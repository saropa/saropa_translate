"""Rank models by what their licenses allow for the intended use.

Tiers, best first:

1. ``preferred``: use permitted and the license text verified.
2. ``permitted-unverified``: a statement says the use is permitted, but no one
   has recorded reading the text.
3. ``unclear``: commercial use unknown, conflicting sources, a territory or
   use-policy clause that needs reading, or an unknown license. Unknown is
   never treated as permissive.
4. ``excluded``: the license forbids the intended use, the user's territory is
   excluded, or the owner ruled the engine out (NLLB, D4).

Within a tier the plan 5.3 order (``plan_rank``) decides, with models the plan
marks as not fitting the GPU after those that fit, because a model that cannot
load is not a usable preference regardless of its license.
"""
from __future__ import annotations

TIERS = ("preferred", "permitted-unverified", "unclear", "excluded")
USES = ("commercial", "noncommercial")


def assess(model: dict, use: str = "commercial", territory: str | None = None) -> tuple[str, list[str]]:
    """Return ``(tier, reasons)`` for one model under the intended use."""
    lic = model["license"]
    reasons: list[str] = []
    ruling = model.get("owner_ruling") or {}
    # An owner ruling overrides any license reading.
    if ruling.get("exclude"):
        return "excluded", [f"owner ruling: {ruling.get('reason', 'excluded')}"]
    commercial = lic.get("commercial_use", "unknown")
    # A license that forbids commercial use rules out commercial products.
    if use == "commercial" and commercial == "no":
        return "excluded", ["license does not allow commercial use"]
    excluded = lic.get("territory_excluded")
    # A known exclusion of the user's territory forbids use there.
    if territory and isinstance(excluded, list) and territory.upper() in (t.upper() for t in excluded):
        return "excluded", [f"license excludes territory {territory.upper()}"]

    # Everything below is "not forbidden"; collect what keeps it unclear.
    if lic.get("verification") == "conflicting":
        reasons.append("sources disagree on the license")
    # Unknown commercial terms matter only when the use is commercial.
    if use == "commercial" and commercial != "yes":
        reasons.append(f"commercial use {commercial}")
    # Unknown territory terms, or a clause naming regions while the user's
    # territory is not set, cannot be cleared mechanically.
    if excluded is None:
        reasons.append("territory terms unknown")
    elif excluded and not territory:
        reasons.append(f"license names territories {', '.join(excluded)}; set --territory")
    output = lic.get("output_restrictions", "unknown")
    # Non-commercial-only output is already handled by the commercial check;
    # anything else that is not "none" needs a person to read it.
    if output != "none" and not (use == "noncommercial" and output == "non-commercial use only"):
        reasons.append(f"output restrictions: {output}")
    if reasons:
        return "unclear", reasons
    # Permitted; verification decides between the top two tiers.
    if lic.get("verification") == "verified":
        return "preferred", ["license text verified"]
    return "permitted-unverified", ["permitted by statement; license text not read"]


def rank(models: list[dict], use: str = "commercial", territory: str | None = None) -> list[dict]:
    """Return models sorted best first, each with ``tier``, ``reasons`` and
    1-based ``rank`` (excluded models get no rank number)."""
    # Reject an unknown use instead of ranking under the wrong rules.
    if use not in USES:
        raise ValueError(f"unknown use {use!r}; choose from {USES}")
    scored = []
    for model in models:
        tier, reasons = assess(model, use, territory)
        scored.append({**model, "tier": tier, "reasons": reasons})

    def key(m: dict) -> tuple:
        """Sort by tier, then GPU fit, then plan order, then id."""
        fits = str(m.get("fits_gpu") or "").lower()
        no_fit = fits == "no" or fits.startswith("no ")
        plan_rank = m.get("plan_rank")
        return (TIERS.index(m["tier"]), no_fit, plan_rank if plan_rank is not None else 10_000, m["id"])

    scored.sort(key=key)
    position = 0
    for model in scored:
        # Excluded models are listed for transparency but never ranked.
        if model["tier"] == "excluded":
            model["rank"] = None
            continue
        position += 1
        model["rank"] = position
    return scored
