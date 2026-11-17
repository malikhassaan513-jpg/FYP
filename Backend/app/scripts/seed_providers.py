"""Seed providers from the plumbers CSV into the database.

Looks for ``Backend/data/plumbers.csv`` first, then falls back to the original
downloads copy used during initial development.
"""
import csv
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models import Provider, ProviderAvailability, ProviderVerification

_DATA_CSV = Path(__file__).resolve().parents[2] / "data" / "plumbers.csv"
_FALLBACK_CSV = Path(r"C:\Users\Habib\Downloads\plumbers (2).csv")

# Rough Attock coords spread for distance calculation
BASE_LAT, BASE_LNG = 33.7686, 72.3609


def _csv_path() -> Path:
    return _DATA_CSV if _DATA_CSV.exists() else _FALLBACK_CSV


def _jitter(i: int):
    return (i % 5 - 2) * 0.01, (i % 4 - 1) * 0.01


def seed() -> None:
    path = _csv_path()
    if not path.exists():
        print(f"CSV not found: {path}")
        return
    db: Session = SessionLocal()
    try:
        with open(path, encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        for i, row in enumerate(rows):
            ext = row.get("plumber_id")
            if db.query(Provider).filter(Provider.external_id == ext).first():
                continue
            dlat, dlng = _jitter(i)
            availability = row.get("current_status", "available").strip().lower()
            try:
                status = ProviderAvailability(availability)
            except ValueError:
                status = ProviderAvailability.AVAILABLE
            db.add(
                Provider(
                    external_id=ext,
                    name=row.get("name"),
                    phone=row.get("phone"),
                    service_type="Plumbing",
                    skills="Pipe Repair, Leak Fix, Drain Cleaning",
                    experience_years=int(row.get("years_experience") or 0),
                    latitude=BASE_LAT + dlat,
                    longitude=BASE_LNG + dlng,
                    service_area=row.get("service_zones"),
                    hourly_rate=600.0,
                    availability_status=status,
                    rating_average=float(row.get("avg_rating") or 0),
                    completed_jobs=int(row.get("jobs_completed") or 0),
                    verification_status=ProviderVerification.VERIFIED,
                )
            )
        db.commit()
        print(f"Seeded providers from {path.name} — total: {db.query(Provider).count()}")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
