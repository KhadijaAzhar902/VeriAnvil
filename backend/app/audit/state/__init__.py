"""State-based verifier audit for shell tasks: judge a verifier by the environment states it accepts.

Nothing here reads the source language of a solution or verifier beyond splitting the reference script into steps.
The stages are separate functions so another task format or mutation strategy can replace one of them:

  load      ingestion        task directory -> StateTask (with blockers)
  execute   invocation       StateTask + Scenario -> Observation (inside the existing sandbox)
  *_scenarios  mutation      which scripts and state perturbations to try, and what a sound verifier should say
  audit     evidence, verdict   findings, each carrying the scenario needed to run it again

Supported subset: one /app directory seeded from environment/seed/, a bash solution/solve.sh and a tests/test.sh
that writes /logs/verifier/reward.txt, using only what the fixed runtime image provides. No Dockerfile is built.
Processes, services, users and files outside /app are not observed.
"""
from __future__ import annotations

import hashlib
import json
import re
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath

from app.audit.harbor import tree_sha256
from app.audit.variants import ORDER_PHRASE
from app.execution import outcomes as oc
from app.execution.spec import JobSpec, Runner
from app.execution.workspace import pack_payload
from app.qc.rules.coverage import COVERS

IMAGE = "evalforge/runtime-py312:1"
SCRATCH = ("/app", "/logs", "/solution", "/tests")
ORACLE_REPEATS = 5
LOG_BYTES = 64 * 1024
MARK = "@@EFSTATE@@"
DRIVER = Path(__file__).with_name("driver.py")

PRESERVE = re.compile(r"\bunchanged\b|\bdo not (delete|change|modify|touch|remove)\b|\bkeep(ing)? (the )?(rest|other)", re.I)
REMOVAL = re.compile(r"\b(delete|remove|move)\b", re.I)
EXACT_FORMAT = re.compile(r"\b(exact(ly)?|compact|indent|byte|minified|format(ted)? as)\b", re.I)


@dataclass
class StateTask:
    name: str
    root: Path
    instruction: str = ""
    solve: str = ""
    seed: dict[str, bytes] = field(default_factory=dict)
    solution_files: dict[str, bytes] = field(default_factory=dict)
    test_files: dict[str, bytes] = field(default_factory=dict)
    requirements: list[dict] = field(default_factory=list)
    timeout_s: int = 30
    blockers: list[str] = field(default_factory=list)


@dataclass
class Scenario:
    id: str
    script: str | None  # None = the agent did nothing
    perturb: list[list[str]] = field(default_factory=list)


@dataclass
class Observation:
    reward: float | None
    state: dict
    before: dict
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.reward is not None and self.reward >= 1

    @property
    def digest(self) -> str:
        raw = json.dumps([self.passed, comparable(self.state), self.error], sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]


def comparable(state: dict) -> dict:
    return {k: (v["type"], v["mode"], v.get("sha"), v.get("target")) for k, v in state.items()}


# --------------------------------------------------------------------------- ingestion
def _files(directory: Path) -> dict[str, bytes]:
    return {p.relative_to(directory).as_posix(): p.read_bytes() for p in sorted(directory.rglob("*"))
            if p.is_file() and not p.is_symlink() and p.stat().st_size <= 512 * 1024}


def load(root: Path) -> StateTask:
    root = Path(root)
    t = StateTask(name=root.name, root=root)
    for attr, rel in (("instruction", "instruction.md"), ("solve", "solution/solve.sh")):
        if (root / rel).is_file():
            setattr(t, attr, (root / rel).read_text("utf-8").replace("\r\n", "\n"))
        else:
            t.blockers.append(f"no {rel}")
    if not (root / "tests" / "test.sh").is_file():
        t.blockers.append("no tests/test.sh")
    if (root / "task.toml").is_file():
        cfg = tomllib.loads((root / "task.toml").read_text("utf-8"))
        t.timeout_s = max(1, min(int(cfg.get("verifier", {}).get("timeout_sec", 30)), 60))
    else:
        t.blockers.append("no task.toml")
    if (root / "environment" / "docker-compose.yaml").is_file():
        t.blockers.append("multi-service environments are not supported")
    t.seed = _files(root / "environment" / "seed")
    t.solution_files = _files(root / "solution")
    t.test_files = _files(root / "tests")
    if (root / "audit.json").is_file():
        t.requirements = json.loads((root / "audit.json").read_text("utf-8")).get("requirements", [])
    return t


# --------------------------------------------------------------------------- verifier invocation
def execute(runner: Runner, t: StateTask, scenario: Scenario) -> Observation:
    files = {f"ef/seed/{k}": v for k, v in t.seed.items()}
    files.update({f"ef/solution/{k}": v for k, v in t.solution_files.items()})
    files.update({f"ef/tests/{k}": v for k, v in t.test_files.items()})
    files["ef/scenario.json"] = json.dumps({"script": scenario.script, "perturb": scenario.perturb,
                                            "timeout_s": t.timeout_s}).encode()
    files["test_ef_driver.py"] = DRIVER.read_bytes().replace(b"\r\n", b"\n")
    limit = t.timeout_s * 2
    job = {"timeout_s": limit, "test_paths": ["test_ef_driver.py"], "pythonpath": [""], "workdir": "ws",
           "max_log_bytes": LOG_BYTES}
    spec = JobSpec(job_id=f"state-{t.name}"[:60], image=IMAGE, timeout_s=limit, memory_mb=512, cpus=1.0, pids=64,
                   disk_mb=32, max_log_bytes=LOG_BYTES, payload=pack_payload(job, files), scratch_dirs=SCRATCH)
    res = runner.run(spec)
    outcome = oc.classify(res, spec.memory_mb)
    lines = [ln for ln in ((res.frame or {}).get("stdout") or "").splitlines() if ln.startswith(MARK)]
    if outcome != oc.PASSED or len(lines) != 1:
        return Observation(None, {}, {}, error=res.infra_error or f"driver did not report ({outcome})")
    data = json.loads(lines[0][len(MARK):])
    return Observation(data["reward"], data["after"], data["before"])


# --------------------------------------------------------------------------- mutation strategies
def steps(script: str) -> list[str]:
    """Split a script into top-level commands, keeping heredocs, continuations and compound blocks whole."""
    out, buf, depth, heredoc = [], [], 0, None
    for line in script.splitlines():
        stripped = line.strip()
        if heredoc:
            buf.append(line)
            if stripped == heredoc:
                heredoc = None
        else:
            if not buf and (not stripped or stripped.startswith("#")):
                continue
            buf.append(line)
            if m := re.search(r"<<-?\s*['\"]?(\w+)", line):
                heredoc = m.group(1)
            words = re.findall(r"(?:^|;)\s*(if|for|while|until|case|fi|done|esac)\b", stripped)
            depth += sum(w in ("if", "for", "while", "until", "case") for w in words)
            depth -= sum(w in ("fi", "done", "esac") for w in words)
        if not heredoc and depth <= 0 and not stripped.endswith(("\\", "&&", "||", "|")):
            out.append("\n".join(buf))
            buf, depth = [], 0
    return out + (["\n".join(buf)] if buf else [])


def step_scenarios(t: StateTask) -> list[Scenario]:
    parts = steps(t.solve)
    skip = re.compile(r"^\s*(set\s|cd\s|#)")
    return [Scenario(f"skip-step-{i}", "\n".join(parts[:i] + parts[i + 1:]) + "\n")
            for i, p in enumerate(parts) if not skip.match(p)]


def named(t: StateTask, rel: str) -> bool:
    """Does the instruction mention this path, its file name, or a `*.ext` pattern covering it?"""
    p = PurePosixPath(rel)
    return any(s and s in t.instruction for s in (rel, p.name, f"*{p.suffix}" if p.suffix else ""))


def state_scenarios(t: StateTask, before: dict, after: dict) -> list[tuple[Scenario, str, str]]:
    """(scenario, expectation, confidence). expectation: "fail" or "pass" for a sound verifier."""
    out: list[tuple[Scenario, str, str]] = []

    def add(op: str, rel: str, expect: str, sure: bool) -> None:
        out.append((Scenario(f"{op}:{rel}", t.solve, [[op, rel]]), expect, "confirmed" if sure else "heuristic"))

    for rel, info in after.items():
        if info["type"] != "file":
            continue
        text = info.get("text")
        if before.get(rel, {}).get("sha") == info["sha"]:
            if PRESERVE.search(t.instruction):  # collateral damage to a file the task says to leave alone
                add("delete", rel, "fail", True)
                add("append_line", rel, "fail", True)
            continue
        sure = named(t, rel)
        add("delete", rel, "fail", sure)
        if info.get("text") != "":
            add("truncate", rel, "fail", sure)
        add("append_line", rel, "fail", sure)
        if text is None:
            continue
        if len(text.splitlines()) > 1:
            add("drop_last_line", rel, "fail", sure)
            if ORDER_PHRASE.search(t.instruction):
                add("reverse_lines", rel, "pass", True)
        if text and not EXACT_FORMAT.search(t.instruction):
            add("toggle_newline", rel, "pass", False)
        if rel.endswith(".json"):
            try:
                json.loads(text)
            except ValueError:
                continue
            add("reformat_json", rel, "pass", not EXACT_FORMAT.search(t.instruction))
    if REMOVAL.search(t.instruction):
        for rel, info in before.items():
            if info["type"] == "file" and rel not in after and rel in t.seed:
                add("restore", rel, "fail", True)
    return out


# --------------------------------------------------------------------------- evidence and verdict
@dataclass
class Finding:
    id: str
    task: str
    defect: str
    confidence: str
    message: str
    evidence: dict


def audit(runner: Runner, t: StateTask, parallel: int = 4) -> dict:
    findings: list[Finding] = []
    jobs: list[tuple[str, Observation]] = []

    def run_all(scenarios: list[Scenario]) -> list[Observation]:
        with ThreadPoolExecutor(parallel) as ex:
            obs = list(ex.map(lambda s: execute(runner, t, s), scenarios))
        jobs.extend((s.id, o) for s, o in zip(scenarios, obs))
        return obs

    def add(defect: str, confidence: str, message: str, scenarios: list[tuple[Scenario, Observation]]) -> None:
        findings.append(Finding(f"{t.name}/{defect}/{len(findings)}", t.name, defect, confidence, message,
                                {"witnesses": [{**asdict(s), "reward": o.reward, "digest": o.digest} for s, o in scenarios[:5]]}))

    checks = "".join(v.decode("utf-8", "replace") for v in t.test_files.values())
    covered = {r.strip() for m in COVERS.finditer(checks) for r in m.group(1).split(",")}
    for req in t.requirements:
        if req["id"] not in covered:
            findings.append(Finding(f"{t.name}/untraced_requirement/{len(findings)}", t.name, "untraced_requirement",
                                    "confirmed", f"no `# covers:` tag for requirement {req['id']}", {}))

    nop = Scenario("nop", None)
    oracles = [Scenario(f"oracle-{i}", t.solve) for i in range(ORACLE_REPEATS)]
    observed = run_all([nop, *oracles])
    nop_obs, oracle_obs = observed[0], observed[1:]
    if nop_obs.passed:
        add("weak_verifier", "confirmed", "verifier passes when nothing at all was done", [(nop, nop_obs)])
    passes = [o.passed for o in oracle_obs]
    if not any(o.error for o in oracle_obs):
        if any(passes) and not all(passes):
            add("flaky", "confirmed", f"reference passed {sum(passes)} of {len(passes)} identical runs",
                list(zip(oracles, oracle_obs)))
        elif not any(passes):
            add("broken_reference", "confirmed", "verifier rejects the reference solution in every run",
                [(oracles[0], oracle_obs[0])])

    reference = oracle_obs[0]
    stable = all(passes) and len({json.dumps(comparable(o.state), sort_keys=True) for o in oracle_obs}) == 1
    equivalent = 0
    if stable:
        skipped = step_scenarios(t)
        for s, o in zip(skipped, run_all(skipped)):
            if o.error:
                continue
            diff = sorted(k for k in {*o.state, *reference.state}
                          if comparable(o.state).get(k) != comparable(reference.state).get(k))
            if not diff:
                equivalent += 1
            elif o.passed:
                add("weak_verifier", "confirmed" if any(named(t, k) for k in diff) else "heuristic",
                    f"verifier passes although a step was skipped and {', '.join(diff[:3])} differs", [(s, o)])
        plan = state_scenarios(t, reference.before, reference.state)
        for (s, expect, confidence), o in zip(plan, run_all([p[0] for p in plan])):
            if o.error or o.passed == (expect == "pass"):
                continue
            if expect == "fail":
                add("weak_verifier", confidence, f"verifier still passes after {s.id}", [(s, o)])
            else:
                add("overly_strict", confidence, f"verifier rejects an equivalent result ({s.id})", [(s, o)])

    inconclusive = [{"scenario": i, "reason": o.error} for i, o in jobs if o.error]
    if not stable:
        inconclusive.append({"scenario": "mutation analysis", "reason": "reference does not pass consistently with one final state"})
    return {"task": t.name, "sha256": tree_sha256(t.root), "status": "audited", "jobs": len(jobs),
            "oracle_and_nop": {"reference_passes": sum(passes), "of": len(passes), "nop_passes": nop_obs.passed},
            "skipped_steps_with_same_state": equivalent, "inconclusive": inconclusive,
            "findings": [asdict(f) for f in findings]}
