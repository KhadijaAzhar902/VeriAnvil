"""Evaluation regression engine. Pure functions over normalised datasets (built from a run or from an immutable baseline snapshot).

Rules that the code enforces (and the tests pin down):
  * only scored trials contribute to scores; provider/infrastructure errors, inconclusive and benchmark-defect trials are *excluded*
    (counted and reported), never treated as 0 and never treated as passes;
  * trials that did not complete are *missing*, also reported;
  * a task is compared only if both sides have the same task definition hash and at least `min_samples` scored trials;
  * runs with different scoring assertions, different benchmarks, or mock-vs-real mixes are not comparable.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from statistics import mean, pstdev
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import EvalTrial, EvaluationRun

DEFAULT_THRESHOLDS: dict[str, float] = {
    "score_drop": 0.10,            # absolute drop of a task's mean score that counts as a regression (inclusive)
    "pass_rate_drop": 0.10,        # absolute drop of the overall pass rate
    "latency_increase_pct": 50.0,  # relative increase of p50 latency
    "token_increase_pct": 50.0,    # relative increase of mean tokens per trial
    "cost_increase_pct": 50.0,     # relative increase of mean cost per trial
    "min_samples": 2,              # scored trials required on EACH side of a task
    "consistency_range": 0.30,     # max-min score across trials above which a task is flagged inconsistent
}
EXCLUDED_CATEGORIES = {"provider_error", "infrastructure_error", "inconclusive", "benchmark_defect"}
FINISHED = {"completed"}


class RegressionError(ValueError):
    pass


def normalize_thresholds(raw: dict | None) -> dict[str, float]:
    t = dict(DEFAULT_THRESHOLDS)
    errs = []
    for k, v in (raw or {}).items():
        if k not in DEFAULT_THRESHOLDS:
            errs.append(f"unknown threshold '{k}'")
        elif isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            errs.append(f"threshold '{k}' must be a non-negative number")
        else:
            t[k] = v
    if not errs and int(t["min_samples"]) < 1:
        errs.append("min_samples must be >= 1")
    if errs:
        raise RegressionError("; ".join(errs))
    t["min_samples"] = int(t["min_samples"])
    return t


def _hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


# ---- dataset construction ---------------------------------------------------------------------------------------------
def dataset_from_run(db: Session, run: EvaluationRun, version_label: str | None = None, version_sha: str | None = None) -> dict:
    cfg = run.config or {}
    ev = cfg.get("eval") or {}
    models: dict[str, dict] = {}
    trials = []
    for t in db.scalars(select(EvalTrial).where(EvalTrial.run_id == run.id).order_by(EvalTrial.task_slug, EvalTrial.model_key, EvalTrial.trial_index)):
        models.setdefault(t.model_key, {"provider": t.provider, "model": t.model, "params": t.params or {}, "is_mock": bool(t.is_mock)})
        u = t.usage or None
        trials.append({"task": t.task_slug, "model_key": t.model_key, "trial": t.trial_index, "status": t.status, "score": t.final_score,
                       "category": (t.classification or {}).get("category"), "latency_ms": t.latency_ms,
                       "tokens_in": u["input_tokens"] if u else None, "tokens_out": u["output_tokens"] if u else None, "cost_usd": t.cost_usd})
    info = cfg.get("tasks_info") or {}
    task_hashes = {slug: _hash({"i": d.get("instructions"), "r": d.get("rubric"), "ref": d.get("ref_hash")}) for slug, d in info.items()}
    return {
        "meta": {"run_id": str(run.id), "benchmark_id": str(run.benchmark_id), "version_id": str(run.version_id) if run.version_id else None,
                 "version": version_label, "version_sha256": version_sha, "prompt": cfg.get("prompt") and {k: cfg["prompt"].get(k) for k in ("name", "version", "hash", "format")},
                 "assertions_hash": _hash(ev.get("assertions")), "trials_per_task": ev.get("trials"), "judge": ev.get("judge"),
                 "created_at": run.created_at.isoformat() if run.created_at else None, "finished_at": run.finished_at.isoformat() if run.finished_at else None,
                 "run_status": run.status, "models": models, "task_hashes": task_hashes},
        "trials": trials,
    }


# ---- statistics helpers -----------------------------------------------------------------------------------------------
def _pct(v: list[float], q: float) -> float | None:
    if not v:
        return None
    s = sorted(v)
    k = (len(s) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 3)


def _is_scored(t: dict) -> bool:
    return t["status"] in FINISHED and t["score"] is not None and t["category"] not in EXCLUDED_CATEGORIES


def _split(trials: list[dict]) -> dict:
    scored = [t for t in trials if _is_scored(t)]
    excluded = [t for t in trials if t["status"] in FINISHED and not _is_scored(t)]
    missing = [t for t in trials if t["status"] not in FINISHED]
    return {"scored": scored, "excluded": excluded, "missing": missing}


def _task_stats(trials: list[dict]) -> dict:
    sp = _split(trials)
    sc = [t["score"] for t in sp["scored"]]
    excl: dict[str, int] = {}
    for t in sp["excluded"]:
        excl[t["category"] or "unclassified"] = excl.get(t["category"] or "unclassified", 0) + 1
    return {"n_scored": len(sc), "n_excluded": len(sp["excluded"]), "excluded_by_category": excl, "n_missing": len(sp["missing"]),
            "mean": round(mean(sc), 6) if sc else None, "min": min(sc) if sc else None, "max": max(sc) if sc else None,
            "stdev": round(pstdev(sc), 6) if len(sc) > 1 else (0.0 if sc else None), "range": round(max(sc) - min(sc), 6) if sc else None,
            "passed": sum(1 for t in sp["scored"] if t["category"] == "passed")}


# ---- compatibility -------------------------------------------------------------------------------------------------------
def check_compat(bm: dict, cm: dict) -> dict:
    blocking, notes, differs = [], [], []
    if bm["benchmark_id"] != cm["benchmark_id"]:
        blocking.append("the runs belong to different benchmarks")
    if bm["assertions_hash"] != cm["assertions_hash"]:
        blocking.append("the runs use different scoring assertions, so their scores are computed differently")
    if bm.get("run_status") not in (None, "completed") or cm.get("run_status") not in (None, "completed"):
        blocking.append("both runs must be completed")
    if bm.get("version_sha256") and cm.get("version_sha256") and bm["version_sha256"] != cm["version_sha256"]:
        differs.append("benchmark_version")
        notes.append(f"benchmark version differs ({bm.get('version')} vs {cm.get('version')}): only tasks whose definition is unchanged are compared")
    if (bm.get("prompt") or {}).get("hash") != (cm.get("prompt") or {}).get("hash"):
        differs.append("prompt")
        notes.append("prompt template differs: this is a prompt comparison, not a like-for-like regression check")
    if bm.get("trials_per_task") != cm.get("trials_per_task"):
        differs.append("trials_per_task")
        notes.append(f"trials per task differ ({bm.get('trials_per_task')} vs {cm.get('trials_per_task')})")
    if bm.get("judge") != cm.get("judge"):
        notes.append("judge configuration differs (judge output is subjective and is never compared)")
    return {"comparable": not blocking, "blocking": blocking, "notes": notes, "differs": differs}


def match_models(bm: dict, cm: dict, pairs: list[dict] | None = None) -> dict:
    bmod, cmod = bm["models"], cm["models"]
    out, notes = [], []
    if pairs:
        for p in pairs:
            if p.get("base") not in bmod or p.get("candidate") not in cmod:
                raise RegressionError(f"unknown model pair {p}")
            out.append((p["base"], p["candidate"], "explicit"))
        used_b = {b for b, _, _ in out}
        used_c = {c for _, c, _ in out}
    else:
        used_b, used_c = set(), set()
        ident = lambda m: (m["provider"], m["model"], json.dumps(m["params"], sort_keys=True))  # noqa: E731
        for ck, cmeta in cmod.items():
            exact = [bk for bk, b in bmod.items() if ident(b) == ident(cmeta) and bk not in used_b]
            if exact:
                out.append((exact[0], ck, "identical")); used_b.add(exact[0]); used_c.add(ck)
        for ck, cmeta in cmod.items():
            if ck in used_c:
                continue
            same = [bk for bk, b in bmod.items() if (b["provider"], b["model"]) == (cmeta["provider"], cmeta["model"]) and bk not in used_b]
            if len(same) == 1:
                out.append((same[0], ck, "same model, different parameters")); used_b.add(same[0]); used_c.add(ck)
    return {"pairs": out, "unmatched_base": sorted(set(bmod) - used_b), "unmatched_candidate": sorted(set(cmod) - used_c), "notes": notes}


# ---- metric comparison ---------------------------------------------------------------------------------------------------
def _metric(name: str, b: float | None, c: float | None, threshold: float | None, kind: str, why_unavailable: str | None = None) -> dict:
    """kind: 'drop' (absolute decrease is bad) | 'rise_pct' (relative increase is bad)."""
    m = {"metric": name, "base": b, "candidate": c, "threshold": threshold, "kind": kind, "delta": None, "pct_change": None, "breach": None, "status": "ok", "reason": None}
    if b is None or c is None:
        m.update(status="unavailable", reason=why_unavailable or "no data on one side")
        return m
    m["delta"] = round(c - b, 6)
    if b != 0:
        m["pct_change"] = round((c - b) / abs(b) * 100, 3)
    if kind == "drop":
        m["breach"] = round(b - c, 6) >= threshold if threshold is not None else None
    else:
        if b == 0:
            m.update(status="unavailable", reason="baseline value is 0: relative change is undefined")
        else:
            m["breach"] = m["pct_change"] >= threshold if threshold is not None else None
    return m


def compare_pair(bkey: str, ckey: str, how: str, bd: dict, cd: dict, th: dict) -> dict:
    bmeta, cmeta = bd["meta"]["models"][bkey], cd["meta"]["models"][ckey]
    pair = {"base_model": bkey, "candidate_model": ckey, "matched_by": how, "provider": cmeta["provider"], "model": cmeta["model"], "is_mock": cmeta["is_mock"],
            "base_params": bmeta["params"], "candidate_params": cmeta["params"], "comparable": True, "reason": None}
    if bmeta["is_mock"] != cmeta["is_mock"]:
        pair.update(comparable=False, reason="one side is mock (simulated) and the other is real: results are not comparable", tasks=[], metrics=[], summary={})
        return pair
    bt = [t for t in bd["trials"] if t["model_key"] == bkey]
    ct = [t for t in cd["trials"] if t["model_key"] == ckey]
    tasks_b, tasks_c = {t["task"] for t in bt}, {t["task"] for t in ct}
    rows = []
    cmp_b, cmp_c = [], []
    for slug in sorted(tasks_b | tasks_c):
        row = {"task": slug, "status": None, "reason": None, "base": None, "candidate": None, "delta": None}
        hb, hc = bd["meta"]["task_hashes"].get(slug), cd["meta"]["task_hashes"].get(slug)
        if slug not in tasks_b:
            row.update(status="missing_in_base", reason="task has no baseline trials")
        elif slug not in tasks_c:
            row.update(status="missing_in_candidate", reason="task has no candidate trials")
        elif hb is None or hc is None or hb != hc:
            row.update(status="incomparable", reason="task definition differs between the runs" if hb and hc else "task definition hash unavailable")
        sb, sc = _task_stats([t for t in bt if t["task"] == slug]), _task_stats([t for t in ct if t["task"] == slug])
        row["base"], row["candidate"] = sb, sc
        if row["status"] is None:
            if sb["n_scored"] < th["min_samples"] or sc["n_scored"] < th["min_samples"]:
                row.update(status="insufficient_samples", reason=f"needs >= {th['min_samples']} scored trials per side (have {sb['n_scored']} / {sc['n_scored']}; "
                                                                  f"excluded {sb['n_excluded']} / {sc['n_excluded']}, missing {sb['n_missing']} / {sc['n_missing']})")
            else:
                d = round(sc["mean"] - sb["mean"], 6)
                row["delta"] = d
                row["status"] = "regression" if round(-d, 6) >= th["score_drop"] else "improvement" if d >= th["score_drop"] else "stable"
                row["inconsistent"] = bool((sb["range"] or 0) > th["consistency_range"] or (sc["range"] or 0) > th["consistency_range"])
                row["within_noise"] = bool(d != 0 and max(sb["range"] or 0, sc["range"] or 0) >= abs(d))
                row["confidence"] = "high" if not row["inconsistent"] and min(sb["n_scored"], sc["n_scored"]) >= 3 else "low"
                cmp_b += [t for t in bt if t["task"] == slug]
                cmp_c += [t for t in ct if t["task"] == slug]
        rows.append(row)
    ok = [r for r in rows if r["status"] in ("regression", "improvement", "stable")]
    metrics = []
    sb_all, sc_all = _split(cmp_b), _split(cmp_c)
    if ok:
        mb = round(mean(r["base"]["mean"] for r in ok), 6)
        mc = round(mean(r["candidate"]["mean"] for r in ok), 6)
        metrics.append(_metric("mean_score", mb, mc, th["score_drop"], "drop"))
        pb = round(sum(r["base"]["passed"] for r in ok) / sum(r["base"]["n_scored"] for r in ok), 6)
        pc = round(sum(r["candidate"]["passed"] for r in ok) / sum(r["candidate"]["n_scored"] for r in ok), 6)
        metrics.append(_metric("pass_rate", pb, pc, th["pass_rate_drop"], "drop"))
        lat = lambda ts: [t["latency_ms"] for t in ts if t["status"] in FINISHED and t["latency_ms"] is not None]  # noqa: E731
        lb, lc = lat(cmp_b), lat(cmp_c)
        metrics.append(_metric("latency_p50_ms", _pct(lb, .5), _pct(lc, .5), th["latency_increase_pct"], "rise_pct"))
        metrics.append(_metric("latency_p95_ms", _pct(lb, .95), _pct(lc, .95), None, "rise_pct"))
        tok = lambda ts: [t["tokens_in"] + t["tokens_out"] for t in ts if t["status"] in FINISHED and t["tokens_in"] is not None]  # noqa: E731
        tb, tc = tok(cmp_b), tok(cmp_c)
        miss_b = sum(1 for t in cmp_b if t["status"] in FINISHED and t["tokens_in"] is None)
        miss_c = sum(1 for t in cmp_c if t["status"] in FINISHED and t["tokens_in"] is None)
        metrics.append(_metric("tokens_per_trial", round(mean(tb), 3) if tb else None, round(mean(tc), 3) if tc else None, th["token_increase_pct"], "rise_pct",
                               f"usage not reported (missing on {miss_b} base / {miss_c} candidate trials)"))
        if miss_b or miss_c:
            metrics[-1]["note"] = f"usage missing on {miss_b} base / {miss_c} candidate completed trials; averages cover only trials with usage"
        cost = lambda ts: [t["cost_usd"] for t in ts if t["cost_usd"] is not None]  # noqa: E731
        cb, cc = cost(cmp_b), cost(cmp_c)
        simulated = bmeta["is_mock"] or cmeta["is_mock"]
        metrics.append(_metric("cost_per_trial_usd", round(mean(cb), 8) if cb and not simulated else None, round(mean(cc), 8) if cc and not simulated else None,
                               th["cost_increase_pct"], "rise_pct", "cost is not applicable to simulated (mock) results" if simulated else "pricing unavailable (LLM_PRICING_JSON) or usage missing"))
    pair["tasks"] = rows
    pair["metrics"] = metrics
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("regression", "improvement", "stable", "insufficient_samples", "incomparable", "missing_in_base", "missing_in_candidate")}
    pair["summary"] = {**counts, "compared_tasks": len(ok), "metric_breaches": [m["metric"] for m in metrics if m["breach"]],
                       "inconsistent_tasks": [r["task"] for r in ok if r.get("inconsistent")]}
    return pair


def compare_datasets(bd: dict, cd: dict, thresholds: dict | None = None, pairs: list[dict] | None = None) -> dict:
    th = normalize_thresholds(thresholds)
    compat = check_compat(bd["meta"], cd["meta"])
    res: dict = {"schema": "evalforge.regression/1", "thresholds": th, "compatibility": compat,
                 "base": {k: bd["meta"].get(k) for k in ("run_id", "version", "version_sha256", "prompt", "trials_per_task", "created_at")},
                 "candidate": {k: cd["meta"].get(k) for k in ("run_id", "version", "version_sha256", "prompt", "trials_per_task", "created_at")},
                 "pairs": [], "unmatched_base": [], "unmatched_candidate": [], "verdict": "inconclusive", "notes": list(compat["notes"])}
    if not compat["comparable"]:
        res["verdict"] = "incomparable"
        res["reason"] = "; ".join(compat["blocking"])
        res["summary"] = {"regressions": 0, "improvements": 0, "compared_tasks": 0}
        return res
    mm = match_models(bd["meta"], cd["meta"], pairs)
    res["unmatched_base"], res["unmatched_candidate"] = mm["unmatched_base"], mm["unmatched_candidate"]
    res["pairs"] = [compare_pair(b, c, how, bd, cd, th) for b, c, how in mm["pairs"]]
    if not res["pairs"]:
        res["reason"] = "no model configuration appears in both runs"
    reg = sum(p["summary"].get("regression", 0) for p in res["pairs"])
    imp = sum(p["summary"].get("improvement", 0) for p in res["pairs"])
    cmpd = sum(p["summary"].get("compared_tasks", 0) for p in res["pairs"])
    breaches = sum(len(p["summary"].get("metric_breaches", [])) for p in res["pairs"])
    res["summary"] = {"regressions": reg, "improvements": imp, "compared_tasks": cmpd, "metric_breaches": breaches,
                      "insufficient_samples": sum(p["summary"].get("insufficient_samples", 0) for p in res["pairs"]),
                      "incomparable_pairs": sum(1 for p in res["pairs"] if not p["comparable"])}
    res["verdict"] = "regression" if (reg or breaches) else "no_regression" if cmpd else "inconclusive"
    if res["verdict"] == "inconclusive" and "reason" not in res:
        res["reason"] = "no task had enough comparable, scored trials on both sides"
    return res


def content_hash(snapshot: dict) -> str:
    return _hash(snapshot)


def new_id() -> uuid.UUID:
    return uuid.uuid4()
