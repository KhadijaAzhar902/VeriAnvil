"""Phase 1 behaviour that must keep working, adapted to Phase 2 semantics."""


def test_live(client):
    assert client.get("/health/live").json() == {"status": "ok"}


def test_ready_reports_degraded_without_redis(client, monkeypatch):
    import app.api.routes as routes

    class Boom:
        @staticmethod
        def from_url(*a, **k):
            raise ConnectionError("no redis")

    monkeypatch.setattr(routes.redis, "Redis", Boom)
    r = client.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["detail"]["checks"]["database"] == "ok"
    assert r.json()["detail"]["checks"]["redis"].startswith("error")


def test_empty_stats_are_zero_not_fake(client):
    s = client.get("/api/v1/stats/overview").json()
    assert s["benchmarks"] == 0 and s["recent_runs"] == [] and s["verdicts"] == [] and s["top_rules"] == []


def test_legacy_json_benchmark_has_no_version_so_qc_is_refused(client):
    r = client.post("/api/v1/benchmarks", json={"name": "b1", "tasks": [{"slug": "t1", "title": "T1"}]})
    assert r.status_code == 201 and r.json()["task_count"] == 1
    bid = r.json()["id"]
    assert client.post("/api/v1/runs", json={"benchmark_id": bid}).status_code == 422
    assert len(client.get(f"/api/v1/benchmarks/{bid}/tasks").json()) == 1


def test_validation_and_404(client):
    assert client.post("/api/v1/benchmarks", json={"name": ""}).status_code == 422
    dup = {"name": "x", "tasks": [{"slug": "a", "title": "A"}, {"slug": "a", "title": "B"}]}
    assert client.post("/api/v1/benchmarks", json=dup).status_code == 422
    zero = "00000000-0000-0000-0000-000000000000"
    assert client.post("/api/v1/runs", json={"benchmark_id": zero}).status_code == 404
    assert client.post("/api/v1/runs", json={"version_id": zero}).status_code == 404
    assert client.get(f"/api/v1/benchmarks/{zero}").status_code == 404
    assert client.get(f"/api/v1/runs/{zero}").status_code == 404


def test_metrics(client):
    assert client.get("/metrics").status_code == 200


def test_manifest_schema_and_rule_catalogue_are_served(client):
    schema = client.get("/api/v1/schema/manifest").json()
    assert schema["properties"]["schema_version"]["const"] == "1.0"
    cat = client.get("/api/v1/rules").json()
    ids = [r["id"] for r in cat["rules"]]
    assert len(ids) == len(set(ids)) >= 35
    assert all(r["remediation"] and r["description"] for r in cat["rules"])
