"""Module 9 — admin dashboard, management, analytics and reports."""
import pytest

from tests.conftest import (
    auth_headers,
    make_admin,
    make_provider,
    register,
    register_and_login,
)


def test_admin_dashboard_requires_admin(client):
    customer = register_and_login(client, "admin-blocked-customer@example.com")["access_token"]
    resp = client.get("/api/v1/admin/dashboard", headers=auth_headers(customer))
    assert resp.status_code == 403


def test_admin_dashboard_shape(client):
    admin, _uid = make_admin(client, "dashboard-admin@example.com")
    resp = client.get("/api/v1/admin/dashboard", headers=auth_headers(admin["access_token"]))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    for key in (
        "total_customers",
        "total_providers",
        "total_complaints",
        "open_complaints",
        "active_bookings",
        "waiting_requests",
        "providers_by_availability",
        "providers_by_verification",
        "providers_by_service_type",
        "complaints_by_status",
    ):
        assert key in body


def test_admin_can_list_and_update_providers(client):
    admin, _uid = make_admin(client, "providers-admin@example.com")
    _provider, provider_id = make_provider(client, "admin-managed-provider@example.com")

    listed = client.get(
        "/api/v1/admin/providers?verification=verified",
        headers=auth_headers(admin["access_token"]),
    )
    assert listed.status_code == 200, listed.text
    assert any(p["provider_id"] == provider_id for p in listed.json()["items"])

    updated = client.patch(
        f"/api/v1/admin/providers/{provider_id}",
        json={"verification_status": "rejected"},
        headers=auth_headers(admin["access_token"]),
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["verification_status"] == "rejected"
    # Rejected providers are removed from matching.
    assert body["availability_status"] == "offline"


def test_admin_can_deactivate_user(client):
    admin, _uid = make_admin(client, "users-admin@example.com")
    created = register(client, "to-deactivate@example.com", password="Passw0rd1")
    assert created.status_code == 201
    user_id = created.json()["user"]["user_id"]

    updated = client.patch(
        f"/api/v1/admin/users/{user_id}/status",
        json={"status": "inactive"},
        headers=auth_headers(admin["access_token"]),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "inactive"

    blocked = client.post(
        "/api/v1/auth/login",
        json={"identifier": "to-deactivate@example.com", "password": "Passw0rd1"},
    )
    assert blocked.status_code == 403


def test_admin_cannot_deactivate_self(client):
    admin, admin_id = make_admin(client, "self-admin@example.com")
    resp = client.patch(
        f"/api/v1/admin/users/{admin_id}/status",
        json={"status": "inactive"},
        headers=auth_headers(admin["access_token"]),
    )
    assert resp.status_code == 409


def test_admin_lists_complaints_and_users(client, fake_ml):
    admin, _uid = make_admin(client, "list-admin@example.com")
    register_and_login(client, "listed-customer@example.com")

    complaints = client.get("/api/v1/admin/complaints?limit=10", headers=auth_headers(admin["access_token"]))
    assert complaints.status_code == 200, complaints.text
    assert "total" in complaints.json() and "items" in complaints.json()

    users = client.get("/api/v1/admin/users?role=customer", headers=auth_headers(admin["access_token"]))
    assert users.status_code == 200, users.text
    assert all(item["role"] == "customer" for item in users.json()["items"])


def test_ml_metrics_come_from_saved_results(client):
    admin, _uid = make_admin(client, "ml-admin@example.com")
    resp = client.get("/api/v1/admin/analytics/ml", headers=auth_headers(admin["access_token"]))
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["source"]["sub_issue"] == "sub_issue_model_comparison.csv"
    assert body["source"]["priority"] == "training_report.md"

    sub = body["sub_issue"]
    assert sub["selected_model"] == "Logistic Regression"
    assert len(sub["models"]) == 4
    assert sub["selected"]["accuracy"] == pytest.approx(0.7175080558539205)

    assert body["priority"]["two_stage"]["accuracy"] == pytest.approx(0.893)
    assert body["priority"]["two_stage"]["macro_f1"] == pytest.approx(0.888)


def test_service_analytics(client):
    admin, _uid = make_admin(client, "service-admin@example.com")
    resp = client.get("/api/v1/admin/analytics/service", headers=auth_headers(admin["access_token"]))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["complaints_last_14_days"]) == 14
    assert "complaints_by_priority" in body
    assert "complaints_by_category" in body
    assert body["ratings_count"] >= 0
    assert set(body["ratings_distribution"]) == {"1", "2", "3", "4", "5"}


def test_reports_csv_export(client):
    admin, _uid = make_admin(client, "reports-admin@example.com")
    resp = client.get("/api/v1/admin/reports", headers=auth_headers(admin["access_token"]))
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/csv")
    first_line = resp.text.splitlines()[0]
    assert first_line.startswith("reference_no,customer,category")
