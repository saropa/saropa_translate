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
* ``model.tag``: the stored model selection's version tag (``hub.models``), or the automatic
  pick's tag with ``model.automatic`` True when nothing is stored.
* ``engines_needing_keys``: the selected model when the registry says it
  needs a key.
* ``storage_recommendation``: the ``recommendation`` of a WS18 storage
  report, when one is passed.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from hub.settings import APPLIED, UNCHANGED, apply_change, hub_root, view
from hub.models import model_pick
from hub.settings import models_bridge

# The setup keys a fix may write, and the C15 path each maps to.
WRITABLE = {"paths.cache": "shared.storage.cache"}
# The history record's reason for every setting a setup fix writes.
REASON = "setup fix (clicked)"


class SettingRefused(RuntimeError):
    """The settings library did not apply a setup fix's change (``apply`` logs it as failed)."""


def automatic_pick(base: Path) -> dict | None:
    """The automatic pick and why: ``{"tag", "source", "card_gb", "need_gb"}``, or None when nothing can be picked.

    Why: with no selection.json the tool still runs a model (``model_pick.pick``: pin, else the
    largest ladder size that fits the card). The setup check reported "no model chosen" while
    that model was in use, and then could not say why that model. Read only: reads the registry and
    the card (nvidia-smi) once and writes nothing, never selection.json. ``source`` is the
    ``model_pick`` source word (``card``, ``no_gpu``, ``pin``); ``card_gb`` is None when no card was
    read; ``need_gb`` is None when the registry has no size for the tag.
    """
    from hub.engines import upgrade  # noqa: PLC0415
    from hub.pc_profile import collect  # noqa: PLC0415
    from hub.pc_profile.live import SystemResources  # noqa: PLC0415

    try:
        models, meta = model_pick.load(None)
        card = upgrade.read_card(SystemResources(collect.default_context()))
        # The same function the Engines screen calls (pin from the environment, then selection, then the
        # card), so the two screens cannot name different models. An unreadable card gives total_gb None:
        # pick answers with the registry's no-GPU default, or the pin when one is set.
        picked = model_pick.default_pick(models, meta, vram_gb=card.total_gb)
        if not picked.tag:
            return None
        return {"tag": picked.tag, "source": picked.source, "card_gb": card.total_gb, "need_gb": picked.need_gb}
    except Exception:  # noqa: BLE001 - an unreadable registry or card must leave the old none_selected answer
        return None


def automatic_pick_tag(base: Path) -> str | None:
    """The tag of ``automatic_pick`` (None when nothing can be picked)."""
    picked = automatic_pick(base)
    return picked["tag"] if picked else None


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
    # Fix: no stored selection used to mean "no model" although the tool runs its automatic pick.
    # Use the same pick as the Engines screen so the check reaches the installed/missing branches;
    # only when nothing can be picked does the check keep asking the user to choose.
    automatic = False
    if not selection.get("version"):
        picked = automatic_pick(base)
        auto = picked["tag"] if picked else None
        if auto:
            selection = {**selection, "version": auto}
            # A shell pin (SAROPA_QWEN_MODEL) outranks any stored default, so Make Default could not change the
            # model in use: the tag is checked, but no "automatic pick" note or button is offered for it.
            automatic = not os.environ.get(model_pick.PIN_ENV, "").strip()
    # The selection stores the model id and its version tag (what Ollama pulls).
    if selection.get("version"):
        out["model"] = {"tag": selection["version"]}
        # The tag came from the automatic pick, not a stored choice: the check says so and offers Make Default.
        if automatic:
            out["model"]["automatic"] = True
            # Why this model, for the note: the card's size against the model's need (None when not known).
            out["model"]["card_gb"] = picked["card_gb"]
            out["model"]["need_gb"] = picked["need_gb"]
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
