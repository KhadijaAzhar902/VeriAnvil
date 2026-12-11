"""Rule-level unit tests against the synthetic fixtures (no DB)."""
import json

import pytest

from app.ingest.package import PackageView
from app.qc import verdict
from app.qc.engine import REGISTRY, QCContext, rule, run_rules, ruleset_version
from tests.fixtures import builders as b


def analyse(tmp_path, data: bytes):
    p = tmp_path / "p.zip"
    p.write_bytes(data)
    with PackageView(p) as pkg:
        ctx = QCContext(pkg, json.loads(pkg.read("manifest.json")))
        findings, errors = run_rules(ctx)
    ds = [{"rule_id": f.rule_id, "severity": f.severity, "confidence": f.confidence} for f in findings]
    return findings, errors, verdict.decide(ds, errors)


def ids(findings):
    return {f.rule_id for f in findings}


def test_valid_package_is_go_with_no_findings(tmp_path):
    findings, errors, v = analyse(tmp_path, b.valid_package())
    assert [f"{f.rule_id}: {f.message}" for f in findings] == []
    assert errors == [] and v["value"] == "GO"


@pytest.mark.parametrize("builder,expected", [
    (b.malformed_manifest, {"EF-PKG-002"}),
    (b.missing_parts, {"EF-TASK-001", "EF-TASK-002", "EF-TASK-003", "EF-TASK-004", "EF-REF-001", "EF-PKG-004", "EF-TASK-005"}),
    (b.bad_rubric, {"EF-RUB-001", "EF-RUB-003", "EF-RUB-004", "EF-RUB-005", "EF-RUB-006", "EF-RUB-007", "EF-RUB-008"}),
    (b.broken_deps, {"EF-DEP-001", "EF-DEP-002", "EF-DEP-003", "EF-DEP-004", "EF-REF-001", "EF-CFG-001"}),
    (b.suspicious_verifier, {"EF-VER-002", "EF-VER-003", "EF-VER-004", "EF-VER-005", "EF-VER-006", "EF-VER-007", "EF-VER-008",
                             "EF-CFG-003", "EF-CFG-004", "EF-CON-001", "EF-CON-002", "EF-COV-001"}),
    (b.secrets_and_hazards, {"EF-SEC-001", "EF-SEC-002", "EF-PKG-006", "EF-PKG-007"}),
])
def test_defective_fixtures_trigger_expected_rules_and_no_go(tmp_path, builder, expected):
    findings, errors, v = analyse(tmp_path, builder())
    assert errors == []
    assert expected <= ids(findings), f"missing: {expected - ids(findings)}"
    assert v["value"] == "NO-GO"


def test_regressed_version_is_review_not_no_go(tmp_path):
    findings, _, v = analyse(tmp_path, b.regressed_v110())
    assert {"EF-VER-001", "EF-COV-001", "EF-TASK-004"} <= ids(findings)
    assert v["value"] == "REVIEW"  # only heuristics + confirmed-medium


def test_malformed_manifest_still_analyses_valid_tasks(tmp_path):
    findings, _, _ = analyse(tmp_path, b.malformed_manifest())
    locs = {f.evidence.get("location") for f in findings if f.rule_id == "EF-PKG-002"}
    assert {"taskz", "tasks[0].id", "tasks[0].environment.timeout_s", "tasks[1].difficulty", "tasks[1].instructions", "tasks[2]"} <= locs


def test_every_finding_is_structured(tmp_path):
    findings, _, _ = analyse(tmp_path, b.suspicious_verifier())
    for f in findings:
        r = REGISTRY[f.rule_id]
        assert f.severity in ("info", "low", "medium", "high", "critical")
        assert f.confidence in ("confirmed", "heuristic") and f.remediation and f.message and f.category
        assert len(f.fingerprint) == 64
        if f.confidence == "heuristic":
            assert f.severity != "critical"
        assert r.id == f.rule_id


def test_results_are_deterministic(tmp_path):
    a = [(f.rule_id, f.fingerprint, f.message) for f in analyse(tmp_path, b.suspicious_verifier())[0]]
    c = [(f.rule_id, f.fingerprint, f.message) for f in analyse(tmp_path, b.suspicious_verifier())[0]]
    assert a == c


def test_secret_values_are_masked_in_evidence(tmp_path):
    findings, _, _ = analyse(tmp_path, b.secrets_and_hazards())
    sec = [f for f in findings if f.rule_id == "EF-SEC-001"]
    assert sec and all("AKIAIOSFODNN7EXAMPLE" not in json.dumps(f.evidence) for f in sec)


def test_rule_ids_unique_and_ruleset_version_stable():
    assert ruleset_version() == ruleset_version() and ruleset_version().startswith("qc-1.")
    with pytest.raises(ValueError):
        rule("EF-PKG-001", title="x", category="manifest", severity="low", confidence="confirmed", description="d", remediation="r")(lambda c, r: [])


def test_crashing_rule_is_contained_and_forces_review(tmp_path, monkeypatch):
    def boom(ctx, r):
        raise RuntimeError("kaboom")
        yield  # pragma: no cover

    import dataclasses
    monkeypatch.setitem(REGISTRY, "EF-TASK-004", dataclasses.replace(REGISTRY["EF-TASK-004"], fn=boom))
    findings, errors, v = analyse(tmp_path, b.valid_package())
    assert errors and errors[0]["rule_id"] == "EF-TASK-004"
    assert "EF-ENG-001" in ids(findings) and v["value"] == "REVIEW"


# ---- verdict policy (pure function) ------------------------------------------------------------------------------
def f(sev, conf, rid="EF-X-1"):
    return {"rule_id": rid, "severity": sev, "confidence": conf}


@pytest.mark.parametrize("findings,expected", [
    ([], "GO"),
    ([f("info", "heuristic"), f("low", "confirmed"), f("low", "heuristic")], "GO"),
    ([f("medium", "confirmed")], "REVIEW"),
    ([f("medium", "heuristic")], "REVIEW"),
    ([f("high", "heuristic")], "REVIEW"),          # heuristics alone never block
    ([f("high", "confirmed")], "NO-GO"),
    ([f("critical", "confirmed"), f("low", "confirmed")], "NO-GO"),
    ([f("high", "heuristic"), f("medium", "confirmed")], "REVIEW"),
])
def test_verdict_policy(findings, expected):
    assert verdict.decide(findings)["value"] == expected


def test_incomplete_analysis_cannot_be_go():
    assert verdict.decide([], [{"rule_id": "EF-X", "error": "boom"}])["value"] == "REVIEW"
    assert verdict.decide([f("high", "confirmed")], [{"rule_id": "EF-X", "error": "boom"}])["value"] == "NO-GO"


def test_rules_documentation_is_current():
    """docs/QC_RULES.md is generated from the registry; regenerate with `python -m app.qc.docgen`."""
    from pathlib import Path
    from app.qc.docgen import render
    doc = Path(__file__).resolve().parents[2] / "docs" / "QC_RULES.md"
    assert doc.read_text(encoding="utf-8").replace("\r\n", "\n") == render()
