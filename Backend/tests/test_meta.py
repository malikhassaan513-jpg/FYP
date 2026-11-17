"""Fixed Attock zone validation and the public zone list."""
from app.core.constants import ATTOCK_ZONES
from tests.conftest import (
    auth_headers,
    register_and_login,
    URDU_TEXT,
)


def _create_complaint(client, token: str) -> int:
    resp = client.post(
        "/api/v1/complaints",
        json={
            "complaint_text_urdu": URDU_TEXT,
            "category": "Plumbing Issue",
            "sub_issue": "Pipe Leak",
            "priority": "Medium",
        },
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["complaint_id"]


def test_zones_endpoint_lists_fixed_attock_zones(client):
    resp = client.get("/api/v1/meta/zones")
    assert resp.status_code == 200, resp.text
    zones = resp.json()["zones"]
    assert zones == list(ATTOCK_ZONES)
    assert "Attock City" in zones
    assert len(zones) >= 20


def test_location_accepts_known_zone_and_normalizes_alias(client, fake_ml):
    token = register_and_login(client, "zone-alias@example.com")["access_token"]
    complaint_id = _create_complaint(client, token)

    resp = client.patch(
        f"/api/v1/complaints/{complaint_id}/location",
        json={"latitude": 33.7686, "longitude": 72.3609, "area": "  attock  "},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["location"] == "Attock City"
    assert resp.json()["status"] == "FINDING_PROVIDER"


def test_location_rejects_unknown_zone(client, fake_ml):
    token = register_and_login(client, "zone-invalid@example.com")["access_token"]
    complaint_id = _create_complaint(client, token)

    resp = client.patch(
        f"/api/v1/complaints/{complaint_id}/location",
        json={"latitude": 33.7686, "longitude": 72.3609, "area": "Model Town Lahore"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 422
    assert "fixed Attock zones" in resp.text
