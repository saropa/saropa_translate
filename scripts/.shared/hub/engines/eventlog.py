"""One log line per engine check, download, trial and default change (plans/history/2026.12/2026.12.13/engine_upgrade.md B10).

Where: the dated log layout (``log_layout``), one file per day in the hub
reports folder: ``<hub reports>/<YYYYMMDD>/<YYYYMMDD>_000000_engine_events.log``.
One file per day, so a page that checks on every open does not leave a file
per check; the fixed ``000000`` stamp gives the day's file the same name
every time it is opened. ``SAROPA_TRANSLATE_LOG_DIR`` moves the folder (the
test isolation helper points it at a temporary folder so no test writes
into the real data folder), and a protected project is never written into.

Fix (owner: "log everything to reports dated folder and files"): the file was
``<YYYYMMDD>_saropa_translate.log`` in the tool's own reports folder, outside
the layout every other log follows, so the Logs views did not list it.

The file starts with the layout's header (what, started, pid) so the Logs
views name it; each line after it is the local time, the event name and a
JSON object of fields, for example::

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

import log_layout
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

LOG_DIR_ENV = log_layout.LOG_DIR_ENV
# The day's file name after its date: <YYYYMMDD>_000000_engine_events.log.
WHAT = "engine_events"
LOG_SUFFIX = f"_000000_{WHAT}{log_layout.SUFFIX}"


def log_dir() -> Path:
    """The hub reports folder (``log_layout.hub_reports``: ``SAROPA_TRANSLATE_LOG_DIR`` when set)."""
    folder = log_layout.hub_reports()
    # Imported here so loading this module stays cheap. A protected project is never logged into.
    from hub.engines.gate import _target_paths
    return _target_paths().redirect_output(folder)


def log_path(now: datetime) -> Path:
    """The day's log file for *now*: ``<reports>/<YYYYMMDD>/<YYYYMMDD>_000000_engine_events.log``."""
    day = now.strftime(log_layout.DAY_FORMAT)
    return log_dir() / day / f"{day}{LOG_SUFFIX}"


def _header(now: datetime) -> str:
    """The layout's header for a new day's file (what, started, pid), so the Logs views name it."""
    return "\n".join([log_layout.HEADER_MARK, "what: Engine events", "project: -", "command: -",
                      f"cwd: {os.getcwd()}", f"pid: {os.getpid()}",
                      f"started: {now.isoformat(timespec='seconds')}", "--- output ---"]) + "\n"


def write(event: str, fields: dict | None = None, *, now: datetime | None = None) -> Path | None:
    """Append one line for *event*; returns the file written, or None when it could not be written."""
    stamp = (now or datetime.now().astimezone())
    # Redacted like every log: a key that reaches a field is never written.
    line = log_layout.clean(f"{stamp.isoformat(timespec='seconds')} {event} "
                            f"{json.dumps(fields or {}, ensure_ascii=False, sort_keys=True)}") + "\n"
    try:
        path = log_path(stamp)
        path.parent.mkdir(parents=True, exist_ok=True)
        # The first line of the day writes the header first.
        new = not path.exists()
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            if new:
                handle.write(_header(stamp))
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
    for raw in safe_read.read_text(path, "eventlog.read", encoding="utf-8").splitlines():
        parts = raw.split(" ", 2)
        # A header line, a hand-edited or a cut-off line is skipped, not fatal.
        if len(parts) != 3:
            continue
        try:
            fields = json.loads(parts[2])
        except ValueError:
            continue
        # Only event lines carry an object; a header line whose tail happens to parse is not one.
        if isinstance(fields, dict):
            out.append((parts[0], parts[1], fields))
    return out
