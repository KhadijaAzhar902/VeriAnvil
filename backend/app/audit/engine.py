"""Execution-backed verifier audit over imported tasks. All candidate code runs only inside the existing sandbox.

Stages per task: oracle repeats (varying hash seed) -> stubs -> mutants -> differential probes on surviving mutants ->
alternative valid solutions -> requirement traceability. A finding is `confirmed` only when it rests on an observed,
re-runnable sandbox result whose interpretation needs no judgement about the instruction.
"""
from __future__ import annotations

import ast
import difflib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field

from app.audit import variants as V
from app.audit.harbor import AuditTask, tree_sha256
from app.execution import outcomes as oc
from app.execution.spec import JobSpec, Runner
from app.execution.workspace import pack_payload
from app.qc.rules.coverage import COVERS

IMAGE = "evalforge/runtime-py312:1"
ORACLE_REPEATS = 5
LOG_BYTES = 16 * 1024
MAX_WITNESSES = 5


@dataclass
class Run:
    outcome: str
    digest: str
    tests: list[dict]
    duration_ms: int
    error: str | None = None

    @property
    def failed(self) -> list[str]:
        return sorted(t["nodeid"] for t in self.tests if t["outcome"] in ("failed", "error"))


@dataclass
class Finding:
    id: str
    task: str
    defect: str  # weak_verifier | overly_strict | flaky | broken_reference | untraced_requirement
    confidence: str  # confirmed | heuristic
    message: str
    evidence: dict = field(default_factory=dict)


class Auditor:
    def __init__(self, runner: Runner, use_probes: bool = True, parallel: int = 4):
        self.runner, self.use_probes, self.parallel = runner, use_probes, parallel
        self.jobs = 0
        self.job_ms = 0
        self.limits: dict[str, int] = {}  # per-task cap for variants, so a looping mutant does not burn the full timeout

    def execute(self, t: AuditTask, solution: str, seed: int = 0, tests: dict[str, str] | None = None, extra: dict[str, str] | None = None) -> Run:
        limit = min(t.timeout_s, self.limits.get(t.name, t.timeout_s))
        files = {t.solution_name: solution.encode()}
        tests = t.tests if tests is None else tests
        files.update({k: v.encode() for k, v in {**tests, **(extra or {})}.items()})
        files.update(t.support)
        job = {"timeout_s": limit, "test_paths": sorted(tests), "pythonpath": ["", "tests"], "workdir": "ws",
               "env": {"PYTHONHASHSEED": str(seed)}, "max_log_bytes": LOG_BYTES}
        spec = JobSpec(job_id=f"audit-{t.name}"[:60], image=IMAGE, timeout_s=limit, memory_mb=t.memory_mb, cpus=t.cpus,
                       pids=64, disk_mb=32, max_log_bytes=LOG_BYTES, payload=pack_payload(job, files))
        res = self.runner.run(spec)
        outcome = oc.classify(res, t.memory_mb)
        tests_out = (res.frame or {}).get("tests") or []
        self.jobs += 1
        self.job_ms += res.duration_ms
        return Run(outcome, oc.digest(outcome, tests_out), tests_out, res.duration_ms, res.infra_error)

    def _many(self, t: AuditTask, sources: list[str]) -> list[Run]:
        with ThreadPoolExecutor(self.parallel) as ex:
            return list(ex.map(lambda s: self.execute(t, s), sources))

    def differing_probes(self, t: AuditTask, candidate: str, order_free: bool) -> list[dict] | None:
        """Run reference and candidate side by side on the in-spec probe inputs. None = could not compare."""
        fns = V.public_functions(t.solution)
        if not (self.use_probes and t.probes and fns):
            return None
        module = t.solution_name[:-3]
        test = (
            "import copy, json, pytest\n"
            f"import _ef_reference as ref\nimport {module} as cand\n"
            f"PROBES = json.loads({json.dumps(json.dumps(t.probes))})\n"
            "def obs(mod, args):\n"
            "    try:\n"
            f"        v = getattr(mod, {fns[0]!r})(*copy.deepcopy(args))\n"
            f"        if {order_free} and isinstance(v, (list, tuple)): v = sorted(v, key=repr)\n"
            "        return ('returns', type(v).__name__, sorted(map(repr, v)) if isinstance(v, set) else repr(v))\n"
            "    except Exception as e:\n"
            "        return ('raises', type(e).__name__)\n"
            "@pytest.mark.parametrize('i', range(len(PROBES)))\n"
            "def test_probe(i):\n"
            "    a, b = obs(ref, PROBES[i]), obs(cand, PROBES[i])\n"
            "    assert a == b, f'EFDIFF reference={a!r} candidate={b!r}'\n"
        )
        run = self.execute(t, candidate, tests={"tests/test_ef_probe.py": test}, extra={"_ef_reference.py": t.solution})
        if run.outcome not in (oc.PASSED, oc.TESTS_FAILED):
            return None
        out = []
        for r in run.tests:
            m = re.search(r"\[(\d+)\]$", r["nodeid"])
            if r["outcome"] == "failed" and m:
                d = re.search(r"EFDIFF (.*)", r.get("message") or r.get("detail") or "")
                out.append({"input": t.probes[int(m.group(1))], "observed": d.group(1)[:300] if d else "differs"})
        return out


def _witness(t: AuditTask, v: V.Variant, run: Run, extra: dict | None = None) -> dict:
    diff = "\n".join(difflib.unified_diff(_normal(t.solution), v.source.splitlines(), "reference", v.id, lineterm="", n=1))
    return {"variant": v.id, "kind": v.kind, "operator": v.operator, "description": v.description, "diff": diff[:2000],
            "source": v.source, "outcome": run.outcome, "digest": run.digest, "failed_tests": run.failed, **(extra or {})}


def _normal(source: str) -> list[str]:
    return ast.unparse(ast.parse(source)).splitlines()


def audit_task(a: Auditor, t: AuditTask) -> dict:
    started, jobs0, ms0 = time.monotonic(), a.jobs, a.job_ms
    findings: list[Finding] = []
    stats: dict = {}

    def add(defect: str, confidence: str, message: str, evidence: dict) -> None:
        findings.append(Finding(f"{t.name}:{defect}:{len(findings) + 1}", t.name, defect, confidence, message, evidence))

    def done(status: str) -> dict:
        return {"task": t.name, "status": status, "sha256": tree_sha256(t.root), "unmapped": t.unmapped, "blockers": t.blockers,
                "findings": [asdict(f) for f in findings], "stats": {**stats, "jobs": a.jobs - jobs0, "job_ms": a.job_ms - ms0,
                                                                     "wall_s": round(time.monotonic() - started, 2)}}

    if t.requirements:
        covered = {r for src in t.tests.values() for m in COVERS.finditer(src) for r in re.split(r"[,\s]+", m.group(1).strip()) if r}
        for q in t.requirements:
            if q["id"] not in covered:
                add("untraced_requirement", "heuristic", f"requirement {q['id']} has no annotated test: {q['text']}", {"requirement": q})

    oracle = [a.execute(t, t.solution, seed=s) for s in range(ORACLE_REPEATS)]
    stats["oracle"] = [r.outcome for r in oracle]
    if any(r.outcome in oc.ENV_OUTCOMES for r in oracle):
        return done("inconclusive")
    if len({r.digest for r in oracle}) > 1:
        add("flaky", "confirmed", "reference solution gets different test results under different Python hash seeds",
            {"runs": [{"seed": s, "outcome": r.outcome, "digest": r.digest, "failed_tests": r.failed} for s, r in enumerate(oracle)],
             "source": t.solution, "variant": "reference", "kind": "seed"})
        return done("audited")
    a.limits[t.name] = max(10, int(5 * max(r.duration_ms for r in oracle) / 1000) + 1)
    stats["variant_timeout_s"] = min(t.timeout_s, a.limits[t.name])
    if oracle[0].outcome != oc.PASSED:
        add("broken_reference", "confirmed", "the reference solution does not pass its own tests",
            {"variant": "reference", "kind": "oracle", "source": t.solution, "outcome": oracle[0].outcome,
             "digest": oracle[0].digest, "failed_tests": oracle[0].failed})
        return done("audited")

    # stubs
    sv = V.stubs(t.solution)
    accepted = [(v, r) for v, r in zip(sv, a._many(t, [v.source for v in sv])) if r.outcome == oc.PASSED]
    stats["stubs"], stats["stubs_accepted"] = len(sv), len(accepted)
    if accepted:
        add("weak_verifier", "confirmed", f"{len(accepted)} do-nothing solution(s) pass every test",
            {"witnesses": [_witness(t, v, r) for v, r in accepted]})

    # mutants
    order_free = bool(V.ORDER_PHRASE.search(t.instruction))
    mv = V.mutants(t.solution)
    survivors = [(v, r) for v, r in zip(mv, a._many(t, [v.source for v in mv])) if r.outcome == oc.PASSED]
    with ThreadPoolExecutor(a.parallel) as ex:
        diffs = list(ex.map(lambda p: a.differing_probes(t, p[0].source, order_free), survivors))
    confirmed = [(v, r, d) for (v, r), d in zip(survivors, diffs) if d]
    unproven = [(v, r) for (v, r), d in zip(survivors, diffs) if d is None]
    stats.update(mutants=len(mv), mutants_survived=len(survivors), survivors_behaviour_differs=len(confirmed),
                 survivors_no_observed_difference=sum(1 for d in diffs if d == []), survivors_unprobed=len(unproven))
    if confirmed:
        add("weak_verifier", "confirmed", f"{len(confirmed)} of {len(mv)} mutants pass every test although they behave differently on probe inputs",
            {"witnesses": [_witness(t, v, r, {"differs_on": d[:3]}) for v, r, d in confirmed[:MAX_WITNESSES]]})
    elif unproven:
        add("weak_verifier", "heuristic", f"{len(unproven)} of {len(mv)} mutants pass every test (no probe inputs: they may be equivalent)",
            {"witnesses": [_witness(t, v, r) for v, r in unproven[:MAX_WITNESSES]]})

    # alternative valid solutions
    av = V.alternatives(t.solution, t.instruction)
    rejected = []
    discarded = 0
    for v, r in zip(av, a._many(t, [v.source for v in av])):
        if r.outcome != oc.TESTS_FAILED and r.outcome != oc.VERIFIER_ERROR:
            continue
        # guard against a bad generator: under the same equivalence, the alternative must match the reference on every probe
        if v.operator in ("refactor", "exception-message", "result-order") and a.differing_probes(t, v.source, order_free):
            discarded += 1
            continue
        rejected.append((v, r))
    stats.update(alternatives=len(av), alternatives_rejected=len(rejected), alternatives_discarded=discarded)
    for v, r in rejected:
        add("overly_strict", "confirmed" if v.by_construction else "heuristic", f"a valid alternative solution is rejected ({v.description})",
            {"licence": v.licence, "witnesses": [_witness(t, v, r)]})
    return done("audited")
