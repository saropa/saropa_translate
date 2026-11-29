"""Classify license text into the fields the model preference ranking needs.

Why this exists: the hub must learn a model's license from the text that ships
with it (plan 5.11, D12) instead of trusting a name in a table. The classifier
is deliberately conservative:

* Only full, recognized permissive texts (Apache 2.0, MIT) with no territory or
  use-policy language count as ``strong``; only a strong match may promote a
  registry entry to ``verified``.
* Anything it does not recognize is ``unknown``. An unknown license is never
  treated as permissive.
* Territory and use-policy wording is flagged, never interpreted: the text has
  to be read by a person before such a license counts as permitted.

Standard library only; no network, no model.
"""
from __future__ import annotations

import hashlib
import re

# Signatures of known licenses. Each entry: id, display name, commercial-use
# answer, list of lowercase phrases that must all appear. Order does not
# matter: more than one hit is reported as "multiple" rather than guessed.
_SIGNATURES = [
    ("Apache-2.0", "Apache 2.0", "yes", ["apache license", "version 2.0"]),
    ("MIT", "MIT", "yes", ["permission is hereby granted, free of charge"]),
    ("CC-BY-NC-4.0", "CC-BY-NC 4.0", "no", ["noncommercial"]),
    ("Gemma", "Gemma terms", "unknown", ["gemma terms of use"]),
    ("Tencent-HY-Community", "Tencent HY Community License", "unknown",
     ["tencent", "community license"]),
    ("Llama-Community", "Llama Community License", "unknown",
     ["llama", "community license"]),
]

# Only these ids can be strong: they grant commercial use without a separate
# use policy. Community and custom licenses always need a human read.
_PERMISSIVE_IDS = {"Apache-2.0", "MIT"}

# Region names whose presence in a license signals a territory clause
# (the earlier Hy-MT2 statement was an EU exclusion). Mapped to short codes.
_REGIONS = {
    "european union": "EU",
    "united kingdom": "UK",
    "south korea": "KR",
}

# Phrases that signal a separate use policy or limits on how output is used.
_USE_POLICY = re.compile(
    r"acceptable use policy|prohibited use|use restrictions|use policy",
    re.IGNORECASE,
)


def sha256_text(text: str) -> str:
    """Hash the text so a learned record names exactly which text it read."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def classify(text: str) -> dict:
    """Return license fields detected in ``text``.

    Keys: ``id``, ``name``, ``commercial_use`` (yes/no/unknown),
    ``territory_excluded`` (list of region codes, [] for none found, None when
    the license is unknown), ``output_restrictions`` (none/unknown/flag text),
    ``strong`` (bool) and ``flags`` (list of human-readable notes).
    """
    lowered = " ".join(text.lower().split())
    flags: list[str] = []

    # An empty or whitespace-only file proves nothing about the license.
    if not lowered:
        return _unknown(["license text is empty"])

    hits = [sig for sig in _SIGNATURES if all(p in lowered for p in sig[3])]
    # The CC phrase "noncommercial" may appear inside other licenses' text;
    # only count it when no other signature matched, or when it is the
    # Creative Commons text itself.
    if len(hits) > 1:
        hits = [h for h in hits if h[0] != "CC-BY-NC-4.0" or "creative commons" in lowered]

    # Nothing recognized: report unknown rather than guessing permissive.
    if not hits:
        return _unknown(["license text not recognized"])

    # Two different licenses in one file (for example a NOTICE that quotes a
    # second license): refuse to pick one.
    if len(hits) > 1:
        names = ", ".join(h[1] for h in hits)
        return _unknown([f"several license texts found: {names}"], name=f"multiple: {names}")

    lic_id, name, commercial, _ = hits[0]
    regions = sorted({code for phrase, code in _REGIONS.items() if phrase in lowered})
    # Region names inside a license mean a territory clause may exist; the
    # codes are recorded and the match stops being strong.
    if regions:
        flags.append(f"territory wording found ({', '.join(regions)}); read the text")

    output = "none" if lic_id in _PERMISSIVE_IDS else "unknown"
    # A use policy limits use beyond the grant; record it and require a read.
    if _USE_POLICY.search(lowered):
        output = "use policy mentioned; read the text"
        flags.append("use-policy wording found; read the text")

    # Non-commercial licenses carry their restriction in the name itself.
    if lic_id == "CC-BY-NC-4.0":
        output = "non-commercial use only"

    strong = lic_id in _PERMISSIVE_IDS and not flags
    return {
        "id": lic_id,
        "name": name,
        "commercial_use": commercial,
        "territory_excluded": regions,
        "output_restrictions": output,
        "strong": strong,
        "flags": flags,
    }


def _unknown(flags: list[str], name: str = "unknown") -> dict:
    """Build the result for text that cannot be classified safely."""
    return {
        "id": None,
        "name": name,
        "commercial_use": "unknown",
        "territory_excluded": None,
        "output_restrictions": "unknown",
        "strong": False,
        "flags": flags,
    }
