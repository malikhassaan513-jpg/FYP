"""Shared domain constants (derived values — no ML model needed)."""

# Spec §5: department is derived directly from the predicted category.
CATEGORY_TO_DEPARTMENT: dict[str, str] = {
    "Electricity Issue": "Electricity Department",
    "Light Issue": "Lighting Department",
    "Plumbing Issue": "Plumbing Department",
}

# Fixed Attock service zones. Location coordinates remain the primary key for
# distance matching; this list keeps the human-readable ``area`` consistent so
# analytics and provider service areas do not drift.
ATTOCK_ZONES: tuple[str, ...] = (
    "Attock City",
    "Attock Kalan",
    "Attock Khurd",
    "Chowk Attock",
    "Fatima Jinnah Colony Attock",
    "Govt Hospital Road Attock",
    "Iqbal Town Attock",
    "Jamia Masjid Road Attock",
    "Kachehri Road Attock",
    "Main Bazar Attock",
    "Malik Mohalla Attock",
    "Muslim Town Attock",
    "Near Attock Fort",
    "New Mohalla Attock",
    "Old Bazar Attock",
    "Pathan Mohalla Attock",
    "Railway Colony Attock",
    "Railway Road Attock",
    "Shah Pur Attock",
    "Thana Road Attock",
)

# Common short forms map onto a canonical zone.
_ATTOCK_ZONE_ALIASES: dict[str, str] = {
    "attock": "Attock City",
    "attock cantt": "Attock City",
    "attock city cantt": "Attock City",
    "civil lines attock": "Attock City",
}

_ATTOCK_ZONE_LOOKUP: dict[str, str] = {
    zone.casefold(): zone for zone in ATTOCK_ZONES
} | {alias.casefold(): zone for alias, zone in _ATTOCK_ZONE_ALIASES.items()}


def normalize_attock_zone(value: str) -> str | None:
    """Return the canonical zone name, or ``None`` when it is not in the list."""
    key = " ".join(value.split()).casefold()
    return _ATTOCK_ZONE_LOOKUP.get(key)
