"""Bridge between the setup checks and the hub settings library (C15, WS07).

Why: the checks read a small settings shape (``paths``, ``model.tag``,
``engines_needing_keys``, ``storage_recommendation``; see ``checks``) and
setting fixes write through one ``settings_writer(key, value)``. Now that
C15 is merged, ``setup`` reads the real hub settings and writes setting
fixes as C15 change requests (validated, atomic, with a history record)
instead of asking for a hand-made settings file.

Mapping, one place:

* ``paths.root``: the hub root (``hub.settings.hub_root``).
* ``paths.cache``: ``shared.storage.cache`` when set.
* ``model.tag``: the stored model selection's version tag (``hub.models``).
* ``engines_needing_keys``: the selected model when the registry says it
  needs a key.
* ``storage_recommendation``: the ``recommendation`` of a WS18 storage
  report, when one is passed.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from hub.settings import APPLIED, UNCHANGED, apply_change, hub_root, view
from hub.settings import models_bridge

# The setup keys a fix may write, and the C15 path each maps to.
WRITABLE = {"paths.cache": "shared.storage.cache"}
# The history record's reason for every setting a setup fix writes.
REASON = "setup fix (clicked)"


class SettingRefused(RuntimeError):
    """The settings library did not apply a setup fix's change (``apply`` logs it as failed)."""


def settings_from_hub(root: Path | None = None, storage_report: dict | None = None) -> dict:
    """The setup settings shape built from the C15 view under *root*."""
    base = hub_root(root)
    shared = view(base)["shared"]
    out: dict = {"paths": {"root": str(base)}}
    cache = (shared.get("storage") or {}).get("cache")
    # An explicit cache folder in the hub settings overrides root/cache.
    if cache:
        out["paths"]["cache"] = str(cache)
    selection = shared.get("model_selection") or {}
    # The selection stores the model id and its version tag (what Ollama pulls).
    if selection.get("version"):
        out["model"] = {"tag": selection["version"]}
        # Only a selected cloud engine needs its key checked.
        if selection.get("model") in models_bridge.keyed_engines():
            out["engines_needing_keys"] = [selection["model"]]
    rec = (storage_report or {}).get("recommendation")
    # The WS18 storage report's recommendation (C10), when the user passed one.
    if isinstance(rec, dict):
        out["storage_recommendation"] = rec
    return out


def settings_writer(root: Path | None = None, *, actor: str = "cli") -> Callable[[str, object], None]:
    """A ``settings_writer`` for ``SetupContext`` that writes C15 change requests."""
    base = hub_root(root)

    def write(key: str, value: object) -> None:
        """Apply one setting fix; raise SettingRefused unless C15 applied it."""
        path = WRITABLE.get(key)
        # Only keys with a C15 home can be written; anything else is a bug in a check.
        if path is None:
            raise SettingRefused(f"no C15 path for {key}")
        result = apply_change({"scope": "shared", "path": path, "value": value,
                               "reason": REASON}, base, actor=actor)
        # Invalid, refused or not approved: nothing was written. Unchanged means
        # the value is already there, which is what the fix wanted.
        if result.status not in (APPLIED, UNCHANGED):
            raise SettingRefused(f"{path}: {result.status}")

    return write
