"""Translations left behind by an English change: the project check's ``outdated`` warnings (error type A10).

Source: the 2026-11-30 error-type report, type A10 (translation outdated
after the English changed; plan ``plans/history/2026.12/2026.12.13/detect_missed_error_types.md``,
Part 1 check 4). The quality levels (C12) already detect a source change, but
only for texts whose history the hub wrote; a project's own pipeline leaves no
such record. This module keeps its own record, in the tool's data folder, so
every translated text of every checked project is covered.

For each translated text (language file and key) the record holds two short
hashes: the translation, and the English it was last seen beside when the
translation itself changed (or was first seen). On the next check:

* a translation that changed takes the current English as its new anchor:
  it is up to date, whatever happened to the English;
* a translation that did not change while the English moved away from its
  anchor is ``outdated``: one warning row per language, at the key's line.

The first check of a project has no record and reports none; the document
says so (``outdated_tracking``). "It's fine" (an accepted ``text.outdated``
finding for that exact translated text) hides the row, as for short labels.
Detection only: no quality level changes here (C12 open point 8 decides that).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from hub.project_config._io import JsonFileError, read_object, write_json_atomic

from . import kinds as K
from . import store

# The record file, beside the per-file cache.
FILE = "texts.json"
# Bumped when the stored shape changes, so an older record is dropped, not misread.
VERSION = 1
# Hash length in hex: 12 hex (48 bits) per text keeps a 100,000-text record small, and a collision
# only hides one warning until the next change.
HASH_HEX = 12
# found_by of an outdated row: the check's own record, not a validator.
FOUND_BY = "history"
# Values of the document's ``outdated_tracking``.
FIRST_CHECK = "first_check"
TRACKING = "on"
_SEP = "\x1f"


def text_hash(text: str) -> str:
    """Short SHA-256 hash of one text (English or translation)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:HASH_HEX]


def marker(resource: str, path: str, key: str) -> str:
    """The record key of one translated text: resource name, language file, key (U+001F joined)."""
    return _SEP.join((resource, path, key))


def load(hub: Path, project: Path) -> dict | None:
    """The stored record ``{marker: [translation hash, English anchor hash]}``, or None when there is none.

    A damaged or foreign file reads as none: the next check starts a new record (and says so) rather
    than reporting from a record it cannot trust.
    """
    path = store.project_folder(hub, project) / FILE
    try:
        data = read_object(path, label=FILE)
    except (JsonFileError, OSError):
        return None
    if not isinstance(data, dict) or data.get("version") != VERSION or not isinstance(data.get("texts"), dict):
        return None
    return data["texts"]


def save(hub: Path, project: Path, texts: dict) -> None:
    """Replace the record (atomic; OSError goes to the caller)."""
    write_json_atomic(store.project_folder(hub, project) / FILE, {"version": VERSION, "texts": texts})


def judge(history: dict | None, resource: str, path: str, key: str, english: str, value: str,
          out: dict) -> None:
    """Record one translated text in *out* (``hist``) and add an outdated warning when it is one.

    *out* is the file's result from ``catalogs.evaluate``. With *history* None (first check) the
    text is only recorded.
    """
    english_hash, value_hash = text_hash(english), text_hash(value)
    old = history.get(marker(resource, path, key)) if history is not None else None
    # A new text, or a translation that changed, is anchored to the English it now stands beside.
    if not isinstance(old, list) or len(old) != 2 or old[0] != value_hash:
        anchor = english_hash
    else:
        anchor = old[1]
    out["hist"][key] = [value_hash, anchor]
    # Same translation, other English: the translation was made for text that is no longer there.
    if history is not None and anchor != english_hash:
        out["old_findings"].append({"key": key, "kind": K.OUTDATED, "found_by": FOUND_BY, "english": english,
                                    "value": value, "detail": "the English changed since this translation "
                                                              "was last changed"})


def collect(pairs) -> dict:
    """The new record from every judged file (reused files carry their stored ``hist``)."""
    texts: dict = {}
    for pair in pairs:
        for key, hashes in (pair.result.get("hist") or {}).items():
            texts[marker(pair.resource, pair.path, key)] = hashes
    return texts
