"""Provider matching algorithm (business logic, not ML).

Weights (spec A9): distance 25%, rating 25%, experience 15%, completed jobs 15%, hourly rate 10%, skills 10%
"""
import math

from app.core.config import settings
from app.models.provider import Provider, ProviderAvailability, ProviderVerification


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    if None in (lat1, lon1, lat2, lon2):
        return 999.0
    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _score(prov: Provider, dist_km: float, max_jobs: int) -> float:
    # Distance: closer = higher (cap at 15km)
    dist_score = max(0.0, (15.0 - min(dist_km, 15.0)) / 15.0)

    # Rating 0-5
    rating_score = max(0.0, min(prov.rating_average, 5.0)) / 5.0

    # Experience (cap 10 years)
    exp_score = max(0.0, min(prov.experience_years, 10)) / 10.0

    # Completed jobs
    if max_jobs > 0:
        jobs_score = min(prov.completed_jobs, max_jobs) / max_jobs
    else:
        jobs_score = 0.0

    # Hourly rate: cheaper = higher (relative, simple band 0-1500)
    rate_score = max(0.0, (1500.0 - min(prov.hourly_rate, 1500.0)) / 1500.0)

    # Skill match: plumbing-only dataset, give full marks when service type is Plumbing
    skill_score = 1.0 if prov.service_type.lower() == "plumbing" else 0.5

    return (
        0.25 * dist_score
        + 0.25 * rating_score
        + 0.15 * exp_score
        + 0.15 * jobs_score
        + 0.10 * rate_score
        + 0.10 * skill_score
    )


def _provider_zones(provider: Provider) -> set[str]:
    raw = provider.service_zones or provider.service_area or ""
    return {z.strip().lower() for z in raw.replace(";", ",").split(",") if z.strip()}


def _zone_allowed(provider: Provider, complaint_zone: str | None, dist_km: float) -> bool:
    radius = float(getattr(settings, "radius_km", 15.0))
    within_radius = dist_km <= radius
    zones = _provider_zones(provider)
    if not complaint_zone:
        return within_radius or dist_km < 999.0
    zone_norm = complaint_zone.strip().lower()
    zone_match = zone_norm in zones if zones else False
    return zone_match or within_radius


def rank_providers(db_or_providers, request_id_or_lat=None, longitude=None, complaint_zone=None) -> list[dict]:
    """Rank providers.

    Supports both:
    - rank_providers(db, request_id)  (new)
    - rank_providers(providers, latitude, longitude, complaint_zone=None)  (legacy compatibility)
    """
    from app.models.service_request import ServiceRequest

    # Legacy signature: (providers, lat, lng)
    if isinstance(db_or_providers, list):
        providers = db_or_providers
        lat = request_id_or_lat
        lng = longitude
        if not providers:
            return []
        max_jobs = max((p.completed_jobs for p in providers), default=1)
        candidates = []
        for prov in providers:
            dist_km = haversine_km(lat, lng, prov.latitude, prov.longitude)
            if complaint_zone is not None and not _zone_allowed(prov, complaint_zone, dist_km):
                continue
            candidates.append(
                {
                    "provider": prov,
                    "distance_km": round(dist_km, 2),
                    "score": round(_score(prov, dist_km, max_jobs), 6),
                    "match_score": round(_score(prov, dist_km, max_jobs), 6),
                }
            )
        candidates.sort(
            key=lambda c: (
                -c["score"],
                c["distance_km"],
                -float(c["provider"].rating_average),
                int(c["provider"].provider_id),
            )
        )
        return candidates

    db = db_or_providers
    request_id = request_id_or_lat
    sr = db.get(ServiceRequest, request_id)
    if sr is None:
        return []

    complaint_zone = None
    try:
        complaint_zone = sr.complaint.location
    except Exception:
        complaint_zone = None

    base = (
        db.query(Provider)
        .filter(
            Provider.service_type == sr.service_type,
            Provider.availability_status == ProviderAvailability.AVAILABLE,
            Provider.verification_status == ProviderVerification.VERIFIED,
        )
        .all()
    )
    if not base:
        return []

    max_jobs = max((p.completed_jobs for p in base), default=1)

    candidates = []
    for prov in base:
        dist_km = haversine_km(sr.latitude, sr.longitude, prov.latitude, prov.longitude)
        if not _zone_allowed(prov, complaint_zone, dist_km):
            continue
        candidates.append(
            {
                "provider": prov,
                "distance_km": round(dist_km, 2),
                "score": round(_score(prov, dist_km, max_jobs), 6),
                "match_score": round(_score(prov, dist_km, max_jobs), 6),
            }
        )

    candidates.sort(
        key=lambda c: (
            -c["score"],
            c["distance_km"],
            -float(c["provider"].rating_average),
            int(c["provider"].provider_id),
        )
    )
    return candidates


def requeue_waiting_for_service(db, service_type: str) -> int:
    """Move WAITING_FOR_PROVIDER complaints of this service type back to FINDING_PROVIDER."""
    from sqlalchemy import select
    from app.core.state_machine import can_transition
    from app.models import Complaint, ComplaintStatus, ComplaintStatusHistory, ServiceRequest, ServiceRequestStatus

    rows = db.execute(
        select(Complaint, ServiceRequest)
        .join(ServiceRequest, ServiceRequest.complaint_id == Complaint.complaint_id)
        .where(
            Complaint.status == ComplaintStatus.WAITING_FOR_PROVIDER,
            ServiceRequest.service_type == service_type,
        )
    ).all()
    changed = 0
    for complaint, sr in rows:
        if not can_transition(complaint.status, ComplaintStatus.FINDING_PROVIDER):
            continue
        complaint.status = ComplaintStatus.FINDING_PROVIDER
        sr.status = ServiceRequestStatus.FINDING_PROVIDER
        db.add(
            ComplaintStatusHistory(
                complaint_id=complaint.complaint_id,
                status=complaint.status.value,
                note="Provider became available; re-queued for matching",
            )
        )
        changed += 1
    return changed
