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
ZONE_COORDS = {
    "attock city": (33.7686, 72.3609),
    "attock kalan": (33.7660, 72.3590),
    "hazro": (33.9091, 72.4921),
    "hasan abdal": (33.8195, 72.6890),
    "fateh jang": (33.5649, 72.6430),
    "pindigheb": (33.2407, 72.2661),
    "jand": (33.4298, 72.0193),
    "kamra": (33.8579, 72.4009),
    "gondal": (33.9000, 72.3500),
    "shadi khan": (33.7000, 72.2500),
    "attock khurd": (33.8833, 72.2333),
    "campbellpur": (33.7667, 72.3667),
}


def _csv_path() -> Path:
    return _DATA_CSV if _DATA_CSV.exists() else _FALLBACK_CSV


def _jitter(i: int):
    return (i % 5 - 2) * 0.002, (i % 4 - 1) * 0.002


def _coords_for_zones(service_zones: str | None, i: int) -> tuple[float, float]:
    zones = [z.strip().lower() for z in (service_zones or "").replace(";", ",").split(",") if z.strip()]
    for z in zones:
        if z in ZONE_COORDS:
            lat, lng = ZONE_COORDS[z]
            dlat, dlng = _jitter(i)
            return lat + dlat, lng + dlng
        for key, (lat, lng) in ZONE_COORDS.items():
            if key in z or z in key:
                dlat, dlng = _jitter(i)
                return lat + dlat, lng + dlng
    dlat, dlng = _jitter(i)
    return BASE_LAT + dlat, BASE_LNG + dlng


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
            availability = row.get("current_status", "available").strip().lower()
            try:
                status = ProviderAvailability(availability)
            except ValueError:
                status = ProviderAvailability.AVAILABLE
            service_zones = row.get("service_zones")
            lat, lng = _coords_for_zones(service_zones, i)
            db.add(
                Provider(
                    external_id=ext,
                    name=row.get("name"),
                    phone=row.get("phone"),
                    service_type="Plumbing",
                    skills="Pipe Repair, Leak Fix, Drain Cleaning",
                    experience_years=int(row.get("years_experience") or 0),
                    latitude=lat,
                    longitude=lng,
                    service_area=service_zones,
                    service_zones=service_zones,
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
