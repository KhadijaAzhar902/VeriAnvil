"""Test doubles for the execution workflow: FakeRunner (no Docker) and a driver that behaves like the Celery exec worker."""
from __future__ import annotations

import io
import re
import tarfile
import threading
from types import SimpleNamespace

from app.core.config import get_settings
from app.execution.governor import LocalGovernor
from app.execution.spec import JobSpec, SandboxResult
from tests.fixtures import exec_builders as eb

TOKEN = "test-operator-token"


def untar(payload: bytes) -> dict[str, bytes]:
    out = {}
    with tarfile.open(fileobj=io.BytesIO(payload)) as tf:
        for m in tf.getmembers():
            if m.isfile():
                out[m.name] = tf.extractfile(m).read()
    return out


def test_names(files: dict[str, bytes]) -> list[str]:
    ids = []
    for name, data in sorted(files.items()):
        if "/tests/" in name and name.endswith(".py"):
            ids += [f"{name[3:]}::{n}" for n in re.findall(r"^def (test_\w+)", data.decode(), re.M)]
    return ids


def frame(files, failed=(), skipped=(), exit_code=None, collection_errors=(), **kw) -> dict:
    tests = []
    for nid in test_names(files):
        o = "failed" if any(f == nid.split("::")[-1] for f in failed) else "skipped" if any(s == nid.split("::")[-1] for s in skipped) else "passed"
        tests.append({"nodeid": nid, "outcome": o, "phase": "call", "duration_s": 0.001, "message": "AssertionError" if o == "failed" else "", "detail": ""})
    bad = any(t["outcome"] == "failed" for t in tests)
    base = {"stage": "done", "exit_code": exit_code if exit_code is not None else (1 if bad else 0), "timed_out": False, "duration_ms": 120, "stdout": "", "stderr": "",
            "stdout_truncated": False, "stderr_truncated": False, "tests": tests, "collection_errors": list(collection_errors), "collected": len(tests),
            "pytest_exitstatus": 1 if bad else 0, "peak_rss_kb": 20000, "cpu_user_s": 0.1, "cpu_sys_s": 0.0, "packages": {}, "harness_ms": 5}
    base.update(kw)
    return base


def result(fr=None, **kw) -> SandboxResult:
    return SandboxResult(container_id="fake" + "0" * 8, image_id="sha256:fake", frame=fr, exit_code=0, duration_ms=150,
                         effective_host_config={"network_mode": "none", "readonly_rootfs": True, "cap_drop": ["ALL"]}, **kw)


CONTROL_TEXTS = {eb.CONTROL_NO_BUZZ: ("test_buzz", "test_fizzbuzz"), eb.CONTROL_OFF_BY_ONE: ("test_fizz", "test_buzz", "test_fizzbuzz"), eb.CONTROL_UNSORTED: ("test_sorted_ports",)}


def faithful_script(spec: JobSpec, files: dict[str, bytes]) -> SandboxResult:
    """Behaves like the real fixtures: known-bad solution texts fail the tests they should fail."""
    sol = next((v.decode() for k, v in files.items() if k.endswith("/solution.py")), "")
    names = test_names(files)
    if sol in CONTROL_TEXTS:
        return result(frame(files, failed=CONTROL_TEXTS[sol]))
    if "return a - b" in sol:
        return result(frame(files, failed=("test_add", "test_negative")))
    if "syntax" in sol or "def add(a, b)\n" in sol:
        return result(frame(files, collection_errors=[{"nodeid": "solution.py", "message": "SyntaxError: invalid syntax", "detail": ""}], tests=[],
                            pytest_exitstatus=2, exit_code=2, collected=0))
    if "return 0" in sol:
        return result(frame(files, failed=("test_add", "test_answer", "test_negative")))
    if "test_callable" in "".join(names):
        return result(frame(files))
    return result(frame(files))


class FakeRunner:
    name = "fake"

    def __init__(self, script=faithful_script):
        self.script, self.calls, self.lock = script, [], threading.Lock()

    def run(self, spec: JobSpec) -> SandboxResult:
        files = untar(spec.payload)
        with self.lock:
            self.calls.append((spec.job_id, files, spec))
        return self.script(spec, files)

    def ping(self) -> bool:
        return True


def attach(env, monkeypatch, runner=None, governor=None):
    """Adds env.exec: enqueue capture + a worker loop that runs the real Celery task function eagerly."""
    from app.api import execution as api_exec
    from app.execution import service, tasks
    from app.worker import celery_app

    s = get_settings()
    monkeypatch.setattr(s, "operator_token", TOKEN)
    runner = runner or FakeRunner()
    governor = governor or LocalGovernor(6, 6000, 4096)
    queue: list[str] = []
    monkeypatch.setattr(api_exec, "_enqueue", lambda ids: [queue.append(str(i)) for i in ids] and len(ids) or 0)
    monkeypatch.setattr(service, "SessionLocal", env.Session)
    monkeypatch.setattr(tasks, "_runner", runner)
    monkeypatch.setattr(tasks, "_governor", governor)
    monkeypatch.setattr(celery_app, "send_task", lambda name, args=None, queue=None, countdown=None, **kw: deferred.append(args[0]))
    deferred: list[str] = []

    def drain(max_rounds=50) -> int:
        n = 0
        for _ in range(max_rounds):
            if not queue and not deferred:
                break
            queue.extend(deferred)
            deferred.clear()
            while queue:
                tasks.run_job.apply(args=[queue.pop(0)])
                n += 1
            if governor.__class__ is LocalGovernor and getattr(governor, "_stuck", False):
                break
        return n

    def post(path, body=None, token=TOKEN, **kw):
        h = {"Authorization": f"Bearer {token}"} if token else {}
        return env.client.post(f"/api/v1/execution{path}", json=body, headers=h, **kw)

    def run_fixture(slug, repeats=2, drain_now=True):
        data = eb.EXEC_FIXTURES[slug][0]()
        up = env.upload(data, name=f"{slug}.zip", auto_qc="false")
        assert up.status_code == 201, up.text
        vid = up.json()["version"]["id"]
        r = post("/runs", {"version_id": vid, "repeats": repeats})
        assert r.status_code == 202, r.text
        if drain_now:
            drain()
        return vid, r.json()["id"]

    env.exec = SimpleNamespace(runner=runner, governor=governor, queue=queue, deferred=deferred, drain=drain, post=post, run_fixture=run_fixture,
                               get=lambda p: env.client.get(f"/api/v1/execution{p}"), service=service, tasks=tasks)
    return env
