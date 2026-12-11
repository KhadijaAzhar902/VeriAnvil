import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import threading
import zipfile
from pathlib import Path

import pytest

from app.execution import analysis as an, outcomes as oc, runtimes, trust, workspace
from app.execution.governor import LocalGovernor
from app.execution.sandbox import build_container_config, effective_hardening, parse_frame
from app.execution.spec import MARKER, JobSpec, SandboxResult
from tests.fixtures import exec_builders as eb

ROOT = Path(__file__).resolve().parents[2]


def spec(**kw):
    d = dict(job_id="j1", image="evalforge/runtime-py312:1", timeout_s=30, memory_mb=256, cpus=1.5, pids=128, disk_mb=64, max_log_bytes=65536)
    return JobSpec(**{**d, **kw})


# ---- container hardening ----------------------------------------------------------------------------------------
def test_container_config_is_hardened():
    c = build_container_config(spec())
    assert c["network_mode"] == "none" and c["network_disabled"] is True
    assert c["read_only"] is True and c["privileged"] is False and c["cap_drop"] == ["ALL"] and "cap_add" not in c
    assert "no-new-privileges:true" in c["security_opt"]
    assert c["user"] == "10001:10001" and c["mem_limit"] == c["memswap_limit"] == "256m"  # no swap
    assert c["nano_cpus"] == 1_500_000_000 and c["pids_limit"] == 128 and c["ipc_mode"] == "private" and c["init"] is True
    assert c["volumes"] is None and c["mounts"] is None and not c.get("binds") and c["auto_remove"] is False
    assert set(c["tmpfs"]) == {"/work", "/tmp"} and all("noexec" in v and "nosuid" in v and "nodev" in v for v in c["tmpfs"].values())
    assert "size=64m" in c["tmpfs"]["/work"]
    assert set(c["environment"]) == {"PYTHONDONTWRITEBYTECODE", "PYTHONUNBUFFERED", "HOME"}  # nothing inherited from the host
    assert c["labels"]["evalforge.sandbox"] == "1" and c["labels"]["evalforge.job"] == "j1"
    flat = json.dumps(c)
    assert "docker.sock" not in flat and "/var/run" not in flat


def test_effective_hardening_reads_daemon_state():
    eff = effective_hardening({"HostConfig": {"NetworkMode": "none", "ReadonlyRootfs": True, "CapDrop": ["ALL"], "Tmpfs": {"/work": "", "/tmp": ""}, "Ulimits": [{"Name": "core", "Soft": 0}]},
                               "Config": {"User": "10001:10001"}})
    assert eff["network_mode"] == "none" and eff["tmpfs"] == ["/tmp", "/work"] and eff["ulimits"] == ["core=0"]


def test_parse_frame_takes_last_marker_and_survives_garbage():
    f = {"stage": "done", "tests": []}
    logs = ("noise\n" + MARKER.strip("\n") + '{"stage":"forged"}\n' + MARKER + json.dumps(f) + "\n").encode()
    assert parse_frame(logs) == f
    assert parse_frame(b"no marker here") is None
    assert parse_frame((MARKER + "{not json").encode()) is None


# ---- outcome classification ------------------------------------------------------------------------------------
def fr(tests=(), **kw):
    t = [{"nodeid": f"t::{n}", "outcome": o, "message": "", "detail": ""} for n, o in tests]
    bad = any(o in ("failed", "error") for _, o in tests)
    return {"stage": "done", "exit_code": 1 if bad else 0, "timed_out": False, "tests": t, "collection_errors": [], "pytest_exitstatus": 1 if bad else 0, "peak_rss_kb": 1000, **kw}


@pytest.mark.parametrize("res,mem,expected", [
    (SandboxResult(frame=fr([("a", "passed")])), 256, oc.PASSED),
    (SandboxResult(frame=fr([("a", "passed"), ("b", "failed")])), 256, oc.TESTS_FAILED),
    (SandboxResult(frame=fr([("a", "error")])), 256, oc.VERIFIER_ERROR),
    (SandboxResult(frame=fr([], collection_errors=[{"message": "x"}], pytest_exitstatus=2)), 256, oc.VERIFIER_ERROR),
    (SandboxResult(frame=fr([], pytest_exitstatus=5)), 256, oc.NO_TESTS),
    (SandboxResult(frame=fr([("a", "passed")], timed_out=True, exit_code=None)), 256, oc.TIMEOUT),
    (SandboxResult(frame=None, wall_timed_out=True), 256, oc.TIMEOUT),
    (SandboxResult(frame=None, oom_killed=True), 256, oc.OOM),
    (SandboxResult(frame=fr([], exit_code=-9, peak_rss_kb=250 * 1024, pytest_exitstatus=None)), 256, oc.OOM),
    (SandboxResult(frame=fr([], exit_code=-9, peak_rss_kb=1000, pytest_exitstatus=None)), 256, oc.KILLED),
    (SandboxResult(frame={"stage": "setup", "setup_error": "bad tar"}), 256, oc.HARNESS_ERROR),
    (SandboxResult(frame=None, exit_code=1), 256, oc.HARNESS_ERROR),
    (SandboxResult(infra_error="daemon down"), 256, oc.INFRA_ERROR),
])
def test_classify(res, mem, expected):
    assert oc.classify(res, mem) == expected


def test_digest_ignores_durations_but_not_outcomes():
    a = [{"nodeid": "x", "outcome": "passed", "duration_s": 1}, {"nodeid": "y", "outcome": "failed", "duration_s": 2}]
    b = [{"nodeid": "y", "outcome": "failed", "duration_s": 9}, {"nodeid": "x", "outcome": "passed", "duration_s": 0.1}]
    c = [{"nodeid": "x", "outcome": "failed"}, {"nodeid": "y", "outcome": "failed"}]
    assert oc.digest("tests_failed", a) == oc.digest("tests_failed", b) != oc.digest("tests_failed", c)


def test_missing_module_detection():
    f = {"collection_errors": [{"message": "ModuleNotFoundError: No module named 'numpy.linalg'", "detail": ""}], "tests": []}
    assert oc.missing_module(f) == "numpy" and oc.missing_module(None) is None


# ---- analysis matrix ---------------------------------------------------------------------------------------------
def J(control, outcome, repeat=0, failed=(), digest=None, exp=(), ident=False, mm=None, skipped=()):
    tests = [{"nodeid": f"t.py::{n}", "outcome": "failed"} for n in failed] + [{"nodeid": f"t.py::{n}", "outcome": "skipped"} for n in skipped] + [{"nodeid": "t.py::ok", "outcome": "passed"}]
    return an.Job("t", control, repeat, outcome, digest or oc.digest(outcome, tests), tests, None, mm, list(exp), ident)


def verdict(jobs):
    v, f, _ = an.analyze_task("t", jobs)
    return v, {x.rule_id for x in f}


def test_analysis_pass_requires_a_rejected_control():
    good = [J("", oc.PASSED), J("c", oc.TESTS_FAILED, failed=["test_x"], exp=["test_x"])]
    assert verdict(good) == ("PASS", set())
    assert verdict([J("", oc.PASSED)]) == ("INCONCLUSIVE", {"EF-RUN-009"})  # passing alone is not enough


@pytest.mark.parametrize("jobs,expected", [
    ([J("", oc.TESTS_FAILED, failed=["a"])], ("FAIL", {"EF-RUN-001", "EF-RUN-009"})),
    ([J("", oc.TIMEOUT)], ("FAIL", {"EF-RUN-002", "EF-RUN-009"})),
    ([J("", oc.OOM)], ("FAIL", {"EF-RUN-003", "EF-RUN-009"})),
    ([J("", oc.VERIFIER_ERROR)], ("FAIL", {"EF-RUN-004", "EF-RUN-009"})),
    ([J("", oc.VERIFIER_ERROR, mm="numpy")], ("INCONCLUSIVE", {"EF-RUN-011", "EF-RUN-009"})),
    ([J("", oc.NO_TESTS)], ("FAIL", {"EF-RUN-013", "EF-RUN-009"})),
    ([J("", oc.INFRA_ERROR)], ("INCONCLUSIVE", {"EF-RUN-010", "EF-RUN-009"})),
    ([J("", oc.PASSED, skipped=["s"]), J("c", oc.TESTS_FAILED, failed=["x"])], ("PASS", {"EF-RUN-012"})),
    ([J("", oc.PASSED, 0, digest="a"), J("", oc.PASSED, 1, digest="b"), J("c", oc.TESTS_FAILED, failed=["x"])], ("FAIL", {"EF-RUN-005"})),
    ([J("", oc.PASSED), J("c", oc.PASSED)], ("FAIL", {"EF-RUN-006"})),
    ([J("", oc.PASSED), J("c", oc.PASSED, ident=True)], ("INCONCLUSIVE", {"EF-RUN-014"})),
    ([J("", oc.PASSED), J("c", oc.VERIFIER_ERROR)], ("INCONCLUSIVE", {"EF-RUN-007"})),
    ([J("", oc.PASSED), J("c", oc.TIMEOUT)], ("INCONCLUSIVE", {"EF-RUN-007"})),
    ([J("", oc.PASSED), J("c", oc.TESTS_FAILED, failed=["other"], exp=["wanted"])], ("INCONCLUSIVE", {"EF-RUN-008"})),
    ([J("", oc.PASSED), J("c", oc.INFRA_ERROR)], ("INCONCLUSIVE", {"EF-RUN-010"})),
    ([J("", oc.PASSED), J("c", oc.TESTS_FAILED, 0, failed=["x"], digest="a"), J("c", oc.TESTS_FAILED, 1, failed=["x"], digest="b")], ("FAIL", {"EF-RUN-005"})),
])
def test_analysis_matrix(jobs, expected):
    assert verdict(jobs) == expected


def test_environment_failure_does_not_count_as_rejected_control():
    # the only control hit an infrastructure failure: it must not be treated as a successful rejection
    v, rules = verdict([J("", oc.PASSED), J("c", oc.INFRA_ERROR)])
    assert v == "INCONCLUSIVE" and "EF-RUN-010" in rules


def test_valid_control_does_not_mask_a_weak_one():
    v, rules = verdict([J("", oc.PASSED), J("good", oc.TESTS_FAILED, failed=["x"]), J("weak", oc.PASSED)])
    assert v == "FAIL" and rules == {"EF-RUN-006"}


def test_run_verdict_aggregation_and_explanation():
    assert an.run_verdict({"a": "PASS", "b": "PASS"}) == "PASS"
    assert an.run_verdict({"a": "PASS", "b": "INCONCLUSIVE"}) == "INCONCLUSIVE"
    assert an.run_verdict({"a": "INCONCLUSIVE", "b": "FAIL"}) == "FAIL"
    assert an.run_verdict({}) == "INCONCLUSIVE"
    assert "not a proof" in an.explain("PASS", {"a": "PASS"})


# ---- governor ----------------------------------------------------------------------------------------------------
def test_local_governor_enforces_every_dimension_and_releases():
    g = LocalGovernor(slots=2, cpu_milli=3000, mem_mb=1000)
    assert g.acquire("a", 1000, 400) and g.acquire("b", 1000, 400)
    assert not g.acquire("c", 500, 100)  # slot limit
    g.release("a")
    assert not g.acquire("c", 2500, 100)  # cpu: 1000 used + 2500 > 3000
    assert not g.acquire("c", 500, 700)  # memory: 400 used + 700 > 1000
    assert g.acquire("c", 500, 100) and g.usage()["slots"] == 2
    g.release("b"), g.release("c")
    assert g.usage()["slots"] == 0


def test_local_governor_is_threadsafe():
    g, got = LocalGovernor(5, 10_000, 10_000), []
    ts = [threading.Thread(target=lambda i=i: got.append(g.acquire(str(i), 100, 100))) for i in range(40)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert sum(got) == 5


def _redis():
    import redis
    url = os.environ.get("EVALFORGE_TEST_REDIS_URL", "redis://127.0.0.1:6380/15")
    try:
        r = redis.Redis.from_url(url)
        r.ping()
        return r
    except Exception:
        pytest.skip("redis not reachable")


def test_redis_governor_matches_local(monkeypatch):
    from app.core.config import get_settings
    from app.execution import governor as gv
    r = _redis()
    s = get_settings()
    monkeypatch.setattr(s, "exec_max_concurrent", 2)
    monkeypatch.setattr(s, "exec_total_cpus", 2.0)
    monkeypatch.setattr(s, "exec_total_memory_mb", 1000)
    monkeypatch.setattr(gv.RedisGovernor, "KEY", "evalforge:test:leases")
    r.delete("evalforge:test:leases")
    g = gv.RedisGovernor(r)
    assert g.acquire("a1", 1000, 400) and g.acquire("b1", 1000, 400) and not g.acquire("c1", 100, 100)
    g.release("a1")
    assert not g.acquire("c1", 1500, 100) and g.acquire("c1", 500, 100) and g.usage()["slots"] == 2
    g.release("b1"), g.release("c1")
    assert g.usage()["slots"] == 0
    r.delete("evalforge:test:leases")


# ---- runtimes / trust -----------------------------------------------------------------------------------------------
def test_runtime_image_mapping_never_trusts_package_images():
    assert runtimes.resolve_image("python:3.12.7-slim") and runtimes.resolve_image(None)
    for bad in ("ubuntu:latest", "python:3.9", "evil/python:3.12", "python:3.12; rm -rf /", "docker.io/library/python:3.12"):
        assert runtimes.resolve_image(bad) is None
    p = runtimes.profiles()[0]
    assert runtimes.check_dependencies(p, ["pyyaml==6.0.2"]) == []
    assert len(runtimes.check_dependencies(p, ["numpy==1.0", "pyyaml>=6", "pytest==1.0.0"])) == 3


def test_bundled_allowlist_matches_the_fixture_builders_exactly():
    listed = {e["slug"]: e["sha256"] for e in json.loads(trust.ALLOWLIST_FILE.read_text())["fixtures"]}
    assert set(listed) == set(eb.EXEC_FIXTURES)
    for slug, (fn, _, _) in eb.EXEC_FIXTURES.items():
        data = fn()
        assert hashlib.sha256(data).hexdigest() == listed[slug], f"{slug}: rebuild with python -m tests.fixtures.build_exec_samples"
        assert (ROOT / "samples" / "exec" / f"{slug}.zip").read_bytes() == data
        assert trust.block_reason(listed[slug]) is None


def test_unlisted_packages_are_blocked_and_disabled_flag_blocks_everything(monkeypatch):
    from app.core.config import get_settings
    assert "allowlist" in trust.block_reason("0" * 64)
    assert "allowlist" in trust.block_reason(hashlib.sha256(b"user upload").hexdigest())
    monkeypatch.setattr(get_settings(), "exec_trusted_sha256", "ab" * 32)
    assert trust.block_reason("ab" * 32) is None
    monkeypatch.setattr(get_settings(), "exec_enabled", False)
    assert "disabled" in trust.block_reason("ab" * 32)


# ---- workspace payload ----------------------------------------------------------------------------------------------
def _plan(zp):
    from app.execution import service
    p = service.build_plans(zp, 1)[0]["fizzbuzz"]
    return workspace.TaskPlan(p["slug"], p["tests"], p["solution"], p["controls"], p["timeout_s"], p["memory_mb"], p["cpus"], p["network"])


def test_payload_contains_only_declared_files_and_swaps_the_solution(tmp_path):
    zp = tmp_path / "g.zip"
    zp.write_bytes(eb.good())
    plan = _plan(zp)
    names = lambda blob: {m.name: tarfile.open(fileobj=io.BytesIO(blob)).extractfile(m).read() for m in tarfile.open(fileobj=io.BytesIO(blob)).getmembers() if m.isfile()}
    oracle = names(workspace.build_payload(zp, plan, None, 0, 1000))
    ctrl = names(workspace.build_payload(zp, plan, "tasks/fizzbuzz/controls/no_buzz.py", 3, 1000))
    assert set(oracle) == set(ctrl) and "ws/tasks/fizzbuzz/solution.py" in oracle and "ws/tasks/fizzbuzz/tests/test_fizzbuzz.py" in oracle
    assert oracle["ws/tasks/fizzbuzz/solution.py"] != ctrl["ws/tasks/fizzbuzz/solution.py"] == eb.CONTROL_NO_BUZZ.encode()
    assert not any("controls" in n or "manifest" in n or "ports" in n for n in oracle)  # controls never leak into the oracle run
    assert json.loads(ctrl["job.json"])["env"] == {"EVALFORGE_REPEAT_INDEX": "3"}


def test_checksum_and_revalidation_guard(tmp_path):
    zp = tmp_path / "g.zip"
    data = eb.good()
    zp.write_bytes(data)
    workspace.verify_archive(zp, hashlib.sha256(data).hexdigest())
    with pytest.raises(workspace.IntegrityError, match="checksum"):
        workspace.verify_archive(zp, "0" * 64)
    with pytest.raises(workspace.IntegrityError, match="missing"):
        workspace.verify_archive(tmp_path / "nope.zip", "0" * 64)
    # checksum matches but the archive violates ingestion policy (path traversal): revalidation rejects it
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../escape.py", "x")
    ep = tmp_path / "e.zip"
    ep.write_bytes(evil.getvalue())
    with pytest.raises(workspace.IntegrityError, match="revalidation"):
        workspace.verify_archive(ep, hashlib.sha256(evil.getvalue()).hexdigest())
