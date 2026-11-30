"""Close rating windows older than RATING_WINDOW_HOURS.

Usage (from Backend/):
    python -m app.scripts.close_stale_ratings

Safe to run from cron/Task Scheduler; the operation is idempotent.
"""
from app.core.database import SessionLocal
from app.services import maintenance_service


def main() -> None:
    with SessionLocal() as db:
        closed = maintenance_service.close_stale_ratings(db)
    if closed:
        print(f"Closed {len(closed)} stale rating window(s): {closed}")
    else:
        print("No stale rating windows.")


if __name__ == "__main__":
    main()
