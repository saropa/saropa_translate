"""Notices and file writes shared by the page build, the gate and the sitemap.

Notices. The build never prints. It returns ``Notice`` objects (a message key, its arguments and the path the message
is about) so each screen shows the sentence in the card where the person acted, with the path clickable. A warning
and a problem are the same shape: both say what happened and what to do (the text lives in the ``site_build`` l10n
area), and ``path`` is what a UI turns into a link.

Writes. Every output goes through ``write_text``: the new text is compared with the bytes on disk first (nothing is
written when it is the same, so a re-run changes no file and no diff), the file is written beside and renamed (an
interrupted run never leaves half a page), and the line ending of an existing file is kept (CRLF when every break in
it is CRLF, else LF; a new file gets LF) so a build never shows a whole-file diff for a line ending alone.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hub.l10n import t
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Statuses of one output file.
WRITTEN, UNCHANGED, WOULD_WRITE = "written", "unchanged", "would_write"


@dataclass(frozen=True)
class Notice:
    """One warning or problem: a message key with its arguments, and the file it is about (None when none)."""

    key: str
    params: Mapping[str, object] = field(default_factory=dict)
    path: Path | None = None
    locale: str | None = None
    stem: str | None = None

    @property
    def message(self) -> str:
        """The sentence in the active language: what happened, why, and what to do."""
        return t(self.key, **self.params)


class WriteFailed(Exception):
    """A file could not be written; ``notice`` says what to do and names the path."""

    def __init__(self, notice: Notice) -> None:
        """Keep the notice so the caller records it as a problem and goes on with the other files."""
        super().__init__(notice.key)
        self.notice = notice


def uses_crlf(data: bytes) -> bool:
    """True when the file has line breaks and every one is CRLF (a mixed file is treated as LF)."""
    return b"\n" in data and data.count(b"\r\n") == data.count(b"\n")


def normalize_newlines(text: str) -> str:
    """Text with LF breaks only (what the build works on, whatever the file on disk uses)."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_text(path: Path) -> str:
    """A file as LF text. Raises ``OSError`` or ``UnicodeDecodeError``; callers turn those into a problem."""
    return normalize_newlines(safe_read.read_bytes(Path(path), "page_io.read_text").decode("utf-8"))


def write_text(path: Path, text: str, *, dry_run: bool, locale: str | None = None, stem: str | None = None) -> str:
    """Write *text* (LF) to *path* when it differs; returns ``written``, ``unchanged`` or ``would_write``.

    ``dry_run`` reports what would change and touches nothing, not even the folder. A write failure raises
    ``WriteFailed`` carrying a plain notice (file in use, folder read-only) so one bad file does not stop the others.
    """
    path = Path(path)
    existing: bytes | None = None
    try:
        if path.is_file():
            existing = path.read_bytes()
    except OSError as exc:
        raise WriteFailed(Notice("site_build.write_failed", {"path": path, "reason": str(exc)}, path, locale, stem)) from exc
    # The same text apart from the line ending is the same file: nothing to write.
    if existing is not None:
        try:
            if normalize_newlines(existing.decode("utf-8")) == text:
                return UNCHANGED
        except UnicodeDecodeError:
            # Not text we wrote: it is replaced (the new text is what the build owns).
            pass
    if dry_run:
        return WOULD_WRITE
    data = text.replace("\n", "\r\n").encode("utf-8") if existing is not None and uses_crlf(existing) else text.encode("utf-8")
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Bytes, not text mode: the platform must not translate line endings.
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except OSError as exc:
        # A failed write must not leave the temp file behind next to the real one.
        try:
            tmp.unlink()
        except OSError:
            pass
        raise WriteFailed(Notice("site_build.write_failed", {"path": path, "reason": str(exc)}, path, locale, stem)) from exc
    return WRITTEN
