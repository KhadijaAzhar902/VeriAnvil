"""Runs inside the sealed VM (no outbound network). Baselines with Harbor, then verifier stress on saved artifacts.

    python3 run.py baseline TASK...      Harbor oracle (x REPEATS) and nop for v40 and v41
    python3 run.py stress TASK...        re-run both verifiers on changed copies of the oracle's artifacts

The candidate (a set of artifacts) is judged by the 4.0 and the 4.1 verifier. A candidate that 4.0 accepts and 4.1
rejects is evidence of a 4.0 defect confirmed by the maintainers' repair, not by this tool.

Results: ~/out/baseline.json and ~/out/stress-<task>.json. Verdicts are read from outside the task container.
Changes made to task copies are limited to naming prebuilt images in task.toml (see `prepare`).
"""
import ast
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import variants as V  # copy of backend/app/audit/variants.py

HOME = Path.home()
OUT = HOME / "out"
WORK = HOME / "work"
VERSIONS = ("v40", "v41")
REPEATS = 3
RUN_TIMEOUT = 600
MAX_MUTANTS_PER_FILE = 24
MAX_DATA_CHANGES = 30
MAX_CANDIDATES = 16  # per task: each verifier run takes 1-2 minutes in this VM
LIMITS = ["--network", "none", "--memory", "2g", "--memory-swap", "3g", "--cpus", "2", "--pids-limit", "512"]


def sh(*args, timeout=RUN_TIMEOUT, **kw):
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "timeout")


def docker(*args, **kw):
    return sh("sudo", "docker", *args, **kw)


def config(task: str, version: str) -> dict:
    return tomllib.loads((HOME / "bundle" / version / "tasks" / task / "task.toml").read_text())


# --------------------------------------------------------------------------- Harbor baselines
def prepare(task: str, version: str) -> Path:
    """Copy of the task whose task.toml names the images built during preparation, so nothing is built while sealed."""
    src = HOME / "bundle" / version / "tasks" / task
    dst = WORK / version / task
    if dst.exists():
        return dst
    shutil.copytree(src, dst)
    text = (dst / "task.toml").read_text()
    text = re.sub(r"(?m)^docker_image\s*=.*\n", "", text)
    text = text.replace("[environment]", f'[environment]\ndocker_image = "va/{task}-environment:{version}"', 1)
    text += f'\n[verifier.environment]\ndocker_image = "va/{task}-tests:{version}"\n'
    (dst / "task.toml").write_text(text)
    return dst


def harbor(task: str, version: str, agent: str, attempt: int) -> dict:
    name = f"{version}-{task}-{agent}-{attempt}"
    jobs = HOME / "jobs"
    started = time.time()
    p = sh("sudo", str(HOME / "harbor" / "bin" / "harbor"), "run", "-p", str(prepare(task, version)), "-a", agent,
           "-o", str(jobs), "--job-name", name, "-y", timeout=1800)
    sh("sudo", "chown", "-R", "runner:runner", str(jobs))
    rewards, error, trial = None, None, None
    for result in (jobs / name).glob("*/result.json"):
        data = json.loads(result.read_text())
        trial = str(result.parent)
        rewards = (data.get("verifier_result") or {}).get("rewards")
        error = (data.get("exception_info") or {}).get("exception_message")
    if trial is None:
        error = (p.stdout + p.stderr)[-1500:]
    return {"task": task, "version": version, "agent": agent, "attempt": attempt, "reward": (rewards or {}).get("reward"),
            "rewards": rewards, "error": error and error[-600:], "seconds": round(time.time() - started), "trial": trial}


def baseline(tasks: list[str]) -> None:
    path = OUT / "baseline.json"
    rows = json.loads(path.read_text()) if path.exists() else []
    for task in tasks:
        for version in VERSIONS:
            for agent, attempt in [("oracle", i) for i in range(REPEATS)] + [("nop", 0)]:
                row = harbor(task, version, agent, attempt)
                rows.append(row)
                path.write_text(json.dumps(rows, indent=1))
                print(task, version, agent, attempt, row["reward"], row["seconds"], "ERR" if row["error"] else "", flush=True)


# --------------------------------------------------------------------------- candidates
def collect(task: str, version: str, dest: Path, solved: bool) -> list[str]:
    """Copy the declared artifacts out of a fresh environment container, after the reference solution or untouched."""
    paths = [a if isinstance(a, str) else a["source"] for a in config(task, "v41").get("artifacts", [])]
    name = "va-collect"
    docker("rm", "-f", name)
    docker("run", "-d", "--name", name, *LIMITS, f"va/{task}-environment:{version}", "sleep", "3600")
    if solved:
        docker("cp", str(HOME / "bundle" / version / "tasks" / task / "solution") + "/.", f"{name}:/solution")
        p = docker("exec", name, "bash", "/solution/solve.sh", timeout=1200)
        if p.returncode:
            raise RuntimeError(f"solve.sh exit {p.returncode}: {(p.stdout + p.stderr)[-600:]}")
    got = []
    for path in paths:
        target = dest / path.strip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        if docker("cp", f"{name}:{path.rstrip('/')}", str(target)).returncode == 0:
            got.append(path)
    docker("rm", "-f", name)
    sh("sudo", "chown", "-R", "runner:runner", str(dest))
    return got


def judge(task: str, version: str, artifacts: Path) -> dict:
    """One verifier run in a fresh offline container holding only the artifacts and the tests."""
    name = f"va-judge-{version}"
    docker("rm", "-f", name)
    started = time.time()
    docker("run", "-d", "--name", name, *LIMITS, f"va/{task}-tests:{version}", "sleep", "3600")
    docker("cp", str(HOME / "bundle" / version / "tasks" / task / "tests") + "/.", f"{name}:/tests")
    for path in [a if isinstance(a, str) else a["source"] for a in config(task, "v41").get("artifacts", [])]:
        local = artifacts / path.strip("/")
        if local.exists():
            parent = str(Path(path.rstrip("/")).parent)
            docker("exec", name, "mkdir", "-p", parent)
            docker("cp", str(local), f"{name}:{parent}/")
    docker("exec", name, "mkdir", "-p", "/logs/verifier")
    timeout = min(int(config(task, version)["verifier"].get("timeout_sec", 600)), RUN_TIMEOUT)
    p = docker("exec", name, "bash", "/tests/test.sh", timeout=timeout)
    logs = WORK / "logs" / version
    shutil.rmtree(logs, ignore_errors=True)
    logs.mkdir(parents=True)
    docker("cp", f"{name}:/logs/verifier/.", str(logs))
    docker("rm", "-f", name)
    sh("sudo", "chown", "-R", "runner:runner", str(logs))
    reward = None
    try:
        if (logs / "reward.json").exists():
            reward = float(json.loads((logs / "reward.json").read_text())["reward"])
        elif (logs / "reward.txt").exists():
            reward = float((logs / "reward.txt").read_text().strip())
    except (ValueError, KeyError, TypeError):
        pass
    if p.returncode == 124:
        reward = None
    return {"accepted": None if reward is None else reward >= 1, "reward": reward, "exit": p.returncode,
            "seconds": round(time.time() - started, 1), "tail": (p.stdout + p.stderr)[-500:] if reward is None else ""}


def leaves(value, path=()):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from leaves(v, (*path, k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from leaves(v, (*path, i))
    else:
        yield path, value


def json_changes(text: str):
    """(id, expected, new text). "fail": the content changed. "pass": only its representation changed."""
    data = json.loads(text)
    yield "reformat", "pass", json.dumps(data, indent=4, sort_keys=True) + "\n"
    seen: set = set()
    for path, value in leaves(data):
        shape = tuple("#" if isinstance(p, int) else p for p in path)
        if shape in seen or not path:
            continue
        seen.add(shape)
        copy = json.loads(text)
        holder = copy
        for p in path[:-1]:
            holder = holder[p]
        label = "/".join(map(str, path))
        if isinstance(value, bool):
            holder[path[-1]] = not value
        elif isinstance(value, (int, float)):
            holder[path[-1]] = value * 1.5 + 7
        elif isinstance(value, str):
            holder[path[-1]] = value + "-x"
        else:
            holder[path[-1]] = 1
        yield f"value:{label}", "fail", json.dumps(copy)
        del holder[path[-1]]
        yield f"drop:{label}", "fail", json.dumps(copy)


def sql_changes(text: str):
    statements = [s for s in text.split(";") if s.strip()]
    step = max(1, len(statements) // 8)
    for i in range(0, len(statements), step):
        yield f"drop-statement:{i}", "fail", ";".join(statements[:i] + statements[i + 1:]) + ";\n"
    for n, m in enumerate(list(re.finditer(r"(?<![\w'-])\d+(?![\w'-])", text))[:8]):
        yield f"number:{n}", "fail", text[: m.start()] + str(int(m.group()) + 1) + text[m.end():]


def candidates(base: Path, instruction: str):
    """(id, kind, expected, relative path, new bytes or None to delete)."""
    files = sorted(p for p in base.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    data_count = 0
    for f in files:
        rel = f.relative_to(base).as_posix()
        try:
            text = f.read_text("utf-8")
        except UnicodeDecodeError:
            yield f"delete:{rel}", "state", "fail", rel, None
            continue
        if not text.strip():
            continue
        yield f"delete:{rel}", "state", "fail", rel, None
        if f.suffix == ".py":
            try:
                ast.parse(text)
            except SyntaxError:
                continue
            mutants = V.mutants(text)
            step = max(1, len(mutants) // MAX_MUTANTS_PER_FILE)
            for m in mutants[::step][:MAX_MUTANTS_PER_FILE]:
                yield f"{rel}:{m.id}:{m.operator}", "code-mutant", "fail", rel, m.source.encode()
            for a in V.alternatives(text, instruction):
                yield f"{rel}:{a.id}", "alternative", "pass", rel, a.source.encode()
        elif f.suffix in (".json", ".sql"):
            for cid, expected, new in (json_changes if f.suffix == ".json" else sql_changes)(text):
                if data_count >= MAX_DATA_CHANGES:
                    break
                data_count += 1
                yield f"{rel}:{cid}", "data", expected, rel, new.encode()


def budget(items: list) -> list:
    """Keep all deletions and alternatives (up to half the budget), then spread the rest evenly over the other candidates."""
    if len(items) <= MAX_CANDIDATES:
        return items
    first = [c for c in items if c[1] in ("state", "alternative")][: MAX_CANDIDATES // 2]
    rest = [c for c in items if c not in first]
    room = MAX_CANDIDATES - len(first)
    return first + [rest[int(i * len(rest) / room)] for i in range(room)]


def stress(tasks: list[str]) -> None:
    for task in tasks:
        started = time.time()
        root = WORK / "stress" / task
        shutil.rmtree(root, ignore_errors=True)
        instruction = (HOME / "bundle" / "v41" / "tasks" / task / "instruction.md").read_text()
        report = {"task": task, "base": None, "controls": {}, "candidates": [], "errors": []}
        # a base both verifiers accept, preferring the older version's reference solution
        for version in VERSIONS:
            try:
                got = collect(task, version, root / f"oracle-{version}", solved=True)
            except RuntimeError as e:
                report["errors"].append(f"{version}: {e}")
                continue
            verdicts = {v: judge(task, v, root / f"oracle-{version}") for v in VERSIONS}
            report["controls"][f"oracle-{version}"] = {"artifacts": got, **verdicts}
            if all(x["accepted"] for x in verdicts.values()):
                report["base"] = version
                break
        collect(task, "v40", root / "nop", solved=False)
        report["controls"]["nop"] = {v: judge(task, v, root / "nop") for v in VERSIONS}
        out = OUT / f"stress-{task}.json"
        if report["base"]:
            base = root / f"oracle-{report['base']}"
            seen = set()
            for cid, kind, expected, rel, new in budget(list(candidates(base, instruction))):
                digest = (rel, hashlib.sha256(new or b"").hexdigest(), new is None)
                if digest in seen:
                    continue
                seen.add(digest)
                trial = root / "candidate"
                shutil.rmtree(trial, ignore_errors=True)
                shutil.copytree(base, trial)
                (trial / rel).unlink() if new is None else (trial / rel).write_bytes(new)
                verdicts = {v: judge(task, v, trial) for v in VERSIONS}
                report["candidates"].append({"id": cid, "kind": kind, "expected": expected, **verdicts})
                out.write_text(json.dumps(report, indent=1))
                print(task, cid[:70], *[verdicts[v]["accepted"] for v in VERSIONS], flush=True)
        report["seconds"] = round(time.time() - started)
        out.write_text(json.dumps(report, indent=1))
        print(task, "done", report["base"], len(report["candidates"]), report["seconds"], flush=True)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    {"baseline": baseline, "stress": stress}[sys.argv[1]](sys.argv[2:])
