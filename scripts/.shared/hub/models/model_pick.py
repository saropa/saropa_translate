"""Which Ollama model the tool uses when nothing else says: one source of truth (plans/history/2026.12/2026.12.13/engine_upgrade.md B2).

Why this module: the old pipeline (``i18n/qwen_engine.py``) kept its own fixed
list of qwen3 sizes, and the hub runner read the model table's choice, so the
two could disagree and neither knew about newer models. Both now read the
model registry (``model_registry.json``) through the functions here.

Order of the choice, first match wins:

1. ``SAROPA_QWEN_MODEL`` (a pin in the shell; the old pipeline's override);
2. the stored model table choice (``translate.py models choose`` or the
   Engines page's Make default, ``model_settings.save_selection``), when it
   names an Ollama model;
3. the registry's latest family generation with a version that fits the card's memory, and in it the
   largest version that fits (``model_choice.best``); the smallest model when none fits;
4. no card read (or none present): the same rule with the assumed size of ``no_gpu_default``.

Step 3 is derived from the registry (decision D7: no hand-kept ladder), and the Engines upgrade
check uses the same function, so the two cannot disagree. Picking a model never
downloads, starts or contacts anything: this module only reads JSON files.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

# Imported both ways: as ``hub.models.model_pick`` (hub code, qwen_engine) and
# flat next to ``models_cli`` (which puts this folder on sys.path).
try:
    from hub.models import model_choice, model_registry, model_settings
except ImportError:  # pragma: no cover - flat import path
    import model_choice  # type: ignore[no-redef]
    import model_registry  # type: ignore[no-redef]
    import model_settings  # type: ignore[no-redef]

PIN_ENV = "SAROPA_QWEN_MODEL"
# Where the choice came from; the status page and the old pipeline's note use these words.
SOURCE_PIN = "pin"
SOURCE_SELECTION = "selection"
SOURCE_CARD = "card"
SOURCE_NO_GPU = "no_gpu"
# The engine id of models this picker may return (the old pipeline talks to Ollama only).
OLLAMA = "ollama"


@dataclass(frozen=True)
class KnownModel:
    """One registry version the old pipeline knows by size and cache stamp.

    Fields:
        tag: the Ollama tag.
        stamp: the cache provenance stamp (``qwen3_8b_local``).
        pull_size: download size text (``~5.2 GB``).
        need_gb: card memory it needs, or None when not known.
    """

    tag: str
    stamp: str
    pull_size: str
    need_gb: float | None

    def as_tuple(self) -> tuple[str, str, str, float]:
        """The old pipeline's row shape ``(tag, stamp, pull size, need)``; unknown need is 0.0."""
        return (self.tag, self.stamp, self.pull_size, self.need_gb or 0.0)


@dataclass(frozen=True)
class Pick:
    """The chosen model and why.

    Fields:
        tag: the Ollama tag to use.
        stamp: its cache provenance stamp.
        pull_size: its download size text (``?`` when unknown).
        note: one plain line saying why (shown by ``qwen_status``).
        source: ``pin``, ``selection``, ``card`` or ``no_gpu``.
        need_gb: card memory it needs, or None.
    """

    tag: str
    stamp: str
    pull_size: str
    note: str
    source: str
    need_gb: float | None = None

    def as_tuple(self) -> tuple[str, str, str, str]:
        """The old pipeline's ``(tag, stamp, pull size, note)`` shape."""
        return (self.tag, self.stamp, self.pull_size, self.note)


def derived_stamp(tag: str) -> str:
    """Cache stamp for a tag the registry has no stamp for (same rule the old pipeline used for pins)."""
    safe = re.sub(r"[^a-z0-9]+", "_", tag.lower()).strip("_")
    return f"{safe}_local"


def _pull_size(version: dict) -> str:
    """``~<size>`` from the registry size text; ``?`` when the size is not known."""
    size = version.get("size")
    # Only a plain "N GB" size is shown with the approximate mark; prose sizes are unknown here.
    if isinstance(size, str) and re.fullmatch(r"\d+(\.\d+)? GB", size.strip()):
        return f"~{size.strip()}"
    return "?"


def known_models(models: list[dict]) -> list[KnownModel]:
    """Every registry version with a cache stamp, in registry order.

    The stamp marks a version the old pipeline may run; without one a tag
    still works through a pin or a selection, with a derived stamp.
    """
    out: list[KnownModel] = []
    for model in models:
        for version in model.get("versions", []):
            # Versions without a tag or a stamp are not runnable by the old pipeline.
            if version.get("tag") and version.get("stamp"):
                need, _source = model_registry.vram_need(version)
                out.append(KnownModel(version["tag"], version["stamp"], _pull_size(version), need))
    return out


def load(registry_path: Path | None = None) -> tuple[list[dict], dict]:
    """``(models, meta)`` from the registry file (the tracked one unless a path is given)."""
    return model_registry.load_registry(registry_path), model_registry.load_meta(registry_path)


def stored_selection(settings_dir: str | Path | None = None) -> dict | None:
    """The model table's global choice, or None when nobody chose one.

    A damaged selection file raises ``ValueError`` (``model_settings``); the
    caller decides whether to stop or say so and go on.
    """
    return model_settings.load_selection(model_settings.settings_dir(settings_dir))


def selection_tag(models: list[dict], selection: dict | None) -> str | None:
    """The Ollama tag of a stored selection, or None when it names no Ollama model.

    Why the engine check: the model table also lists NLLB, which the Ollama
    pipeline cannot run; such a choice is ignored here, not passed to Ollama.
    """
    tag = (selection or {}).get("version")
    # No choice, or a choice without a tag: nothing to use.
    if not isinstance(tag, str) or not tag.strip():
        return None
    model = model_registry.find_model(models, str(selection.get("model") or ""))
    # A model the registry lists under another engine is not an Ollama model.
    if model is not None and model.get("engine") != OLLAMA:
        return None
    return tag.strip()


def default_pick(models: list[dict], meta: dict, *, vram_gb: float | None, selection: dict | None = None,
                 use_pin: bool = True) -> Pick:
    """The tool's model today: ``pick`` with the shell pin read from the environment.

    Why one function: the Engines screen (``hub.cli.engines``) and the Setup check
    (``hub.setup.c15.automatic_pick_tag``) each read ``SAROPA_QWEN_MODEL`` and called ``pick`` on
    their own, so a change to one could make the two screens name different models. Both call
    this. *vram_gb* is the card's total memory (None when no card can be read, which ``pick``
    answers with the registry's no-GPU default; a pin still wins). *use_pin* False ignores the
    pin: the two callers that always did (the model a Make Default replaces, the old-strings
    scan) keep that behavior.
    """
    pin = os.environ.get(PIN_ENV, "").strip() or None if use_pin else None
    return pick(models, meta, vram_gb=vram_gb, selection=selection, pin=pin)


def pick(models: list[dict], meta: dict, *, vram_gb: float | None, selection: dict | None = None,
         pin: str | None = None) -> Pick:
    """The model to use (see the module doc for the order); pure, reads nothing."""
    known = {k.tag: k for k in known_models(models)}
    # 1. A shell pin wins over everything, as it always did.
    if pin and pin.strip():
        tag = pin.strip()
        row = known.get(tag)
        # Known tags keep their recorded stamp and size.
        if row is not None:
            return Pick(tag, row.stamp, row.pull_size, f"pinned via {PIN_ENV} ({tag})", SOURCE_PIN, row.need_gb)
        return Pick(tag, derived_stamp(tag), "?", f"pinned via {PIN_ENV} ({tag}, unknown size)", SOURCE_PIN)
    # 2. The stored choice (model table or Make default).
    chosen = selection_tag(models, selection)
    if chosen:
        row = known.get(chosen)
        _model, version = model_registry.find_version(models, chosen)
        need, _source = model_registry.vram_need(version)
        stamp = row.stamp if row else derived_stamp(chosen)
        size = row.pull_size if row else (_pull_size(version) if version else "?")
        return Pick(chosen, stamp, size, f"model table selection ({chosen})", SOURCE_SELECTION, need)
    # 4. No card read (or none present): the same rule as step 3, with the assumed size of the registry's
    # no-GPU default. One literal (the tag) in the registry; its need is the assumed size, so the answer is
    # that model unless a newer family has a version needing no more (then the rule picks that one).
    source = SOURCE_CARD
    # The size the rule fits against; the card's own total stays in vram_gb for the notes.
    usable = vram_gb
    if vram_gb is None or vram_gb <= 0:
        assumed = known.get(str(meta.get("no_gpu_default") or ""))
        # A registry without a usable no-GPU default is a registry defect: raise rather than guess.
        if assumed is None or assumed.need_gb is None:
            raise ValueError("registry no_gpu_default names no runnable model with a known need")
        vram_gb = usable = assumed.need_gb
        source = SOURCE_NO_GPU
        note = "no NVIDIA GPU detected — using the registry's assumed no-GPU card size"
    else:
        note = None
        # Fix: the rule compared a model's need with the card's TOTAL memory, but the load needs it free
        # (plus headroom) and the desktop holds part of it, so a model the PC could not load was picked.
        # Only a real card reading is reduced; the no-GPU size above is already a model's own need.
        usable = model_choice.usable_gb(vram_gb)
    # 3. The newest generation that fits, its largest version (one rule, shared with the upgrade check).
    best = model_choice.best(models, usable)
    if best is not None:
        row = known[best.tag]
        return Pick(row.tag, row.stamp, row.pull_size,
                    note or f"GPU {vram_gb:.1f} GB VRAM → {row.tag} (needs ~{row.need_gb:.1f} GB)", source, row.need_gb)
    # None fits: the smallest, with the reason said.
    least = model_choice.smallest(models)
    if least is None:
        raise ValueError("registry lists no runnable model (a version with a tag, a stamp and vram_need_gb)")
    row = known[least.tag]
    return Pick(row.tag, row.stamp, row.pull_size,
                f"GPU {vram_gb:.1f} GB VRAM below smallest requirement — using {row.tag}", source, row.need_gb)
