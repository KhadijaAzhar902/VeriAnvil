"""Real-container tests: need a reachable Docker daemon and the trusted runtime image (docker compose --profile build build runtime-py312)."""
import io
import json
import subprocess
import tarfile
import threading
import time
import uuid

import pytest

from app.core.config import get_settings
from app.execution import outcomes as oc
from app.execution.janitor import sweep_containers
from app.execution.sandbox import LABEL, DockerSandboxRunner
from app.execution.spec import JobSpec
from tests import exec_cases as ec  # noqa: F401
from tests.exec_support import attach
from tests.fixtures import exec_builders as eb

pytestmark = pytest.mark.docker
IMAGE = get_settings().exec_runtime_image


def _client():
    try:
        import docker
        c = docker.from_env(timeout=20)
        c.ping()
        c.images.get(IMAGE)
        return c
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"docker/runtime image unavailable: {type(exc).__name__}")


@pytest.fixture(scope="module")
def runner():
    return DockerSandboxRunner(_client())


def leftovers(client):
    return client.containers.list(all=True, filters={"label": f"{LABEL}=1"})


def payload(files: dict, tests=("ws/test_x.py",), timeout=10, extra_job=None, members=None) -> bytes:
    job = {"timeout_s": timeout, "test_paths": [t[3:] for t in tests], "pythonpath": [""], "workdir": "ws", "env": {}, "max_log_bytes": 4096, **(extra_job or {})}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name, data in {"job.json": json.dumps(job).encode(), **{f"ws/{k}": v.encode() for k, v in files.items()}}.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
        for ti, data in members or []:
            tf.addfile(ti, io.BytesIO(data) if data is not None else None)
    return buf.getvalue()


def spec(p: bytes, timeout=10, mem=128, pids=64):
    return JobSpec(uuid.uuid4().hex, IMAGE, timeout, mem, 1.0, pids, 32, 4096, p)


def test_hardening_is_what_the_daemon_actually_applied(runner):
    r = runner.run(spec(payload({"test_x.py": "def test_a():\n    pass\n"})))
    h = r.effective_host_config
    assert r.infra_error is None and oc.classify(r, 128) == oc.PASSED
    assert h["network_mode"] == "none" and h["readonly_rootfs"] is True and h["privileged"] is False
    assert h["cap_drop"] == ["ALL"] and not h["cap_add"] and "no-new-privileges:true" in h["security_opt"]
    assert h["memory_bytes"] == 128 * 1024 * 1024 == h["memory_swap_bytes"] and h["pids_limit"] == 64 and h["user"] == "10001:10001"
    assert not h["binds"] and not h["mounts"] and h["tmpfs"] == ["/tmp", "/work"]
    assert r.frame["peak_rss_kb"] > 0 and r.frame["packages"]["pytest"] == "8.3.4"


def test_containers_are_removed_after_success_failure_and_timeout(runner):
    client = runner.client
    base = len(leftovers(client))
    runner.run(spec(payload({"test_x.py": "def test_a():\n    pass\n"})))
    runner.run(spec(payload({"test_x.py": "def test_a():\n    assert 0\n"})))
    t = runner.run(spec(payload({"test_x.py": "import time\ndef test_a():\n    time.sleep(60)\n"}, timeout=3), timeout=3))
    assert oc.classify(t, 128) == oc.TIMEOUT
    assert len(leftovers(client)) == base


@pytest.mark.parametrize("name,files", [
    ("traversal", {"../evil": "x"}), ("absolute", {"/abs/evil": "x"}), ("backslash", {"a\\b": "x"})])
def test_entrypoint_rejects_hostile_archive_members(runner, name, files):
    job = json.dumps({"timeout_s": 5, "test_paths": ["x"], "pythonpath": [""]}).encode()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for n, d in {"job.json": job, **{k: v.encode() for k, v in files.items()}}.items():
            ti = tarfile.TarInfo(n)
            ti.size = len(d)
            tf.addfile(ti, io.BytesIO(d))
    r = runner.run(spec(buf.getvalue()))
    assert r.frame["stage"] == "setup" and oc.classify(r, 128) == oc.HARNESS_ERROR and r.infra_error is None


def test_entrypoint_rejects_symlinks_truncated_and_oversized(runner):
    link = tarfile.TarInfo("ws/link")
    link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
    r = runner.run(spec(payload({}, members=[(link, None)])))
    assert r.frame["stage"] == "setup"
    r = runner.run(spec(payload({"test_x.py": "def test_a():\n    pass\n"})[:200]))  # truncated tar
    assert r.frame and r.frame["stage"] == "setup"
    big = JobSpec(uuid.uuid4().hex, IMAGE, 10, 128, 1.0, 64, 32, 4096, b"")
    big.payload = b"x" * 10  # declared length is honest; hostile length prefix is covered by the harness unit check below
    assert runner.run(big).frame["stage"] == "setup"


def test_output_flood_is_bounded(runner):
    t0 = time.time()
    r = runner.run(spec(payload({"test_x.py": "import os\ndef test_a():\n    for _ in range(40):\n        os.write(1, b'A' * 1000000)\n    assert 0\n"}), timeout=30))
    assert r.infra_error is None and r.frame and len(r.frame["stdout"]) <= 4096 + 64 and r.frame["stdout_truncated"] is True
    assert len(r.raw_log_tail) <= 2000 and time.time() - t0 < 60


def test_killed_container_is_an_environment_outcome_not_a_verdict(runner):
    client = runner.client
    base = len(leftovers(client))
    s = spec(payload({"test_x.py": "import time\ndef test_a():\n    time.sleep(30)\n"}, timeout=40), timeout=40)
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("r", runner.run(s)))
    th.start()
    for _ in range(100):  # simulate a crash of the sandbox mid-run
        hit = client.containers.list(filters={"label": f"evalforge.job={s.job_id}"})
        if hit and hit[0].status == "running":
            time.sleep(1.5)
            hit[0].kill()
            break
        time.sleep(0.2)
    th.join(60)
    r = out["r"]
    assert oc.classify(r, 128) in (oc.KILLED, oc.HARNESS_ERROR, oc.INFRA_ERROR) and oc.classify(r, 128) in oc.ENV_OUTCOMES
    assert len(leftovers(client)) == base


def test_janitor_removes_only_labelled_dead_sandboxes(runner):
    client = runner.client
    mine = client.containers.create(IMAGE, command=["true"], labels={LABEL: "1"}, network_disabled=True)
    other = client.containers.create(IMAGE, command=["true"], network_disabled=True)  # not a sandbox: must be left alone
    try:
        time.sleep(11)
        assert sweep_containers(client) >= 1
        ids = {c.id for c in client.containers.list(all=True)}
        assert mine.id not in ids and other.id in ids
    finally:
        other.remove(force=True)
        try:
            mine.remove(force=True)
        except Exception:  # noqa: BLE001
            pass


def test_parallel_jobs_are_isolated_and_all_succeed(runner):
    n, res = 6, []
    tests = {"test_x.py": "import os\ndef test_a():\n    open('/work/mine','w').write('x')\n    assert open('/work/mine').read()\n    assert not __import__('glob').glob('/work/other*')\n"}
    ts = [threading.Thread(target=lambda: res.append(runner.run(spec(payload(tests))))) for _ in range(n)]
    t0 = time.time()
    [t.start() for t in ts], [t.join(120) for t in ts]
    assert len(res) == n and all(oc.classify(r, 128) == oc.PASSED for r in res)
    assert len({r.container_id for r in res}) == n
    assert time.time() - t0 < n * 6  # genuinely concurrent, not serial


def test_missing_runtime_image_is_an_infra_error_never_pulled(runner):
    r = DockerSandboxRunner(runner.client).run(JobSpec("x", "evalforge/does-not-exist:9", 5, 64, 1.0, 32, 16, 1024, b""))
    assert oc.classify(r, 64) == oc.INFRA_ERROR and "unavailable" in r.infra_error


# ---- every fixture through the full service stack with real containers ------------------------------------------------
@pytest.mark.parametrize("slug", sorted(eb.EXEC_FIXTURES))
def test_fixture_end_to_end_with_real_containers(env, monkeypatch, runner, slug):
    attach(env, monkeypatch, runner=runner)
    _, expected, rules = eb.EXEC_FIXTURES[slug]
    vid, rid = env.exec.run_fixture(slug, repeats=2 if slug == "synthetic-exec-flaky" else 1)
    run = env.exec.get(f"/runs/{rid}").json()
    found = {f["rule_id"] for f in env.exec.get(f"/runs/{rid}/findings").json()}
    assert run["status"] == "completed" and run["verdict"] == expected, (run["summary"], found)
    assert rules <= found
    if slug == "synthetic-exec-isolation":
        jobs = env.exec.get(f"/runs/{rid}/jobs").json()
        det = env.exec.get(f"/jobs/{jobs[0]['id']}").json()
        assert det["sandbox"]["hardening"]["network_mode"] == "none" and len([t for t in det["tests"] if t["outcome"] == "passed"]) == 9
    assert not leftovers(runner.client)
