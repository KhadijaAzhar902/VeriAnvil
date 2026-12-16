"""Builds the public demo's data: drives a LOCAL, freshly started stack with the synthetic samples, then records the
GET responses the web UI asks for into frontend/public/demo/. Run from the repository root:

    python scripts/demo_data.py            # needs the compose stack on 127.0.0.1:8000 and OPERATOR_TOKEN in .env

Only synthetic packages and the mock model provider are used. See docs/DEMO.md."""
import json
import re
import shutil
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend" / "public" / "demo"
sys.path.insert(0, str(ROOT / "backend"))
from tests.fixtures import builders, exec_builders  # noqa: E402

http = httpx.Client(base_url="http://127.0.0.1:8000", timeout=60)
TOKEN = re.search(r"^OPERATOR_TOKEN=(\S+)", (ROOT / ".env").read_text(), re.M).group(1)
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def ok(r):
    if r.status_code >= 300:
        raise SystemExit(f"{r.request.method} {r.request.url.path}: {r.status_code} {r.text[:300]}")
    return r.json()


def wait(path):
    for _ in range(400):
        run = ok(http.get(path))
        if run["status"] in ("completed", "failed", "cancelled"):
            return run
        time.sleep(1.5)
    raise SystemExit(f"stuck: {path}")


def upload(name, data, **params):
    return ok(http.post("/api/v1/packages", files={"file": (name, data, "application/zip")}, params=params))


def curate():
    for zp in sorted((ROOT / "samples").glob("*.zip")):
        up = upload(zp.name, zp.read_bytes())
        if up.get("run"):
            wait(f"/api/v1/runs/{up['run']['id']}")
    newer = upload("valid-1.1.0.zip", builders.regressed_v110())  # a second version, for the version diff
    wait(f"/api/v1/runs/{newer['run']['id']}")
    for zp in sorted((ROOT / "samples" / "exec").glob("*.zip")):
        up = upload(zp.name, zp.read_bytes())
        if up.get("run"):
            wait(f"/api/v1/runs/{up['run']['id']}")
        vid = up["version"]["id"]
        if "eval-suite" not in zp.name:
            r = ok(http.post("/api/v1/execution/runs", json={"version_id": vid, "repeats": 2}, headers=AUTH))
            print(zp.name, wait(f"/api/v1/execution/runs/{r['id']}")["verdict"], flush=True)
        else:
            suite = vid

    def evaluate(models, tasks, trials):
        cfg = {"models": [{"provider": "mock", "model": m} for m in models], "tasks": tasks, "trials": trials}
        r = ok(http.post("/api/v1/evaluations/runs", json={"version_id": suite, "config": cfg}, headers=AUTH))
        print("eval", models, flush=True)
        return wait(f"/api/v1/evaluations/runs/{r['id']}")

    evaluate(["mock-expert", "mock-syntax", "mock-slowcode", "mock-chatty"], ["fizzbuzz"], 1)
    base = evaluate(["mock-expert", "mock-average"], ["fizzbuzz", "slugify"], 3)
    cand = evaluate(["mock-expert", "mock-sloppy"], ["fizzbuzz", "slugify"], 3)
    bl = ok(http.post("/api/v1/regression/baselines", json={"run_id": base["id"], "name": "release-baseline"}, headers=AUTH))
    ok(http.post("/api/v1/regression/compare", headers=AUTH, json={"candidate_run_id": cand["id"], "baseline_id": bl["id"], "pairs": [
        {"base": "mock/mock-expert#0", "candidate": "mock/mock-expert#0"}, {"base": "mock/mock-average#1", "candidate": "mock/mock-sloppy#1"}]}))
    for models in (["mock-expert"], None):
        policy = {"evaluation": {"min_mean_score": 0.9, **({"models": models} if models else {})}}
        ok(http.post("/api/v1/quality/check", headers=AUTH, json={"version_id": cand["version_id"], "eval_run_id": cand["id"], "policy": policy}))


# ------------------------------------------------------------------------------------------------------- recording
def key(path):
    """Must match demoKey() in frontend/lib/demo.ts."""
    fmt = re.search(r"[?&]format=(json|html|csv)", path)
    return re.sub(r"[^A-Za-z0-9-]+", "_", re.sub(r"^/(api/v1/)?", "", path)) + "." + (fmt.group(1) if fmt else "json")


def save(path, as_path=None):
    r = http.get(path)
    if r.status_code != 200:
        raise SystemExit(f"record {path}: {r.status_code} {r.text[:200]}")
    (OUT / key(as_path or path)).write_bytes(r.content)
    return r.json() if "format=" not in path or "format=json" in path else None


def record():
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    v1 = "/api/v1"
    save("/health/ready")
    for p in ("stats/overview", "evaluations/status", "evaluations/providers", "evaluations/prompts", "execution/status", "rules",
              "findings?limit=200", "quality/policies", "regression/baselines", "benchmarks?limit=200"):
        save(f"{v1}/{p}")
    benchmarks = save(f"{v1}/benchmarks")
    for b in benchmarks:
        detail = save(f"{v1}/benchmarks/{b['id']}")
        save(f"{v1}/runs?benchmark_id={b['id']}&limit=20")
        vids = [v["id"] for v in detail["versions"]]
        for vid in vids:
            save(f"{v1}/benchmarks/{b['id']}/tasks?version_id={vid}")
            for other in vids:
                if other != vid:
                    save(f"{v1}/versions/compare?base={vid}&candidate={other}")
    runs = save(f"{v1}/runs")
    for r in runs:
        save(f"{v1}/runs/{r['id']}")
        save(f"{v1}/runs/{r['id']}/findings?limit=1000", f"{v1}/runs/{r['id']}/findings")
        if r["status"] == "completed":
            save(f"{v1}/runs/{r['id']}/report")
    save(f"{v1}/evaluations/runs?limit=200")
    evals = save(f"{v1}/evaluations/runs?limit=100")
    for r in evals:
        base = f"{v1}/evaluations/runs/{r['id']}"
        save(base)
        save(f"{base}/summary")
        save(f"{base}/report")
        for t in save(f"{base}/trials?limit=2000", f"{base}/trials")["items"]:
            trial = save(f"{v1}/evaluations/trials/{t['id']}")
            if trial.get("exec_job_id"):
                save(f"{v1}/execution/jobs/{trial['exec_job_id']}")
    execs = save(f"{v1}/execution/runs?limit=100")
    for r in execs:
        base = f"{v1}/execution/runs/{r['id']}"
        save(base)
        save(f"{base}/findings")
        save(f"{base}/report")
        for j in save(f"{base}/jobs"):
            save(f"{v1}/execution/jobs/{j['id']}")
    for c in save(f"{v1}/quality/checks?limit=50"):
        save(f"{v1}/quality/checks/{c['id']}")
        for f in ("json", "html", "csv"):
            save(f"{v1}/quality/checks/{c['id']}/report?format={f}")
    for c in save(f"{v1}/regression/reports?limit=30"):
        save(f"{v1}/regression/reports/{c['id']}")
        for f in ("json", "html", "csv"):
            save(f"{v1}/regression/reports/{c['id']}/report?format={f}")
    sections = ("models", "quality", "failures", "regressions", "findings", "resources", "configs")
    for bid in [None, *[b["id"] for b in benchmarks]]:
        q = f"benchmark_id={bid}" if bid else ""
        save(f"{v1}/analytics/summary" + (f"?{q}" if q else ""))
        for f in ("html", "json"):
            save(f"{v1}/analytics/report?" + (q + "&" if q else "") + f"format={f}")
        for s in sections:
            save(f"{v1}/analytics/report?" + (q + "&" if q else "") + f"format=csv&section={s}")
    index = {"benchmarks": [b["id"] for b in benchmarks], "runs": [r["id"] for r in runs],
             "executions": [r["id"] for r in execs], "evaluations": [r["id"] for r in evals]}
    (OUT / "index.json").write_text(json.dumps(index))
    files = list(OUT.iterdir())
    print(f"recorded {len(files)} files, {sum(f.stat().st_size for f in files) / 1e6:.1f} MB")


if __name__ == "__main__":
    if "--record-only" not in sys.argv:
        curate()
    record()
