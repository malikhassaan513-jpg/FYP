# Backend — Smart Complaint Classification & Automation System

FastAPI backend for the FYP, implementing the customer → AI → provider → booking → OTP → rating flow.

**Modules completed:** 1 (Auth), 2 (Complaints + AI), 3 (Providers + Matching), 4 (Bookings),
5 (Booking lifecycle), 6 (OTP + email/SMS delivery), 7 (Two-way ratings), 8 (Notifications),
9 (Admin), plus fixed Attock zone validation, internal ML diagnostics and the focused
priority/matching/security upgrade.
**Tests:** 79 passing. **Deployment:** Alembic migrations, Docker Compose + PostgreSQL,
Postman collection and OpenAPI export included.

## Architecture

```
app/
├── main.py                 # FastAPI app, CORS, startup (migrations/create tables + load ML)
├── core/
│   ├── config.py           # Settings from .env (pydantic-settings)
│   ├── database.py         # SQLAlchemy engine/session, Base, get_db
│   ├── security.py         # bcrypt hashing, JWT (access/refresh), token hashing
│   ├── deps.py             # get_current_user, require_roles / customer / provider / admin
│   ├── rate_limit.py       # in-memory IP limits for login / password reset / OTP verify
│   ├── state_machine.py    # Complaint status transitions (spec §14) — single source of truth
│   └── constants.py        # department mapping + fixed Attock zones
├── models/                 # users, customers, complaints, ai_analysis, providers,
│                           # service_requests, provider_assignments, bookings,
│                           # otp_verifications, ratings, notifications, refresh_tokens,
│                           # complaint_reference_counters
├── schemas/                # Pydantic request/response models
├── services/
│   ├── ml_service.py       # model_bundle.pkl + final_model.joblib priority stage
│   ├── auth_service.py     # hashed refresh-token store + revocation
│   ├── complaint_service.py
│   ├── matching_service.py # zone/radius filter + weighted provider ranking
│   ├── booking_service.py  # atomic provider claim, priority preemption, lifecycle
│   ├── otp_service.py      # Generate / display / verify / regenerate / lock / dispatch
│   ├── email_service.py    # SMTP for reset links + OTP (logs in dev)
│   ├── sms_service.py      # Twilio / generic gateway / log fallback
│   ├── rating_service.py   # Two-way ratings + provider average
│   ├── maintenance_service.py  # automatic stale-rating closure
│   ├── notification_service.py
│   ├── provider_service.py
│   ├── admin_service.py    # dashboard, management, service analytics
│   └── metrics_service.py  # reads saved ML evaluation artefacts
├── scripts/
│   ├── seed_providers.py          # Backend/data/plumbers.csv → providers
│   ├── seed_provider_accounts.py  # creates a login per seeded provider
│   ├── seed_admin.py              # initial admin account
│   ├── close_stale_ratings.py     # cron/Task Scheduler maintenance entrypoint
│   ├── dump_schema.py             # database/schema.sql for the report
│   ├── export_openapi.py          # docs/openapi.json
│   └── generate_postman.py        # docs/postman_collection.json
├── api/v1/                 # auth, meta, complaints, providers, bookings, otp, ratings,
│                           # notifications, admin, internal, router
alembic/                    # env.py + versions/ (initial, OTP, integrity, refresh-token)
alembic.ini                 # URL is injected from app.core.config
docker-entrypoint.sh        # migrate → optional demo seed → uvicorn
docs/                       # openapi.json + postman_collection.json
../Model Training/
├── model_bundle.pkl        # sub-issue classifier, category/department map, confidence
├── final_model.joblib      # char TF-IDF + LinearSVC priority pipeline
├── reexport_final_model.py # one-time scikit-learn 1.6.1 export
tests/                      # pytest suite (79 tests)
```

**Layering:** `routers → services → models`. Routers stay thin; business rules live in services.

## Setup

```powershell
cd Backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt          # includes pytest + httpx
Copy-Item .env.example .env                  # then set SECRET_KEY
```

Generate a secret key:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

### New operational settings (optional)

| Setting | Default | Purpose |
|---|---|---|
| `PRIORITY_MODEL` | `svm` | `svm` uses `final_model.joblib`; `bundle` uses the legacy `clf_pri`. Missing/broken SVM falls back to bundle. |
| `PRIORITY_MODEL_PATH` | `../Model Training/final_model.joblib` | Override the priority artifact location. |
| `RADIUS_KM` | `15` | Distance hard gate for ranked providers. |
| `SLA_HIGH_HOURS` / `SLA_MEDIUM_HOURS` / `SLA_LOW_HOURS` | `2` / `24` / `72` | Admin overdue calculation. |
| `RATE_LIMIT_ENABLED` | `true` | Limits login (10/min), password reset (5/5min) and OTP verify (10/min). Tests disable it. |

## Seed data (first run)

```powershell
python -m app.scripts.seed_providers          # 20 plumbers from data/plumbers.csv
python -m app.scripts.seed_provider_accounts  # login per provider
python -m app.scripts.seed_admin              # admin@fyp.com / Admin1234 (dev only)
```

Provider demo logins: `plb-1001@fyp.com` … `plb-1020@fyp.com`, password `Provider123`.
Admin demo login: `admin@fyp.com` / `Admin1234`.
**Development only — change these before any deployment.**

Generate the SQL schema for the report (models stay the source of truth):

```powershell
python -m app.scripts.dump_schema             # → Backend/database/schema.sql
```

## Migrations (Alembic)

The initial migration creates every table; later revisions add OTP delivery tracking,
the priority/zone/integrity columns + partial active-complaint index + reference
sequence/counter, and the refresh-token revocation table. `alembic/env.py` reads
`DATABASE_URL` from the app settings, so the same migration runs on SQLite and PostgreSQL.

```powershell
python -m alembic upgrade head                 # apply migrations
python -m alembic current                      # show revision
python -m alembic check                        # models vs DB drift check
python -m alembic revision --autogenerate -m "change"   # after model edits
```

Development still auto-creates missing tables at startup (`AUTO_CREATE_TABLES=true`).
Docker sets it to `false` and relies on migrations (`docker-entrypoint.sh`).

## Run

```powershell
uvicorn app.main:app --reload
```

- Swagger UI: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health

## Test

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests run against an isolated temporary SQLite database; AI-flow tests use a deterministic fake
classifier so they never depend on model accuracy.

## API (v1)

### Module 1 — Authentication
| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/auth/register` | Name + email **or phone**. Role: `customer` or `provider` (admin cannot self-register). |
| POST | `/api/v1/auth/login` | `identifier` = email or phone. Returns access + refresh tokens. Limited to 10/min/IP. |
| POST | `/api/v1/auth/refresh` | Rotates refresh tokens; an access token is rejected here. |
| POST | `/api/v1/auth/logout` | Body `{"refresh_token": "..."}` revokes the stored token hash (replay → 401). |
| POST | `/api/v1/auth/forgot-password` | 1-hour, single-use reset token (logged if SMTP unset). Same response always. Limited to 5/5min/IP. |
| POST | `/api/v1/auth/reset-password` | Consumes the token; rejects reused/expired tokens. |
| GET | `/api/v1/auth/me` | Current user + profile. |
| PATCH | `/api/v1/auth/me` | Update name/phone/address (customer) or service_area (provider). |

### Module 2 — Complaints (customer-only)
| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/complaints/analyze` | Urdu text → category, sub-issue, priority, department. Not persisted. |
| POST | `/api/v1/complaints` | Persist confirmed complaint → `LOCATION_REQUIRED`; assigns `reference_no`. Enforces **one active complaint per customer** (409). |
| GET | `/api/v1/complaints` \| `/complaints/mine` | Customer's complaints (history). |
| GET | `/api/v1/complaints/active` | Active complaint or `{has_active:false}`. |
| GET | `/api/v1/complaints/{id}` | Own complaint only (else 404), incl. AI analysis + status history. |
| PATCH | `/api/v1/complaints/{id}/location` | Sets location → `FINDING_PROVIDER`. `area` must be a fixed Attock zone (case-insensitive; `Attock` normalizes to `Attock City`). |
| GET | `/api/v1/meta/zones` | Public list of accepted Attock zones (for the location picker). |

### Module 3 — Providers & Matching
| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/providers/ranked?complaint_id=` | Ranked providers for a complaint in `FINDING_PROVIDER` / `PROVIDER_SELECTION`. Creates `service_request` + `provider_assignments`, moves complaint to `PROVIDER_SELECTION`. |
| GET | `/api/v1/providers/{id}` | Provider profile (customer-only). |
| GET | `/api/v1/providers/me` | Provider's own profile. |
| PATCH | `/api/v1/providers/me/availability` | `available` / `busy` / `offline`. |

Ranking weights (spec §9): distance 25%, rating 25%, experience 15%, completed jobs 15%,
hourly rate 10%, skills 10%. Available + verified + matching service type are hard gates,
plus a `service_zones` match or `RADIUS_KM` distance gate. Equal scores are ordered by
distance, rating, then provider id (no priority in the score). A `WAITING_FOR_PROVIDER`
complaint is re-queued to `FINDING_PROVIDER` when a provider of that service type becomes
available (provider self-service, admin update, rejection/cancel or OTP completion).

### Module 4–5 — Bookings & Lifecycle
| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/bookings` | Body `{complaint_id, provider_id}` → `BOOKING_PENDING`; provider marked busy via atomic `UPDATE ... WHERE availability_status='AVAILABLE'`. |
| POST | `/api/v1/providers/book?complaint_id=` | Older alias for the same action. |
| POST | `/api/v1/bookings/{id}/accept` | Provider only → `BOOKING_ACCEPTED`; **generates OTP**. |
| POST | `/api/v1/bookings/{id}/reject` | Provider only → complaint re-queued (`FINDING_PROVIDER` / `WAITING_FOR_PROVIDER`). |
| POST | `/api/v1/bookings/{id}/on-the-way` | Provider → `PROVIDER_ON_THE_WAY`. |
| POST | `/api/v1/bookings/{id}/start-work` | Provider → `WORK_IN_PROGRESS`. |
| POST | `/api/v1/bookings/{id}/work-done` | Provider → `WAITING_FOR_OTP`. |
| POST | `/api/v1/bookings/{id}/cancel` | Customer only, before work starts → re-queue. |
| GET | `/api/v1/bookings/active` | Current booking for the caller (customer or provider). |
| GET | `/api/v1/bookings/history` | Caller's booking history. |
| GET | `/api/v1/bookings/{id}` | Own booking only (else 404). |

Provider-side booking history is ordered High → Medium → Low, then oldest request first.
If two customers claim the same provider, the higher-priority pending booking wins; the
loser gets `409` with `detail.code = PROVIDER_NO_LONGER_AVAILABLE` and a refreshed ranked
list. Equal/lower priority never preempts an existing booking.

### Module 6 — OTP
| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/otp/{booking_id}` | Customer only — returns the 6-digit code + expiry (in-app demo fallback). |
| GET | `/api/v1/otp/{booking_id}/options` | **Step 1:** both channels (email + SMS) with masked destinations and `available` flags. |
| POST | `/api/v1/otp/{booking_id}/send` | **Step 2:** body `{"channel":"email"}` or `{"channel":"sms"}` — sends the current code via the customer's chosen channel. Max 5 dispatches per code (429). Delivery failure → 502. |
| POST | `/api/v1/otp/{booking_id}/verify` | Provider only — body `{"code":"123456"}`. Wrong code → 400 with attempts remaining; 5 failures → 423 locked. Correct → `COMPLETION_VERIFIED`. Limited to 10/min/IP. |
| POST | `/api/v1/otp/{booking_id}/regenerate` | Customer only, when expired/locked/send-capped → new code, attempts and send counter reset. |

Email uses `SMTP_*`. SMS uses `SMS_PROVIDER` = `log` (default, writes to the API log), `twilio`,
or `gateway` (JSON webhook). `send` records `delivery_channel`, `sent_at`, and `send_count`;
the plain OTP is still never stored.

### Module 7 — Ratings (after OTP verification)
| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/ratings` | Body `{booking_id, rating 1–5, comment?}`. One rating per side per booking (409 on duplicate). Customer → provider and provider → customer. |
| GET | `/api/v1/ratings/provider/{id}` | Rating summary + reviews for a provider card. |

### Module 8 — Notifications
| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/notifications` | Unread first, then newest. |
| POST | `/api/v1/notifications/{id}/read` | Mark one as read. |
| POST | `/api/v1/notifications/read-all` | Mark all as read. |

### Module 9 — Admin (admin-only)
| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/admin/dashboard` | Counts: customers, providers, open complaints, active bookings, waiting requests; breakdowns by complaint status, provider availability/verification/service type. |
| GET | `/api/v1/admin/complaints` | All complaints; filter by `status` / `category` / `priority` / `overdue`, paginated. Each item includes `overdue`. |
| GET | `/api/v1/admin/providers` | All providers; filter by `verification` / `availability`, paginated. |
| PATCH | `/api/v1/admin/providers/{id}` | Verify/reject a provider (`rejected` also removes them from matching). |
| GET | `/api/v1/admin/users` | All users; filter by `role` / `status`, paginated. |
| PATCH | `/api/v1/admin/users/{id}/status` | Activate / deactivate / suspend. Self-deactivation and last-admin deactivation are blocked. |
| GET | `/api/v1/admin/analytics/ml` | **Real saved metrics** from `sub_issue_model_comparison.csv` + `training_report.md` (never hardcoded). |
| GET | `/api/v1/admin/analytics/service` | Complaints/day (14 days), priority + category breakdowns, completed bookings, avg completion time, ratings average + 1–5 distribution. |
| GET | `/api/v1/admin/reports` | CSV export of complaints. |

### Internal diagnostics (admin-only)
| Method | Path | Notes |
|---|---|---|
| POST | `/api/v1/internal/predict-test` | Urdu text → raw category/sub-issue/priority/department **+ confidence** for model debugging. Public `/analyze` still hides confidence. |

## Rules enforced (from spec)

- **Urdu script only** — Latin/mixed text rejected (422) (§4, §20).
- **One active complaint per customer** — application check plus a PostgreSQL partial unique index
  (`uq_active_complaint_per_customer`); 409 with `آپ کی پہلے سے ایک فعال شکایت موجود ہے۔` (§11, §12).
- **Complaint references** come from `complaint_reference_seq` (PostgreSQL) or a counter table
  (`complaint_reference_counters`), never `count() + 1`.
- **No user-facing confidence** — raw probability stored in `ai_analysis` only (§20).
- **Priority is operational** — High bookings take precedence over lower-priority pending claims;
  provider history is priority-then-time; admin SLA is 2h/24h/72h.
- **Department derived** from category — no ML (§5).
- **State machine** — every status change validated centrally and appended to `complaint_status_history` (§14, §22).
- **OTP is generated once at acceptance**, 6 digits, 15-minute window (extended if work finishes late), max 5 attempts, `COMPLETION_VERIFIED` on success (§7).
- **OTP is never stored in plain text** — only a SHA-256 hash; the code is HMAC-derived from the booking id + nonce + app secret so the customer can re-display it safely.
- **OTP delivery is customer-selected** — options first, then send via email or SMS; one code per booking, max 5 dispatches.
- **Ratings only after OTP verification**; one per side; provider average + completed jobs update automatically (§4.6).
- **Provider freed automatically** after OTP verification, so they re-enter ranking (§9).
- **Rating windows auto-close** after `RATING_WINDOW_HOURS` (default 72) — even if nobody rated — so the active-complaint lock is always released.
- **Location `area` is validated** against the fixed Attock zone list; coordinates remain the primary distance signal.
- **Passwords** bcrypt-hashed; reset tokens and refresh tokens stored as SHA-256 hashes.
  Refresh rotation/logout revokes the old token; replay returns 401.
- **Sensitive endpoints are rate-limited** — login, forgot/reset password and OTP verification.

## ML integration

`services/ml_service.py` keeps the train-once bundle for sub-issue, category/department and
confidence, but replaces only the priority stage with `../Model Training/final_model.joblib`:
a scikit-learn `Pipeline` of char 2–5 gram TF-IDF + `LinearSVC` with classes
`High` / `Medium` / `Low`. The priority model receives the raw Urdu text; the bundle's
`preprocess()` is still used for sub-issue classification. `PRIORITY_MODEL=svm` is the
default; `bundle` (or a missing/failed SVM load) falls back to the legacy `clf_pri`.
`ai_analysis.model_version` records the active stage, e.g.
`logreg-tfidf-v1+svm-priority-v1`. Public `/analyze` still hides confidence; only
admin-only `/internal/predict-test` exposes it.

`requirements.txt` pins `scikit-learn==1.8.0` so both pickles load in one runtime.
`Model Training/reexport_final_model.py` reproduces the requested 1.6.1 export; the
artifact is verified to load under the pinned 1.8.0 runtime. Run that script only when
retraining the priority model.

## Database

Development uses SQLite (`Backend/fyp.db`, set by `DATABASE_URL`). In production the schema is
owned by Alembic; the models remain the single source of truth. PostgreSQL is a `DATABASE_URL`
change (`postgresql+psycopg2://…`) plus `psycopg2-binary`, already in `requirements.txt`.
The integrity revision adds the partial unique index for active complaints, a reference
sequence/counter and the `refresh_tokens` table. `alembic/env.py` excludes the partial index
from autogenerate comparison so `alembic check` stays clean.

## Deployment (Docker + PostgreSQL)

Docker files live in the project root (`FYP/Dockerfile`, `FYP/docker-compose.yml`) because the
image needs both `Backend/` and `Model Training/`.

```powershell
cd FYP
Copy-Item .env.docker.example .env      # then set SECRET_KEY
docker compose up --build
```

- API: http://localhost:8000 · Swagger: `/docs` · Health: `/health`
- The API container runs `alembic upgrade head` before starting.
- `SEED_DEMO_DATA=true` (default) seeds 20 providers, their logins and the admin account.
- PostgreSQL data persists in the `pgdata` volume. Stop with `docker compose down`;
  add `-v` to also delete the database.
- Demo credentials are development-only — change `ADMIN_PASSWORD` and
  `POSTGRES_PASSWORD` before any shared deployment.
- `.env` is passed to the API container, so `SMTP_*`, `SMS_*`/`TWILIO_*`,
  `OTP_*`, `RATING_*`, `PRIORITY_*`, `RADIUS_KM`, `SLA_*` and `RATE_LIMIT_ENABLED`
  settings work without editing Compose.
- `RATING_SWEEP_MINUTES=15` (example config) enables the in-process stale-rating sweeper.
  Idempotent, so multiple workers are safe. Cron alternative:

```powershell
python -m app.scripts.close_stale_ratings
```

## OTP delivery configuration

| Setting | Values | Behaviour |
|---|---|---|
| `SMTP_HOST` | empty / host | Empty logs the email (development). Set host/port/user/password for real mail. |
| `SMS_PROVIDER` | `log` / `twilio` / `gateway` | `log` writes the SMS to the API log; `twilio` uses `TWILIO_*`; `gateway` posts JSON `{to,message,sender}` to `SMS_GATEWAY_URL` (optional bearer token). |
| `OTP_MAX_SENDS` | int (default 5) | Per-code dispatch cap; regenerate resets it. |
| `RATING_WINDOW_HOURS` | int (default 72) | Time both parties have to rate before automatic closure. |
| `RATING_SWEEP_MINUTES` | int (default 0) | 0 disables the in-process sweeper; the script still works. |

## API artefacts

```powershell
python -m app.scripts.export_openapi      # → docs/openapi.json
python -m app.scripts.generate_postman    # → docs/postman_collection.json
```

`docs/postman_collection.json` is a curated 58-request collection that runs the happy path in
order (register → complaint → rank → book → lifecycle → OTP channels/delivery → ratings → admin).
Import it into Postman, start the API, and use the Collection Runner. `docs/openapi.json`
(50 paths) can also be imported directly into Postman/Insomnia.

## Optional / deferred

The planned v1 API and deployment foundation are complete. The remaining work is operational,
not missing features:

- Fill SMTP/Twilio/gateway credentials to replace the development log fallback with live delivery.
- Choose `RATING_SWEEP_MINUTES` (or run the script from cron/Task Scheduler) for automatic closure.
- Frontend clients for the zone picker, OTP channel selector, and internal diagnostics.
