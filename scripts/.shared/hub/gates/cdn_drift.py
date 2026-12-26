"""Public-host drift: one service must be named by the same host in every file (gate ``cdn_drift``).

Ported from the contacts audit (``find_cdn_url_drift`` / ``report_cdn_url_drift`` in ``agents_validate.py`` and
its CI entry ``ci_guard_cdn_url_drift.py``). The bucket that serves translated files is often written by hand in
the app code AND in the publish scripts, held together only by "keep in sync" comments; rotating it needs several
coordinated edits, and a missed one fails silently where the publish probe still checks the URL it was given.

Which files and which hosts are the project's ``gates.cdn_urls`` setting (``files`` globs, ``patterns``
regular expressions matching the host). The defaults are contacts': the Python scripts and Dart sources, and the
R2 public host. Each pattern is its own service: drift is one pattern matching two different texts, never two
patterns matching different things.
"""
from __future__ import annotations

import re
from pathlib import Path

from hub.l10n import t

from . import _settings

GATE_ID = "cdn_drift"
DEFAULT_FILES = ("scripts/**/*.py", "lib/**/*.dart")
# The R2 public host. The hash is the bucket's public id, so two hashes in one tree is genuine drift.
DEFAULT_PATTERNS = (r"pub-[0-9a-f]+\.r2\.dev",)


def find(root: Path, hub: Path | None = None) -> tuple[dict[str, dict[str, list[str]]], int]:
    """``({pattern: {host text: sorted project-relative files}}, files scanned)``."""
    root = Path(root)
    # *hub* goes with the read so a settings copy in a chosen data folder is found.
    own = _settings.block(root, "cdn_urls", hub)
    files = tuple(own.get("files") or DEFAULT_FILES)
    patterns = tuple(own.get("patterns") or DEFAULT_PATTERNS)
    compiled = [(p, re.compile(p)) for p in patterns]
    found: dict[str, dict[str, set[str]]] = {p: {} for p in patterns}
    scanned = 0
    for path in _settings.glob_files(root, files):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            # A file that vanished mid-scan is not a source-of-truth disagreement.
            continue
        scanned += 1
        rel = path.relative_to(root).as_posix()
        for source, pattern in compiled:
            for match in {m.group(0) for m in pattern.finditer(text)}:
                found[source].setdefault(match, set()).add(rel)
    return {p: {h: sorted(f) for h, f in hosts.items()} for p, hosts in found.items()}, scanned


def run(root: Path, hub: Path | None = None) -> dict:
    """The gate result for the project at *root* (see ``hub.gates.runner`` for the shape)."""
    # *hub* picks the data folder the project's settings copy is read from.
    found, scanned = find(root, hub)
    drifted = {p: hosts for p, hosts in found.items() if len(hosts) > 1}
    seen = sorted({h for hosts in found.values() for h in hosts})
    data = {"scanned": scanned, "hosts": seen}
    if not drifted:
        # One host (or none, when the project has no such constant) is consistent.
        message = t("gates.cdn.ok_one", host=seen[0], files=scanned) if seen else t("gates.cdn.ok_none", files=scanned)
        return {"status": "ok", "message": message, "items": [], "fix": None, "data": data}
    items = []
    for hosts in drifted.values():
        for host, files in sorted(hosts.items()):
            items.extend({"path": rel, "text": t("gates.cdn.item", host=host), "host": host} for rel in files)
    # No button can choose which host is right, so the fix is the plain sentence saying what to do and where.
    return {"status": "failed", "message": t("gates.cdn.drift", count=sum(len(h) for h in drifted.values())),
            "items": items, "fix": {"kind": "text", "action": None, "label": None, "text": t("gates.cdn.fix")},
            "data": data}
