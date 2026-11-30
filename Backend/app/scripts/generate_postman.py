"""Generate a Postman v2.1 collection for the demo end-to-end flow.

The collection is intentionally curated (not a raw OpenAPI dump) so the happy
path runs in order: register -> complaint -> location -> ranked providers ->
booking -> provider lifecycle -> OTP -> two-way ratings -> admin analytics.

Usage (from Backend/):
    python -m app.scripts.generate_postman

Requires demo data (providers + provider logins + admin):
    python -m app.scripts.seed_providers
    python -m app.scripts.seed_provider_accounts
    python -m app.scripts.seed_admin

Output: docs/postman_collection.json
"""
import json
from pathlib import Path

BASE_URL = "{{baseUrl}}"
COLLECTION_PATH = Path(__file__).resolve().parents[2] / "docs" / "postman_collection.json"

URDU_TEXT = "میرے گھر کے پائپ سے پانی لیک ہو رہا ہے اور باتھ روم میں پانی جمع ہو گیا ہے"


def request(
    name: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict | None = None,
    body_raw: str | None = None,
    tests: list[str] | None = None,
    description: str | None = None,
    use_root: bool = False,
) -> dict:
    headers: list[dict] = []
    if token:
        headers.append({"key": "Authorization", "value": f"Bearer {{{{{token}}}}}"})
    if body is not None or body_raw is not None:
        headers.append({"key": "Content-Type", "value": "application/json"})

    req: dict = {
        "method": method,
        "header": headers,
        "url": ("{{rootUrl}}" if use_root else BASE_URL) + path,
    }
    if description:
        req["description"] = description
    if body is not None:
        req["body"] = {
            "mode": "raw",
            "raw": json.dumps(body, ensure_ascii=False, indent=2),
            "options": {"raw": {"language": "json"}},
        }
    elif body_raw is not None:
        req["body"] = {"mode": "raw", "raw": body_raw, "options": {"raw": {"language": "json"}}}

    item: dict = {"name": name, "request": req}
    if tests:
        item["event"] = [{"listen": "test", "script": {"type": "text/javascript", "exec": tests}}]
    return item


def folder(name: str, items: list[dict], description: str | None = None) -> dict:
    data: dict = {"name": name, "item": items}
    if description:
        data["description"] = description
    return data


# --- Authentication ---------------------------------------------------------

auth_folder = folder(
    "1. Authentication",
    [
        request(
            "Register customer (fresh account per run)",
            "POST",
            "/auth/register",
            body={
                "name": "Demo Customer",
                "email": "customer{{$timestamp}}@example.com",
                "phone": "03{{$timestamp}}",
                "password": "Customer123",
                "role": "customer",
            },
            tests=[
                "const data = pm.response.json();",
                "pm.collectionVariables.set('customerToken', data.tokens.access_token);",
                "pm.collectionVariables.set('refreshToken', data.tokens.refresh_token);",
                "pm.collectionVariables.set('customerEmail', data.user.email);",
                "pm.collectionVariables.set('customerUserId', data.user.user_id);",
            ],
            description=(
                "A new customer each run avoids the one-active-complaint lock. "
                "Email + phone are both set so either OTP delivery channel is available."
            ),
        ),
        request(
            "Login admin",
            "POST",
            "/auth/login",
            body={"identifier": "{{adminEmail}}", "password": "{{adminPassword}}"},
            tests=[
                "const data = pm.response.json();",
                "pm.collectionVariables.set('adminToken', data.tokens.access_token);",
            ],
        ),
        request(
            "Login customer (existing account)",
            "POST",
            "/auth/login",
            body={"identifier": "{{customerEmail}}", "password": "Customer123"},
            tests=[
                "const data = pm.response.json();",
                "pm.collectionVariables.set('customerToken', data.tokens.access_token);",
                "pm.collectionVariables.set('refreshToken', data.tokens.refresh_token);",
            ],
            description="Optional — useful when reusing the account created by Register.",
        ),
        request("My profile", "GET", "/auth/me", token="customerToken"),
        request(
            "Update my profile",
            "PATCH",
            "/auth/me",
            token="customerToken",
            body={"city": "Attock", "area": "City Centre"},
        ),
        request(
            "Refresh access token",
            "POST",
            "/auth/refresh",
            body={"refresh_token": "{{refreshToken}}"},
            tests=[
                "const data = pm.response.json();",
                "pm.collectionVariables.set('customerToken', data.access_token);",
                "pm.collectionVariables.set('refreshToken', data.refresh_token);",
            ],
        ),
        request(
            "Forgot password",
            "POST",
            "/auth/forgot-password",
            body={"identifier": "{{customerEmail}}"},
            description="Without SMTP configured the reset link is written to the API log.",
        ),
        request(
            "Logout (revoke refresh token)",
            "POST",
            "/auth/logout",
            body={"refresh_token": "{{refreshToken}}"},
            description=(
                "Stores only a hash of the refresh token and marks it revoked. "
                "Reusing this token at /auth/refresh then returns 401."
            ),
        ),
    ],
)

# --- Complaints -------------------------------------------------------------

complaints_folder = folder(
    "2. Complaints + AI",
    [
        request(
            "Analyze Urdu complaint (no persistence)",
            "POST",
            "/complaints/analyze",
            token="customerToken",
            body={"complaint_text_urdu": URDU_TEXT},
        ),
        request(
            "Create complaint",
            "POST",
            "/complaints",
            token="customerToken",
            body={
                "complaint_text_urdu": URDU_TEXT,
                "category": "Plumbing Issue",
                "sub_issue": "Pipe Leak",
                "priority": "Medium",
            },
            tests=[
                "const data = pm.response.json();",
                "pm.collectionVariables.set('complaintId', data.complaint_id);",
                "pm.collectionVariables.set('referenceNo', data.reference_no || '');",
            ],
        ),
        request(
            "Set complaint location",
            "PATCH",
            "/complaints/{{complaintId}}/location",
            token="customerToken",
            body={"latitude": 33.7686, "longitude": 72.3609, "area": "Attock City"},
            description="Moves the complaint into FINDING_PROVIDER so ranked providers can be fetched.",
        ),
        request("My complaints", "GET", "/complaints/mine", token="customerToken"),
        request("Active complaint", "GET", "/complaints/active", token="customerToken"),
        request("Complaint detail", "GET", "/complaints/{{complaintId}}", token="customerToken"),
        request(
            "Fixed Attock zones",
            "GET",
            "/meta/zones",
            description="Area values accepted by the complaint location endpoint.",
        ),
    ],
)

# --- Providers --------------------------------------------------------------

providers_folder = folder(
    "3. Providers",
    [
        request(
            "Ranked providers for complaint",
            "GET",
            "/providers/ranked?complaint_id={{complaintId}}",
            token="customerToken",
            tests=[
                "const data = pm.response.json();",
                "pm.test('At least one provider ranked', () => pm.expect(data.providers.length).to.be.above(0));",
                "const pick = data.providers.find(p => p.availability_status === 'available') || data.providers[0];",
                "if (pick) {",
                "  pm.collectionVariables.set('providerId', pick.provider_id);",
                "  pm.collectionVariables.set('providerName', pick.name);",
                "}",
            ],
        ),
        request(
            "Provider detail",
            "GET",
            "/providers/{{providerId}}",
            token="customerToken",
        ),
        request(
            "Find selected provider's login (admin)",
            "GET",
            "/admin/users?role=provider&limit=200",
            token="adminToken",
            tests=[
                "const users = pm.response.json().items;",
                "const name = pm.collectionVariables.get('providerName');",
                "const match = users.find(u => u.name === name);",
                "pm.test('Provider account found for ' + name, () => pm.expect(match).to.be.ok);",
                "if (match) { pm.collectionVariables.set('providerEmail', match.email); }",
            ],
            description="Resolves the seeded provider account so the booking can be accepted automatically.",
        ),
        request(
            "Login selected provider",
            "POST",
            "/auth/login",
            body={"identifier": "{{providerEmail}}", "password": "Provider123"},
            tests=[
                "const data = pm.response.json();",
                "pm.collectionVariables.set('providerToken', data.tokens.access_token);",
            ],
        ),
        request("My provider profile", "GET", "/providers/me", token="providerToken"),
        request(
            "Set availability (available)",
            "PATCH",
            "/providers/me/availability",
            token="providerToken",
            body={"availability_status": "available"},
        ),
    ],
)

# --- Bookings ---------------------------------------------------------------

bookings_folder = folder(
    "4. Bookings",
    [
        request(
            "Create booking",
            "POST",
            "/bookings",
            token="customerToken",
            body_raw='{\n  "complaint_id": {{complaintId}},\n  "provider_id": {{providerId}}\n}',
            tests=[
                "const data = pm.response.json();",
                "pm.collectionVariables.set('bookingId', data.booking_id);",
            ],
            description="Run after Ranked providers so the complaint is in PROVIDER_SELECTION.",
        ),
        request("Active booking", "GET", "/bookings/active", token="customerToken"),
        request("Booking history", "GET", "/bookings/history", token="customerToken"),
        request("Booking detail", "GET", "/bookings/{{bookingId}}", token="customerToken"),
        request("Provider accepts booking", "POST", "/bookings/{{bookingId}}/accept", token="providerToken"),
        request("Provider on the way", "POST", "/bookings/{{bookingId}}/on-the-way", token="providerToken"),
        request("Provider starts work", "POST", "/bookings/{{bookingId}}/start-work", token="providerToken"),
        request("Provider marks work done", "POST", "/bookings/{{bookingId}}/work-done", token="providerToken"),
    ],
)

# --- OTP --------------------------------------------------------------------

otp_folder = folder(
    "5. OTP completion",
    [
        request(
            "Get completion OTP (customer)",
            "GET",
            "/otp/{{bookingId}}",
            token="customerToken",
            tests=[
                "const data = pm.response.json();",
                "pm.collectionVariables.set('otpCode', data.code);",
            ],
            description="Provider must have marked work done first.",
        ),
        request(
            "OTP delivery options (email/SMS)",
            "GET",
            "/otp/{{bookingId}}/options",
            token="customerToken",
            tests=[
                "const data = pm.response.json();",
                "pm.test('Email and SMS offered', () => pm.expect(data.options.length).to.equal(2));",
            ],
            description="Step 1: customer sees both channels with masked destinations.",
        ),
        request(
            "Send OTP by email",
            "POST",
            "/otp/{{bookingId}}/send",
            token="customerToken",
            body={"channel": "email"},
            tests=[
                "pm.test('Email dispatch accepted', () => pm.expect(pm.response.code).to.equal(200));",
            ],
            description="Step 2: dispatch via the chosen channel (logs when SMTP is unset).",
        ),
        request(
            "Send OTP by SMS",
            "POST",
            "/otp/{{bookingId}}/send",
            token="customerToken",
            body={"channel": "sms"},
            tests=[
                "pm.test('SMS dispatch accepted', () => pm.expect(pm.response.code).to.equal(200));",
            ],
            description=(
                "Alternative channel — the code does not change. With SMS_PROVIDER=log "
                "the message is written to the API log."
            ),
        ),
        request(
            "Verify OTP (provider)",
            "POST",
            "/otp/{{bookingId}}/verify",
            token="providerToken",
            body_raw='{\n  "code": "{{otpCode}}"\n}',
            description="Moves booking to COMPLETION_VERIFIED and opens the rating stage.",
        ),
    ],
)

# --- Ratings ----------------------------------------------------------------

ratings_folder = folder(
    "6. Two-way ratings",
    [
        request(
            "Customer rates provider",
            "POST",
            "/ratings",
            token="customerToken",
            body_raw='{\n  "booking_id": {{bookingId}},\n  "rating": 5,\n  "comment": "بہت اچھا کام کیا"\n}',
        ),
        request(
            "Provider rates customer",
            "POST",
            "/ratings",
            token="providerToken",
            body_raw='{\n  "booking_id": {{bookingId}},\n  "rating": 4,\n  "comment": "تعاون کرنے والا گاہک"\n}',
            description="Both ratings complete the job (provider-only accounts finish with the customer rating).",
        ),
        request(
            "Provider rating summary",
            "GET",
            "/ratings/provider/{{providerId}}",
            token="customerToken",
        ),
    ],
)

# --- Notifications ----------------------------------------------------------

notifications_folder = folder(
    "7. Notifications",
    [
        request(
            "List notifications",
            "GET",
            "/notifications",
            token="customerToken",
            tests=[
                "const data = pm.response.json();",
                "if (data.length) { pm.collectionVariables.set('notificationId', data[0].notification_id); }",
            ],
        ),
        request(
            "Mark one read",
            "POST",
            "/notifications/{{notificationId}}/read",
            token="customerToken",
            tests=[
                "pm.test('Marked read (404 tolerated when there are no notifications)',",
                "  () => pm.expect([200, 404]).to.include(pm.response.code));",
            ],
        ),
        request("Mark all read", "POST", "/notifications/read-all", token="customerToken"),
    ],
)

# --- Admin ------------------------------------------------------------------

admin_folder = folder(
    "8. Admin",
    [
        request("Dashboard summary", "GET", "/admin/dashboard", token="adminToken"),
        request("Complaints list", "GET", "/admin/complaints?limit=20", token="adminToken"),
        request(
            "Overdue High-priority complaints",
            "GET",
            "/admin/complaints?priority=High&overdue=true&limit=20",
            token="adminToken",
            description="SLA thresholds: High 2h, Medium 24h, Low 72h. Each item includes an `overdue` flag.",
        ),
        request("Providers list", "GET", "/admin/providers?limit=20", token="adminToken"),
        request(
            "Update provider",
            "PATCH",
            "/admin/providers/{{providerId}}",
            token="adminToken",
            body={"verification_status": "verified"},
        ),
        request("Users list", "GET", "/admin/users?limit=20", token="adminToken"),
        request(
            "Update user status",
            "PATCH",
            "/admin/users/{{customerUserId}}/status",
            token="adminToken",
            body={"status": "active"},
        ),
        request(
            "ML model metrics",
            "GET",
            "/admin/analytics/ml",
            token="adminToken",
            description="Reads the saved evaluation artifacts — never hardcoded.",
        ),
        request("Service analytics", "GET", "/admin/analytics/service", token="adminToken"),
        request(
            "Raw prediction test (internal)",
            "POST",
            "/internal/predict-test",
            token="adminToken",
            body={"complaint_text_urdu": URDU_TEXT},
            description=(
                "Admin-only diagnostics: returns the raw model confidence, which the public "
                "/complaints/analyze endpoint deliberately hides."
            ),
        ),
        request(
            "Complaints CSV report",
            "GET",
            "/admin/reports",
            token="adminToken",
            description="Returns text/csv with an attachment filename.",
        ),
    ],
)

# --- Alternative / manual flows ---------------------------------------------

alternative_folder = folder(
    "9. Alternative flows (manual)",
    [
        request(
            "Reset password (paste token from logs)",
            "POST",
            "/auth/reset-password",
            body={"token": "{{resetToken}}", "new_password": "Customer1234"},
            tests=[
                "pm.test('Reset accepted or token rejected as expected',",
                "  () => pm.expect([200, 400, 422]).to.include(pm.response.code));",
            ],
            description="Copy the token from the API log after Forgot password.",
        ),
        request(
            "Regenerate OTP",
            "POST",
            "/otp/{{bookingId}}/regenerate",
            token="customerToken",
            tests=[
                "pm.test('Regenerated or blocked while still valid (409)',",
                "  () => pm.expect([200, 409]).to.include(pm.response.code));",
            ],
            description="Only allowed after the current code expires or is locked.",
        ),
        request(
            "Customer cancels booking",
            "POST",
            "/bookings/{{bookingId}}/cancel",
            token="customerToken",
            tests=[
                "pm.test('Cancelled or too late in the lifecycle (409)',",
                "  () => pm.expect([200, 409]).to.include(pm.response.code));",
            ],
            description="Re-queues the complaint. Run before work starts.",
        ),
        request(
            "Provider rejects booking",
            "POST",
            "/bookings/{{bookingId}}/reject",
            token="providerToken",
            tests=[
                "pm.test('Rejected or too late in the lifecycle (409)',",
                "  () => pm.expect([200, 409]).to.include(pm.response.code));",
            ],
            description="Frees the provider and re-queues the complaint.",
        ),
    ],
)

# --- System -----------------------------------------------------------------

system_folder = folder(
    "10. System",
    [
        request("Health check", "GET", "/health", use_root=True),
        request("OpenAPI schema", "GET", "/openapi.json", use_root=True),
        request("Swagger UI", "GET", "/docs", use_root=True),
    ],
)


collection = {
    "info": {
        "name": "FYP Smart Complaint System API",
        "description": (
            "End-to-end demo flow for the AI-Powered Smart Complaint Classification & Automation "
            "System. Run the folders in order with the Collection Runner. The OTP folder shows "
            "both delivery channels, then dispatches via email and SMS (log fallback in dev).\n\n"
            "Prereqs: API running on http://127.0.0.1:8000, demo data seeded "
            "(seed_providers, seed_provider_accounts, seed_admin).\n\n"
            "Provider accounts password: Provider123. Admin credentials: "
            "{{adminEmail}} / {{adminPassword}}."
        ),
        "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
    },
    "variable": [
        {"key": "rootUrl", "value": "http://127.0.0.1:8000"},
        {"key": "baseUrl", "value": "http://127.0.0.1:8000/api/v1"},
        {"key": "customerToken", "value": ""},
        {"key": "providerToken", "value": ""},
        {"key": "adminToken", "value": ""},
        {"key": "refreshToken", "value": ""},
        {"key": "customerEmail", "value": "customer@example.com"},
        {"key": "customerUserId", "value": ""},
        {"key": "providerEmail", "value": ""},
        {"key": "adminEmail", "value": "admin@fyp.com"},
        {"key": "adminPassword", "value": "Admin1234"},
        {"key": "resetToken", "value": ""},
        {"key": "complaintId", "value": ""},
        {"key": "referenceNo", "value": ""},
        {"key": "providerId", "value": ""},
        {"key": "providerName", "value": ""},
        {"key": "bookingId", "value": ""},
        {"key": "otpCode", "value": ""},
        {"key": "notificationId", "value": ""},
    ],
    "item": [
        auth_folder,
        complaints_folder,
        providers_folder,
        bookings_folder,
        otp_folder,
        ratings_folder,
        notifications_folder,
        admin_folder,
        alternative_folder,
        system_folder,
    ],
}


def main() -> None:
    COLLECTION_PATH.parent.mkdir(parents=True, exist_ok=True)
    COLLECTION_PATH.write_text(
        json.dumps(collection, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    total = sum(len(f["item"]) for f in collection["item"])
    print(f"Wrote {COLLECTION_PATH} ({len(collection['item'])} folders, {total} requests)")


if __name__ == "__main__":
    main()
