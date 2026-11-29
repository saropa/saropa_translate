"""C14 profile layout: version, section names and validation.

Why a schema module: the configuration screens and later workstreams read
``profile.json`` without importing the probes, so the rules for a valid
profile (version, ``measured`` and ``source`` per section, point-in-time
fields) live in one place.
"""
from __future__ import annotations

PROFILE_VERSION = 1

# Sections in output order. ``ollama_settings``, ``disk`` and ``tools`` extend
# the first C14 table (recorded in the WS18 status log).
SECTIONS = ("system", "gpu", "ram", "python", "ollama", "ollama_settings",
            "model_store", "environment", "disk", "tools")

# Values that are true only at the moment of measuring. Consumers read them
# live before acting (WS18 ruling); the stored copy is a snapshot only.
POINT_IN_TIME = {
    "gpu": ("vram_free_mib",),
    "ram": ("available_bytes",),
    "disk": ("free_bytes",),
}


def validate(profile: dict) -> list[str]:
    """Return the problems found in *profile*; an empty list means valid.

    A section that failed is valid when it records ``error``: each section
    fails alone, so one broken probe never hides the rest.
    """
    problems: list[str] = []
    # A wrong or missing version means the reader cannot trust any field.
    if profile.get("profile_version") != PROFILE_VERSION:
        problems.append(f"profile_version is {profile.get('profile_version')!r}, "
                        f"expected {PROFILE_VERSION}")
    # The creation time tells the screens how old the snapshot is.
    if not profile.get("created"):
        problems.append("created is missing")
    for name in SECTIONS:
        section = profile.get(name)
        # Every section must be present, even when its probe failed.
        if not isinstance(section, dict):
            problems.append(f"{name}: section missing")
            continue
        # Provenance is mandatory per section (C14).
        for key in ("measured", "source"):
            if not section.get(key):
                problems.append(f"{name}: {key} missing")
    return problems


def stale_fields(profile: dict) -> list[str]:
    """List the point-in-time fields present, as ``section.field`` names.

    The screens show these with the section's ``measured`` time so a stored
    free-memory number is never presented as current.
    """
    out: list[str] = []
    for section, fields in POINT_IN_TIME.items():
        data = profile.get(section) or {}
        # GPU values sit per device; the others sit on the section itself.
        rows = data.get("devices") or data.get("volumes") or [data]
        for field in fields:
            # Only report fields that the probe actually filled.
            if any(isinstance(r, dict) and r.get(field) is not None for r in rows):
                out.append(f"{section}.{field}")
    return out
