def test_first_user_is_admin_next_is_member(client, signup):
    a = signup("a@acme.io")
    b = signup("b@acme.io")
    assert client.get("/v1/me", headers=a).json()["role"] == "admin"
    assert client.get("/v1/me", headers=b).json()["role"] == "member"


def test_duplicate_email_rejected(client, signup):
    signup("a@acme.io")
    r = client.post("/v1/auth/register", json={"email": "a@acme.io", "password": "supersecret1", "tenant_id": "acme"})
    assert r.status_code == 409


def test_bad_login_and_bad_token(client, signup):
    signup("a@acme.io")
    assert client.post("/v1/auth/token", data={"username": "a@acme.io", "password": "wrongwrong"}).status_code == 401
    assert client.get("/v1/me", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/v1/me").status_code == 401


def test_pydantic_validation(client):
    r = client.post("/v1/auth/register", json={"email": "not-an-email", "password": "x", "tenant_id": "Bad Tenant"})
    assert r.status_code == 422


def test_rbac_member_cannot_view_metrics_or_approvals(client, signup):
    signup("a@acme.io")
    m = signup("m@acme.io")
    assert client.get("/v1/metrics/summary", headers=m).status_code == 403
    assert client.get("/v1/approvals", headers=m).status_code == 403
    assert client.post("/v1/documents", json={"content": "x"}, headers=m).status_code == 403


def test_admin_can_change_role_only_within_tenant(client, signup):
    admin = signup("a@acme.io")
    signup("m@acme.io")
    other_admin = signup("z@other.io", tenant="other")
    assert client.patch("/v1/users/2/role", params={"role": "approver"}, headers=admin).json()["role"] == "approver"
    assert client.patch("/v1/users/2/role", params={"role": "approver"}, headers=other_admin).status_code == 404
    assert client.patch("/v1/users/99/role", params={"role": "approver"}, headers=admin).status_code == 404
