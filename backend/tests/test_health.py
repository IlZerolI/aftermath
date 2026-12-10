def test_health_and_meta(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    meta = client.get("/api/meta")
    assert meta.status_code == 200
    body = meta.json()
    assert body["app"] == "AFTERMATH"
    assert body["engine"] == "deterministic dependency propagation"


def test_workspace_seeded(client):
    response = client.get("/api/workspace")
    assert response.status_code == 200
    body = response.json()
    assert body["workspace"]["slug"] == "aft-demo-university"
    assert body["default_environment_id"]
    assert body["totals"]["components"] > 0
    assert body["totals"]["dependencies"] > 0
