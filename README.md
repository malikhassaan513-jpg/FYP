# Daily Progress Log — Backend Development

**Date:** 19 October 2026
**Worked on:** Backend — Module 1 (Authentication) + Module 2 (Complaints + AI Classification)
**Location:** `FYP/Backend/`
**Status:** ✅ Complete — 31/31 automated tests passing, verified end-to-end with the real trained ML model

---

## Summary

Built the first two backend modules of the system from scratch, following the **Master Reference specification** (the relational/booking-style design), in a new `FYP/Backend/` folder. The backend integrates the ML model that was already trained in `FYP/Model Training/`.

---

## Step-by-Step Work Done

### Step 1 — Reconnaissance (before writing code)

- Read the existing project folder to see what already existed (`Backend/` was empty).
- Inspected the trained model in `Model Training/`:
  - `model_bundle.pkl` contains: `vectorizer`, `sub_issue_classes` (22), `clf_sub`, `clf_pri`, `category_map`.
  - Read `training_report.md`: Logistic Regression sub-issue model (71.8% acc / 0.712 macro-F1) + two-stage priority model (89.3% acc / 0.888 macro-F1).
  - Read `preprocess.py` and `build_service.py` to reuse the **exact** inference pipeline (no re-implementation, no train/serve skew).
- Read the attached `Backend_Development_Plan.docx` and compared it against `Backend_Plan.md` / the Master Reference.
- Generated a secure JWT secret with Python `secrets.token_hex(32)`.

### Step 2 — Project foundation

Created the package layout (layered, scalable):

```
Backend/
├── app/
│   ├── main.py                 # FastAPI app, CORS, startup (create tables + load ML)
│   ├── core/                   # config, database, security, deps, state machine, constants
│   ├── models/                 # SQLAlchemy ORM models
│   ├── schemas/                # Pydantic request/response models
│   ├── services/               # business logic (ml, auth, complaint, email)
│   └── api/v1/                 # auth.py, complaints.py, router.py
├── tests/                      # pytest suite
├── requirements.txt / requirements-dev.txt
├── .env / .env.example
├── pytest.ini
└── README.md
```

**Architecture principle:** `routers → services → models`. Routers stay thin; all business rules live in services.

- Created `requirements.txt` — pinned `scikit-learn==1.8.0` to **match the training environment** (avoids unpickle warnings / wrong results).
- Created `.env` + `.env.example` with the generated secret key.
- Created `.gitignore` (excludes `.env`, `.venv`, `*.db`).

### Step 3 — Core layer

| File | What it does |
|---|---|
| `core/config.py` | Settings from `.env` via pydantic-settings; paths to the ML bundle. |
| `core/database.py` | SQLAlchemy engine/session, `Base`, `get_db` dependency; SQLite foreign-key pragma. |
| `core/security.py` | bcrypt password hashing; JWT access + refresh tokens; one-time token helpers. |
| `core/deps.py` | `get_current_user`, `require_roles`, `require_customer`, `require_admin`. |
| `core/state_machine.py` | Complaint status transitions (spec §14) — single source of truth. |
| `core/constants.py` | `CATEGORY_TO_DEPARTMENT` mapping (derived — no ML). |

### Step 4 — Database models (SQLAlchemy ORM)

Built the entities needed for these two modules plus forward-compatibility:

1. `users` — roles (customer/provider/admin), status, hashed password; **email or phone** both unique.
2. `customers` — profile + lat/lng for later distance matching.
3. `complaints` — Urdu text, category/sub-issue/priority, location, status, **reference_no**, timestamps.
4. `ai_analysis` — audit of each AI run (incl. real confidence, stored but never exposed).
5. `complaint_status_history` — audit trail of every status change.
6. `password_reset_tokens` — SHA-256-hashed, single-use, expiring reset tokens.

Used a portable string-backed enum helper so the schema works identically on SQLite (dev) and PostgreSQL (production).

### Step 5 — Pydantic schemas

- `schemas/auth.py` — register (email **or** phone), login, refresh, logout, profile, forgot/reset password, token pair, user/profile responses.
- `schemas/complaint.py` — analyze, create, location, complaint/detail responses (with computed `department` and `status_history`), active-complaint response.
- **Urdu-only validation** on complaint text (rejects Latin/Roman Urdu, enforces length).

### Step 6 — Service layer

| Service | Responsibility |
|---|---|
| `ml_service.py` | Loads `model_bundle.pkl` + reuses `preprocess.py`; one `classify()` entry point; loaded once at startup and cached. |
| `auth_service.py` | Register, login (timing-safe), refresh, profile get/update, password reset (issue + consume). |
| `complaint_service.py` | AI analyze, create complaint (with reference number + status history), list/get, **one-active-complaint guard**, set location. |
| `email_service.py` | Password-reset email; falls back to logging the link when SMTP is unset (dev-friendly). |

### Step 7 — API router modules

**Module 1 — Authentication** (`/api/v1/auth/*`)
- `POST /register`, `POST /login`, `POST /refresh`, `POST /logout`
- `POST /forgot-password`, `POST /reset-password`
- `GET /me`, `PATCH /me`

**Module 2 — Complaints** (`/api/v1/complaints/*`, customer-only)
- `POST /analyze`, `POST /complaints`, `GET /complaints` + `GET /complaints/mine`
- `GET /complaints/active`, `GET /complaints/{id}`, `PATCH /complaints/{id}/location`

### Step 8 — App entrypoint

- `main.py` — FastAPI app, CORS from env, `/health` endpoint, and a **lifespan hook** that creates tables and loads the ML model at startup.

### Step 9 — Tests

- `tests/conftest.py` — isolated temp SQLite DB + a **deterministic fake classifier** so API tests never depend on model accuracy.
- `tests/test_auth.py` — registration, phone/email login, duplicates, weak passwords, admin-block, JWT, refresh, logout, profile, password-reset (incl. single-use), provider-access-blocked.
- `tests/test_complaints.py` — analyze, Urdu-only rejection, create, one-active-complaint rule, cross-customer isolation (404 not 403), `/active`, `/mine`, location + status history, coordinate validation.

### Step 10 — Environment setup & verification

- Created virtual environment and installed dependencies (`scikit-learn==1.8.0` matched the model).
- Ran the test suite → **31 passed**.
- Verified the **real** model loads and classifies correctly (no version warning).
- Ran a live end-to-end smoke test with the real model:
  - register → profile update → complaint created (`C-2026-00002`) → location → status history → `mine` → forgot-password.
- Cleaned up temporary smoke-test files.

---

## Business Rules Enforced (from the Master Reference)

| Rule | Spec | Status |
|---|---|---|
| Urdu script only (no English/Roman Urdu) | §4, §20 | ✅ |
| One active complaint per customer (per-customer, not global) | §11, §12 | ✅ |
| Exact Urdu lock message | §11 | ✅ |
| No user-facing confidence percentage | §20 | ✅ |
| Department derived from category (no ML) | §5 | ✅ |
| Central status state machine | §14 | ✅ |
| OTP stored hashed (for later module) | §15 | ✅ (design in place) |

---

## Verification Results

```
31 passed, 1 warning in 20.23s
```

Live end-to-end (real model):
```
register(phone+email): 201
profile update: 200
me: Attock
complaint: C-2026-00002 LOCATION_REQUIRED | history: ['LOCATION_REQUIRED']
after location: FINDING_PROVIDER | history: ['LOCATION_REQUIRED', 'FINDING_PROVIDER']
mine: ['C-2026-00002']
forgot-password: 200 If the account exists, a password reset link has been sent.
```

---

## Notes & Findings

1. **Plan conflict noted.** The attached `Backend_Development_Plan.docx` proposes MongoDB + Celery/Redis + auto-dispatch + duplicate/fake detection, while the Master Reference specifies a relational, customer-books design with no global queue. **Followed the Master Reference.** The `.docx` items are compatible to add later except the architecture-changing ones.
2. **Two bugs found and fixed while reviewing:** `/analyze` would have returned 500 because `model_version` wasn't provided to the response schema; and the real confidence value would have made the response schema fail validation (fixed with `extra="ignore"` so it's dropped, not exposed).
3. **Priority prediction observation:** the pipe-leak example was classified **Low** priority while the spec's example says Medium — this matches the duration/context limitation already documented in `training_report.md`, not a backend bug. Worth noting for the viva.

---

## What's Next (not done today)

- **Module 3:** Provider matching & ranking (`/providers/ranked`, Haversine distance).
- ~~Remaining `.docx` Week 1–3 items: seed script from `plumbers.csv`, fixed Attock zone list, admin seeding, `/internal/predict-test`.~~ All completed in later updates.
- Later modules: bookings, OTP, two-way ratings, notifications, admin panel.
- Same-day architecture decision still open: stay relational (current) or migrate toward the `.docx` stack.

---

# Update — 13 November 2026

**Worked on:** Modules 3–9 — Provider matching, Booking lifecycle, OTP, Two-way ratings,
Notifications, Admin
**Location:** `FYP/Backend/`
**Status:** ✅ Complete — **56/56 tests passing**, full real-model flow verified end-to-end

---

## What was added

### Module 3 — Providers + Matching
- Models: `providers`, `service_requests`, `provider_assignments`.
- `matching_service.py`: Haversine distance + weighted score (distance 25%, rating 25%,
  experience 15%, completed jobs 15%, hourly rate 10%, skills 10%). Availability + verification +
  service type are hard gates. **Ranking is business logic, not ML.**
- Seed data from `Backend/data/plumbers.csv` (copied from the provided CSV): 20 plumbers.
- Endpoints: `GET /providers/ranked`, `GET /providers/{id}`, `GET /providers/me`,
  `PATCH /providers/me/availability`.
- Ranked screen can be refreshed while the complaint is in `PROVIDER_SELECTION`.

### Module 4–5 — Bookings + Full Lifecycle
- Model: `bookings`.
- Endpoints: create / accept / reject / on-the-way / start-work / work-done / cancel,
  plus `GET /bookings/active`, `GET /bookings/history`, `GET /bookings/{id}`.
- Provider actions are authorised: a provider can only act on their own booking.
- Reject or customer-cancel re-queues the complaint (`FINDING_PROVIDER`, or
  `WAITING_FOR_PROVIDER` when no other provider is available) and frees the provider.
- Fixed a latent bug: booking before ranking used to attempt an illegal transition
  (`FINDING_PROVIDER → BOOKING_PENDING`) and 500; it now returns a clear 409.

### Module 6 — OTP
- Model: `otp_verifications` (one row per booking, `otp_hash`, `nonce`, `expires_at`,
  `attempt_count`, `verified`).
- Generated **once at booking acceptance**, 6 digits, 15-minute window (extended if the job
  finishes late), max 5 attempts. Correct OTP → `COMPLETION_VERIFIED`.
- Stored **hashed only** — the code is HMAC-derived from booking id + nonce + app secret so the
  customer can re-display it without plaintext at rest.
- Endpoints: `GET /otp/{booking_id}` (customer), `POST /otp/{booking_id}/verify` (provider),
  `POST /otp/{booking_id}/regenerate` (customer, only when expired/locked).
- On success: provider returns to `available`, `completed_jobs += 1`, parties notified.

### Module 7 — Two-way Ratings
- Model: `ratings` with `UNIQUE(booking_id, from_role)` and `CHECK rating BETWEEN 1 AND 5`.
- Only allowed after OTP verification. Customer rates provider, provider rates customer.
- First rating opens `RATING_PENDING`; both ratings close the complaint (`COMPLETED`) and release
  the one-active-complaint lock.
- Provider `rating_average` recalculated from real customer ratings.
- Endpoints: `POST /ratings`, `GET /ratings/provider/{id}`.

### Module 8 — Notifications
- Model: `notifications` (unread first, per user).
- Booking/OTP/rating events create rows automatically.
- Endpoints: `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/read-all`.

### Module 9 — Admin
- Dashboard counts (customers, providers, open complaints, active bookings, waiting requests,
  status breakdowns).
- Complaint / provider / user listing with filters + pagination.
- Provider verification and rejection (rejected providers leave matching immediately).
- User activation / deactivation / suspension, with self-deactivation and last-admin protection.
- **Real saved ML metrics** — `/admin/analytics/ml` reads `sub_issue_model_comparison.csv` and
  `training_report.md`; nothing is hardcoded.
- Service analytics (14-day complaint volume, priority mix, average completion time, ratings).
- CSV complaint report export.
- Admin account is provisioned by `app/scripts/seed_admin.py` (admin cannot self-register).

### Admin + schema artefacts
- `app/scripts/seed_admin.py` — initial admin (`admin@fyp.com` / `Admin1234`, dev only).
- `app/scripts/dump_schema.py` — writes `Backend/database/schema.sql` from the live dev schema
  (the SQLAlchemy models remain the source of truth).

### Provider demo accounts
- New script `app/scripts/seed_provider_accounts.py` links a login to every seeded provider.
- Demo logins: `plb-1001@fyp.com` … `plb-1020@fyp.com`, password `Provider123`
  (**development only**).

### Database
- New tables auto-created from models: `providers`, `service_requests`, `provider_assignments`,
  `bookings`, `otp_verifications`, `ratings`, `notifications`.
- Dev DB remains SQLite at `Backend/fyp.db`; PostgreSQL is a `DATABASE_URL` change only.

---

## Verification

```
56 passed, 1 warning in 62.96s
```

Live end-to-end with the **real** trained model and seeded providers:

```
AI: Plumbing Issue | Pipe Leak | Low | Plumbing Department
Complaint: C-2026-00003 LOCATION_REQUIRED
Ranked: 12 | best: Bilal Sheikh 86.12
Booking: 2 BOOKING_PENDING
  accept: BOOKING_ACCEPTED
  on-the-way: PROVIDER_ON_THE_WAY
  start-work: WORK_IN_PROGRESS
  work-done: WAITING_FOR_OTP
OTP shown to customer: 746485
Verified: COMPLETION_VERIFIED
Final complaint status: COMPLETED
Booking history: 1 | Notifications: 6
```

The dev DB was reset afterwards and reseeded with 20 providers + 20 provider logins.

---

## Updated progress against `Backend_Plan.md`

| Area | Status |
|---|---|
| Auth + roles + password reset | ✅ |
| Complaints + AI + one-active rule | ✅ |
| Provider matching + distance | ✅ |
| Booking lifecycle + state machine | ✅ |
| OTP (hashed, attempts, expiry, regenerate) | ✅ |
| Two-way ratings + provider average | ✅ |
| Notifications (DB + polling) | ✅ |
| Admin dashboard + management | ✅ |
| Admin ML/service analytics + CSV report | ✅ |
| `schema.sql` generated for the report | ✅ |
| Alembic + Docker + PostgreSQL deployment | ⏳ before deployment |

**Overall backend: ~90% of the planned v1 API.**

---

## What's next now

1. ~~**Deployment** — Docker Compose, PostgreSQL switch, Alembic migrations, Postman collection.~~
   Completed in the update below.
2. ~~**Optional** — SMS/email delivery for OTP instead of the in-app display, rating-window
   auto-close job, fixed Attock zone validation list, `/internal/predict-test`.~~
   Completed in the update below.

---

# Update — 13 November 2026 (deployment foundation)

**Worked on:** Alembic migrations, Docker Compose + PostgreSQL, OpenAPI/Postman artefacts,
final admin analytics fields
**Status:** ✅ Complete — **56/56 tests still passing**, v1 API is deployment-ready

## What was added

### Alembic migrations
- `Backend/alembic/` (`env.py`, `script.py.mako`, initial revision) + `alembic.ini`.
- `env.py` imports the application `Base.metadata` and reads `DATABASE_URL` from settings,
  so one migration set targets both SQLite (dev) and PostgreSQL (Docker/prod).
- Enums render as portable `VARCHAR` (`native_enum=False`) — no native PostgreSQL enum types.
- `python -m alembic upgrade head | current | check | revision --autogenerate`.
- Startup table creation is now controlled by `AUTO_CREATE_TABLES` (default `true` for
  dev/tests; Docker sets `false` and uses migrations).

### Docker + PostgreSQL
- `FYP/Dockerfile` — Python 3.13 slim, installs from `Backend/requirements.txt`, copies
  `Backend/` **and** `Model Training/`, runs as a non-root user, has a `/health` healthcheck.
- `FYP/docker-compose.yml` — PostgreSQL 16 + API, DB healthcheck, persistent `pgdata` volume,
  environment-driven secrets, `alembic upgrade head` before serving, optional demo seeding.
- `Backend/docker-entrypoint.sh` — migrate → seed (if `SEED_DEMO_DATA=true`) → uvicorn.
- `.env.docker.example` + `.dockerignore`; `psycopg2-binary` added to `requirements.txt`.

### API artefacts
- `app/scripts/export_openapi.py` → `Backend/docs/openapi.json` (46 paths).
- `app/scripts/generate_postman.py` → `Backend/docs/postman_collection.json`
  (10 folders / 52 requests) covering the full happy path plus admin/alternative flows.
- The Postman collection resolves the booked provider's login automatically via the admin
  users API, so the provider lifecycle can run without manual variable edits.

### Admin analytics completion
- Dashboard now also returns `providers_by_service_type`.
- Service analytics now also returns `complaints_by_category` and `ratings_distribution`
  (1–5 stars).
- Tests updated to assert the new fields (still 56 tests, no new modules needed).

## Verification

```
compileall: OK
pytest:     56 passed, 1 warning (47.65s)
alembic upgrade head (fresh SQLite): 13 tables + alembic_version
alembic check: "No new upgrade operations detected."
openapi.json: 46 paths
postman_collection.json: 10 folders, 52 requests, valid JSON
```

Docker Desktop is not installed on this machine, so the image/Compose stack was not built here.
The files are ready for `docker compose up --build` on a Docker host.

## Updated progress

| Area | Status |
|---|---|
| Modules 1–9 (auth → admin) | ✅ |
| Admin analytics (ML + service + reports + breakdowns) | ✅ |
| Alembic migrations | ✅ |
| Docker Compose + PostgreSQL | ✅ (not executed locally — Docker absent) |
| OpenAPI + Postman collection | ✅ |
| SMS/email OTP delivery, rating auto-close, zone list | ✅ (see update below) |

**Overall backend: 100% of the planned v1 API.**

---

# Update — 13 November 2026 (optional extras)

**Worked on:** OTP delivery over email/SMS with customer-selected channel, automatic
stale-rating closure, fixed Attock zone validation, admin raw-prediction diagnostic
**Status:** ✅ Complete — **70/70 tests passing**, version `1.0.0`

## What was added

### OTP delivery — choose, then send
- Two-step customer flow:
  `GET /otp/{booking_id}/options` returns **both** channels with masked destinations and
  `available` flags; `POST /otp/{booking_id}/send` with `{"channel":"email"|"sms"}` dispatches
  the current code via the selected channel.
- Email uses SMTP (`SMTP_*`). SMS supports Twilio (`TWILIO_*`) or a generic JSON gateway
  (`SMS_GATEWAY_URL`), with `SMS_PROVIDER=log` as the development fallback.
- Only the hash remains in the database; new audit fields are `delivery_channel`, `sent_at`,
  `send_count`. Max 5 sends per code (429), regenerating resets the counter.
- The existing in-app OTP display remains as a demo fallback.

### Automatic stale-rating closure
- `maintenance_service.close_stale_ratings` closes bookings left in `COMPLETION_VERIFIED` /
  `RATING_PENDING` after `RATING_WINDOW_HOURS` (default 72), even when nobody rated, so the
  one-active-complaint lock is always released.
- Runs in-process when `RATING_SWEEP_MINUTES > 0` (Docker example: 15), or via
  `python -m app.scripts.close_stale_ratings` from cron/Task Scheduler. Idempotent.

### Fixed Attock zone validation
- 20 canonical zones in `app/core/constants.py`; location updates normalize case/aliases
  (`Attock` → `Attock City`) and reject unknown areas with 422.
- Public `GET /api/v1/meta/zones` exposes the list for the frontend picker.

### `/internal/predict-test`
- Admin-only diagnostic that returns category, sub-issue, priority, department **and raw
  confidence**. Public `/analyze` continues to hide confidence per spec §20.

### Migration + artefacts
- Alembic revision `5dbac35ad4cd` adds the OTP delivery audit columns; `alembic check` clean.
- OpenAPI now 50 paths; Postman 10 folders / 57 requests (includes options → email/SMS send,
  zone list, internal prediction).
- `.env.example` / `.env.docker.example` document SMTP, SMS/Twilio, OTP and rating-window settings.

## Verification

```
pytest:     70 passed, 1 warning
alembic:    5dbac35ad4cd (head), check clean
openapi:    50 paths
postman:    10 folders, 57 requests
```

## Updated progress

| Area | Status |
|---|---|
| OTP email/SMS delivery with customer choice | ✅ |
| Automatic rating-window closure | ✅ |
| Fixed Attock zone list + validation | ✅ |
| Admin raw prediction diagnostic | ✅ |
| All previous modules, deployment, artefacts | ✅ |

**Overall backend: 100% of the planned v1 API plus all optional extras.**
Live email/SMS still needs real SMTP/Twilio/gateway credentials; development logs the message.
