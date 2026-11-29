"""The daemon log: JSON lines, one file per day, kept ``keep_days`` days (WS11 task 7).

``<hub>/logs/daemon-YYYY-MM-DD.jsonl``, one object per line:
``{"time", "level", "event", ...fields}``. Every record passes through the
WS20 redaction (``hub.keystore.redaction.redact_obj``), so a key that ever
reaches a field is written as ``[redacted]``. Records below the configured
level are dropped. ``prune`` deletes daemon log files older than
``keep_days``; it touches no other file.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

from . import clock as _clock
from .settings import LOG_LEVELS, LogSettings

FOLDER = "logs"
_NAME = re.compile(r"^daemon-(\d{4}-\d{2}-\d{2})\.jsonl$")


class DaemonLog:
    """Append-only JSON-lines log under the hub folder."""

    def __init__(self, hub_root: Path, clock: _clock.Clock, settings: LogSettings | None = None):
        """Bind the folder and the clock; settings may change later (``settings`` attribute)."""
        self.folder = Path(hub_root) / FOLDER
        self.clock = clock
        self.settings = settings or LogSettings()

    def path_for(self, when: datetime) -> Path:
        """The file for *when*'s local day."""
        return self.folder / f"daemon-{when.date().isoformat()}.jsonl"

    def log(self, level: str, event: str, **fields: object) -> dict | None:
        """Write one record when *level* is at or above the setting; returns it (or None)."""
        if LOG_LEVELS.index(level) < LOG_LEVELS.index(self.settings.level):
            return None
        from hub.keystore.redaction import redact_obj  # noqa: PLC0415 - WS20 redaction for every record
        now = self.clock.now()
        record = redact_obj({"time": _clock.stamp(now), "level": level, "event": event, **fields})
        self.folder.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str) + "\n"
        # Binary append keeps LF on Windows; one write per record.
        with self.path_for(now).open("ab") as handle:
            handle.write(line.encode("utf-8"))
        return record

    def prune(self) -> list[Path]:
        """Delete daemon log files older than ``keep_days``; returns what was deleted."""
        if not self.folder.is_dir():
            return []
        oldest = (self.clock.now() - timedelta(days=self.settings.keep_days)).date()
        gone = []
        for path in self.folder.iterdir():
            match = _NAME.match(path.name)
            # Only our own dated files; anything else in logs\ belongs to someone else.
            if match and datetime.strptime(match.group(1), "%Y-%m-%d").date() < oldest:
                os.remove(path)
                gone.append(path)
        return gone
