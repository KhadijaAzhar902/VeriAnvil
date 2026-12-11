"""Synthetic datasets for the regression / gate unit tests (no database)."""
from __future__ import annotations


def trial(task, model_key, idx, score, category="passed", status="completed", lat=100, tin=10, tout=5, cost=None):
    return {"task": task, "model_key": model_key, "trial": idx, "status": status, "score": score, "category": category, "latency_ms": lat,
            "tokens_in": tin, "tokens_out": tout, "cost_usd": cost}


def dataset(trials, models=None, *, bench="b1", prompt="p1", assertions="a1", hashes=None, sha="s1", version="1.0.0", per_task=None, status="completed", run_id="r"):
    models = models or {"m#0": {"provider": "mock", "model": "m", "params": {"temperature": 0.0}, "is_mock": True}}
    tasks = {t["task"] for t in trials}
    return {"meta": {"run_id": run_id, "benchmark_id": bench, "version_id": None, "version": version, "version_sha256": sha, "prompt": {"name": "code", "version": 1, "hash": prompt},
                     "assertions_hash": assertions, "trials_per_task": per_task, "judge": None, "created_at": None, "finished_at": None, "run_status": status,
                     "models": models, "task_hashes": hashes or {t: f"h-{t}" for t in tasks}},
            "trials": trials}


def series(task, key, scores, **kw):
    return [trial(task, key, i, s, **kw) for i, s in enumerate(scores)]


REAL = {"m#0": {"provider": "openai", "model": "m", "params": {"temperature": 0.0}, "is_mock": False}}
