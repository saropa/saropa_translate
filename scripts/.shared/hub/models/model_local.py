"""Read installed Ollama models and their license text from the model store on disk.

Why files and not the Ollama API: the learn step must work with no server
running and must never start one (CLAUDE.md hard rules). Ollama keeps every
pulled model as a JSON manifest under ``<store>/manifests/<host>/<namespace>/
<repo>/<tag>`` whose layers point at blobs in ``<store>/blobs/sha256-<hex>``;
the license is the layer with media type ``application/vnd.ollama.image.license``.
This module only reads those files. It runs no command and opens no socket.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

LICENSE_MEDIA_TYPE = "application/vnd.ollama.image.license"
DEFAULT_HOST = "registry.ollama.ai"
# A license blob larger than this is not a license; reading is capped so a
# mislabeled weight blob cannot be pulled into memory.
MAX_LICENSE_BYTES = 1_000_000


def default_store() -> Path:
    """Resolve the Ollama model store the same way Ollama does.

    ``OLLAMA_MODELS`` wins when set (this machine sets it, plan D9); otherwise
    the per-user default ``~/.ollama/models``.
    """
    env = os.environ.get("OLLAMA_MODELS", "").strip()
    # An explicit store location is authoritative.
    if env:
        return Path(env)
    return Path.home() / ".ollama" / "models"


def display_tag(host: str, namespace: str, repo: str, tag: str) -> str:
    """Return the name a user types for a manifest path.

    Library models on the default registry are ``repo:tag`` (``qwen3.5:9b``);
    other namespaces keep their namespace; other hosts keep the full path
    (``hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M``).
    """
    # Default registry plus the official library namespace: short name.
    if host == DEFAULT_HOST and namespace == "library":
        return f"{repo}:{tag}"
    # Default registry, user namespace: Ollama shows namespace/repo.
    if host == DEFAULT_HOST:
        return f"{namespace}/{repo}:{tag}"
    return f"{host}/{namespace}/{repo}:{tag}"


def blob_path(store: Path, digest: str) -> Path:
    """Map a manifest digest (``sha256:<hex>``) to its blob file name."""
    return store / "blobs" / digest.replace(":", "-")


def list_installed(store: Path | None = None) -> list[dict]:
    """List installed models found in the store's manifests.

    Each item: ``tag`` (display name), ``manifest`` (path), ``size_bytes`` (sum
    of layer sizes), ``license_text`` (str or None) and ``license_blob`` (path
    or None). A missing store returns an empty list; an unreadable manifest is
    reported with ``error`` rather than stopping the scan.
    """
    store = store or default_store()
    root = store / "manifests"
    # No store means no installed models; that is a normal state, not an error.
    if not root.is_dir():
        return []
    found: list[dict] = []
    for manifest in sorted(p for p in root.rglob("*") if p.is_file()):
        parts = manifest.relative_to(root).parts
        # Only host/namespace/repo/tag paths are model manifests.
        if len(parts) != 4:
            continue
        item = {"tag": display_tag(*parts), "manifest": str(manifest),
                "size_bytes": None, "license_text": None, "license_blob": None}
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            # A damaged manifest must be visible, not silently skipped.
            item["error"] = f"manifest unreadable: {exc}"
            found.append(item)
            continue
        layers = data.get("layers") or []
        sizes = [layer.get("size") for layer in layers if isinstance(layer.get("size"), int)]
        config = data.get("config") or {}
        # The config blob counts toward the store size Ollama reports.
        if isinstance(config.get("size"), int):
            sizes.append(config["size"])
        item["size_bytes"] = sum(sizes) if sizes else None
        texts = []
        for layer in layers:
            # Only the license layer is read; weights are never opened.
            if layer.get("mediaType") != LICENSE_MEDIA_TYPE or not layer.get("digest"):
                continue
            path = blob_path(store, layer["digest"])
            text = read_license_file(path)
            # A license layer whose blob is missing or oversized is recorded
            # as such, so the model shows an unknown license with a reason.
            if text is None:
                item.setdefault("warnings", []).append(f"license blob missing or too large: {path}")
                continue
            texts.append(text)
            item["license_blob"] = str(path)
        # Several license layers are joined so the classifier sees them all
        # and reports "multiple" instead of keeping only the first.
        if texts:
            item["license_text"] = "\n\n".join(texts)
        found.append(item)
    return found


def read_license_file(path: Path) -> str | None:
    """Read a license text file (capped size, UTF-8 with replacement).

    Returns None when the file does not exist or is too large to be a license.
    """
    try:
        size = path.stat().st_size
    except OSError:
        return None
    # Oversized files are refused rather than truncated: a partial license
    # could hide a restriction at the end.
    if size > MAX_LICENSE_BYTES:
        return None
    return safe_read.read_bytes(path, "model_local.read_license_file").decode("utf-8", errors="replace")
