"""Pure aggregation over trial dicts for the comparison dashboard. Deterministic scores and subjective judge scores stay separate."""
from __future__ import annotations

import math
from statistics import mean, pstdev


def _pct(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    k = (len(s) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 1)


def aggregate(trials: list[dict]) -> dict:
    """trials: dicts with model_key, provider, model, is_mock, task_slug, status, final_score, classification, latency_ms, usage, cost_usd, judge, score."""
    models: dict[str, dict] = {}
    for t in trials:
        m = models.setdefault(t["model_key"], {"model_key": t["model_key"], "provider": t["provider"], "model": t["model"], "is_mock": t["is_mock"], "trials": [], })
        m["trials"].append(t)
    out = []
    for key, m in sorted(models.items()):
        ts = m.pop("trials")
        done = [t for t in ts if t["status"] in ("completed", "failed")]
        cat = lambda t: (t.get("classification") or {}).get("category")  # noqa: E731
        scored = [t for t in done if t.get("final_score") is not None]
        provider_fail = [t for t in done if cat(t) == "provider_error"]
        by_task: dict[str, list[dict]] = {}
        for t in scored:
            by_task.setdefault(t["task_slug"], []).append(t)
        tasks = {}
        for slug, tt in sorted(by_task.items()):
            sc = [x["final_score"] for x in tt]
            tasks[slug] = {"mean": round(mean(sc), 4), "min": min(sc), "max": max(sc), "n": len(sc), "inconsistent": (max(sc) - min(sc)) > 1e-9,
                           "categories": sorted({cat(x) for x in tt if cat(x)})}
        dist: dict[str, int] = {}
        for t in done:
            if cat(t):
                dist[cat(t)] = dist.get(cat(t), 0) + 1
        lat = [t["latency_ms"] for t in done if t.get("latency_ms") is not None]
        with_usage = [t for t in done if t.get("usage")]
        costs = [t["cost_usd"] for t in done if t.get("cost_usd") is not None]
        full_pass = [t for t in scored if cat(t) == "passed"]
        judged = [t["judge"]["score"] for t in done if t.get("judge") and t["judge"].get("score") is not None]
        rub = [t["score"]["rubric"]["score"] for t in scored if (t.get("score") or {}).get("rubric", {}).get("score") is not None]
        out.append({
            **m, "n_trials": len(ts), "n_done": len(done), "n_scored": len(scored), "n_provider_failures": len(provider_fail),
            "mean_score": round(mean(t["final_score"] for t in scored), 4) if scored else None,
            "score_stdev": round(pstdev([t["final_score"] for t in scored]), 4) if len(scored) > 1 else 0.0 if scored else None,
            "pass_rate": round(len(full_pass) / len(scored), 4) if scored else None,
            "mean_rubric_score": round(mean(rub), 4) if rub else None,
            "inconsistent_tasks": sorted(k for k, v in tasks.items() if v["inconsistent"]), "tasks": tasks, "failure_distribution": dist,
            "latency_ms": {"mean": round(mean(lat), 1) if lat else None, "p50": _pct(lat, .5), "p95": _pct(lat, .95), "n": len(lat)},
            "tokens": {"input": sum(t["usage"]["input_tokens"] for t in with_usage), "output": sum(t["usage"]["output_tokens"] for t in with_usage),
                       "trials_with_usage": len(with_usage), "trials_missing_usage": sum(1 for t in done if t["status"] == "completed" and not t.get("usage") and cat(t) != "provider_error")},
            "cost_usd": {"total": round(sum(costs), 6) if costs else None, "complete": len(costs) == len(with_usage) and bool(costs), "simulated": bool(m["is_mock"])},
            "judge": {"mean_score": round(mean(judged), 4) if judged else None, "n": len(judged), "subjective": True} if judged else None,
        })
    return {"models": out, "tasks": sorted({t["task_slug"] for t in trials}), "contains_mock_results": any(t["is_mock"] for t in trials)}
