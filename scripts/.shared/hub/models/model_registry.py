"""Load the candidate-model registry and merge learned license evidence into it.

Why two layers: ``model_registry.json`` (tracked) holds what the plan and docs
state; learned evidence (per machine, ``model_settings``) holds what this
machine actually read. The effective license shown and ranked is the merge,
and the merge only ever moves an entry toward caution unless the learned text
is a strong match for the same license the registry names:

* evidence agrees with the registry and every read is strong -> ``verified``;
* evidence names a different license, an unrecognized text, or several
  licenses -> ``conflicting``;
* a registry entry already ``conflicting`` stays ``conflicting`` until a person
  edits the registry; learned text alone cannot settle a dispute.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

REGISTRY_PATH = Path(__file__).resolve().parent / "model_registry.json"
LOCAL_PREFIX = "local:"


def load_registry(path: Path | None = None) -> list[dict]:
    """Return the registry's model entries (deep copies, safe to modify)."""
    data = safe_read.read_json(path or REGISTRY_PATH, "model_registry.load_registry", encoding="utf-8")
    # A schema bump means fields changed meaning; refuse rather than misread.
    if data.get("schema") != 1:
        raise ValueError(f"unsupported registry schema: {data.get('schema')!r}")
    return copy.deepcopy(data["models"])


# Top-level registry fields the engine upgrade check reads (plans/history/2026.12/2026.12.13/engine_upgrade.md
# B1), with the value used when an older registry file lacks one. One place, so
# the status page, the old pipeline's picker and the tests agree on them.
META_DEFAULTS: dict = {
    "list_date": None,
    "watch": [],
    "default_ladder": [],
    "no_gpu_default": None,
    "trial_locales": [],
    "digest_check": {"proven": False, "note": None},
}


def load_meta(path: Path | None = None) -> dict:
    """Return the registry's top-level upgrade fields (list date, watch list, ladder, digest proof).

    Why separate from ``load_registry``: that returns the model list only, and
    every existing caller relies on that shape. Missing fields take
    ``META_DEFAULTS`` so a registry without them still loads (the check then
    simply has nothing to compare).
    """
    data = safe_read.read_json(path or REGISTRY_PATH, "model_registry.load_meta", encoding="utf-8")
    # Same schema guard as load_registry: a bump means fields changed meaning.
    if data.get("schema") != 1:
        raise ValueError(f"unsupported registry schema: {data.get('schema')!r}")
    return {key: copy.deepcopy(data.get(key, default)) for key, default in META_DEFAULTS.items()}


def find_version(models: list[dict], tag: str) -> tuple[dict, dict] | tuple[None, None]:
    """Return ``(model, version)`` for ``tag``, or ``(None, None)`` when no model lists it.

    Case-insensitive like ``find_by_tag``; the version dict carries the
    upgrade fields (``vram_need_gb``, ``stamp``) the model entry does not.
    """
    for model in models:
        for version in model["versions"]:
            # Ollama tags are case-insensitive in practice.
            if version.get("tag") and version["tag"].lower() == tag.lower():
                return model, version
    return None, None


def vram_need(version: dict | None) -> tuple[float | None, str]:
    """``(gigabytes, source)`` a version needs on the card; ``(None, "unknown")`` when not known.

    The source is ``measured`` or ``estimate`` so the page can say which; a
    malformed or missing block is unknown, never zero (zero would "fit").
    """
    block = (version or {}).get("vram_need_gb")
    # Only a mapping with a positive number counts as known.
    if isinstance(block, dict):
        value = block.get("value")
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            return float(value), str(block.get("source") or "estimate")
    return None, "unknown"


def unknown_license() -> dict:
    """License block for a model nothing has been learned about."""
    return {"name": "unknown", "id": None, "commercial_use": "unknown",
            "territory_excluded": None, "output_restrictions": "unknown",
            "source_url": None, "date_checked": None, "verification": "unverified",
            "notes": "no license text read"}


def find_model(models: list[dict], model_id: str) -> dict | None:
    """Look a model up by id, case-insensitively."""
    for model in models:
        # Ids are typed by users; case should not matter.
        if model["id"].lower() == model_id.lower():
            return model
    return None


def find_by_tag(models: list[dict], tag: str) -> dict | None:
    """Return the model that lists ``tag`` among its versions."""
    for model in models:
        for version in model["versions"]:
            # Ollama tags are case-insensitive in practice.
            if version.get("tag") and version["tag"].lower() == tag.lower():
                return model
    return None


def effective_license(model: dict, evidence: list[dict]) -> dict:
    """Merge the registry license with learned evidence (see module doc)."""
    lic = copy.deepcopy(model["license"])
    lic["evidence"] = evidence
    # Nothing learned: the registry statement stands as written.
    if not evidence:
        return lic
    learned_ids = {e["classification"]["id"] for e in evidence}
    summary = "; ".join(f"{e['source']} {e['date']}: {e['classification']['name']}" for e in evidence)
    lic["notes"] = f"{lic.get('notes') or ''} Learned: {summary}.".strip()

    # A recorded conflict is kept; learned text is attached for the reader.
    if lic["verification"] == "conflicting":
        return lic

    registry_known = lic.get("id") is not None
    # Disagreement: an unrecognized text, two licenses, or a license other
    # than the one the registry names. Never resolved automatically.
    if None in learned_ids or len(learned_ids) > 1 or (registry_known and learned_ids != {lic["id"]}):
        lic["verification"] = "conflicting"
        # The registry's answers no longer stand; show the uncertainty.
        lic["commercial_use"] = "unknown"
        lic["territory_excluded"] = None
        lic["output_restrictions"] = "unknown"
        return lic

    latest = max(evidence, key=lambda e: e["date"])
    found = latest["classification"]
    # Registry had no license (local-only model): adopt the learned name.
    if not registry_known:
        lic["name"] = found["name"]
        lic["id"] = found["id"]
        lic["commercial_use"] = found["commercial_use"]
    # The text's own territory and use-policy findings replace the statement.
    lic["territory_excluded"] = found["territory_excluded"]
    lic["output_restrictions"] = found["output_restrictions"]
    # Only strong reads of the same license verify it; a flagged read keeps
    # the entry unverified so a person reads the text.
    if all(e["classification"]["strong"] for e in evidence):
        lic["verification"] = "verified"
        lic["date_checked"] = latest["date"]
        lic["source_url"] = latest["source_ref"]
    else:
        lic["verification"] = "unverified"
    return lic


def build_view(models: list[dict], learned: dict, installed: dict) -> list[dict]:
    """Return registry entries plus local-only models, each with its
    effective license and per-version ``installed`` flags."""
    view = copy.deepcopy(models)
    known_tags = {v["tag"].lower() for m in view for v in m["versions"] if v.get("tag")}
    for tag, info in sorted(installed.items()):
        # An installed model the registry does not list still has to appear,
        # with an unknown license until its text is learned.
        if tag.lower() in known_tags:
            continue
        view.append({
            "id": LOCAL_PREFIX + tag, "name": tag, "vendor": None, "kind": "installed, not in registry",
            "engine": "ollama", "plan_id": None, "plan_rank": None, "locales": None,
            "fits_gpu": None, "owner_ruling": None, "license": unknown_license(),
            "versions": [{"tag": tag, "tag_verified": True, "quant": None,
                          "size": info.get("size"), "status": "installed"}],
        })
    lowered = {k.lower(): v for k, v in installed.items()}
    for model in view:
        model["license"] = effective_license(model, learned.get(model["id"], []))
        for version in model["versions"]:
            tag = (version.get("tag") or "").lower()
            version["installed"] = tag in lowered
    return view
