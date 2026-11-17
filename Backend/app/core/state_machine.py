"""Complaint status state machine (spec §14).

Single source of truth for legal transitions — every module validates
against this table so status flow can never drift between endpoints.
"""
from app.models.complaint import ComplaintStatus as S

ALLOWED_TRANSITIONS: dict[S, frozenset[S]] = {
    S.SUBMITTED: frozenset({S.ANALYZING}),
    S.ANALYZING: frozenset({S.CLASSIFIED}),
    S.CLASSIFIED: frozenset({S.LOCATION_REQUIRED}),
    S.LOCATION_REQUIRED: frozenset({S.FINDING_PROVIDER}),
    S.FINDING_PROVIDER: frozenset({S.PROVIDER_SELECTION, S.WAITING_FOR_PROVIDER}),
    S.WAITING_FOR_PROVIDER: frozenset({S.FINDING_PROVIDER}),
    S.PROVIDER_SELECTION: frozenset({S.BOOKING_PENDING}),
    # reject / provider unavailable -> back to provider finding
    S.BOOKING_PENDING: frozenset({S.BOOKING_ACCEPTED, S.FINDING_PROVIDER, S.WAITING_FOR_PROVIDER}),
    # customer cancellation before work starts -> re-find a provider
    S.BOOKING_ACCEPTED: frozenset({S.PROVIDER_ON_THE_WAY, S.FINDING_PROVIDER}),
    S.PROVIDER_ON_THE_WAY: frozenset({S.WORK_IN_PROGRESS, S.FINDING_PROVIDER}),
    S.WORK_IN_PROGRESS: frozenset({S.WAITING_FOR_OTP}),
    S.WAITING_FOR_OTP: frozenset({S.COMPLETION_VERIFIED}),
    S.COMPLETION_VERIFIED: frozenset({S.RATING_PENDING}),
    S.RATING_PENDING: frozenset({S.COMPLETED}),
    S.COMPLETED: frozenset(),  # terminal — unlocks the customer's next complaint
}


def can_transition(current: S, target: S) -> bool:
    return target in ALLOWED_TRANSITIONS.get(current, frozenset())


def validate_transition(current: S, target: S) -> None:
    if not can_transition(current, target):
        raise ValueError(f"Illegal status transition: {current.value} -> {target.value}")
