"""Atomic file replacement for catalog writes (WS09 task 1, hub plan 6.6, invariant 4).

A catalog file is never written in place. The new bytes go to a temporary
file in the same folder, are flushed and fsynced, and then replace the
target with ``os.replace``. A crash or an exception at any point before the
replace leaves the previous file byte for byte, and the temporary file is
removed (incident C11: a crash mid-write left a truncated catalog).

Same folder, because ``os.replace`` is only atomic within one file system;
a temporary file under the system temp folder could sit on another drive.

Windows (LOCAL-VERIFY): ``os.replace`` raises ``PermissionError`` while
another process holds the target open without share-delete (editors, VS
Code file watchers, antivirus). The write retries a few times with a short
wait and then fails with a message that names the file and the cause. The
retry count and the wait are owner-tunable defaults, verified on the owner's
PC only.

Python note: nothing here needs a feature newer than 3.11.
"""
from __future__ import annotations

import os
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

# Result type of the action retry_while_held runs, so it passes it through.
_T = TypeVar("_T")

# Retries of os.replace when the target is held open (Windows sharing
# violation). 5 tries over about 1 s covers a file watcher's brief open;
# LOCAL-VERIFY on the owner's PC.
REPLACE_TRIES = 5
REPLACE_WAIT_S = 0.2
# Prefix of every temporary file, so a leftover from a killed process is
# recognizable (and ignored by adapters, which read configured paths only).
TEMP_PREFIX = ".saropa-translate-tmp-"


class AtomicWriteError(OSError):
    """The write could not finish (replace or pre-write read); the target is unchanged."""


def _fsync_dir(folder: Path) -> None:
    """Flush the folder entry on POSIX so the rename survives a power loss.

    Windows cannot open a folder for fsync; NTFS journals the rename, so the
    step is skipped there.
    """
    # os.O_DIRECTORY exists only on POSIX.
    if not hasattr(os, "O_DIRECTORY"):
        return
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write_bytes(path: Path, data: bytes, *,
                       replace: Callable[[str, str], None] | None = None,
                       sleep: Callable[[float], None] = time.sleep,
                       tries: int = REPLACE_TRIES) -> None:
    """Replace *path* with *data* atomically; on any failure the old file stays.

    *replace* and *sleep* are seams for tests (a simulated crash between
    write and rename, a held file); production passes neither.
    Raises AtomicWriteError when the replace keeps failing, and re-raises
    any other exception after removing the temporary file.
    """
    path = Path(path)
    do_replace = replace or os.replace
    folder = path.parent
    # The folder must exist: creating catalog folders is a migration step,
    # not something a value write should do silently.
    if not folder.is_dir():
        raise AtomicWriteError(f"folder does not exist: {folder}")
    fd, tmp = tempfile.mkstemp(prefix=TEMP_PREFIX, dir=folder)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        replace_with_retry(tmp, str(path), do_replace, sleep, tries)
        _fsync_dir(folder)
    except BaseException:
        # Any failure (including KeyboardInterrupt or MemoryError) removes
        # the temporary file; the target was not touched before the replace.
        Path(tmp).unlink(missing_ok=True)
        raise


def retry_while_held(action: Callable[[], _T], path: str, verb: str,
                     sleep: Callable[[float], None] = time.sleep,
                     tries: int = REPLACE_TRIES) -> _T:
    """Run *action*, retrying on PermissionError; the one retry loop and held-file message.

    *path* is the file another program may be holding and *verb* is what was
    being done to it ("replace", "read"). *action* must be safe to repeat from
    the start. Raises AtomicWriteError after the last try; other errors pass
    straight through.
    """
    for attempt in range(1, tries + 1):
        try:
            return action()
        except PermissionError as exc:
            # Last try: give up with a message that says what to close. A
            # read-only flag or ACL raises the same error, so name that too.
            if attempt == tries:
                raise AtomicWriteError(
                    f"cannot {verb} {path}: the file is held open by another program, "
                    f"or its permissions block it ({tries} tries); close it and run again. "
                    f"Cause: {exc}") from exc
            sleep(REPLACE_WAIT_S)
    # Only reachable with tries < 1, a caller bug: never report success.
    raise ValueError(f"tries must be at least 1, got {tries}")


def replace_with_retry(tmp: str, target: str, do_replace: Callable[[str, str], None] = os.replace,
                       sleep: Callable[[float], None] = time.sleep,
                       tries: int = REPLACE_TRIES) -> None:
    """``os.replace`` with retries on PermissionError (target held open on Windows)."""
    retry_while_held(lambda: do_replace(tmp, target), target, "replace", sleep, tries)
