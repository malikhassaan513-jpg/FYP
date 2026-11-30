"""Admin-only raw prediction diagnostic endpoint."""
from app.services import ml_service
from tests.conftest import (
    FakeML,
    URDU_TEXT,
    auth_headers,
    make_admin,
    register_and_login,
)


def test_predict_test_requires_admin(client):
    token = register_and_login(client, "internal-customer@example.com")["access_token"]
    resp = client.post(
        "/api/v1/internal/predict-test",
        json={"complaint_text_urdu": URDU_TEXT},
        headers=auth_headers(token),
    )
    assert resp.status_code == 403


def test_predict_test_returns_raw_confidence(client, monkeypatch):
    admin, _admin_id = make_admin(client, "internal-admin@example.com")
    monkeypatch.setattr(ml_service, "get_ml_service", lambda: FakeML())

    resp = client.post(
        "/api/v1/internal/predict-test",
        json={"complaint_text_urdu": URDU_TEXT},
        headers=auth_headers(admin["access_token"]),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["category"] == "Plumbing Issue"
    assert body["sub_issue"] == "Pipe Leak"
    assert body["priority"] == "Medium"
    assert body["department"] == "Plumbing Department"
    assert body["confidence"] == 0.91
    assert body["model_version"] == "test"
