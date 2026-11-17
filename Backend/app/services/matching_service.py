"""Provider matching algorithm (business logic, not ML).

Weights (spec §9): distance 25%, rating 25%, experience 15%, completed jobs 15%, hourly rate 10%, skills 10%
"""
import math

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

    # Hourly rate: cheaper = higher (relative, fallback)
    rate_score = max(0.0, 1.0 - min(prov.hourly_rate, 2000.0) / 2000.0)

    # Skills presence gives small boost
    skills_score = 0.5 if prov.skills else 0.25

    # Weighted (spec §9)
    score = (
        dist_score * 0.25
        + rating_score * 0.25
        + exp_score * 0.15
        + jobs_score * 0.15
        + rate_score * 0.10
        + skills_score * 0.10
    )
    return round(score * 100.0, 2)


def rank_providers(providers: list[Provider], cust_lat: float | None, cust_lng: float | None):
    if not providers:
        return []
    max_jobs = max((p.completed_jobs for p in providers), default=0)
    results = []
    for p in providers:
        if p.availability_status != ProviderAvailability.AVAILABLE:
            continue
        if p.verification_status != ProviderVerification.VERIFIED:
            continue
        d = haversine_km(cust_lat, cust_lng, p.latitude, p.longitude)
        results.append(
            {
                "provider": p,
                "distance_km": round(d, 2),
                "match_score": _score(p, d, max_jobs),
            }
        )
    results.sort(key=lambda x: x["match_score"], reverse=True)
    return results
