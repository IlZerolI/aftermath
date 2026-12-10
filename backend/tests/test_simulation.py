def _first_component(client):
    ws = client.get("/api/workspace").json()
    env = ws["default_environment_id"]
    items = client.get(f"/api/components?environment_id={env}").json()["items"]
    return ws, env, items[0]


def test_simulation_determinism(client):
    ws, env, component = _first_component(client)
    payload = {
        "environment_id": env,
        "name": "Determinism check",
        "initial_states": [{"component_id": component["id"], "state": "unavailable"}],
        "persist": True,
    }
    first = client.post("/api/simulations", json=payload)
    second = client.post("/api/simulations", json=payload)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["result_hash"] == second.json()["result_hash"]
    assert first.json()["result"]["counts"] == second.json()["result"]["counts"]


def test_simulation_stores_snapshot_and_result(client):
    ws, env, component = _first_component(client)
    payload = {
        "environment_id": env,
        "name": "Snapshot check",
        "initial_states": [{"component_id": component["id"], "state": "unavailable"}],
        "persist": True,
    }
    response = client.post("/api/simulations", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["graph_snapshot"] is not None
    assert len(body["graph_snapshot"].get("nodes", [])) > 0
    assert body["result"]["result_hash"] == body["result_hash"]


def test_historical_simulation_retrieval(client):
    ws, env, component = _first_component(client)
    payload = {
        "environment_id": env,
        "name": "History check",
        "initial_states": [{"component_id": component["id"], "state": "unavailable"}],
        "persist": True,
    }
    created = client.post("/api/simulations", json=payload).json()
    fetched = client.get(f"/api/simulations/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["result_hash"] == created["result_hash"]
