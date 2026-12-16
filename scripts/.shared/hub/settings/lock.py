"""One writer at a time for the hub's registry and settings files.

Why: every change reads a file, edits it and writes it back
(``project_config._io.write_json_atomic``). The write is atomic, but two
writers at once (the extension's command, the background helper, a console)
could each read the old file, and the second write silently drop the first
change, such as a project the owner just left out of background runs. One
lock per hub folder serializes those read-change-write steps, across
processes and across threads: a named mutex on Windows (the tool data folder
gains no file), elsewhere an ``flock`` on a file in the temp folder. The
system releases either when a process dies, so a crash never leaves it stuck.
"""
from __future__ import annotations

import contextlib
import functools
import hashlib
import os
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import data_paths  # noqa: E402 - scripts/.shared: the single data-root definition
from daemon import locks
from hub.l10n import t

# Mutex and lock-file name prefix; the folder's hash follows, so two data folders never wait on each other.
PREFIX = "saropa-translate-write-"
# A change takes milliseconds; this only runs out when another writer hangs.
TIMEOUT = 10.0
_POLL = 0.05
# Per thread: the folders this thread already holds, so nested writers do not wait for themselves.
_local = threading.local()


class HubBusy(OSError):
    """Another writer held the lock for the whole wait; nothing was read or written.

    An ``OSError``, so callers that already treat "cannot write now" that way need no new case.
    """


def _acquire(name: str, timeout: float) -> Callable[[], None] | None:
    """Take the lock called *name* within *timeout* seconds; its release function, or None."""
    if os.name == "nt":
        mutex = locks._Win32Mutex("Local\\" + name)  # noqa: SLF001 - the one mutex wrapper of the tool
        # An abandoned mutex is ours now; the dead writer's file is still whole (atomic writes).
        return None if mutex.wait(int(timeout * 1000)) == "timeout" else mutex.release
    flock = locks._Flock(data_paths.temp_dir() / name)  # noqa: SLF001 - as above
    deadline = time.monotonic() + timeout
    while not flock.create_exclusive():
        if time.monotonic() >= deadline:
            return None
        time.sleep(_POLL)
    return flock.release


@contextlib.contextmanager
def writing(root: Path, timeout: float = TIMEOUT) -> Iterator[None]:
    """Hold the write lock of the hub folder *root*; raises ``HubBusy`` after *timeout* seconds."""
    held = _local.__dict__.setdefault("held", set())
    key = str(Path(root).resolve()).casefold()
    # Already ours (a writer calling another writer): nothing to take.
    if key in held:
        yield
        return
    release = _acquire(PREFIX + hashlib.sha256(key.encode("utf-8")).hexdigest()[:32], timeout)
    if release is None:
        raise HubBusy(t("cli.settings.busy"))
    held.add(key)
    try:
        yield
    finally:
        held.discard(key)
        release()


def locked(function: Callable) -> Callable:
    """Run a writer whose first argument is the hub folder under that folder's write lock."""
    @functools.wraps(function)
    def run(root, *args, **kwargs):
        """The wrapped writer, one at a time."""
        with writing(root):
            return function(root, *args, **kwargs)

    return run
