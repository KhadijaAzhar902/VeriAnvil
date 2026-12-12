"""Original synthetic fixtures for sandboxed execution (Phase 3). Bytes are deterministic (fixed timestamps, STORED entries),
so their sha256 can live in the committed trusted-fixture allowlist. Nothing here is third-party or confidential."""
from __future__ import annotations

import io
import json
import zipfile
from typing import Callable

from tests.fixtures import builders as b

CONTROL_NO_BUZZ = '''def fizzbuzz(n):
    out = []
    for i in range(1, n + 1):
        word = ("Fizz" if i % 3 == 0 else "")
        out.append(word or str(i))
    return out
'''
CONTROL_OFF_BY_ONE = '''def fizzbuzz(n):
    out = []
    for i in range(1, n):
        word = ("Fizz" if i % 3 == 0 else "") + ("Buzz" if i % 5 == 0 else "")
        out.append(word or str(i))
    return out
'''
CONTROL_UNSORTED = '''import yaml


def load_ports(text):
    data = yaml.safe_load(text) or {}
    return [int(p) for p in data.get("ports", [])]
'''


def make_zip(files: dict[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for name, data in sorted(files.items()):
            zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            zi.create_system = 0  # else bytes and allowlisted hashes differ by OS
            zi.compress_type = zipfile.ZIP_STORED
            zi.external_attr = 0o100644 << 16
            z.writestr(zi, data)
    return buf.getvalue()


def _ctl(cid, path, why, failures):
    return {"id": cid, "path": path, "description": why, "expected_failures": failures}


def good() -> bytes:
    files, m = b.valid_files(), b.valid_manifest()
    m["benchmark"].update(id="synthetic-exec-good", name="Synthetic Exec Good", version="1.0.0")
    files["tasks/fizzbuzz/controls/no_buzz.py"] = CONTROL_NO_BUZZ
    files["tasks/fizzbuzz/controls/off_by_one.py"] = CONTROL_OFF_BY_ONE
    files["tasks/ports/controls/unsorted.py"] = CONTROL_UNSORTED
    m["tasks"][0]["negative_controls"] = [
        _ctl("no-buzz", "tasks/fizzbuzz/controls/no_buzz.py", "Forgets multiples of five", ["test_buzz"]),
        _ctl("off-by-one", "tasks/fizzbuzz/controls/off_by_one.py", "Stops one short", ["test_fizz"])]
    m["tasks"][1]["negative_controls"] = [_ctl("unsorted", "tasks/ports/controls/unsorted.py", "Returns ports unsorted", ["test_sorted_ports"])]
    files["manifest.json"] = json.dumps(m, indent=2)
    return make_zip(files)


def _single(slug: str, task_id: str, instr: str, solution: str, test: str, *, controls=None, env=None, deps=None, extra=None) -> bytes:
    d = f"tasks/{task_id}"
    files = {"README.md": f"# {slug}\nOriginal synthetic execution fixture.\n", f"{d}/instructions.md": instr, f"{d}/solution.py": solution,
             f"{d}/tests/test_{task_id}.py": test}
    task = {"id": task_id, "title": task_id.replace("-", " ").title(), "difficulty": "easy", "tags": ["exec"], "instructions": f"{d}/instructions.md",
            "reference_solution": f"{d}/solution.py", "tests": [f"{d}/tests/test_{task_id}.py"], "verifier": {"type": "pytest", "timeout_s": 30},
            "requirements": [{"id": "R1", "text": "Behaviour is verified by the tests"}]}
    ctl = []
    for cid, src, failures in (controls or []):
        files[f"{d}/controls/{cid}.py"] = src
        ctl.append(_ctl(cid, f"{d}/controls/{cid}.py", f"control {cid}", failures))
    task["negative_controls"] = ctl
    if env:
        task["environment"] = env
    if deps:
        task["dependencies"] = {"python": deps}
    files.update(extra or {})
    m = {"schema_version": "1.0", "benchmark": {"id": slug, "name": slug.replace("-", " ").title(), "version": "1.0.0", "description": "Execution fixture.",
                                                "license": "CC0-1.0", "authors": ["EvalForge synthetic fixtures"]},
         "defaults": {"environment": {"image": "python:3.12.7-slim", "timeout_s": 20, "memory_mb": 128, "cpus": 1, "network": "none"}}, "tasks": [task]}
    files["manifest.json"] = json.dumps(m, indent=2)
    return make_zip(files)


ADD_SOL = "def add(a, b):\n    return a + b\n"
ADD_TEST = "from solution import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n\n\ndef test_negative():\n    assert add(-1, 1) == 0\n"
ADD_WRONG = "def add(a, b):\n    return a - b\n"
INSTR = "# Task\nImplement `add(a, b)` in `solution.py`. Python 3.12.\n"


def bad_oracle() -> bytes:
    return _single("synthetic-exec-bad-oracle", "add", INSTR, ADD_WRONG, ADD_TEST,
                   controls=[("wrong", "def add(a, b):\n    return 0\n", ["test_add"])])


def weak_verifier() -> bytes:
    weak_test = "from solution import add\n\n\ndef test_callable():\n    assert callable(add)\n"
    return _single("synthetic-exec-weak-verifier", "add", INSTR, ADD_SOL, weak_test,
                   controls=[("wrong", ADD_WRONG, ["test_callable"])])


def invalid_control() -> bytes:
    return _single("synthetic-exec-invalid-control", "add", INSTR, ADD_SOL, ADD_TEST,
                   controls=[("syntax-error", "def add(a, b)\n    return a +\n", ["test_add"])])


def flaky() -> bytes:
    t = ("import os\n\nfrom solution import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n\n\ndef test_flaky():\n"
         "    # deterministic flake: fails only on the second repeat\n    assert os.environ.get('EVALFORGE_REPEAT_INDEX') != '1'\n")
    return _single("synthetic-exec-flaky", "add", INSTR, ADD_SOL, t, controls=[("wrong", ADD_WRONG, ["test_add"])])


def timeout() -> bytes:
    sol = "import time\n\n\ndef add(a, b):\n    time.sleep(120)\n    return a + b\n"
    return _single("synthetic-exec-timeout", "add", INSTR, sol, ADD_TEST, env={"timeout_s": 4})


def memory() -> bytes:
    sol = "def add(a, b):\n    hog = bytearray(900 * 1024 * 1024)\n    hog[::4096] = b'x' * len(hog[::4096])\n    return a + b\n"
    return _single("synthetic-exec-memory", "add", INSTR, sol, ADD_TEST, env={"memory_mb": 64, "timeout_s": 20})


def malformed_config() -> bytes:
    return _single("synthetic-exec-malformed-config", "add", INSTR, ADD_SOL, ADD_TEST, controls=[("wrong", ADD_WRONG, ["test_add"])],
                   env={"image": "ubuntu:latest", "memory_mb": 9000}, deps=["numpy==1.26.4"])


ISOLATION_TEST = '''import os
import socket
import threading

from solution import answer


def test_answer():
    assert answer() == 42


def test_network_is_blocked():
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((host, 53), timeout=2).close()
        except OSError:
            continue
        raise AssertionError("outbound connection succeeded")
    try:
        socket.getaddrinfo("example.com", 80)
    except OSError:
        return
    raise AssertionError("DNS resolution worked")


def test_runs_as_non_root():
    assert os.getuid() == 10001 and os.getgid() == 10001


def test_root_filesystem_is_read_only():
    for p in ("/etc/evalforge-probe", "/usr/evalforge-probe", "/opt/evalforge/evil.py"):
        try:
            open(p, "w").close()
        except OSError:
            continue
        raise AssertionError(f"wrote to {p}")


def test_capabilities_dropped_and_no_new_privs():
    status = dict(line.split(":\\t", 1) for line in open("/proc/self/status").read().splitlines() if ":\\t" in line)
    assert int(status["CapEff"], 16) == 0 and int(status["CapBnd"], 16) == 0
    assert status["NoNewPrivs"].strip() == "1"


def test_no_docker_socket_or_host_mounts():
    assert not os.path.exists("/var/run/docker.sock") and not os.path.exists("/run/docker.sock")
    mounts = open("/proc/self/mountinfo").read()
    for needle in ("docker.sock", "/Users", "/mnt/host", "/run/desktop"):
        assert needle not in mounts, needle


def test_no_host_secrets_in_environment():
    bad = [k for k in os.environ if any(w in k.upper() for w in ("TOKEN", "PASSWORD", "SECRET", "DATABASE", "REDIS", "DOCKER_HOST", "AWS_"))]
    assert not bad, bad


def test_disk_quota_is_enforced():
    chunk = b"x" * (1024 * 1024)
    written = 0
    try:
        for i in range(200):
            with open(f"/tmp/fill{i}", "wb") as f:
                f.write(chunk)
            written += 1
    except OSError:
        pass
    assert written < 100, written  # /tmp is a 16 MB tmpfs


def test_process_limit_is_enforced():
    stop, threads, failed = threading.Event(), [], False
    try:
        for _ in range(2000):
            t = threading.Thread(target=stop.wait)
            t.start()
            threads.append(t)
    except (RuntimeError, OSError):
        failed = True
    finally:
        stop.set()
        for t in threads:
            t.join()
    assert failed, "created 2000 threads without hitting the pids limit"
'''


def isolation() -> bytes:
    return _single("synthetic-exec-isolation", "probe", "# Probe\nImplement `answer()` returning 42.\n", "def answer():\n    return 42\n", ISOLATION_TEST,
                   controls=[("zero", "def answer():\n    return 0\n", ["test_answer"])], env={"timeout_s": 30, "memory_mb": 256})



# ---- evaluation suite (Phase 4): four small original tasks used to evaluate (mock) models --------------------------------
def eval_suite() -> bytes:
    from app.llm.mock import BUGGY, CORRECT
    specs = {
        "fizzbuzz": ("FizzBuzz list", "Implement `fizzbuzz(n)` returning a list of strings for 1..n: multiples of 3 are \"Fizz\", of 5 \"Buzz\", of both \"FizzBuzz\", others the decimal string.",
                     "from solution import fizzbuzz\n\n\ndef test_plain():\n    assert fizzbuzz(2) == ['1', '2']\n\n\ndef test_fizz():\n    assert fizzbuzz(3)[-1] == 'Fizz'\n\n\n"
                     "def test_buzz():\n    assert fizzbuzz(5)[-1] == 'Buzz'\n\n\ndef test_fizzbuzz():\n    assert fizzbuzz(15)[-1] == 'FizzBuzz'\n", ["test_buzz", "test_fizzbuzz"]),
        "ports": ("Parse listening ports", "Implement `load_ports(text)`: `text` is YAML with a top-level `ports` list of integers. Return the ports sorted ascending; a document without `ports` gives [].",
                  "from solution import load_ports\n\n\ndef test_sorted():\n    assert load_ports('ports: [8080, 80, 443]') == [80, 443, 8080]\n\n\ndef test_missing():\n    assert load_ports('name: x') == []\n\n\n"
                  "def test_empty():\n    assert load_ports('') == []\n", ["test_sorted"]),
        "slugify": ("Slugify text", "Implement `slugify(text)`: lowercase the text, replace every run of non-alphanumeric characters with a single hyphen and strip leading/trailing hyphens.",
                    "from solution import slugify\n\n\ndef test_basic():\n    assert slugify('Hello World') == 'hello-world'\n\n\ndef test_punctuation():\n    assert slugify('Hello,   World!') == 'hello-world'\n\n\n"
                    "def test_edges():\n    assert slugify('  --A b--  ') == 'a-b'\n", ["test_punctuation", "test_edges"]),
        "running-total": ("Running total", "Implement `running_total(nums)` returning the cumulative sums of a list of numbers, e.g. [1, 2, 3] -> [1, 3, 6]. An empty list gives [].",
                          "from solution import running_total\n\n\ndef test_basic():\n    assert running_total([1, 2, 3]) == [1, 3, 6]\n\n\ndef test_empty():\n    assert running_total([]) == []\n\n\n"
                          "def test_negative():\n    assert running_total([5, -2, 1]) == [5, 3, 4]\n", ["test_basic", "test_negative"]),
    }
    files = {"README.md": "# Synthetic evaluation suite\nOriginal fixture for model evaluation.\n"}
    tasks = []
    for tid, (title, instr, test, expect) in specs.items():
        d = f"tasks/{tid}"
        files[f"{d}/instructions.md"] = f"# {title}\n\n{instr}\n"
        files[f"{d}/solution.py"] = CORRECT[tid][1]
        files[f"{d}/tests/test_{tid.replace('-', '_')}.py"] = test
        files[f"{d}/controls/buggy.py"] = BUGGY[tid]
        tpath = f"{d}/tests/test_{tid.replace('-', '_')}.py"
        files[f"{d}/rubric.json"] = json.dumps({"name": f"{title} rubric", "criteria": [
            {"id": "correct", "description": "Produces the specified results", "weight": 0.7, "kind": "automated", "verifier_ref": tpath},
            {"id": "clarity", "description": "Readable, idiomatic code", "weight": 0.3, "kind": "manual"}]}, indent=2)
        tasks.append({"id": tid, "title": title, "difficulty": "easy", "tags": ["eval"], "instructions": f"{d}/instructions.md", "reference_solution": f"{d}/solution.py",
                      "tests": [tpath], "verifier": {"type": "pytest", "timeout_s": 8}, "rubric": f"{d}/rubric.json",
                      "requirements": [{"id": "R1", "text": "Behaviour matches the specification"}],
                      "negative_controls": [_ctl("buggy", f"{d}/controls/buggy.py", "Plausible but incorrect", expect)],
                      **({"dependencies": {"python": ["pyyaml==6.0.2"]}} if tid == "ports" else {})})
    m = {"schema_version": "1.0", "benchmark": {"id": "synthetic-eval-suite", "name": "Synthetic Eval Suite", "version": "1.0.0", "description": "Four small original Python tasks for model evaluation.",
                                                "license": "CC0-1.0", "authors": ["EvalForge synthetic fixtures"]},
         "defaults": {"environment": {"image": "python:3.12.7-slim", "timeout_s": 8, "memory_mb": 128, "cpus": 1, "network": "none"}}, "tasks": tasks}
    files["manifest.json"] = json.dumps(m, indent=2)
    return make_zip(files)


# slug -> (builder, expected runtime verdict, rule ids that must be present)
EXEC_FIXTURES: dict[str, tuple[Callable[[], bytes], str, set[str]]] = {
    "synthetic-exec-good": (good, "PASS", set()),
    "synthetic-exec-bad-oracle": (bad_oracle, "FAIL", {"EF-RUN-001"}),
    "synthetic-exec-weak-verifier": (weak_verifier, "FAIL", {"EF-RUN-006"}),
    "synthetic-exec-invalid-control": (invalid_control, "INCONCLUSIVE", {"EF-RUN-007"}),
    "synthetic-exec-flaky": (flaky, "FAIL", {"EF-RUN-005"}),
    "synthetic-exec-timeout": (timeout, "FAIL", {"EF-RUN-002"}),
    "synthetic-exec-memory": (memory, "FAIL", {"EF-RUN-003"}),
    "synthetic-exec-malformed-config": (malformed_config, "INCONCLUSIVE", {"EF-RUN-011"}),
    "synthetic-exec-isolation": (isolation, "PASS", set()),
    "synthetic-eval-suite": (eval_suite, "PASS", set()),
}
