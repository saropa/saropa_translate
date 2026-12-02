"""Where an unused Ollama file came from, for the "before you delete" preview (read only, never guesses).

Why this exists: a person deciding whether to delete 4 GB of unused files needs more than a hash. This module
adds, to each unused file the scan found, the model it belonged to and the day it was last used, but only
when a source says so. Nothing here changes a file, starts Ollama or reads a model.

Sources, in the order of trust:

* **Manifests of other stores.** The unused file is by definition named by no manifest of its own store, so the
  origin is looked for in the manifests of every OTHER Ollama folder on the PC (an older copy of the same model
  there names the same digest). The model is the manifest's folder path (``library/qwen3/8b`` becomes ``qwen3:8b``);
  its date is the manifest file's last-modified day.
* **The Ollama server log** (the same ``server.log`` ``active_store`` reads, plus its rotated ``server-N.log``
  siblings). A log line that mentions the digest and carries a ``time=YYYY-MM-DD`` stamp gives the last day the
  file was used. A log line never names the model, so the log alone gives a date but no model.

When no source names a model the file is reported as origin unknown. Nothing is inferred from file times.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from hub.engines import blobs

# Ollama's default registry: its host and the "library" namespace are left out of a model's displayed name.
DEFAULT_HOST = "registry.ollama.ai"
DEFAULT_NAMESPACE = "library"
# Only the end of each log is read: the last use is what is wanted and a log can reach hundreds of megabytes.
LOG_TAIL_BYTES = 16 * 1024 * 1024
# A digest as the log writes it (path form ``sha256-<hex>`` or manifest form ``sha256:<hex>``).
_DIGEST = re.compile(r"sha256[-:]([0-9a-f]{64})")
# The day of a log line's ``time=2026-11-02T10:11:12...`` stamp.
_STAMP = re.compile(r"\btime=(\d{4}-\d{2}-\d{2})T")


def _day(epoch: float) -> str:
    """A file time as a local ``YYYY-MM-DD`` day."""
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d")


def model_name(root: Path, manifest: Path) -> str:
    """A manifest's model as ``name:tag``; the default host and ``library`` namespace are not shown."""
    parts = list(manifest.relative_to(root).parts)
    # Layout is <host>/<namespace>/<model>/<tag>; a shorter path is shown as it is rather than guessed at.
    if len(parts) < 4:
        return "/".join(parts)
    host, namespace, model, tag = parts[0], parts[1], "/".join(parts[2:-1]), parts[-1]
    prefix = "" if host == DEFAULT_HOST else f"{host}/"
    prefix += "" if namespace == DEFAULT_NAMESPACE else f"{namespace}/"
    return f"{prefix}{model}:{tag}"


def manifest_origins(stores: list[Path], wanted: set[str]) -> dict[str, dict]:
    """For each wanted blob name, the newest manifest in *stores* that names it: ``{model, model_date}``.

    A manifest that cannot be read is skipped: here it only means one origin stays unknown, nothing is at risk.
    """
    found: dict[str, tuple[float, dict]] = {}
    for store in stores:
        store = blobs.resolve_store(Path(store))
        for folder in blobs.MANIFEST_DIRS:
            root = store / folder
            if not root.is_dir():
                continue
            for path in sorted(p for p in root.rglob("*") if p.is_file()):
                try:
                    # Manifest lists are followed, so a model known only through manifests-v2 is named too.
                    names = blobs.manifest_digests(store, path) & wanted
                    mtime = path.stat().st_mtime
                except (OSError, ValueError):
                    continue
                for name in names:
                    # The newest manifest wins: it is the model's most recent known use of the file.
                    if name not in found or mtime > found[name][0]:
                        found[name] = (mtime, {"model": model_name(root, path), "model_date": _day(mtime)})
    return {name: info for name, (_m, info) in found.items()}


def server_logs(log: Path) -> list[Path]:
    """The server log and its rotated siblings (``server-1.log``...), those that exist."""
    log = Path(log)
    try:
        return sorted(p for p in log.parent.glob("server*.log") if p.is_file())
    except OSError:
        return []


def log_last_use(logs: list[Path], wanted: set[str]) -> dict[str, str]:
    """For each wanted blob name, the newest ``YYYY-MM-DD`` of a log line that mentions its digest."""
    last: dict[str, str] = {}
    for path in logs:
        try:
            with path.open("rb") as handle:
                size = handle.seek(0, 2)
                # Start inside the file's tail; the first (possibly cut) line is dropped below.
                handle.seek(max(0, size - LOG_TAIL_BYTES))
                text = handle.read().decode("utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            if "sha256" not in line:
                continue
            stamp = _STAMP.search(line)
            if not stamp:
                continue
            for hexdigest in set(_DIGEST.findall(line)):
                name = f"sha256-{hexdigest}"
                # ISO days compare correctly as text.
                if name in wanted and stamp.group(1) > last.get(name, ""):
                    last[name] = stamp.group(1)
    return last


def annotate(orphans: list[dict], blobs_dir: Path, other_stores: list[Path], logs: list[Path]) -> list[dict]:
    """The orphans with the optional preview fields added (the old fields stay as they are).

    Added to each: ``modified`` (day the file was last written), ``model`` (``name:tag`` or None),
    ``model_date`` (day of the manifest that names it, or None), ``last_used`` (day from the log, or None) and
    ``origin_known`` (True only when a manifest names a model).
    """
    wanted = {o["name"] for o in orphans}
    models = manifest_origins(other_stores, wanted) if wanted else {}
    used = log_last_use(logs, wanted) if wanted else {}
    out = []
    for o in orphans:
        info = models.get(o["name"])
        try:
            modified = _day((Path(blobs_dir) / o["name"]).stat().st_mtime)
        except OSError:
            # The file vanished between the scan and now: no date, the rest still stands.
            modified = None
        out.append({**o, "modified": modified, "model": info["model"] if info else None,
                    "model_date": info["model_date"] if info else None, "last_used": used.get(o["name"]),
                    "origin_known": bool(info)})
    return out
