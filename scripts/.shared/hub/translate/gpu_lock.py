"""The machine-wide GPU lock shared with the Saropa Workspace extension and Saropa Contacts' old translation script.

Why this exists: the extension launches GPU jobs from pins and schedules, and its own run guard keeps a lock file per
NAME in the user's temp folder. A model run of this tool that ignored that file could load a second multi-gigabyte
model while a pinned job held the GPU. Honoring the same file lets either side see the other and refuse cleanly
("already running") instead of failing late or running out of video memory.

The convention (the extension's ``LockRecord``, also written by Contacts' ``acquire_shared_lock``):

* path ``<temp folder>/saropa-workspace-locks/<name>.lock``;
* content JSON ``{"pid", "host", "startedAt" (epoch milliseconds), "label"}``;
* the name is ``SAROPA_GPU_LOCK_NAME``, else ``nllb-gpu``, with every character outside ``[A-Za-z0-9._-]`` turned
  into ``-``.

Held means: a record from another host (it cannot be checked from here), or one whose process still runs on this
host, or one that cannot be read (an unreadable record errs toward held, so a running job is never stomped). A
record of a dead process on this host is stale and is replaced. A record of this very process is not a block: a
run inside a run (a preview in a run) must not refuse itself.

Writes are best effort: a temp folder that cannot be written never stops a run, because losing the coordination is
acceptable and refusing to translate over a file error is not. The record is removed when the run ends, and only
when this process wrote it.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import socket
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import data_paths  # noqa: E402 - scripts/.shared: the single data-root definition
from hub.engines.blobs import _process_stamp

# The name every GPU job of the Saropa tools shares unless the environment names another.
DEFAULT_NAME = "nllb-gpu"
NAME_ENV = "SAROPA_GPU_LOCK_NAME"
# Tests (and a PC with a locked-down temp folder) point the lock files elsewhere with this variable.
DIR_ENV = "SAROPA_GPU_LOCK_DIR"
FOLDER = "saropa-workspace-locks"
# Written into the record so the other side's refusal can name who holds the GPU.
LABEL = "saropa_translate"


@dataclass(frozen=True)
class Holder:
    """Who holds the lock, as far as its record says (every field may be empty when the record was unreadable)."""

    name: str
    label: str = ""
    pid: int = 0
    host: str = ""


class GpuLockHeld(RuntimeError):
    """The GPU lock is held by another job; ``holder`` says whose (the cause code ``gpu_lock_held``)."""

    def __init__(self, holder: Holder):
        """Keep the holder for the cause line."""
        super().__init__(f"the GPU lock {holder.name!r} is held by {holder.label or 'another job'}")
        self.holder = holder


def lock_name(environ: dict | None = None) -> str:
    """The lock's name: ``SAROPA_GPU_LOCK_NAME`` or the default, in the characters the extension allows."""
    raw = (environ if environ is not None else os.environ).get(NAME_ENV, "").strip() or DEFAULT_NAME
    # The same collapse as the extension, so both sides land on one file name.
    return re.sub(r"[^A-Za-z0-9._-]", "-", raw)


def lock_path(name: str | None = None) -> Path:
    """The record's file for *name* (the current name when omitted)."""
    base = os.environ.get(DIR_ENV, "").strip()
    folder = Path(base) if base else data_paths.temp_dir() / FOLDER
    return folder / f"{name or lock_name()}.lock"


def _read(path: Path) -> dict | None:
    """The record, or None when there is no file; an unreadable file reads as an empty record (held)."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError:
        # A file that cannot be opened may well be in use: treat it as held, never as free.
        return {}
    try:
        doc = json.loads(text)
    except ValueError:
        return {}
    return doc if isinstance(doc, dict) else {}


def holder_of(path: Path, name: str) -> Holder | None:
    """The live holder of the lock at *path*, or None when it is free, stale or this process's own."""
    record = _read(path)
    # No record: free.
    if record is None:
        return None
    pid = record.get("pid") if isinstance(record.get("pid"), int) else 0
    host = str(record.get("host") or "")
    label = str(record.get("label") or "")
    who = Holder(name, label, pid, host)
    # An unreadable record (empty dict) errs toward held.
    if not record:
        return who
    # Another PC (a shared temp folder): its process cannot be tested from here, so it counts as running.
    if host and host != socket.gethostname():
        return who
    # This process's own record: a nested use must not block itself.
    if pid == os.getpid():
        return None
    # A record without a usable id cannot be shown stale.
    if pid <= 0:
        return who
    # Dead on this PC: stale, to be replaced.
    return who if _process_stamp(pid) is not None else None


def acquire(name: str | None = None) -> Holder | None:
    """Take the lock; returns the live holder instead when another job has it, None when taken (or not writable)."""
    chosen = name or lock_name()
    path = lock_path(chosen)
    held = holder_of(path, chosen)
    if held is not None:
        return held
    record = {"pid": os.getpid(), "host": socket.gethostname(), "startedAt": int(time.time() * 1000), "label": LABEL}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record), encoding="utf-8")
    except OSError:
        # Best effort by design (module docstring): the run goes on without the shared record.
        pass
    return None


def release(name: str | None = None) -> None:
    """Remove the record, only when it is this process's own (a newer holder's record is never deleted)."""
    path = lock_path(name or lock_name())
    record = _read(path)
    if record and record.get("pid") == os.getpid():
        with contextlib.suppress(OSError):
            path.unlink()


@contextlib.contextmanager
def holding(name: str | None = None) -> Iterator[None]:
    """Hold the lock for this block; raises :class:`GpuLockHeld` when another job has it."""
    chosen = name or lock_name()
    # A nested use (a run that starts another) already owns the record: it neither rewrites nor removes it, or the
    # inner block's end would free the GPU for another job while the outer run still holds it.
    own = _read(lock_path(chosen))
    if own and own.get("pid") == os.getpid():
        yield
        return
    held = acquire(chosen)
    if held is not None:
        raise GpuLockHeld(held)
    try:
        yield
    finally:
        release(chosen)
