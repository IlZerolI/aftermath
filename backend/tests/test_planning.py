def test_change_plan_evaluate_and_comparison(client):
    ws = client.get("/api/workspace").json()
    env = ws["default_environment_id"]
    component = client.get(f"/api/components?environment_id={env}").json()["items"][0]

    simulation = client.post(
        "/api/simulations",
        json={
            "environment_id": env,
            "name": "Plan baseline",
            "initial_states": [{"component_id": component["id"], "state": "unavailable"}],
            "persist": True,
        },
    ).json()

    plan = client.post(
        "/api/change-plans",
        json={
            "name": "No-op plan",
            "baseline_run_id": simulation["id"],
            "changes": [
                {"op": "set_status", "component_id": component["id"], "status": "healthy"}
            ],
        },
    )
    assert plan.status_code == 201
    plan_id = plan.json()["id"]

    evaluated = client.post(f"/api/change-plans/{plan_id}/evaluate", json={})
    assert evaluated.status_code == 200
    comparison = evaluated.json()["comparison"]
    assert comparison["comparison_hash"]

    fetched = client.get(f"/api/change-plans/{plan_id}/comparison")
    assert fetched.status_code == 200
    assert fetched.json()["comparison"]["comparison_hash"] == comparison["comparison_hash"]


def test_stress_test_requires_priors(client):
    ws = client.get("/api/workspace").json()
    env = ws["default_environment_id"]
    response = client.post("/api/stress-test", json={"environment_id": env, "priors": {}, "runs": 10})
    assert response.status_code == 422


def test_stress_test_runs_with_priors(client):
    ws = client.get("/api/workspace").json()
    env = ws["default_environment_id"]
    component = client.get(f"/api/components?environment_id={env}").json()["items"][0]
    response = client.post(
        "/api/stress-test",
        json={"environment_id": env, "priors": {component["id"]: 0.2}, "runs": 20, "seed": 1},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["runs"] == 20
    assert "component_exposure" in body


def test_tenant_isolation(client):
    # Create a second workspace as the local owner.
    second = client.post(
        "/api/workspaces",
        json={"name": "Second tenant", "slug": "second-tenant", "description": "isolation test"},
    )
    assert second.status_code == 201
    second_id = second.json()["id"]

    # Create a user scoped to the original (demo) workspace only.
    demo = client.get("/api/workspace").json()
    demo_id = demo["workspace"]["id"]
    user = client.post(
        "/api/users",
        json={"email": "isolated@example.com", "name": "Isolated", "workspace_id": demo_id, "role": "viewer"},
    ).json()
    token = user["token"]
    headers = {"Authorization": f"Bearer {token}", "X-Workspace-Id": second_id}

    # The user is not a member of the second workspace.
    response = client.get("/api/workspace", headers=headers)
    assert response.status_code == 403
