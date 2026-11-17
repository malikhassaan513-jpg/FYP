"""Module 1 — authentication tests."""
from tests.conftest import auth_headers, register, register_and_login


def test_register_creates_customer_and_returns_tokens(client):
    resp = register(client, "ali@example.com")
    assert resp.status_code == 201
    body = resp.json()
    assert body["user"]["email"] == "ali@example.com"
    assert body["user"]["role"] == "customer"
    assert "password" not in body["user"] and "password_hash" not in body["user"]
    assert body["tokens"]["access_token"] and body["tokens"]["refresh_token"]


def test_register_with_phone_only(client):
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": "Phone User", "phone": "+923001234567", "password": "Passw0rd1", "role": "customer"},
    )
    assert resp.status_code == 201
    assert resp.json()["user"]["phone"] == "+923001234567"
    assert resp.json()["user"]["email"] is None


def test_register_requires_email_or_phone(client):
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": "No Contact", "password": "Passw0rd1", "role": "customer"},
    )
    assert resp.status_code == 422


def test_login_with_phone(client):
    client.post(
        "/api/v1/auth/register",
        json={"name": "Phone Login", "phone": "03001234567", "password": "Passw0rd1", "role": "customer"},
    )
    resp = client.post("/api/v1/auth/login", json={"identifier": "03001234567", "password": "Passw0rd1"})
    assert resp.status_code == 200


def test_duplicate_email_rejected(client):
    register(client, "dup@example.com")
    resp = register(client, "dup@example.com")
    assert resp.status_code == 409


def test_duplicate_phone_rejected(client):
    client.post(
        "/api/v1/auth/register",
        json={"name": "First", "phone": "03111222333", "password": "Passw0rd1", "role": "customer"},
    )
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": "Second", "phone": "03111222333", "password": "Passw0rd1", "role": "customer"},
    )
    assert resp.status_code == 409


def test_weak_password_rejected(client):
    resp = register(client, "weak@example.com", password="password")
    assert resp.status_code == 422


def test_admin_cannot_self_register(client):
    resp = register(client, "root@example.com", role="admin")
    assert resp.status_code == 422


def test_login_success_and_wrong_password(client):
    register(client, "login@example.com")
    ok = client.post("/api/v1/auth/login", json={"identifier": "login@example.com", "password": "Passw0rd1"})
    assert ok.status_code == 200
    bad = client.post("/api/v1/auth/login", json={"identifier": "login@example.com", "password": "Wrong1234"})
    assert bad.status_code == 401


def test_login_unknown_identifier_is_401(client):
    resp = client.post("/api/v1/auth/login", json={"identifier": "ghost@example.com", "password": "Passw0rd1"})
    assert resp.status_code == 401


def test_me_requires_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401


def test_me_returns_current_user(client):
    tokens = register_and_login(client, "me@example.com")
    resp = client.get("/api/v1/auth/me", headers=auth_headers(tokens["access_token"]))
    assert resp.status_code == 200
    assert resp.json()["email"] == "me@example.com"


def test_refresh_token_issues_new_pair(client):
    tokens = register_and_login(client, "refresh@example.com")
    resp = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert resp.status_code == 200
    assert resp.json()["access_token"]


def test_refresh_rejects_access_token(client):
    tokens = register_and_login(client, "wrongtype@example.com")
    resp = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert resp.status_code == 401


def test_logout(client):
    tokens = register_and_login(client, "logout@example.com")
    resp = client.post("/api/v1/auth/logout", headers=auth_headers(tokens["access_token"]))
    assert resp.status_code == 200
    assert resp.json()["message"] == "Logged out"


def test_update_profile_customer(client):
    tokens = register_and_login(client, "profile@example.com")
    h = auth_headers(tokens["access_token"])
    resp = client.patch(
        "/api/v1/auth/me",
        json={"name": "New Name", "address": "12 Mall Road", "city": "Attock", "area": "Model Town"},
        headers=h,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "New Name"
    assert body["city"] == "Attock"
    assert body["area"] == "Model Town"


def test_update_profile_rejects_taken_phone(client):
    register(client, "taken@example.com")  # not used; phone set below
    client.post(
        "/api/v1/auth/register",
        json={"name": "Owner", "phone": "03999888777", "password": "Passw0rd1", "role": "customer"},
    )
    tokens = register_and_login(client, "conflict@example.com")
    resp = client.patch(
        "/api/v1/auth/me",
        json={"phone": "03999888777"},
        headers=auth_headers(tokens["access_token"]),
    )
    assert resp.status_code == 409


def test_password_reset_flow(client, caplog):
    register_and_login(client, "reset@example.com")
    import logging

    with caplog.at_level(logging.WARNING, logger="fyp.email"):
        resp = client.post("/api/v1/auth/forgot-password", json={"identifier": "reset@example.com"})
    assert resp.status_code == 200
    # Development mode logs the reset link instead of emailing it.
    link = caplog.text.strip().split("token=")[-1]
    assert link

    reset = client.post(
        "/api/v1/auth/reset-password", json={"token": link, "new_password": "Brandnew123"}
    )
    assert reset.status_code == 200

    assert client.post(
        "/api/v1/auth/login", json={"identifier": "reset@example.com", "password": "Passw0rd1"}
    ).status_code == 401
    assert client.post(
        "/api/v1/auth/login", json={"identifier": "reset@example.com", "password": "Brandnew123"}
    ).status_code == 200

    # Token is single-use.
    reuse = client.post(
        "/api/v1/auth/reset-password", json={"token": link, "new_password": "Another123"}
    )
    assert reuse.status_code == 400


def test_forgot_password_does_not_reveal_account_existence(client):
    resp = client.post("/api/v1/auth/forgot-password", json={"identifier": "nobody@example.com"})
    assert resp.status_code == 200
    assert "sent" in resp.json()["message"].lower()


def test_provider_cannot_access_customer_endpoints(client):
    tokens = register_and_login(client, "plumber@example.com", role="provider")
    resp = client.get("/api/v1/complaints", headers=auth_headers(tokens["access_token"]))
    assert resp.status_code == 403
