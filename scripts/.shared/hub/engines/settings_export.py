"""``engines export-settings``: every engine configuration setting in one JSON file (Setup > Engine, Export Settings).

The content is read through the one settings reader the screens use (``hub.settings.view``), so nothing new is
stored and the file always agrees with the Settings screens:

* ``engine``: every engine setting with its default filled in (model, ports, temperatures, timeouts, step-down,
  llama.cpp fields and so on), and ``engine_saved``: only what the person saved.
* ``model_selection``: the saved default model, and ``per_language_models``: the model chosen per language.
* ``keys``: for each online engine that takes a service access code, only whether a code is present.

Secrets are never written. The access codes themselves live in the key store and are not read here (the settings
view reports presence only), and ``redact`` blanks any field of the engine blocks whose name looks like a secret, so a
future setting named ``api_key`` cannot leak into an export that people attach to bug reports. The file says so in its
``secrets`` field.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path

from hub import settings as hub_settings
from hub.engines import settings as engine_settings
from hub.write.atomic import atomic_write_bytes

SCHEMA = "engines-settings-export.v1"
# Folder under the hub root for files the tool writes for the person to keep or send (next to ``logs``, ``audits``).
EXPORTS_FOLDER = "exports"
FILE_PREFIX = "engine-settings-"
# A field name that holds a secret; matched case-insensitively on the whole name.
# Review fix: "private_key", "access_key", "bearer" and a bare "key" (also "my-key", "key_id") slipped past the first
# pattern. A bare key is matched only as a whole word between separators so "keep_alive" and "keys_note" style names
# are not blanked by accident.
_SECRET_NAME = re.compile(
    r"(api[_-]?key|private[_-]?key|access[_-]?key|bearer|token|secret|password|passwd|credential|auth|(?:^|[_\-\s])key(?:$|[_\-\s]))",
    re.IGNORECASE)
REDACTED = "[redacted]"
SECRETS_NOTE = "No service access codes, tokens or passwords are included; any such field is shown as [redacted]."


def redact(value: object) -> object:
    """A copy of *value* with every secret-looking field blanked, at any depth (lists and objects are walked)."""
    if isinstance(value, Mapping):
        # The check is on the field name, not the value, so an empty secret is blanked too and nothing is guessed.
        return {k: (REDACTED if _SECRET_NAME.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def build(root: Path, *, generated_at: str) -> dict:
    """The export document; raises ``hub.settings.SettingsError`` when the settings file is damaged."""
    view = hub_settings.view(root)
    shared = view.get("shared") or {}
    # The saved block alone (no defaults), so a reader can tell a chosen value from a default.
    saved = hub_settings.stored_section(root, "engine")
    from hub.settings import models_bridge  # noqa: PLC0415 - reads the per-language model choices

    return {
        "schema": SCHEMA,
        "generated_at": generated_at,
        "secrets": SECRETS_NOTE,
        # The shared view holds only what was saved; resolve() lays the defaults under it (what a run really uses).
        "engine": redact(dict(engine_settings.resolve(shared.get("engine")).data)),
        "engine_saved": redact(saved if isinstance(saved, dict) else {}),
        "model_selection": redact(shared.get("model_selection") or {}),
        "per_language_models": redact(models_bridge.read_per_language(root)),
        # Presence only: the view never carries a code, and the status word is all that is copied.
        "keys": [{"engine_id": k.get("engine_id"), "status": k.get("status")} for k in view.get("keys") or []],
    }


def encode(doc: dict) -> bytes:
    """The file's bytes: UTF-8 JSON, two-space indent, non-ASCII kept."""
    return (json.dumps(doc, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def target(root: Path, stamp: str) -> Path:
    """A new file in ``<root>/exports``; a taken name gets a counter, so two exports in one second keep both."""
    base = FILE_PREFIX + stamp.replace("-", "").replace(":", "")
    folder = Path(root) / EXPORTS_FOLDER
    path = folder / (base + ".json")
    number = 2
    while path.exists():
        path = folder / f"{base}-{number}.json"
        number += 1
    return path


def write(root: Path, doc: dict, stamp: str) -> Path:
    """Write *doc* atomically and return its path; raises OSError when the file cannot be written."""
    path = target(root, stamp)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, encode(doc))
    return path
