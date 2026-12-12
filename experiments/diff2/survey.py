"""Static survey of public benchmark data: counts only, nothing downloaded is executed or copied out.

Usage: python -I experiments/diff2/survey.py DATA_DIR TB2_DIR OUT.json

DATA_DIR holds tb1/, tau-bench/, OSWorld/ (git clones), harbor_registry.json and the dataset row dumps
(humaneval.json, mbpp.json, bigcodebench.json, swe_verified.json, swe_pro.json). TB2_DIR is a clone of
terminal-bench-2. Python sources are only parsed with `ast`; shell scripts are only pattern-matched.

Counts read directly from files are under "measured". Anything inferred from text patterns is under
"signals" and is a heuristic, not a verified property of the task.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import tomllib
import warnings
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.audit.harbor import load_task  # noqa: E402  (read-only importer, stdlib only)

warnings.filterwarnings("ignore")  # SyntaxWarnings from third-party source strings

SIGNALS = {
    "reads_files": r"\bopen\(|\bPath\(|os\.path\.|os\.stat|\.exists\(\)|read_text|read_bytes",
    "runs_processes": r"\bsubprocess\b|os\.system\(|os\.popen\(",
    "talks_to_service": r"\brequests\.|\bhttpx\b|\bsocket\b|https?://(localhost|127\.0\.0\.1)|psycopg|\bredis\b",
    "inspects_os_state": r"\bpwd\.|\bgrp\.|getfacl|systemctl|crontab|\bps aux\b|/proc/|os\.getuid|st_mode",
}
NETWORK_INSTALL = r"\b(apt-get|apt|pip3?|uv pip|npm|cargo) +(update|install)\b|\bcurl\b|\bwget\b|\buvx\b"
LANG = {".py": "python", ".sh": "shell", ".js": "javascript", ".ts": "typescript", ".c": "c", ".cpp": "c++",
        ".rs": "rust", ".go": "go", ".r": "r", ".java": "java", ".rb": "ruby", ".sql": "sql", ".ml": "ocaml"}


def read(p: Path) -> str:
    return p.read_text("utf-8", errors="replace") if p.is_file() and p.stat().st_size < 2_000_000 else ""


def commit(d: Path) -> str:
    return subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


def top(c: Counter, n: int = 15) -> dict:
    return dict(c.most_common(n))


def py_parses(src: str) -> bool:
    try:
        ast.parse(src)
        return True
    except (SyntaxError, ValueError):
        return False


def imports_of(src: str) -> set[str]:
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):
        return set()
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            out.add(n.module.split(".")[0])
    return out


def shell_shape(script: str) -> str:
    """Coarse shape of a reference solution script."""
    body = [ln.strip() for ln in script.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not body:
        return "empty"
    heredocs = len(re.findall(r"<<-?\s*['\"]?\w+", script))
    if re.search(NETWORK_INSTALL, script):
        return "needs network or package install"
    if heredocs:
        return "writes files with heredocs (plus commands)"
    return "plain commands" if len(body) > 1 else "single command"


def terminal_tasks(dirs: list[Path], layout: str) -> dict:
    m = {k: Counter() for k in ("has", "solution_files", "test_files", "runner", "base_image", "shape",
                                "category", "environment", "heredoc_targets")}
    offline = 0
    sig: Counter = Counter()
    blockers: Counter = Counter()
    runnable = 0
    for d in dirs:
        sol_dir = d / "solution"
        solve = sol_dir / "solve.sh" if layout == "harbor" else d / "solution.sh"
        sols = [p for p in sol_dir.rglob("*") if p.is_file()] if layout == "harbor" else (
            [solve] if solve.is_file() else [p for p in [d / "solution.yaml"] if p.is_file()])
        runner = d / "tests" / "test.sh" if layout == "harbor" else d / "run-tests.sh"
        tests = [p for p in (d / "tests").rglob("*") if p.is_file()] if (d / "tests").is_dir() else []
        docker = d / ("environment/Dockerfile" if layout == "harbor" else "Dockerfile")
        compose = list(d.glob("environment/docker-compose*.y*ml" if layout == "harbor" else "docker-compose*.y*ml"))
        cfg_text = read(d / ("task.toml" if layout == "harbor" else "task.yaml"))
        m["has"].update({"reference solution": bool(sols), "solve script": solve.is_file(),
                         "verifier script": runner.is_file(), "test files": bool(tests),
                         "Dockerfile": docker.is_file(), "compose file": bool(compose)})
        for p in sols:
            m["solution_files"][LANG.get(p.suffix.lower(), "other")] += 1
        if solve.is_file():
            script = read(solve)
            m["shape"][shell_shape(script)] += 1
            targets = re.findall(r"\bcat\s*>+\s*[\"']?([\w./${}-]+)[\"']?\s*<<|\bcat\s*<<-?\s*[\"']?\w+[\"']?\s*>+\s*[\"']?([\w./${}-]+)", script)
            m["heredoc_targets"].update({LANG.get(Path(a or b).suffix.lower(), "other") for a, b in targets})
        exts = {LANG.get(p.suffix.lower()) for p in tests} - {None, "shell"}
        m["test_files"].update(exts or {"shell only" if tests else "none"})
        run_text = read(runner)
        m["runner"]["mentions pytest" if "pytest" in run_text else "no pytest"] += 1
        m["environment"]["verifier installs or downloads at test time"] += bool(re.search(NETWORK_INSTALL, run_text))
        dtext = read(docker)
        froms = re.findall(r"^FROM\s+(?:--platform=\S+\s+)?(\S+)", dtext, re.M)
        if froms:
            m["base_image"][froms[-1].split("@")[0].split(":")[0]] += 1
        m["environment"]["Dockerfile installs packages"] += bool(re.search(NETWORK_INSTALL, dtext))
        if layout == "harbor":
            cfg = tomllib.loads(cfg_text) if cfg_text else {}
            env = cfg.get("environment", {})
            m["category"][str(cfg.get("metadata", {}).get("category", "?")).lower()] += 1
            m["environment"]["names a prebuilt image"] += "docker_image" in env
            m["environment"]["allows internet"] += bool(env.get("allow_internet"))
            m["environment"]["requests a GPU"] += bool(env.get("gpus"))
            t = load_task(d)
            runnable += t.runnable
            blockers.update(t.blockers)
        else:
            cat = re.search(r"^category:\s*(.+)$", cfg_text, re.M)
            m["category"][cat.group(1).strip().lower() if cat else "?"] += 1
        services = sum(1 for p in compose if len(re.findall(r"^\s{2}[\w-]+:\s*$", read(p).split("services:")[-1], re.M)) > 1)
        m["environment"]["compose file with more than one service (approx.)"] += bool(services)

        verifier_src = "\n".join(read(p) for p in tests if p.suffix in (".py", ".sh"))
        for name, rx in SIGNALS.items():
            sig[name] += bool(re.search(rx, verifier_src))
        sig["uses_absolute_container_paths"] += bool(re.search(r"[\"'](/app|/tests|/logs|/srv|/etc|/var|/home|/root|/usr|/tmp|/workspace|/data|/output)\b", verifier_src))
        files, procs, svc = (bool(re.search(SIGNALS[k], verifier_src)) for k in ("reads_files", "runs_processes", "talks_to_service"))
        offline += not svc and not services and solve.is_file() and shell_shape(read(solve)) != "needs network or package install"
        sig["shape: " + ("talks to a service" if svc else "runs processes" if procs else
                         "reads files only" if files else "none of these")] += 1
    out = {"measured": {"tasks": len(dirs), "has": dict(m["has"]), "solution_files_by_language": top(m["solution_files"]),
                        "solve_script_shape (pattern match)": top(m["shape"]), "test_file_languages (tasks)": top(m["test_files"]),
                        "verifier_runner": dict(m["runner"]), "environment": dict(m["environment"]),
                        "base_image": top(m["base_image"]),
                        "heredoc_target_languages (tasks)": top(m["heredoc_targets"]), "category": top(m["category"])},
           "signals (heuristic, verifier source)": dict(sig),
           "estimate": {"no_service_and_offline_solution (upper bound for a state-based adapter)": offline}}
    if layout == "harbor":
        out["current_importer"] = {"runnable": runnable, "blockers": dict(blockers)}
    return out


def function_rows(rows: list[dict], solution, tests, extra=lambda r: {}) -> dict:
    stdlib = set(sys.stdlib_module_names)
    parsed_s = parsed_t = stdlib_only = 0
    third: Counter = Counter()
    ex: Counter = Counter()
    for r in rows:
        s, t = solution(r), tests(r)
        parsed_s += py_parses(s)
        parsed_t += py_parses(t)
        missing = (imports_of(s) | imports_of(t)) - stdlib
        stdlib_only += not missing
        third.update(missing)
        ex.update(k for k, v in extra(r).items() if v)
    return {"tasks": len(rows), "reference_parses_as_python": parsed_s, "tests_parse_as_python": parsed_t,
            "imports_only_stdlib": stdlib_only, "third_party_imports": top(third), **dict(ex)}


def diff_paths(patch: str) -> list[str]:
    return re.findall(r"^diff --git a/(\S+) b/", patch, re.M)


def swe(rows: list[dict], lang_key: str | None) -> dict:
    repos = Counter(r["repo"] for r in rows)
    patch_lang: Counter = Counter()
    test_lang: Counter = Counter()
    nfiles: Counter = Counter()
    for r in rows:
        paths = diff_paths(r["patch"])
        patch_lang.update({LANG.get(Path(p).suffix, "other") for p in paths})
        test_lang.update({LANG.get(Path(p).suffix, "other") for p in diff_paths(r["test_patch"])})
        nfiles["1" if len(paths) == 1 else "2-3" if len(paths) <= 3 else "4+"] += 1
    out = {"tasks": len(rows), "repositories": len(repos), "largest_repositories": top(repos, 5),
           "has_reference_patch": sum(bool(r["patch"].strip()) for r in rows),
           "files_changed_by_reference_patch": dict(nfiles), "patch_languages (tasks)": top(patch_lang),
           "test_patch_languages (tasks)": top(test_lang)}
    if lang_key:
        out["repository_language"] = top(Counter(r[lang_key] for r in rows))
    return out


def tau(root: Path) -> dict:
    out = {"commit": commit(root), "task_files": {}}
    everything: set[str] = set()
    for p in sorted((root / "tau_bench" / "envs").glob("*/tasks*.py")):
        tree = ast.parse(read(p))  # tasks are either Task(instruction=...) calls or {"instruction": ...} dicts
        values = [k.value for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "Task"
                  for k in n.keywords if k.arg == "instruction"]
        values += [v for n in ast.walk(tree) if isinstance(n, ast.Dict)
                   for k, v in zip(n.keys, n.values) if isinstance(k, ast.Constant) and k.value == "instruction"]
        instr = {ast.unparse(v) for v in values}
        everything |= instr
        out["task_files"][f"{p.parent.name}/{p.name}"] = {"tasks": len(values), "distinct_instructions": len(instr)}
    out["distinct_instructions_across_all_files"] = len(everything)
    return out


def osworld(root: Path) -> dict:
    domains, funcs, results = Counter(), Counter(), Counter()
    multi = 0
    for p in sorted((root / "evaluation_examples" / "examples").rglob("*.json")):
        d = json.loads(read(p))
        domains[p.parent.name] += 1
        ev = d.get("evaluator", {})
        f = ev.get("func")
        multi += isinstance(f, list)
        funcs.update(f if isinstance(f, list) else [f])
        res = ev.get("result") or []
        results.update((x or {}).get("type", "?") for x in (res if isinstance(res, list) else [res]))
    return {"commit": commit(root), "tasks": sum(domains.values()), "domains": dict(domains),
            "distinct_evaluator_functions": len(funcs), "most_common_evaluator_functions": top(funcs, 8),
            "distinct_result_getter_types": len(results), "most_common_result_getters": top(results, 8),
            "tasks_with_several_evaluator_functions": multi}


def registry(path: Path, tb2: set[str]) -> dict:
    data = json.loads(read_big(path))
    entries = [t for d in data for t in d.get("tasks", [])]
    unique = {(t.get("git_url"), t.get("path")) for t in entries}
    by_repo = Counter(u for u, _ in unique)
    names = {d["name"] for d in data}
    return {"datasets (name+version)": len(data), "distinct_dataset_names": len(names), "task_entries": len(entries),
            "distinct (git_url, path) tasks": len(unique), "distinct_tasks_by_source": top(by_repo, 8),
            "entries_from_terminal_bench_2_repo": sum("terminal-bench-2.git" in str(t.get("git_url")) for t in entries),
            "datasets_with_terminal_or_swe_in_name": sorted(n for n in names if "terminal" in n or "swe" in n.lower())}


def read_big(p: Path) -> str:
    return p.read_text("utf-8")


def main(data: Path, tb2: Path, out: Path) -> None:
    rows = {n: json.loads(read_big(data / f"{n}.json"))["rows"]
            for n in ("humaneval", "mbpp", "bigcodebench", "swe_verified", "swe_pro")}
    tb2_dirs = sorted(d for d in tb2.iterdir() if (d / "task.toml").is_file())
    tb1_dirs = sorted(d for d in (data / "tb1" / "original-tasks").iterdir() if (d / "task.yaml").is_file())
    shared = {d.name for d in tb1_dirs} & {d.name for d in tb2_dirs}
    result = {
        "terminal_bench_2": {"commit": commit(tb2), **terminal_tasks(tb2_dirs, "harbor")},
        "terminal_bench_1": {"commit": commit(data / "tb1"), **terminal_tasks(tb1_dirs, "tb1")},
        "overlap": {"tb1_and_tb2_same_task_name": len(shared)},
        "humaneval": function_rows(rows["humaneval"], lambda r: r["prompt"] + r["canonical_solution"], lambda r: r["test"]),
        "mbpp_test_split": function_rows(rows["mbpp"], lambda r: r["code"].replace("\r\n", "\n"),
                                         lambda r: "\n".join([r.get("test_setup_code") or "", *r["test_list"]]),
                                         lambda r: {"has_extra_challenge_tests": r.get("challenge_test_list")}),
        "bigcodebench": function_rows(rows["bigcodebench"], lambda r: r["code_prompt"] + r["canonical_solution"],
                                      lambda r: r["test"], lambda r: {"tests_use_unittest": "unittest" in r["test"],
                                                                      "tests_use_mocks": "mock" in r["test"]}),
        "swe_bench_verified": swe(rows["swe_verified"], None),
        "swe_bench_pro": swe(rows["swe_pro"], "repo_language"),
        "tau_bench": tau(data / "tau-bench"),
        "osworld": osworld(data / "OSWorld"),
        "harbor_registry": registry(data / "harbor_registry.json", {d.name for d in tb2_dirs}),
    }
    out.write_text(json.dumps(result, indent=1) + "\n", "utf-8", newline="\n")


if __name__ == "__main__":
    main(*(Path(a) for a in sys.argv[1:4]))
