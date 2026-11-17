"""Module 2 — complaint + AI endpoint tests."""
from tests.conftest import URDU_TEXT, auth_headers, register_and_login

ANALYZE_BODY = {"complaint_text_urdu": URDU_TEXT}


def _create_complaint(client, token):
    return client.post(
        "/api/v1/complaints",
        json={
            "complaint_text_urdu": URDU_TEXT,
            "category": "Plumbing Issue",
            "sub_issue": "Pipe Leak",
            "priority": "Medium",
        },
        headers=auth_headers(token),
    )


def test_analyze_returns_classification(client, fake_ml):
    token = register_and_login(client, "analyze@example.com")["access_token"]
    resp = client.post("/api/v1/complaints/analyze", json=ANALYZE_BODY, headers=auth_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body["category"] == "Plumbing Issue"
    assert body["sub_issue"] == "Pipe Leak"
    assert body["priority"] == "Medium"
    assert body["department"] == "Plumbing Department"
    # Spec §20: no user-facing confidence percentage
    assert "confidence" not in body


def test_analyze_rejects_non_urdu(client):
    token = register_and_login(client, "nonurdu@example.com")["access_token"]
    resp = client.post(
        "/api/v1/complaints/analyze",
        json={"complaint_text_urdu": "my pipe is leaking badly"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 422


def test_analyze_rejects_latin_mixed_with_urdu(client):
    token = register_and_login(client, "mixed@example.com")["access_token"]
    resp = client.post(
        "/api/v1/complaints/analyze",
        json={"complaint_text_urdu": "پانی لیک water جا رہا ہے"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 422


def test_create_complaint_sets_location_required(client, fake_ml):
    token = register_and_login(client, "create@example.com")["access_token"]
    resp = _create_complaint(client, token)
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "LOCATION_REQUIRED"
    assert body["department"] == "Plumbing Department"
    assert body["ai_analysis"]["sub_issue"] == "Pipe Leak"
    assert body["reference_no"].startswith("C-")
    assert [h["status"] for h in body["status_history"]] == ["LOCATION_REQUIRED"]


def test_one_active_complaint_rule(client, fake_ml):
    token = register_and_login(client, "active@example.com")["access_token"]
    assert _create_complaint(client, token).status_code == 201
    second = _create_complaint(client, token)
    assert second.status_code == 409
    detail = second.json()["detail"]
    assert detail["code"] == "ACTIVE_COMPLAINT_EXISTS"
    assert detail["message"] == "آپ کی پہلے سے ایک فعال شکایت موجود ہے۔"


def test_different_customers_can_have_active_complaints(client, fake_ml):
    t1 = register_and_login(client, "cust1@example.com")["access_token"]
    t2 = register_and_login(client, "cust2@example.com")["access_token"]
    assert _create_complaint(client, t1).status_code == 201
    # Per-customer restriction, not global (spec §11)
    assert _create_complaint(client, t2).status_code == 201


def test_get_and_list_complaints(client, fake_ml):
    token = register_and_login(client, "getlist@example.com")["access_token"]
    created = _create_complaint(client, token).json()
    cid = created["complaint_id"]

    detail = client.get(f"/api/v1/complaints/{cid}", headers=auth_headers(token))
    assert detail.status_code == 200 and detail.json()["complaint_id"] == cid

    listing = client.get("/api/v1/complaints", headers=auth_headers(token))
    assert listing.status_code == 200
    assert [c["complaint_id"] for c in listing.json()] == [cid]

    mine = client.get("/api/v1/complaints/mine", headers=auth_headers(token))
    assert mine.status_code == 200
    assert [c["complaint_id"] for c in mine.json()] == [cid]


def test_customer_cannot_read_another_customers_complaint(client, fake_ml):
    owner = register_and_login(client, "owner@example.com")["access_token"]
    intruder = register_and_login(client, "intruder@example.com")["access_token"]
    cid = _create_complaint(client, owner).json()["complaint_id"]
    resp = client.get(f"/api/v1/complaints/{cid}", headers=auth_headers(intruder))
    assert resp.status_code == 404  # 404 not 403 — no existence leak


def test_active_complaint_endpoint(client, fake_ml):
    token = register_and_login(client, "activeep@example.com")["access_token"]
    empty = client.get("/api/v1/complaints/active", headers=auth_headers(token))
    assert empty.status_code == 200 and empty.json() == {"has_active": False, "complaint": None}

    _create_complaint(client, token)
    after = client.get("/api/v1/complaints/active", headers=auth_headers(token)).json()
    assert after["has_active"] is True
    assert after["complaint"]["sub_issue"] == "Pipe Leak"


def test_location_update_transitions_to_finding_provider(client, fake_ml):
    token = register_and_login(client, "loc@example.com")["access_token"]
    cid = _create_complaint(client, token).json()["complaint_id"]

    resp = client.patch(
        f"/api/v1/complaints/{cid}/location",
        json={"latitude": 33.7686, "longitude": 72.3609, "area": "Attock City"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "FINDING_PROVIDER"
    assert body["location"] == "Attock City"
    assert body["latitude"] == 33.7686
    assert [h["status"] for h in body["status_history"]] == ["LOCATION_REQUIRED", "FINDING_PROVIDER"]

    # Repeating the same transition must fail (state machine)
    again = client.patch(
        f"/api/v1/complaints/{cid}/location",
        json={"latitude": 31.5, "longitude": 74.3},
        headers=auth_headers(token),
    )
    assert again.status_code == 409


def test_location_validates_coordinates(client, fake_ml):
    token = register_and_login(client, "badcoords@example.com")["access_token"]
    cid = _create_complaint(client, token).json()["complaint_id"]
    resp = client.patch(
        f"/api/v1/complaints/{cid}/location",
        json={"latitude": 999, "longitude": 74.3},
        headers=auth_headers(token),
    )
    assert resp.status_code == 422
