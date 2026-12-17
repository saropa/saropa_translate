"""Per-machine storage for learned license evidence and the user's model choice.

Why outside the repo: the choice and the learned evidence describe one
machine and one user (plan 11: per machine, ``%LOCALAPPDATA%\\saropa-translate\\``).
Keeping them out of tracked files means a choice never lands in a commit and
tests can point the whole store at a temp folder.

Resolution order for the folder: an explicit path (``--settings-dir``), then
``SAROPA_TRANSLATE_SETTINGS_DIR``, then the derived default of
``hub.settings.paths.default_root`` (a non-system drive when one exists). Everything this module writes goes into the
``models`` subfolder of that location.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from pathlib import Path
import data_paths  # noqa: E402 - scripts/.shared: the single data-root definition
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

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
    # One definition of the default root (a non-system drive when one exists): data_paths loads it without the hub package.
    return data_paths.hub_root() / "models"


def _read_json(path: Path, default: dict) -> dict:
    """Load a JSON object, or ``default`` when the file does not exist.

    A file that exists but does not parse raises: silently starting from an
    empty store would drop the user's choice and learned evidence.
    """
    # Absent file is the first-run state.
    if not path.is_file():
        return default
    data = safe_read.read_json(path, "model_settings._read_json", encoding="utf-8")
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


def load_previous_selection(folder: Path) -> dict | None:
    """The global choice that was replaced by the last ``make_default``, or None.

    Kept for the Engines page's Go back button (plans/history/2026.12/2026.12.13/engine_upgrade.md B7).
    """
    return _read_json(folder / SELECTION_FILE, {}).get("previous_selection")


def make_default(folder: Path, model_id: str, tag: str, quant: str | None,
                 chosen_on: str, tier: str, *, auto_tag: str | None = None) -> tuple[dict, dict | None]:
    """Store a new global choice and remember the one it replaces; returns ``(new, previous)``.

    Why not ``save_selection`` alone: the upgrade flow promises one-click
    rollback, so the replaced choice must survive the write. Choosing the
    model that is already the default keeps the remembered one unchanged
    (a repeat click must not erase the way back).

    *auto_tag* is the model the tool used when nobody had chosen one (the
    card-size choice). It is remembered as ``{"auto": true, ...}``, and Go
    back then removes the stored choice so the card-size choice applies again.
    """
    data = _read_json(folder / SELECTION_FILE, {})
    current = data.get("selection")
    previous = data.get("previous_selection")
    # Only a real change moves the current choice into the rollback slot.
    if current and current.get("version") != tag:
        previous = current
    # No stored choice yet: remember the automatic one, if the caller knows it.
    elif not current and auto_tag and auto_tag != tag:
        previous = {"model": None, "version": auto_tag, "auto": True}
    selection = _choice(model_id, tag, quant, chosen_on, tier)
    _write_json(folder / SELECTION_FILE, {**data, "schema": SCHEMA, "selection": selection,
                                          "previous_selection": previous})
    return selection, previous


class DefaultChanged(Exception):
    """The stored default is no longer the one the caller's click set, so going back would overwrite a newer choice.

    Fields: ``expected`` is the tag the caller expected to find stored.
    """

    def __init__(self, expected: str):
        super().__init__(expected)
        self.expected = expected


def _same_tag(stored: str | None, expect: str) -> bool:
    """Whether the stored default is the tag the caller expected (whitespace trimmed on both sides).

    Registry tags (``qwen3.5:9b``) are case-insensitive, so they compare without case. A digest-style
    tag (``name@sha256:...``) names one exact blob, so it compares exactly after the trim. An empty
    expectation never matches: it names nothing, so it must not pass against "no stored default"
    (both empty), which would let an Undo with a lost tag overwrite a state it never saw.
    """
    wanted = (expect or "").strip()
    have = (stored or "").strip()
    if not wanted or not have:
        return False
    if "@sha256:" in wanted or "@sha256:" in have:
        return have == wanted
    return have.lower() == wanted.lower()


def go_back(folder: Path, *, expect: str | None = None) -> tuple[dict, dict] | None:
    """Swap the global choice with the remembered one; returns ``(restored, now_previous)`` or None.

    Swapped rather than dropped, so a second Go back returns to the newer
    model. None when nothing is remembered (no Make default happened yet).

    *expect* is the tag the caller's own Make Default stored (Setup's Undo). Fix: Undo swapped
    whatever default was stored at that moment, so after another window or the command line chose a
    third model, Undo silently replaced that newer choice. When *expect* is given and the stored
    choice is not that tag (whitespace trimmed; case ignored except for digest tags; see ``_same_tag``), nothing is written and ``DefaultChanged`` is
    raised. Without *expect* the behavior is unchanged.
    """
    data = _read_json(folder / SELECTION_FILE, {})
    previous = data.get("previous_selection")
    # Nothing remembered: there is no way back to offer.
    if not previous:
        return None
    current = data.get("selection")
    # The default moved on since the caller's click: refuse before writing anything.
    if expect is not None and not _same_tag((current or {}).get("version"), expect):
        raise DefaultChanged(expect)
    # The remembered state was "nobody chose": restoring it removes the stored choice.
    restored = None if previous.get("auto") else previous
    _write_json(folder / SELECTION_FILE, {**data, "schema": SCHEMA, "selection": restored,
                                          "previous_selection": current})
    return previous, current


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
    """Route one language to its own model and version (WS17 task 7); returns what was stored.

    The choice it replaces is kept in the undo journal (:func:`last_locale_undo` names it), so the screen can offer
    Undo instead of asking first (UI plan 6b and 9.8).
    """
    key = _locale_key(locale)
    data = _read_json(folder / SELECTION_FILE, {})
    # Fix (review): read before the change is written, so a damaged journal stops the change instead of
    # leaving it made with no record (the screen would then offer an Undo naming an older change).
    record = _read_journal(folder)
    per_locale = dict(data.get("per_locale", {}))
    before = per_locale.get(key)
    per_locale[key] = _choice(model_id, tag, quant, chosen_on, tier)
    _write_json(folder / SELECTION_FILE, {**data, "schema": SCHEMA, "per_locale": per_locale})
    _journal(folder, key, before, per_locale[key], record)
    return per_locale[key]


def clear_locale_selection(folder: Path, locale: str) -> bool:
    """Send a language back to the global model; True when a per-language choice was removed (journaled for Undo)."""
    key = _locale_key(locale)
    data = _read_json(folder / SELECTION_FILE, {})
    per_locale = dict(data.get("per_locale", {}))
    # Nothing set for that language: it already follows the global model.
    if key not in per_locale:
        return False
    # Read before the write, as in save_locale_selection: no change without its Undo record.
    record = _read_journal(folder)
    before = per_locale.pop(key)
    _write_json(folder / SELECTION_FILE, {**data, "schema": SCHEMA, "per_locale": per_locale})
    _journal(folder, key, before, None, record)
    return True


# The undo journal of per-language choices (UI plan 9.8): beside the selection file, the newest few changes only.
UNDO_FILE = "locale_undo.json"
UNDO_KEEP = 20
# Why an Undo refused (the CLI words each one).
UNDO_UNKNOWN, UNDO_ALREADY, UNDO_CHANGED = "unknown", "already", "changed"


def _read_journal(folder: Path) -> dict:
    """The undo journal (empty when there is none); ValueError when it is damaged.

    A journal whose ``entries`` is not a list is damage too: read as empty, the next change would write over
    the record of every earlier one.
    """
    record = _read_json(folder / UNDO_FILE, {})
    if not isinstance(record.get("entries", []), list):
        raise ValueError(f"{folder / UNDO_FILE}: entries is not a list")
    return record


def _journal(folder: Path, locale: str, before: dict | None, after: dict | None,
             record: dict | None = None) -> str:
    """Record one per-language change (the choice before and after it) and return its id.

    The selection file holds only the current choice, so without this record the choice a change replaced would
    be lost and no Undo could put it back. Kept to the newest UNDO_KEEP entries so the file stays small.
    *record* is the journal as the caller read it before its write (read here when not given).
    """
    record = _read_journal(folder) if record is None else record
    entries = [e for e in record.get("entries", []) if isinstance(e, dict)]
    change_id = uuid.uuid4().hex[:12]
    entries.append({"id": change_id, "locale": locale, "before": before, "after": after, "undone": False})
    _write_json(folder / UNDO_FILE, {"schema": "locale-undo.v1", "entries": entries[-UNDO_KEEP:]})
    return change_id


def last_locale_undo(folder: Path) -> str | None:
    """The id of the newest per-language change, for the command that made it to name (None when there is none)."""
    entries = _read_json(folder / UNDO_FILE, {}).get("entries", [])
    return entries[-1].get("id") if entries and isinstance(entries[-1], dict) else None


def undo_locale_change(folder: Path, change_id: str) -> tuple[str | None, str | None]:
    """Put back the per-language choice change *change_id* replaced: ``(refusal or None, locale or None)``.

    Refused when the id is not in the journal (UNDO_UNKNOWN), was undone before (UNDO_ALREADY), or the language's
    choice is no longer what that change left (UNDO_CHANGED): a newer change owns it, and Undo never writes over it.
    """
    # A damaged journal raises (ValueError) rather than reading as "unknown change": the caller says it is damaged.
    record = _read_journal(folder)
    entries = [e for e in record.get("entries", []) if isinstance(e, dict)]
    entry = next((e for e in entries if e.get("id") == change_id), None)
    # A record without a language name (hand-edited or damaged) cannot say what to put back.
    if entry is None or not isinstance(entry.get("locale"), str):
        return UNDO_UNKNOWN, None
    locale = entry.get("locale")
    if entry.get("undone"):
        return UNDO_ALREADY, locale
    data = _read_json(folder / SELECTION_FILE, {})
    per_locale = dict(data.get("per_locale", {}))
    # The guard: the language still holds exactly what the change left (None: still no choice of its own).
    if per_locale.get(locale) != entry.get("after"):
        return UNDO_CHANGED, locale
    if entry.get("before") is None:
        per_locale.pop(locale, None)
    else:
        per_locale[locale] = entry["before"]
    _write_json(folder / SELECTION_FILE, {**data, "schema": SCHEMA, "per_locale": per_locale})
    entry["undone"] = True
    _write_json(folder / UNDO_FILE, {"schema": "locale-undo.v1", "entries": entries})
    return None, locale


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
