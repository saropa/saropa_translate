"""The log file of one llama.cpp install attempt.

Its own module so the file writes sit apart from the ``llamacpp`` command: the
one-write-path source scan (``test_write_source_scan``) lists writer modules one
by one, and a listed module may not import the catalog adapters. It writes
``<hub folder>/logs/llamacpp-install-<time>.log`` and nothing else.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path


class InstallLog:
    """One install attempt's own log file, written line by line so a killed run still leaves what it did."""

    def __init__(self, root: Path):
        """Create ``<root>/logs/llamacpp-install-<time>.log``.

        When the disk refuses, ``path`` is None and ``error`` is (wanted path,
        reason), so the caller can say it in its own words.
        """
        now = datetime.now()
        # Microseconds keep two clicks in one second from sharing a file.
        path = root / "logs" / f"llamacpp-install-{now:%Y%m%d-%H%M%S-%f}.log"
        self.path: Path | None = path
        self.error: tuple[Path, str] | None = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")
        except OSError as exc:
            # An unwritable log never stops the install; the caller reports it instead of silently skipping.
            self.path = None
            self.error = (path, str(exc))

    def line(self, text: str) -> None:
        """Append one timed line."""
        # No file could be made: there is nowhere to write, and the caller already said so.
        if self.path is None:
            return
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                # The 12-hour clock, as every line a person reads (the date stays so a log cut by midnight keeps it).
                now = datetime.now()
                f.write(f"{now:%Y-%m-%d} {now.strftime('%I:%M:%S %p').lstrip('0')} {text}\n")
        except OSError:
            # The disk filled part way: the install's own result is still reported.
            pass
