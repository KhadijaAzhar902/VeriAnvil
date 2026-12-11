"""Quality gates: a policy turns evidence (static QC, runtime validation, evaluation results, regression vs baseline) into
PASS / FAIL / INCONCLUSIVE. Missing evidence is never a pass: a check that cannot be evaluated is INCONCLUSIVE and says why."""
from __future__ import annotations

import hashlib
import json
import uuid
from statistics import mean

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.intel import regression as reg
from app.intel.versions import latest_run
from app.models import BenchmarkVersion, EvalBaseline, EvaluationRun, Finding, QualityPolicy, RunKind

PASS, FAIL, INCONCLUSIVE = "PASS", "FAIL", "INCONCLUSIVE"

SCHEMA: dict[str, dict[str, tuple]] = {
    "static": {"max_critical_findings": (int, 0), "max_high_findings": (int, 0), "allowed_verdicts": (list, None)},
    "runtime": {"required": (bool, None), "allowed_verdicts": (list, None)},
    "evaluation": {"min_mean_score": (float, 1), "min_pass_rate": (float, 1), "max_failure_rate": (float, 1), "max_provider_error_rate": (float, 1),
                   "min_scored_trials": (int, 0), "max_latency_p95_ms": (float, 0), "max_cost_per_trial_usd": (float, 0), "models": (list, None)},
    "regression": {"max_score_degradation": (float, 1), "max_regressed_tasks": (int, 0), "require_baseline": (bool, None), "thresholds": (dict, None)},
}
BUILTIN = {"name": "standard", "config": {
    "static": {"max_critical_findings": 0, "allowed_verdicts": ["GO", "REVIEW"]},
    "runtime": {"required": True, "allowed_verdicts": ["PASS"]},
    "evaluation": {"min_mean_score": 0.7, "max_failure_rate": 0.5, "max_provider_error_rate": 0.2, "min_scored_trials": 4},
    "regression": {"max_score_degradation": 0.05, "max_regressed_tasks": 0},
}}


class PolicyError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def normalize_policy(raw: dict) -> dict:
    errs, out = [], {}
    if not isinstance(raw, dict) or not raw:
        raise PolicyError(["policy must be a non-empty object"])
    for sect, body in raw.items():
        if sect not in SCHEMA:
            errs.append(f"unknown section '{sect}' (allowed: {sorted(SCHEMA)})")
            continue
        if not isinstance(body, dict) or not body:
            errs.append(f"{sect} must be a non-empty object")
            continue
        o = {}
        for k, v in body.items():
            if k not in SCHEMA[sect]:
                errs.append(f"{sect}.{k}: unknown setting (allowed: {sorted(SCHEMA[sect])})")
                continue
            typ, hi = SCHEMA[sect][k]
            if typ is bool:
                ok = isinstance(v, bool)
            elif typ is list:
                ok = isinstance(v, list) and all(isinstance(x, str) for x in v) and bool(v)
            elif typ is dict:
                ok = isinstance(v, dict)
            elif typ is int:
                ok = isinstance(v, int) and not isinstance(v, bool) and v >= 0
            else:
                ok = isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 and (hi is None or hi != 1 or v <= 1)
            if not ok:
                errs.append(f"{sect}.{k}: invalid value {v!r}" + (" (must be in [0, 1])" if typ is float and hi == 1 else ""))
                continue
            o[k] = v
        if sect == "regression" and "thresholds" in o:
            try:
                reg.normalize_thresholds(o["thresholds"])
            except reg.RegressionError as e:
                errs.append(f"regression.thresholds: {e}")
        if sect == "static" and "allowed_verdicts" in o and not set(o["allowed_verdicts"]) <= {"GO", "REVIEW", "NO-GO"}:
            errs.append("static.allowed_verdicts must be a subset of GO, REVIEW, NO-GO")
        if sect == "runtime" and "allowed_verdicts" in o and not set(o["allowed_verdicts"]) <= {"PASS", "FAIL", "INCONCLUSIVE"}:
            errs.append("runtime.allowed_verdicts must be a subset of PASS, FAIL, INCONCLUSIVE")
        if o:
            out[sect] = o
    if errs:
        raise PolicyError(errs)
    if not out:
        raise PolicyError(["policy defines no checks"])
    return out


def policy_hash(cfg: dict) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()


def save_policy(db: Session, name: str, raw: dict) -> QualityPolicy:
    cfg = normalize_policy(raw)
    h = policy_hash(cfg)
    for _ in range(6):  # concurrent creators may race for the same version number: re-read and retry
        last = db.scalar(select(QualityPolicy).where(QualityPolicy.name == name).order_by(QualityPolicy.version.desc()).limit(1))
        if last and last.content_hash == h:
            return last
        p = QualityPolicy(name=name, version=(last.version + 1) if last else 1, config=cfg, content_hash=h)
        db.add(p)
        try:
            db.commit()
            return p
        except IntegrityError:
            db.rollback()
    raise PolicyError(["could not allocate a policy version under contention; retry"])


def ensure_builtin(db: Session) -> None:
    if db.scalar(select(QualityPolicy).where(QualityPolicy.name == BUILTIN["name"]).limit(1)) is None:
        save_policy(db, BUILTIN["name"], BUILTIN["config"])


# ---- evidence -----------------------------------------------------------------------------------------------------------
def build_context(db: Session, version: BenchmarkVersion, eval_run: EvaluationRun | None, baseline: EvalBaseline | None) -> dict:
    qc = latest_run(db, version.id, RunKind.qc.value)
    findings = [] if qc is None else [{"rule_id": f.rule_id, "severity": f.severity, "task": f.task_slug, "file": f.file_path, "fingerprint": f.fingerprint}
                                      for f in db.scalars(select(Finding).where(Finding.run_id == qc.id))]
    rt = latest_run(db, version.id, RunKind.oracle.value)
    ds = reg.dataset_from_run(db, eval_run, version.version, version.sha256) if eval_run is not None else None
    return {"version": version, "qc": qc, "findings": findings, "runtime": rt, "dataset": ds, "baseline": baseline.snapshot if baseline else None,
            "baseline_row": baseline, "eval_run": eval_run}


def _chk(cid: str, group: str, status: str, observed, threshold, message: str, evidence=None) -> dict:
    return {"id": cid, "group": group, "status": status, "observed": observed, "threshold": threshold, "message": message, "evidence": evidence if evidence is not None else []}


def _per_model(ds: dict, models: list[str] | None) -> dict[str, dict]:
    out = {}
    for key, meta in ds["meta"]["models"].items():
        if models and meta["model"] not in models and key not in models:
            continue
        ts = [t for t in ds["trials"] if t["model_key"] == key]
        done = [t for t in ts if t["status"] in reg.FINISHED]
        scored = [t for t in done if reg._is_scored(t)]
        lat = [t["latency_ms"] for t in done if t["latency_ms"] is not None]
        costs = [t["cost_usd"] for t in done if t["cost_usd"] is not None]
        out[key] = {"label": f"{meta['provider']}/{meta['model']}", "is_mock": meta["is_mock"], "n_trials": len(ts), "n_done": len(done), "n_scored": len(scored),
                    "mean": round(mean(t["score"] for t in scored), 6) if scored else None,
                    "pass_rate": round(sum(1 for t in scored if t["category"] == "passed") / len(scored), 6) if scored else None,
                    "provider_error_rate": round(sum(1 for t in done if t["category"] in ("provider_error", "infrastructure_error")) / len(done), 6) if done else None,
                    "p95": reg._pct(lat, .95), "cost": round(mean(costs), 8) if costs else None}
    return out


def _worst(statuses: list[str]) -> str:
    return FAIL if FAIL in statuses else INCONCLUSIVE if INCONCLUSIVE in statuses else PASS


def evaluate(ctx: dict, policy: dict) -> dict:
    checks: list[dict] = []
    st = policy.get("static")
    if st:
        qc = ctx["qc"]
        crit = [f for f in ctx["findings"] if f["severity"] == "critical"]
        high = [f for f in ctx["findings"] if f["severity"] == "high"]
        for key, items, sev in (("max_critical_findings", crit, "critical"), ("max_high_findings", high, "high")):
            if key in st:
                if qc is None:
                    checks.append(_chk(f"static.{key}", "static", INCONCLUSIVE, None, st[key], "no completed static QC run for this version"))
                else:
                    ok = len(items) <= st[key]
                    checks.append(_chk(f"static.{key}", "static", PASS if ok else FAIL, len(items), st[key],
                                       f"{len(items)} {sev} finding(s); at most {st[key]} allowed" + ("" if ok else ": fix " + ", ".join(sorted({f['rule_id'] for f in items}))),
                                       sorted({f["rule_id"] + (f"@{f['task']}" if f["task"] else "") for f in items})))
        if "allowed_verdicts" in st:
            if qc is None:
                checks.append(_chk("static.allowed_verdicts", "static", INCONCLUSIVE, None, st["allowed_verdicts"], "no completed static QC run for this version"))
            else:
                ok = qc.verdict in st["allowed_verdicts"]
                checks.append(_chk("static.allowed_verdicts", "static", PASS if ok else FAIL, qc.verdict, st["allowed_verdicts"], f"static verdict is {qc.verdict}"))
    rtp = policy.get("runtime")
    if rtp:
        rt = ctx["runtime"]
        allowed = rtp.get("allowed_verdicts", ["PASS"])
        if rt is None:
            if rtp.get("required", True):
                checks.append(_chk("runtime.required", "runtime", INCONCLUSIVE, None, allowed, "runtime validation is required but no completed runtime run exists for this version"))
        else:
            v = rt.verdict
            status = PASS if v in allowed else INCONCLUSIVE if v == "INCONCLUSIVE" else FAIL
            checks.append(_chk("runtime.required", "runtime", status, v, allowed, f"runtime validation verdict is {v}", [str(rt.id)]))
    ev = policy.get("evaluation")
    if ev:
        ds = ctx["dataset"]
        keys = [k for k in ev if k != "models"]
        if ds is None:
            for k in keys:
                checks.append(_chk(f"evaluation.{k}", "evaluation", INCONCLUSIVE, None, ev[k], "no completed evaluation run to check"))
        else:
            pm = _per_model(ds, ev.get("models"))
            if not pm:
                for k in keys:
                    checks.append(_chk(f"evaluation.{k}", "evaluation", INCONCLUSIVE, None, ev[k], "no model in the evaluation matches the policy's model filter"))
            else:
                def per(cid, thr, getter, fail_if, label, need_scored=True, unit=""):
                    sts, obs, ev_ = [], {}, []
                    for key, m in pm.items():
                        val = getter(m)
                        obs[m["label"]] = val
                        if val is None or (need_scored and m["n_scored"] < max(1, ev.get("min_scored_trials", 1))):
                            sts.append(INCONCLUSIVE)
                            ev_.append(f"{m['label']}: insufficient data ({m['n_scored']} scored trial(s))")
                        elif fail_if(val, thr):
                            sts.append(FAIL)
                            ev_.append(f"{m['label']}: {label} {val}{unit} vs limit {thr}{unit}")
                        else:
                            sts.append(PASS)
                    s = _worst(sts)
                    checks.append(_chk(cid, "evaluation", s, obs, thr, f"{label}: " + ("all models within limit" if s == PASS else "; ".join(ev_)), ev_))
                if "min_mean_score" in ev:
                    per("evaluation.min_mean_score", ev["min_mean_score"], lambda m: m["mean"], lambda v, t: v < t, "mean score")
                if "min_pass_rate" in ev:
                    per("evaluation.min_pass_rate", ev["min_pass_rate"], lambda m: m["pass_rate"], lambda v, t: v < t, "pass rate")
                if "max_failure_rate" in ev:
                    per("evaluation.max_failure_rate", ev["max_failure_rate"], lambda m: None if m["pass_rate"] is None else round(1 - m["pass_rate"], 6), lambda v, t: v > t, "failure rate")
                if "max_provider_error_rate" in ev:
                    per("evaluation.max_provider_error_rate", ev["max_provider_error_rate"], lambda m: m["provider_error_rate"], lambda v, t: v > t, "provider/infrastructure error rate", need_scored=False)
                if "min_scored_trials" in ev:
                    tot = {m["label"]: m["n_scored"] for m in pm.values()}
                    low = {k: v for k, v in tot.items() if v < ev["min_scored_trials"]}
                    checks.append(_chk("evaluation.min_scored_trials", "evaluation", INCONCLUSIVE if low else PASS, tot, ev["min_scored_trials"],
                                       "enough scored trials" if not low else "too few scored trials to judge: " + ", ".join(f"{k} ({v})" for k, v in low.items()), [f"{k}: {v}" for k, v in low.items()]))
                if "max_latency_p95_ms" in ev:
                    per("evaluation.max_latency_p95_ms", ev["max_latency_p95_ms"], lambda m: m["p95"], lambda v, t: v > t, "p95 latency", need_scored=False, unit=" ms")
                if "max_cost_per_trial_usd" in ev:
                    thr = ev["max_cost_per_trial_usd"]
                    sts, obs, ev_ = [], {}, []
                    for m in pm.values():
                        obs[m["label"]] = m["cost"]
                        if m["is_mock"] or m["cost"] is None:
                            sts.append(INCONCLUSIVE); ev_.append(f"{m['label']}: cost unavailable" + (" (simulated results)" if m["is_mock"] else " (pricing or usage missing)"))
                        elif m["cost"] > thr:
                            sts.append(FAIL); ev_.append(f"{m['label']}: ${m['cost']} per trial vs limit ${thr}")
                        else:
                            sts.append(PASS)
                    s = _worst(sts)
                    checks.append(_chk("evaluation.max_cost_per_trial_usd", "evaluation", s, obs, thr, "cost per trial: " + ("within limit" if s == PASS else "; ".join(ev_)), ev_))
    rg = policy.get("regression")
    if rg:
        base, ds = ctx["baseline"], ctx["dataset"]
        if base is None or ds is None:
            if rg.get("require_baseline", True):
                why = "no baseline is available for this benchmark" if base is None else "no completed evaluation run to compare"
                for k in [k for k in rg if k in ("max_score_degradation", "max_regressed_tasks")]:
                    checks.append(_chk(f"regression.{k}", "regression", INCONCLUSIVE, None, rg[k], why))
        else:
            res = reg.compare_datasets(base, ds, rg.get("thresholds"))
            ctx["regression_result"] = res
            if res["verdict"] in ("incomparable", "inconclusive"):
                for k in [k for k in rg if k in ("max_score_degradation", "max_regressed_tasks")]:
                    checks.append(_chk(f"regression.{k}", "regression", INCONCLUSIVE, None, rg[k], f"regression comparison is {res['verdict']}: {res.get('reason', '')}", res["compatibility"]["blocking"]))
            else:
                if "max_score_degradation" in rg:
                    worst, ev_ = 0.0, []
                    for p in res["pairs"]:
                        m = next((m for m in p["metrics"] if m["metric"] == "mean_score"), None)
                        if m and m["delta"] is not None:
                            drop = round(-m["delta"], 6)
                            worst = max(worst, drop)
                            if drop > rg["max_score_degradation"]:
                                ev_.append(f"{p['provider']}/{p['model']}: mean score {m['base']} -> {m['candidate']} (drop {drop})")
                    checks.append(_chk("regression.max_score_degradation", "regression", FAIL if ev_ else PASS, worst, rg["max_score_degradation"],
                                       "mean-score degradation vs baseline: " + ("; ".join(ev_) if ev_ else f"largest drop {worst}"), ev_))
                if "max_regressed_tasks" in rg:
                    rows = [f"{p['provider']}/{p['model']}:{r['task']} ({r['base']['mean']} -> {r['candidate']['mean']})" for p in res["pairs"] for r in p["tasks"] if r["status"] == "regression"]
                    n = len(rows)
                    checks.append(_chk("regression.max_regressed_tasks", "regression", FAIL if n > rg["max_regressed_tasks"] else PASS, n, rg["max_regressed_tasks"],
                                       f"{n} regressed task(s)" + (": " + "; ".join(rows) if rows else ""), rows))
    decision = _worst([c["status"] for c in checks]) if checks else INCONCLUSIVE
    counts = {s: sum(1 for c in checks if c["status"] == s) for s in (PASS, FAIL, INCONCLUSIVE)}
    return {"schema": "evalforge.quality-check/1", "decision": decision, "counts": counts, "checks": checks,
            "summary": ("all checks passed" if decision == PASS else
                        f"{counts[FAIL]} check(s) failed: " + ", ".join(c["id"] for c in checks if c["status"] == FAIL) if decision == FAIL else
                        f"{counts[INCONCLUSIVE]} check(s) could not be evaluated: " + ", ".join(c["id"] for c in checks if c["status"] == INCONCLUSIVE))}


def new_id() -> uuid.UUID:
    return uuid.uuid4()
