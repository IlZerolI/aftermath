def test_viewer_cannot_write(client):
    ws = client.get("/api/workspace").json()
    workspace_id = ws["workspace"]["id"]

    created = client.post(
        "/api/users",
        json={
            "email": "viewer-test@example.com",
            "name": "Viewer test",
            "workspace_id": workspace_id,
            "role": "viewer",
        },
    )
    assert created.status_code == 201
    token = created.json()["token"]

    # A read works with the viewer token.
    read = client.get(
        "/api/workspace",
        headers={"Authorization": f"Bearer {token}", "X-Workspace-Id": workspace_id},
    )
    assert read.status_code == 200

    # A write is rejected.
    env = ws["default_environment_id"]
    write = client.post(
        "/api/components",
        json={"environment_id": env, "name": "should not be created", "type": "service"},
        headers={"Authorization": f"Bearer {token}", "X-Workspace-Id": workspace_id},
    )
    assert write.status_code == 403


def test_revoked_token_is_rejected(client):
    ws = client.get("/api/workspace").json()
    workspace_id = ws["workspace"]["id"]

    created = client.post(
        "/api/users",
        json={
            "email": "revoke-test@example.com",
            "name": "Revoke test",
            "workspace_id": workspace_id,
            "role": "viewer",
        },
    )
    assert created.status_code == 201
    token = created.json()["token"]
    headers = {"Authorization": f"Bearer {token}", "X-Workspace-Id": workspace_id}

    revoke = client.delete("/api/auth/session", headers=headers)
    assert revoke.status_code == 204

    after = client.get("/api/workspace", headers=headers)
    assert after.status_code in (401, 403)
