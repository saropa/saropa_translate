"""One log line per engine check, download, trial and default change (PLAN_engine_upgrade.md B10).

Where: ``reports/<YYYYMMDD>_saropa_translate.log`` under the repository
(``reports/`` is git-ignored), one file per day so a page that checks on
every open does not leave a file per check. ``SAROPA_TRANSLATE_LOG_DIR``
moves the folder; the test isolation helper points it at a temporary
folder so no test writes into the repository.

Each line is the local time, the event name and a JSON object of fields,
for example::

    2026-11-29T14:14:02-05:00 engines.status {"ollama": "running", "default": "qwen3:8b", "state": "old"}

A log that cannot be written never stops the action it records: the
writer returns None and the caller carries on (the action's own output
already told the person what happened).
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

LOG_DIR_ENV = "SAROPA_TRANSLATE_LOG_DIR"
# scripts/.shared/hub/engines/eventlog.py -> the repository root is four folders up.
REPO_ROOT = Path(__file__).resolve().parents[4]
LOG_SUFFIX = "_saropa_translate.log"


def log_dir() -> Path:
    """The log folder: ``SAROPA_TRANSLATE_LOG_DIR`` when set, else the repository's ``reports``."""
    env = os.environ.get(LOG_DIR_ENV, "").strip()
    # The override is how tests and other machines redirect the log.
    folder = Path(env) if env else REPO_ROOT / "reports"
    # Imported here so loading this module stays cheap. A protected project is never logged into.
    from hub.engines.gate import _target_paths
    return _target_paths().redirect_output(folder)


def log_path(now: datetime) -> Path:
    """Today's log file for *now*."""
    return log_dir() / f"{now:%Y%m%d}{LOG_SUFFIX}"


def write(event: str, fields: dict | None = None, *, now: datetime | None = None) -> Path | None:
    """Append one line for *event*; returns the file written, or None when it could not be written."""
    stamp = (now or datetime.now().astimezone())
    line = f"{stamp.isoformat(timespec='seconds')} {event} {json.dumps(fields or {}, ensure_ascii=False, sort_keys=True)}\n"
    path = log_path(stamp)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
    except OSError:
        # A read-only or missing drive must not fail the check being logged.
        return None
    return path


def read(path: Path) -> list[tuple[str, str, dict]]:
    """``(time, event, fields)`` per line of a log file; for tests and the page's history view."""
    out: list[tuple[str, str, dict]] = []
    # A day without events has no file yet.
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        parts = raw.split(" ", 2)
        # A hand-edited or cut-off line is skipped, not fatal.
        if len(parts) != 3:
            continue
        try:
            out.append((parts[0], parts[1], json.loads(parts[2])))
        except ValueError:
            continue
    return out
