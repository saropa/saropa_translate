"""Model stores and installed models, read from Ollama manifest files only.

Why files: Ollama must not be contacted (contributor rule 1). Manifest
naming and blob paths reuse ``hub.models.model_local`` so the model table
(WS17) and the profile agree on tag names.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from hub.models import model_local

# Layers holding weights or projectors; their blob must exist for the model to run.
WEIGHT_MEDIA_TYPES = ("application/vnd.ollama.image.model",
                      "application/vnd.ollama.image.projector")


def candidate_stores(active: Path, extra: list) -> list:
    """Active store first, then other known locations, without duplicates.

    Other locations: the per-user default and folders named by the app
    settings or other environment scopes (the caller passes them as *extra*).
    """
    seen, out = set(), []
    for raw in [active, *extra]:
        # Empty values come from unset scopes; skip them.
        if not raw:
            continue
        path = Path(raw)
        key = str(path).rstrip("\\/").lower()
        # The same folder named twice (case or trailing slash) counts once.
        if key in seen:
            continue
        seen.add(key)
        out.append(path)
    return out


def read_store(store: Path, active: bool) -> dict:
    """Summarize one store: blob count and bytes, and every manifest's model."""
    info = {"path": str(store), "active": active, "exists": store.is_dir(),
            "blob_count": 0, "blob_bytes": 0, "models": []}
    # A configured but missing folder is reported, never created.
    if not info["exists"]:
        return info
    blobs = store / "blobs"
    # Blob sizes come from stat only; no weight file is opened.
    if blobs.is_dir():
        for blob in blobs.iterdir():
            if blob.is_file():
                info["blob_count"] += 1
                info["blob_bytes"] += blob.stat().st_size
    root = store / "manifests"
    # A store without manifests holds no installed model.
    if not root.is_dir():
        return info
    for manifest in sorted(p for p in root.rglob("*") if p.is_file()):
        parts = manifest.relative_to(root).parts
        # Only host/namespace/repo/tag paths are model manifests.
        if len(parts) != 4:
            continue
        info["models"].append(_read_manifest(store, manifest, parts))
    return info


def _read_manifest(store: Path, manifest: Path, parts: tuple) -> dict:
    """One model row from one manifest file; a damaged file gives ``error``."""
    host, namespace, _repo, _tag = parts
    row = {"name": model_local.display_tag(*parts), "registry": host, "namespace": namespace,
           "manifest": str(manifest),
           "manifest_modified": datetime.fromtimestamp(manifest.stat().st_mtime)
           .astimezone().isoformat(timespec="seconds"),
           "size_bytes": None, "weight_bytes": 0, "weight_digests": [],
           "weight_blobs_present": None}
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        # A damaged manifest must stay visible, not vanish from the list.
        row["error"] = f"manifest unreadable: {exc}"
        return row
    layers = data.get("layers") or []
    config = data.get("config") or {}
    sizes = [x.get("size") for x in [*layers, config] if isinstance(x.get("size"), int)]
    row["size_bytes"] = sum(sizes) if sizes else None
    present = True
    for layer in layers:
        # Only weight and projector layers decide whether the model can load.
        if layer.get("mediaType") not in WEIGHT_MEDIA_TYPES or not layer.get("digest"):
            continue
        row["weight_digests"].append(layer["digest"])
        row["weight_bytes"] += layer.get("size") or 0
        # A missing weight blob makes the model unusable (gap store.blob_missing).
        if not model_local.blob_path(store, layer["digest"]).is_file():
            present = False
    row["weight_blobs_present"] = present if row["weight_digests"] else None
    return row
