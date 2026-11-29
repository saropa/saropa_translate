"""Per-machine storage for learned license evidence and the user's model choice.

Why outside the repo: the choice and the learned evidence describe one
machine and one user (plan 11: per machine, ``%LOCALAPPDATA%\\saropa-translate\\``).
Keeping them out of tracked files means a choice never lands in a commit and
tests can point the whole store at a temp folder.

Resolution order for the folder: an explicit path (``--settings-dir``), then
``SAROPA_TRANSLATE_SETTINGS_DIR``, then ``%LOCALAPPDATA%\\saropa-translate``,
then ``~/.saropa-translate``. Everything this module writes goes into the
``models`` subfolder of that location.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

SETTINGS_ENV = "SAROPA_TRANSLATE_SETTINGS_DIR"
SELECTION_FILE = "selection.json"
LEARNED_FILE = "learned.json"
LICENSE_DIR = "licenses"
SCHEMA = 1
# Locale codes accepted for per-language choices (language, then subtags such as zh-TW).
LOCALE_PATTERN = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")


def settings_dir(explicit: str | os.PathLike | None = None) -> Path:
    """Return the ``models`` settings folder (not created here)."""
    # A path given on the command line overrides every default.
    if explicit:
        return Path(explicit) / "models"
    env = os.environ.get(SETTINGS_ENV, "").strip()
    # The environment override is how tests and other tools redirect storage.
    if env:
        return Path(env) / "models"
    local = os.environ.get("LOCALAPPDATA", "").strip()
    # Windows per-user application data, as plan section 11 specifies.
    if local:
        return Path(local) / "saropa-translate" / "models"
    return Path.home() / ".saropa-translate" / "models"


def _read_json(path: Path, default: dict) -> dict:
    """Load a JSON object, or ``default`` when the file does not exist.

    A file that exists but does not parse raises: silently starting from an
    empty store would drop the user's choice and learned evidence.
    """
    # Absent file is the first-run state.
    if not path.is_file():
        return default
    data = json.loads(path.read_text(encoding="utf-8"))
    # A non-object top level is damage, not an empty store.
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return data


def _write_json(path: Path, data: dict) -> None:
    """Write JSON atomically so a crash never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        # Remove the temp file on any failure so no stray files accumulate.
        Path(tmp).unlink(missing_ok=True)
        raise


def load_selection(folder: Path) -> dict | None:
    """Return the stored selection, or None when the user has not chosen."""
    data = _read_json(folder / SELECTION_FILE, {})
    return data.get("selection")


def _choice(model_id: str, tag: str, quant: str | None, chosen_on: str, tier: str) -> dict:
    """One stored choice; the global and the per-language choices share this shape."""
    return {"model": model_id, "version": tag, "quant": quant,
            "chosen_on": chosen_on, "tier_at_choice": tier}


def save_selection(folder: Path, model_id: str, tag: str, quant: str | None,
                   chosen_on: str, tier: str) -> dict:
    """Store the user's global model and version choice; returns what was stored.

    Per-language choices in the same file are kept: changing the global
    model must not drop a language the user routed to another model.
    """
    data = _read_json(folder / SELECTION_FILE, {})
    selection = _choice(model_id, tag, quant, chosen_on, tier)
    _write_json(folder / SELECTION_FILE, {**data, "schema": SCHEMA, "selection": selection})
    return selection


def _locale_key(locale: str) -> str:
    """Validate a locale code and return its stored (lowercase) form.

    Lowercase so ``zh-TW`` and ``zh-tw`` name one setting; the pattern keeps
    path separators and other junk out of the settings file.
    """
    # A plain BCP 47 style code only: language, then optional subtags.
    if not isinstance(locale, str) or not LOCALE_PATTERN.fullmatch(locale.strip()):
        raise ValueError("locale must be a code such as de or zh-TW")
    return locale.strip().lower()


def load_locale_selections(folder: Path) -> dict:
    """Return the per-language choices (locale -> choice); empty when none is set."""
    return dict(_read_json(folder / SELECTION_FILE, {}).get("per_locale", {}))


def save_locale_selection(folder: Path, locale: str, model_id: str, tag: str, quant: str | None,
                          chosen_on: str, tier: str) -> dict:
    """Route one language to its own model and version (WS17 task 7); returns what was stored."""
    key = _locale_key(locale)
    data = _read_json(folder / SELECTION_FILE, {})
    per_locale = dict(data.get("per_locale", {}))
    per_locale[key] = _choice(model_id, tag, quant, chosen_on, tier)
    _write_json(folder / SELECTION_FILE, {**data, "schema": SCHEMA, "per_locale": per_locale})
    return per_locale[key]


def clear_locale_selection(folder: Path, locale: str) -> bool:
    """Send a language back to the global model; True when a per-language choice was removed."""
    key = _locale_key(locale)
    data = _read_json(folder / SELECTION_FILE, {})
    per_locale = dict(data.get("per_locale", {}))
    # Nothing set for that language: it already follows the global model.
    if key not in per_locale:
        return False
    del per_locale[key]
    _write_json(folder / SELECTION_FILE, {**data, "schema": SCHEMA, "per_locale": per_locale})
    return True


def selection_for_locale(folder: Path, locale: str) -> dict | None:
    """The model a language uses: its own choice, else the global one, else None.

    The result carries ``applies``: ``"locale"`` for a per-language choice,
    ``"global"`` when the language follows the global selection (the default
    for every language).
    """
    key = _locale_key(locale)
    data = _read_json(folder / SELECTION_FILE, {})
    own = data.get("per_locale", {}).get(key)
    # A per-language choice wins over the global one.
    if own:
        return {**own, "locale": key, "applies": "locale"}
    selection = data.get("selection")
    # No language choice: the global model applies, if the user chose one.
    if selection:
        return {**selection, "locale": key, "applies": "global"}
    return None


def load_learned(folder: Path) -> dict:
    """Return learned evidence keyed by model id (empty dict when none)."""
    return _read_json(folder / LEARNED_FILE, {"schema": SCHEMA, "models": {}}).get("models", {})


def load_installed(folder: Path) -> dict:
    """Return the installed-model snapshot from the last learn (tag -> info)."""
    return _read_json(folder / LEARNED_FILE, {}).get("installed", {})


def save_installed(folder: Path, installed: dict, store: str, seen_on: str) -> None:
    """Replace the installed-model snapshot with the result of a fresh scan.

    Replaced, not merged: a model removed from the store must stop showing
    as installed.
    """
    data = _read_json(folder / LEARNED_FILE, {"schema": SCHEMA, "models": {}})
    data["installed"] = installed
    data["installed_scan"] = {"store": store, "seen_on": seen_on}
    _write_json(folder / LEARNED_FILE, data)


def add_evidence(folder: Path, model_id: str, evidence: dict, text: str) -> dict:
    """Record one license read for ``model_id`` and keep a copy of its text.

    The text copy is named by its hash, so the evidence always points at the
    exact bytes that were classified, even if the source changes later. A
    repeat of the same source and hash replaces the earlier record instead of
    piling up duplicates.
    """
    lic_dir = folder / LICENSE_DIR
    lic_dir.mkdir(parents=True, exist_ok=True)
    copy = lic_dir / f"{evidence['sha256']}.txt"
    # Same hash means same text; no need to rewrite it.
    if not copy.exists():
        copy.write_text(text, encoding="utf-8")
    evidence = {**evidence, "text_copy": str(copy)}
    data = _read_json(folder / LEARNED_FILE, {"schema": SCHEMA, "models": {}})
    models = data.setdefault("models", {})
    items = [e for e in models.get(model_id, [])
             if not (e.get("source_ref") == evidence["source_ref"] and e.get("sha256") == evidence["sha256"])]
    items.append(evidence)
    models[model_id] = items
    _write_json(folder / LEARNED_FILE, data)
    return evidence
