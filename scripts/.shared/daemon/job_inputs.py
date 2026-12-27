"""Input files of queued ``change`` jobs (``<hub>/queued_actions``).

A job's command is bounded (200 arguments of 4096 characters), so a long pick
or an agent's request travels as a file the command names. The file is needed
until the job ends; the helper removes it then.
"""
from __future__ import annotations

import json
import time
import uuid
from collections.abc import Iterable
from pathlib import Path

from . import status as st

FOLDER = "queued_actions"
# A file no job names is kept this long: it is written just before its job is added to the line.
ORPHAN_SECONDS = 3600


def write(root: Path, data: object) -> str:
    """Write one job's input under the hub folder; the path to put in the job's command."""
    folder = Path(root) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(path)


def _settle_agent_request(root: Path, path: Path) -> None:
    """Tell an agent waiting on an ended job that its change did not run.

    Fix (review): only the job's own command recorded an end, so a job removed or canceled on Activity, or one that
    crashed, left the agent's status call saying "queued" for good.
    """
    from hub.l10n import t  # noqa: PLC0415 - loaded on use
    from hub.mcp import requests  # noqa: PLC0415
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        request_id = str(record["request_id"])
    except (OSError, ValueError, LookupError, TypeError):
        # Not an agent's request file (a picked list), or one that cannot be read: nothing waits on it.
        return
    # An OSError here reaches sweep, which keeps the file, so a locked result is settled at the next poll.
    try:
        requests.settle_unfinished(root, request_id, t("mcp.act.job_ended"))
    except ValueError:
        # Not a request id: nothing waits on it.
        return


def sweep(root: Path, entries: Iterable) -> list[str]:
    """Remove the input files of ended jobs, and old files no job names; the removed file names.

    A job that is waiting, running or paused keeps its file: it may still be started.
    """
    folder = Path(root) / FOLDER
    if not folder.is_dir():
        return []
    open_args: list[str] = []
    ended_args: list[str] = []
    for entry in entries:
        command = entry.job.get("command") or {}
        (ended_args if entry.state in st.FINAL_STATES else open_args).extend(command.get("args") or [])
    removed = []
    for path in folder.glob("*.json"):
        # The name is a fresh random id, so finding it in an argument means that job's own file.
        if any(path.name in arg for arg in open_args):
            continue
        ended = any(path.name in arg for arg in ended_args)
        try:
            if not ended and time.time() - path.stat().st_mtime < ORPHAN_SECONDS:
                continue
            # Fix: a file whose job already left history was removed unsettled, leaving the agent's request "queued".
            # Settling changes only a request still marked queued, and a young orphan is left alone above.
            _settle_agent_request(root, path)
            path.unlink()
        except OSError:
            # Held open or already gone: the next poll tries again.
            continue
        removed.append(path.name)
    return removed
