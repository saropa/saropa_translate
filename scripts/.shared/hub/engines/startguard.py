"""One start of the Ollama server at a time on this PC.

Every start of Ollama by this tool goes through ``engines ollama start`` or the
setup fix; both take this lock. Why: two windows, a console and a dashboard
could each launch the program while the first launch was not yet answering, so
"is it running" said no to all of them.

The operating system's lock is what counts, and it is dropped when the process
ends in any way, so a crashed start never blocks the next one. The file sits in
the user's temp folder, which a checkout and the bundled copy of the tool share.

Not covered: Ollama started outside this tool (its own app, a console).
"""
from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterator
from pathlib import Path

# The lock of model-folder changes already holds the per-system locking calls; one copy of them.
import data_paths  # noqa: E402 - scripts/.shared: the single data-root definition
from hub.engines.blobs import _try_lock, _unlock

LOCK_NAME = "saropa_translate_ollama_start.lock"
# How long a start waits for the server to answer, and how often it asks.
WAIT_S = 30.0
POLL_S = 1.0


def wait_until(answers: Callable[[], bool], sleep: Callable[[float], None],
               tick: Callable[[int, int], None] | None = None) -> bool:
    """Ask *answers* until it says yes or the time is up. *tick* gets checks made and the most there will be."""
    # One check at once, then one per poll up to the limit.
    limit = int(WAIT_S / POLL_S) + 1
    for done in range(1, limit + 1):
        if answers():
            return True
        # The last check failed: nothing left to wait for.
        if done == limit:
            break
        if tick:
            tick(done, limit)
        sleep(POLL_S)
    return False


def lock_path() -> Path:
    """The lock file, shared by every copy of the tool this user runs."""
    folder = data_paths.temp_dir()
    # The lock lives under the data root's tmp folder (never the system temp folder); opening it needs the folder.
    folder.mkdir(parents=True, exist_ok=True)
    return folder / LOCK_NAME


@contextlib.contextmanager
def starting(path: Path | None = None) -> Iterator[bool]:
    """Hold the start lock for this block; yields False when another start holds it.

    A lock file that cannot be opened yields True: an unwritable temp folder must not make Ollama unstartable.
    """
    try:
        handle = open(path or lock_path(), "a+b")  # noqa: SIM115 - closed below, after the unlock
    except OSError:
        yield True
        return
    with handle:
        owned = _try_lock(handle)
        try:
            yield owned
        finally:
            # Only the holder releases; the other caller never took it.
            if owned:
                _unlock(handle)
