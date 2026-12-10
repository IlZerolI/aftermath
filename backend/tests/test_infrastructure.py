def _workspace(client):
    return client.get("/api/workspace").json()


def test_list_components(client):
    ws = _workspace(client)
    env = ws["default_environment_id"]
    response = client.get(f"/api/components?environment_id={env}")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] > 0
    assert all(item["environment_id"] == env for item in body["items"])


def test_create_and_delete_component(client):
    ws = _workspace(client)
    env = ws["default_environment_id"]
    name = "Test node for submission readiness"
    created = client.post(
        "/api/components",
        json={
            "environment_id": env,
            "name": name,
            "type": "application",
            "status": "healthy",
            "criticality": "medium",
            "owner": "test",
        },
    )
    assert created.status_code == 201
    component_id = created.json()["id"]

    fetched = client.get(f"/api/components/{component_id}")
    assert fetched.status_code == 200
    assert fetched.json()["component"]["name"] == name

    deleted = client.delete(f"/api/components/{component_id}")
    assert deleted.status_code == 204

    missing = client.get(f"/api/components/{component_id}")
    assert missing.status_code == 404


def test_component_not_found_does_not_leak(client):
    response = client.get("/api/components/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert "does-not-exist" not in str(body)
