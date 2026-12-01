"""The old NLLB engine's model folder, read from disk only (no import of the engine, no load, no download).

Owner rule: no new NLLB runs. Everything here lists folders and reads small JSON files; nothing starts a
model, a package install or a network call. The engine itself (``i18n/nllb_engine.py``) stores its model
in a Hugging Face cache layout::

    <model folder>/models--<org>--<name>/refs/main             (the revision hash)
    <model folder>/models--<org>--<name>/snapshots/<hash>/     (model.bin, config.json, tokenizer files)

``find_model`` understands that layout under the configured folder, and also a folder chosen one or two
levels deeper (the ``models--`` folder, or a snapshot folder), so a person may pick either.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Mapping

# The variable the engine honors first, and the file it keeps a chosen folder in (same name, same
# folder as nllb_engine._config_path, so a folder chosen here is the one the engine reads).
ENV_VAR = "SAROPA_NLLB_MODEL_DIR"
CONFIG_NAME = "nllb_config.txt"
# The model the engine downloads and loads (nllb_engine._NLLB_MODEL_ID). Copied rather than imported:
# importing the engine is slow and sets up runtime state, and this reader must stay side-effect free.
ENGINE_REPO = "JustFrederik/nllb-200-3.3B-ct2-float16"
# Where the engine's own default folder sits under the drive root (nllb_engine._default_model_dir).
DEFAULT_PARTS = ("tools", "meta_nllb")

# Files that show a snapshot holds usable weights: CTranslate2 writes model.bin; a Transformers copy
# writes safetensors or pytorch_model*.bin.
_CT2_WEIGHTS = "model.bin"
_HF_WEIGHTS = ("model.safetensors", "model.safetensors.index.json", "pytorch_model.bin", "pytorch_model.bin.index.json")
# Precision words as Hugging Face CTranslate2 conversions put them at the end of the repo name.
_PRECISIONS = ("int8_float16", "int8_bfloat16", "int8_float32", "int16", "int8", "bfloat16", "float16", "float32")
_SIZE = re.compile(r"(\d+(?:\.\d+)?)([bm])\b", re.IGNORECASE)
_REVISION_SHORT = 8


def default_folder() -> Path:
    """The engine's default folder: ``<drive of this repository>/tools/meta_nllb`` (same rule as the engine)."""
    anchor = Path(__file__).resolve().anchor
    return Path(anchor).joinpath(*DEFAULT_PARTS)


def saved_folder(cache_dir: Path | None = None) -> str | None:
    """The folder a person chose (kept by the engine's config file), or None when none was saved."""
    cfg = _config_file(cache_dir)
    try:
        text = cfg.read_text(encoding="utf-8").strip() if cfg.is_file() else ""
    except OSError:
        # An unreadable file counts as nothing saved; the default then applies.
        return None
    return text or None


def _config_file(cache_dir: Path | None) -> Path:
    """The engine's config file; the cache folder comes from ``target_paths`` unless a test gives one."""
    if cache_dir is None:
        # Deferred: the hub's one definition of the cache folder (env-overridable, isolated in tests).
        from hub.engines.gate import _target_paths  # noqa: PLC0415

        cache_dir = Path(_target_paths().CACHE_DIR)
    return Path(cache_dir) / CONFIG_NAME


def resolve_folder(environ: Mapping[str, str] | None = None, *, cache_dir: Path | None = None,
                   default: Path | None = None) -> tuple[str, str]:
    """The folder the engine would use and where that came from: ``env``, ``saved`` or ``default``.

    Same priority as ``nllb_engine._resolve_model_dir``: the variable, then the saved choice, then the default.
    """
    env = (environ if environ is not None else os.environ).get(ENV_VAR, "").strip()
    if env:
        return env, "env"
    saved = saved_folder(cache_dir)
    if saved:
        return saved, "saved"
    return str(default if default is not None else default_folder()), "default"


def save_folder(folder: str, cache_dir: Path | None = None) -> Path:
    """Store the chosen folder (the path only; nothing is read, loaded or downloaded). Returns the config file.

    Raises ``ValueError`` for a path that is not an existing folder, so a typo is never stored.
    """
    path = Path(folder.strip())
    # A missing folder would make every later check say "not found" with no way to tell why.
    if not folder.strip() or not path.is_dir():
        raise ValueError(folder)
    cfg = _config_file(cache_dir)
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(str(path) + "\n", encoding="utf-8")
    return cfg


def _read_json(path: Path) -> dict:
    """A small JSON file as a dict; an unreadable or non-object file reads as empty (the card shows less, never fails)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _has_weights(snapshot: Path) -> bool:
    """True when the snapshot holds a weights file (a symlink into ``blobs`` counts only when its target exists)."""
    return any((snapshot / name).is_file() for name in (_CT2_WEIGHTS, *_HF_WEIGHTS))


def _snapshot_of(hf_dir: Path) -> tuple[Path, str] | None:
    """The snapshot of one ``models--org--name`` folder to describe: the one ``refs/main`` names, else the newest usable one."""
    snaps = hf_dir / "snapshots"
    if not snaps.is_dir():
        return None
    try:
        ref = (hf_dir / "refs" / "main").read_text(encoding="utf-8").strip()
    except OSError:
        ref = ""
    # The ref is what a download of the main branch pinned, so it is the revision in use.
    if ref and _has_weights(snaps / ref):
        return snaps / ref, ref
    try:
        candidates = sorted((p for p in snaps.iterdir() if p.is_dir() and _has_weights(p)),
                            key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return None
    return (candidates[0], candidates[0].name) if candidates else None


def describe(repo: str, snapshot: Path, revision: str) -> dict:
    """What the folder says about the model: family, parameters, format, precision and revision.

    The name comes from the repo name in the folder (``models--org--name``); precision and format
    come from the name first, then from the snapshot's files (``model.bin`` is a CTranslate2 model).
    """
    lower = repo.lower()
    size = _SIZE.search(repo.split("/", 1)[-1].replace("nllb-200", ""))
    params = (size.group(1) + size.group(2).upper()) if size else None
    # Distilled models are a different model from the plain one of the same size: say so.
    distilled = "distilled" in lower
    ct2 = (snapshot / _CT2_WEIGHTS).is_file() or "ct2" in lower
    fmt = "CTranslate2" if ct2 else "Transformers"
    precision = next((p for p in _PRECISIONS if lower.endswith("-" + p) or lower.endswith("_" + p)), None)
    # A Transformers copy records its precision in config.json; a CTranslate2 one does not.
    if precision is None and not ct2:
        dtype = _read_json(snapshot / "config.json").get("torch_dtype")
        precision = dtype if isinstance(dtype, str) else None
    family = "NLLB-200" + (" distilled" if distilled else "")
    name = " ".join(x for x in (family, params) if x)
    label = ", ".join(x for x in (name, " ".join(y for y in (fmt, precision) if y)) if x)
    return {"repo": repo, "family": family, "params": params, "format": fmt, "precision": precision,
            "name": name, "label": label, "revision": revision, "revision_short": revision[:_REVISION_SHORT],
            "snapshot": str(snapshot), "engine_model": repo == ENGINE_REPO}


def find_model(folder: str | Path) -> dict | None:
    """The NLLB model under *folder*, described, or None when none is there (read only).

    Looks for ``models--*nllb*`` folders in the Hugging Face cache layout; *folder* may itself be one
    of those folders, or a snapshot folder. The model the engine loads wins over any other NLLB copy.
    """
    root = Path(folder)
    try:
        if not root.is_dir():
            return None
        # A snapshot folder chosen directly: its parents name the repo (.../models--org--name/snapshots/<hash>).
        if _has_weights(root) and root.parent.name == "snapshots" and root.parent.parent.name.startswith("models--"):
            return describe(_repo_of(root.parent.parent), root, root.name)
        hf_dirs = [root] if root.name.startswith("models--") else sorted(
            p for p in root.iterdir() if p.is_dir() and p.name.startswith("models--"))
    except OSError:
        return None
    found: list[dict] = []
    for hf_dir in hf_dirs:
        repo = _repo_of(hf_dir)
        # Only NLLB models: the same folder may hold other Hugging Face models.
        if "nllb" not in repo.lower():
            continue
        picked = _snapshot_of(hf_dir)
        if picked:
            found.append(describe(repo, picked[0], picked[1]))
    # The engine's own model first, so the card names the one a run would load.
    found.sort(key=lambda m: not m["engine_model"])
    return found[0] if found else None


def _repo_of(hf_dir: Path) -> str:
    """``org/name`` from a ``models--org--name`` folder name."""
    parts = hf_dir.name[len("models--"):].split("--")
    return "/".join(parts)


def state(environ: Mapping[str, str] | None = None, *, cache_dir: Path | None = None,
          default: Path | None = None) -> dict:
    """The old NLLB engine for the Engines page: folder, where it came from, and the model found there.

    ``state`` is ``found`` (a model is in the folder; it has not been run here) or ``not_found``.
    """
    folder, source = resolve_folder(environ, cache_dir=cache_dir, default=default)
    model = find_model(folder)
    return {"state": "found" if model else "not_found", "folder": folder, "source": source, "model": model}
