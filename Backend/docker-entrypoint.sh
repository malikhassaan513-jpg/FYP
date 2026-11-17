#!/bin/sh
# Container entrypoint: apply migrations, optionally seed demo data, then serve.
# Runs from /app/Backend inside the image.
set -e

alembic upgrade head

if [ "${SEED_DEMO_DATA:-false}" = "true" ]; then
    echo "Seeding demo data (providers, provider logins, admin)..."
    python -m app.scripts.seed_providers
    python -m app.scripts.seed_provider_accounts
    python -m app.scripts.seed_admin
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
