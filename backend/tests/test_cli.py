import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests.eval_support import attach_eval
from tests.exec_support import TOKEN
from tests.intel_cases import E, S

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "cli"))
import verianvil_cli as cli  # noqa: E402


@pytest.fixture()
def gate(env, monkeypatch):
    attach_eval(env, monkeypatch)

    def fake_post(url, token, body, timeout):
        r = env.client.post(url.split("8000", 1)[-1] if "8000" in url else url.replace("http://testserver", ""), json=body, headers={"Authorization": f"Bearer {token}"})
        return r.status_code, r.json()
    monkeypatch.setattr(cli, "_post", fake_post)
    vid, good = env.ev.start([E], trials=2)
    _, weak = env.ev.start([S], trials=2)

    def run(*argv, token=TOKEN):
        out, err = io.StringIO(), io.StringIO()
        full = ["check", "--api", "http://127.0.0.1:8000", *argv] + (["--token", token] if token else [])
        return cli.main(full, out, err), out.getvalue(), err.getvalue()
    return env, run, vid, good, weak


def pol(tmp_path, cfg):
    p = tmp_path / "policy.json"
    p.write_text(json.dumps(cfg))
    return str(p)


def test_exit_pass_fail_inconclusive(gate, tmp_path):
    env, run, vid, good, weak = gate
    p = pol(tmp_path, {"evaluation": {"min_mean_score": 0.9}})
    code, out, _ = run("--benchmark", "synthetic-eval-suite", "--version", "1.0.0", "--run-id", good, "--policy-file", p)
    assert code == 0 and "quality gate: PASS" in out and "mock-provider" in out  # mock data is called out in the text output
    code, out, _ = run("--version-id", vid, "--run-id", weak, "--policy-file", p)
    assert code == 1 and "FAIL" in out and "How to fix" in out and "evaluation.min_mean_score" in out
    inc = pol(tmp_path, {"runtime": {"required": True}})
    code, out, _ = run("--version-id", vid, "--policy-file", inc)
    assert code == 2 and "Missing evidence" in out and "not a failure, but not a pass" in out
    code, out, _ = run("--version-id", vid, "--policy-file", inc, "--strict")
    assert code == 1 and "treated as failure" in out


def test_json_output_file_and_github_summary(gate, tmp_path, monkeypatch):
    env, run, vid, good, weak = gate
    p = pol(tmp_path, {"evaluation": {"min_mean_score": 0.9}})
    outfile, summary = tmp_path / "r.json", tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    code, out, _ = run("--version-id", vid, "--run-id", weak, "--policy-file", p, "--json", "--output", str(outfile), "--github")
    data = json.loads(out[out.index("{"):])
    assert code == 1 and data["decision"] == "FAIL" and data["exit_code"] == 1 and json.loads(outfile.read_text())["decision"] == "FAIL"
    assert "::error title=VeriAnvil evaluation.min_mean_score::" in out and "| evaluation.min_mean_score | FAIL |" in summary.read_text()
    code, _, _ = run("--version-id", vid, "--run-id", weak, "--policy-file", p, "--no-record")
    assert code == 1
    code, out, _ = run("--version-id", vid, "--policy-file", p, "--run-id", good)
    assert code == 0
    assert len([c for c in env.client.get("/api/v1/quality/checks").json()]) == 2  # --no-record left no trace


def test_stored_policy_references(gate, tmp_path):
    env, run, vid, good, weak = gate
    env.client.post("/api/v1/quality/policies", json={"name": "ci", "config": {"evaluation": {"min_mean_score": 0.5}}}, headers={"Authorization": f"Bearer {TOKEN}"})
    assert run("--version-id", vid, "--policy", "ci", "--run-id", good)[0] == 0
    assert run("--version-id", vid, "--policy", "ci@1", "--run-id", good)[0] == 0
    code, _, err = run("--version-id", vid, "--policy", "ci@9", "--run-id", good)
    assert code == 3 and "404" in err and "policy not found" in err
    assert run("--version-id", vid, "--policy", "ci@x")[0] == 3


def test_usage_and_config_errors_exit_3(gate, tmp_path):
    env, run, vid, good, weak = gate
    assert run("--policy", "standard")[0] == 3                                         # no target
    assert run("--version-id", vid)[0] == 3                                            # no policy
    assert run("--version-id", vid, "--policy", "a", "--policy-file", "b.json")[0] == 3  # both
    code, _, err = run("--version-id", vid, "--policy-file", str(tmp_path / "missing.json"))
    assert code == 3 and "cannot read policy file" in err
    bad = tmp_path / "bad.json"
    bad.write_text("{nope")
    assert run("--version-id", vid, "--policy-file", str(bad))[0] == 3
    code, _, err = run("--version-id", vid, "--policy-file", pol(tmp_path, {"evaluation": {"min_mean_score": 5}}))
    assert code == 3 and "min_mean_score" in err and "422" in err                        # actionable: names the offending setting
    code, _, err = run("--benchmark", "nope", "--version", "1", "--policy-file", pol(tmp_path, {"static": {"max_critical_findings": 0}}))
    assert code == 3 and "not found" in err
    assert cli.main(["--bogus"], io.StringIO(), io.StringIO()) == 3 and cli.main([], io.StringIO(), io.StringIO()) == 3


def test_auth_failures_exit_5(gate, tmp_path, monkeypatch):
    env, run, vid, good, weak = gate
    p = pol(tmp_path, {"evaluation": {"min_mean_score": 0.5}})
    monkeypatch.delenv("VERIANVIL_TOKEN", raising=False)
    code, _, err = run("--version-id", vid, "--policy-file", p, token=None)
    assert code == 5 and "VERIANVIL_TOKEN" in err
    code, _, err = run("--version-id", vid, "--policy-file", p, token="wrong")
    assert code == 5 and "401" in err
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "operator_token", None)
    code, _, err = run("--version-id", vid, "--policy-file", p)
    assert code == 5 and "503" in err and "OPERATOR_TOKEN" in err


def test_unavailable_exits_4_for_real_connection_failure(tmp_path):
    p = tmp_path / "p.json"
    p.write_text('{"static": {"max_critical_findings": 0}}')
    r = subprocess.run([sys.executable, str(ROOT / "cli" / "verianvil_cli.py"), "check", "--api", "http://127.0.0.1:9", "--token", "t", "--version-id", "x", "--policy-file", str(p), "--timeout", "3"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 4 and "cannot reach the VeriAnvil API" in r.stderr
    r = subprocess.run([sys.executable, str(ROOT / "cli" / "verianvil_cli.py"), "check"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 3
    h = subprocess.run([sys.executable, str(ROOT / "cli" / "verianvil_cli.py"), "check", "--help"], capture_output=True, text=True, timeout=60)
    assert h.returncode == 0 and "Exit codes" in h.stdout and "INCONCLUSIVE" in h.stdout


def test_server_error_exits_4(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "_post", lambda *a, **k: (502, {"detail": "bad gateway"}))
    p = tmp_path / "p.json"
    p.write_text('{"static": {"max_critical_findings": 0}}')
    err = io.StringIO()
    assert cli.main(["check", "--token", "t", "--version-id", "x", "--policy-file", str(p)], io.StringIO(), err) == 4 and "502" in err.getvalue()


def test_github_actions_example_is_valid_and_matches_the_cli():
    wf = yaml.safe_load((ROOT / "docs" / "examples" / "verianvil-quality-gate.yml").read_text())
    steps = wf["jobs"]["gate"]["steps"]
    run = next(s["run"] for s in steps if "verianvil_cli.py" in s.get("run", ""))
    assert "VERIANVIL_TOKEN" in wf["jobs"]["gate"]["env"] and "secrets." in wf["jobs"]["gate"]["env"]["VERIANVIL_TOKEN"]
    tokens = run.replace("\\\n", " ").split()
    flags = [t for t in tokens if t.startswith("--")]
    parser = cli._parser()
    sub = next(a for a in parser._actions if a.dest == "command").choices["check"]
    known = {o for a in sub._actions for o in a.option_strings}
    assert flags and set(flags) <= known
    ns = sub.parse_args([t for t in tokens[tokens.index("check") + 1:]])
    assert ns.github and ns.policy == "standard" and ns.output == "gate-result.json"
    assert not (ROOT / ".github" / "workflows" / "verianvil-quality-gate.yml").exists()  # shipped as an example only, not installed


def test_legacy_script_name_and_environment_variables_still_work():
    """CI scripts written before the rename call evalforge_cli.py with EVALFORGE_* variables."""
    legacy = Path(__file__).resolve().parents[2] / "cli" / "evalforge_cli.py"
    env = {"EVALFORGE_API": "http://127.0.0.1:9", "EVALFORGE_TOKEN": "x", "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    r = subprocess.run([sys.executable, str(legacy), "check", "--benchmark", "b", "--version", "1", "--policy", "p"],
                       capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 4 and "cannot reach the VeriAnvil API" in r.stderr
