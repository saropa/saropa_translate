"""Model selection through ``hub.models`` (WS17), as contract C15 requires.

The model choice is stored by ``hub/models/model_settings.py`` in
``<root>/models/selection.json``; the settings library never writes that
file itself. ``hub/models`` is imported flat (its modules import each other
by bare name), so its folder goes on ``sys.path`` on first use only.
"""
from __future__ import annotations

import datetime as _dt
import sys
from pathlib import Path

_MODELS_DIR = Path(__file__).resolve().parents[1] / "models"


def _modules():
    """``(model_settings, model_registry, model_rank)``, imported on first use."""
    # Added once: the models package is a flat folder, not an importable package.
    if str(_MODELS_DIR) not in sys.path:
        sys.path.insert(0, str(_MODELS_DIR))
    import model_rank  # noqa: PLC0415 - flat module, needs the path above
    import model_registry  # noqa: PLC0415
    import model_settings  # noqa: PLC0415
    return model_settings, model_registry, model_rank


def models_folder(root: Path) -> Path:
    """``<root>/models``: the folder model_settings uses under this root."""
    model_settings, _, _ = _modules()
    return model_settings.settings_dir(root)


def read(root: Path) -> dict:
    """The stored selection, or an empty object when none is chosen."""
    model_settings, _, _ = _modules()
    return model_settings.load_selection(models_folder(root)) or {}


def read_per_language(root: Path) -> dict:
    """The saved model per language (``per_locale``), or an empty object; the settings catalog reports it."""
    model_settings, _, _ = _modules()
    return model_settings.load_locale_selections(models_folder(root))


def check(value: dict, root: Path) -> tuple[list[str], dict | None]:
    """Problems with a requested selection, and the resolved model and version.

    Returns ``(problems, resolved)``; *resolved* is ``{"model", "version",
    "quant", "tier"}`` when valid. The rules are those of ``models.py
    choose``: known id, a version with a known tag, and a license tier that
    is not ``excluded``.
    """
    model_settings, model_registry, model_rank = _modules()
    folder = models_folder(root)
    view = model_registry.build_view(model_registry.load_registry(), model_settings.load_learned(folder),
                                     model_settings.load_installed(folder))
    model = model_registry.find_model(view, value["model"])
    # Unknown ids are refused with the list of valid ones.
    if model is None:
        ids = ", ".join(m["id"] for m in view)
        return [f"shared.model_selection.model: unknown model {value['model']!r}; known: {ids}"], None
    wanted = value["version"].lower()
    version = next((v for v in model["versions"] if (v.get("tag") or "").lower() == wanted), None)
    # Only versions with a known tag can be loaded by an engine.
    if version is None:
        tags = ", ".join(v["tag"] for v in model["versions"] if v.get("tag")) or "none known"
        return [(f"shared.model_selection.version: {model['id']} has no version {value['version']!r}; "
                 f"known: {tags}")], None
    tier, reasons = model_rank.assess(model, value.get("use", "commercial"), value.get("territory"))
    # Forbidden uses are refused outright, as in models.py choose.
    if tier == "excluded":
        return [f"shared.model_selection: {model['id']} is excluded ({'; '.join(reasons)})"], None
    return [], {"model": model["id"], "version": version["tag"], "quant": version.get("quant"), "tier": tier}


def write(root: Path, resolved: dict, today: _dt.date) -> dict:
    """Store the selection through model_settings; returns what was stored."""
    model_settings, _, _ = _modules()
    return model_settings.save_selection(models_folder(root), resolved["model"], resolved["version"],
                                         resolved["quant"], today.isoformat(), resolved["tier"])


def keyed_engines() -> list[str]:
    """Model ids whose registry entry says ``needs_key`` (cloud engines, WS17)."""
    _, model_registry, _ = _modules()
    # Entries without the field are local models and take no key.
    return [m["id"] for m in model_registry.load_registry() if m.get("needs_key")]
