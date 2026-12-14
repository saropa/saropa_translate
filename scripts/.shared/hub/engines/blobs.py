"""Unused Ollama files: blobs no manifest names, found, deleted or moved (``engines blobs``).

Why this exists: Ollama keeps every pulled model as a manifest plus blob files
(``blobs/sha256-<hex>``). A model that was removed by hand, or a pull that was
replaced, leaves blobs behind that nothing refers to; on one PC they were
gigabytes. This module finds them and acts on them only when asked.

Safety rules (each one is a refusal in code, not a convention):

* A blob is an orphan only when NO manifest of ``manifests/`` or ``manifests-v2/`` names its digest.
  One unreadable manifest makes the whole scan unsafe: what it names is unknown, so nothing is touched.
* Partial files (``sha256-<hex>-partial*``) and any other file that is not a plain ``sha256-<64 hex>``
  are never touched; they are listed so the page can say they were skipped.
* A pull in progress writes partial files, and its finished layers have no manifest until the very end.
  So partial files, or an orphan changed within ``RECENT_SECONDS``, mean Ollama may be mid-pull: delete
  and move refuse (``busy``).
* Delete and move scan again at the moment they act; a list shown earlier is never trusted.
* Move copies, checks the size, then removes the original; a destination inside the models folder, or
  one without room, is refused before anything is copied.

Layouts handled: ``<store>/{blobs,manifests}`` and ``<store>/models/{blobs,manifests}`` (the folder
Ollama uses is the one ``OLLAMA_MODELS`` names; the other layout is looked at only when the named
folder holds neither directory).
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import sys
import time
from collections.abc import Callable
from pathlib import Path

from hub.engines import trash
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

SCHEMA = "engines-blobs.v1"
# A finished blob: sha256- and exactly 64 lowercase hex characters. Anything else (partial, temp) is skipped.
BLOB_RE = re.compile(r"^sha256-[0-9a-f]{64}$")
# Both manifest folders Ollama has used.
MANIFEST_DIRS = ("manifests", "manifests-v2")
# An orphan changed this recently may be a layer of a pull that has not written its manifest yet.
RECENT_SECONDS = 15 * 60
# Free space kept on the destination after a move to another drive.
KEEP_FREE_OTHER_DRIVE = 1_000_000_000
# A destination on the same drive as the store must keep at least this much free (moving there frees nothing).
KEEP_FREE_SAME_DRIVE = 5_000_000_000
# Copy chunk for a move; progress is reported after each chunk.
CHUNK = 8 * 1024 * 1024
# Name of the half-copied file on the destination, so a stopped move never leaves a blob that looks complete.
MOVING_SUFFIX = ".moving"


class Refused(Exception):
    """An action was refused before it changed anything; ``code`` is a stable id for the message and the tests."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


# ---- seams: tests replace these ------------------------------------------------------------------

_clock: Callable[[], float] = time.time
_free_bytes: Callable[[Path], int] = lambda p: shutil.disk_usage(p).free  # noqa: E731
# The pause between the two "is Ollama running" requests; tests replace it so they do not wait.
_sleep: Callable[[float], None] = time.sleep

# What the "is Ollama running" probe can answer. ``unknown`` is its own answer: a timeout or an odd reply must never be
# read as "not running", because Undo would then move files out from under a server that is in fact using them.
OLLAMA_RUNNING, OLLAMA_STOPPED, OLLAMA_UNKNOWN = "running", "stopped", "unknown"
# Wait before the one retry of an indeterminate answer (a server that is busy starting often answers a moment later).
PROBE_RETRY_SECONDS = 1.5


def _is_refusal(exc: BaseException) -> bool:
    """True when *exc* was caused by a connection the machine refused outright (nothing listens on the port).

    Only that proves Ollama is not running. A timeout, a reset or an HTTP error says a process may be there, so they
    are not refusals. The explicit cause chain is walked because the transport wraps the socket error twice (URLError,
    then OllamaUnavailable), and ``URLError.reason`` holds the real error. ``__context__`` is deliberately not followed:
    it holds whatever was being handled when the error was raised, so a timeout raised while handling an earlier
    refusal would wrongly read as a refusal.
    """
    seen: BaseException | None = exc
    for _depth in range(6):
        if seen is None:
            return False
        if isinstance(seen, ConnectionRefusedError):
            return True
        # URLError keeps the socket error in ``reason`` instead of ``__cause__``.
        reason = getattr(seen, "reason", None)
        seen = reason if isinstance(reason, BaseException) else seen.__cause__
    return False


def probe_ollama(read_version: Callable[[], object]) -> str:
    """Ask once, and once more after a short wait when the answer is indeterminate: running, stopped or unknown.

    *read_version* makes one read-only version request and raises when Ollama does not answer. Stopped is returned
    only for a clear refusal; anything else that fails twice (timeout, reset, HTTP error, unreadable reply) is
    ``unknown``, which the caller treats as a reason to refuse, never as "not running".
    """
    from hub.engines.ollama import OllamaError, OllamaUnavailable  # noqa: PLC0415 - heavy module, only needed here

    for attempt in range(2):
        try:
            read_version()
            return OLLAMA_RUNNING
        except OllamaUnavailable as exc:
            # Refused outright: nothing is listening, so the answer is final and needs no retry.
            if _is_refusal(exc):
                return OLLAMA_STOPPED
        except OllamaError:
            # It answered with an HTTP error: a process is there, so this is indeterminate, never stopped.
            pass
        except Exception as exc:  # noqa: BLE001 - any other failure (odd reply shape, reset socket) is "could not tell"
            # A bare refused connection that was not wrapped is still a clear refusal; everything else is
            # indeterminate, and must not crash Undo with a traceback instead of its own refusal sentence.
            if _is_refusal(exc):
                return OLLAMA_STOPPED
        # One retry with a short wait: a timeout during a busy moment is not evidence either way.
        if attempt == 0:
            _sleep(PROBE_RETRY_SECONDS)
    return OLLAMA_UNKNOWN


def resolve_store(store: Path) -> Path:
    """The folder that holds the blobs Ollama uses: *store* itself, or ``<store>/models`` when only that has them."""
    # The named folder is authoritative whenever it has either directory.
    if any((store / name).is_dir() for name in ("blobs", *MANIFEST_DIRS)):
        return store
    inner = store / "models"
    # The other layout: the named folder is Ollama's data folder and the store sits one level down.
    if any((inner / name).is_dir() for name in ("blobs", *MANIFEST_DIRS)):
        return inner
    return store


def _digests_in(data: object) -> set[str]:
    """Every digest one manifest document names (config, layers, and the entries of a manifest list), as blob names."""
    if not isinstance(data, dict):
        raise ValueError("not a manifest object")
    found: set[str] = set()
    # ``manifests`` is the list form Ollama writes to manifests-v2: each entry is another manifest, kept as a blob.
    parts = [data.get("config")] + list(data.get("layers") or []) + list(data.get("manifests") or [])
    for part in parts:
        digest = part.get("digest") if isinstance(part, dict) else None
        # A digest is written sha256:<hex>; the blob file is sha256-<hex>. Lower case: a manifest that spells
        # the hex in capitals still names the (lower-case) blob file, so it must still count as a reference.
        if isinstance(digest, str) and digest:
            found.add(digest.replace(":", "-").lower())
    return found


def _digests_of(manifest: Path) -> set[str]:
    """Every digest one manifest file names, as blob file names (``sha256-<hex>``); raises ValueError when unreadable."""
    return _digests_in(safe_read.read_json(manifest, "blobs._digests_of", encoding="utf-8"))


# A manifest kept as a blob (the entry of a manifest list) is small; anything larger is a weight file, never parsed.
CHILD_MANIFEST_MAX = 1_000_000


def manifest_digests(store: Path, manifest: Path) -> set[str]:
    """Every blob one manifest needs, following manifest lists into the manifests they name (kept as blobs).

    Fix: a manifests-v2 file is a LIST naming other manifests by digest; those manifests are blobs, and THEIR layers
    are the model's files. Reading only config and layers missed both, so a model known only through manifests-v2
    looked like it needed no blobs: its files could be listed as unused, and a move would leave them behind.
    """
    blob_dir = Path(store) / "blobs"

    def needs(data: object) -> tuple[set[str], set[str]]:
        """(blobs this document needs, list entries to follow). A list entry for a variant that was never downloaded
        (another runner's manifest, absent here) is not needed: the model runs from the entry that is present."""
        direct = _digests_in({k: v for k, v in data.items() if k != "manifests"}) if isinstance(data, dict) else set()
        listed = _digests_in({"manifests": data.get("manifests") or []}) if isinstance(data, dict) else set()
        present = {d for d in listed if _entry_present(blob_dir / d)}
        return direct | present, present

    top = safe_read.read_json(manifest, "blobs.manifest_digests", encoding="utf-8")
    # Same rule as before for the file itself: anything but a JSON object is an unreadable manifest.
    if not isinstance(top, dict):
        raise ValueError("not a manifest object")
    found, entries = needs(top)
    queue = set(found)
    seen: set[str] = set()
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        blob = blob_dir / name
        try:
            # Only a small blob can be a manifest; weights are never opened.
            if not blob.is_file() or blob.stat().st_size > CHILD_MANIFEST_MAX:
                # A list entry is a manifest by definition: one that cannot be one leaves the model's files unknown.
                if name in entries:
                    raise ValueError(f"listed manifest cannot be read: {name}")
                continue
            data = json.loads(blob.read_bytes().decode("utf-8"))
        except (OSError, ValueError):
            # Fix: a list entry that is locked, denied or damaged was skipped silently, so the weights it names counted
            # as unused and could be deleted. It now makes the whole manifest unreadable, which blocks every change.
            if name in entries:
                raise
            # Not JSON (a template, a license text): an ordinary blob, nothing more to follow.
            continue
        # A list entry that is JSON but not a manifest (no layers, config or list) names files in a way not understood:
        # treating it as "needs nothing" would leave whatever it refers to open to deletion.
        if name in entries and not (isinstance(data, dict) and any(k in data for k in ("layers", "manifests", "config"))):
            raise ValueError(f"listed entry is not a manifest: {name}")
        if isinstance(data, dict) and ("layers" in data or "manifests" in data or name in entries):
            more, listed_more = needs(data)
            # Entries of a nested list are held to the same rule as the top list's.
            entries |= listed_more
            more -= found
            found |= more
            queue |= more
    return found


def _entry_present(path: Path) -> bool:
    """False only when a listed manifest blob is really absent; any other failure to look at it is raised.

    Why not ``is_file``: it answers False for "access denied" too, which would read as "never downloaded".
    """
    try:
        path.stat()
    except FileNotFoundError:
        return False
    return True


def referenced(store: Path) -> tuple[set[str], list[str]]:
    """Digests named by any manifest of either layout (manifest lists followed), and the manifests that could not be read."""
    names: set[str] = set()
    bad: list[str] = []
    for folder in MANIFEST_DIRS:
        root = store / folder
        if not root.is_dir():
            continue
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            try:
                names |= manifest_digests(store, path)
            except (OSError, ValueError):
                # Unknown contents: the scan cannot say what is unused, so it is marked unsafe.
                bad.append(str(path))
    return names, bad


def inactive_store(named: Path, active: Path) -> dict | None:
    """Another store beside the one in use (the parent of a ``models`` folder) with blobs Ollama does not read.

    Reported as a fact only: its blobs are named by its own manifests, so they are never orphans and never touched.
    """
    other = Path(named).parent
    # Only the classic case: OLLAMA_MODELS names ``<data>/models`` and ``<data>`` still holds an older store.
    if Path(named).name.lower() != "models" or Path(os.path.realpath(other)) == Path(os.path.realpath(active)):
        return None
    folder = other / "blobs"
    if not folder.is_dir():
        return None
    sizes = []
    for p in folder.iterdir():
        try:
            if p.is_file():
                sizes.append(p.stat().st_size)
        except OSError:
            continue
    return {"path": str(other), "blob_count": len(sizes), "blob_bytes": sum(sizes)} if sizes else None


def scan(store: Path) -> dict:
    """Read-only: the orphans, partial files and the reasons an action would be refused. Changes nothing."""
    named = Path(store)
    store = resolve_store(named)
    blobs = store / "blobs"
    now = _clock()
    names, unreadable = referenced(store)
    orphans: list[dict] = []
    partial: list[dict] = []
    kept_bytes = 0
    kept_count = 0
    if blobs.is_dir():
        for path in sorted(blobs.iterdir()):
            try:
                if not path.is_file():
                    continue
                st = path.stat()
            except OSError:
                continue
            if not BLOB_RE.match(path.name):
                # Partial downloads and temp files: never touched, always reported.
                partial.append({"name": path.name, "bytes": st.st_size})
            elif path.name in names:
                kept_count += 1
                kept_bytes += st.st_size
            else:
                orphans.append({"name": path.name, "bytes": st.st_size, "age_days": max(0, int((now - st.st_mtime) // 86400)),
                                "age_seconds": max(0, int(now - st.st_mtime))})
    # Largest first: the two big ones are what the person came to see.
    orphans.sort(key=lambda o: (-o["bytes"], o["name"]))
    recent = [o for o in orphans if o["age_seconds"] < RECENT_SECONDS]
    busy = ""
    if partial:
        busy = "partial"
    elif recent:
        busy = "recent"
    blocked = "unreadable" if unreadable else busy
    return {"schema": SCHEMA, "store": str(store), "blobs_dir": str(blobs), "orphans": orphans,
            "orphan_count": len(orphans), "orphan_bytes": sum(o["bytes"] for o in orphans), "partial": partial,
            "partial_count": len(partial), "unreadable": unreadable, "referenced_count": kept_count,
            "referenced_bytes": kept_bytes,
            # Why delete and move would refuse right now ("" when they may run).
            "blocked": blocked, "busy": bool(busy), "inactive_store": inactive_store(named, store)}


def _same_drive(a: Path, b: Path) -> bool:
    """True when both paths are on one drive (same device id; the drive letter on Windows)."""
    if os.name == "nt":
        return os.path.splitdrive(os.path.abspath(a))[0].lower() == os.path.splitdrive(os.path.abspath(b))[0].lower()
    return os.stat(a).st_dev == os.stat(b).st_dev


def _inside(child: Path, parent: Path) -> bool:
    """True when *child* is *parent* or lies under it (resolved, so links and ``..`` cannot hide it)."""
    c, p = Path(os.path.realpath(child)), Path(os.path.realpath(parent))
    return c == p or p in c.parents


def _require_absolute(dest: Path) -> None:
    """Refuse an empty or relative destination: it would resolve against the process's folder, not a place the person chose."""
    if not str(dest).strip() or not dest.is_absolute():
        raise Refused("dest_relative", str(dest))


def check_destination(store: Path, dest: Path, need: int) -> None:
    """Refuse an unsafe move destination before anything is copied (raises ``Refused``)."""
    store = resolve_store(Path(store))
    # Inside the models folder: the copies would become part of the store, or be mistaken for blobs.
    if _inside(dest, store):
        raise Refused("dest_inside_store", str(dest))
    # The reverse: moving into a parent of the store would later put the store inside the destination.
    if _inside(store, dest):
        raise Refused("dest_contains_store", str(dest))
    probe = dest
    # The folder may not exist yet: space and drive are read from its nearest existing parent.
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    if not probe.exists():
        raise Refused("dest_missing", str(dest))
    free = _free_bytes(probe)
    if _same_drive(store, probe):
        if free < KEEP_FREE_SAME_DRIVE:
            raise Refused("dest_low_space", str(free))
    elif free < need + KEEP_FREE_OTHER_DRIVE:
        raise Refused("dest_low_space", str(free))


def _refuse_if_blocked(found: dict) -> None:
    """The shared guard of delete and move: an unreadable manifest or a pull in progress stops everything."""
    if found["unreadable"]:
        raise Refused("unreadable", found["unreadable"][0])
    if found["busy"]:
        raise Refused("busy", found["blocked"])


def _still_unreferenced(store: Path, name: str) -> bool:
    """True when no manifest names blob *name* right now (read again just before the file is touched).

    Why: the scan that listed the orphan may be seconds old. A manifest written since (a pull that finished)
    must protect its blob, so every removal asks again; an unreadable manifest answers False (unknown = keep).
    """
    names, bad = referenced(store)
    return not bad and name not in names


def _require_trash(path: Path, total: int) -> None:
    """Refuse the trash route (``trash_unavailable``, detail = the reason id) unless the bin can take *total* bytes."""
    verdict = trash.plan(path, total)
    if verdict["mode"] != "trash":
        raise Refused("trash_unavailable", verdict["reason"])


def delete(store: Path, *, dry_run: bool = False, to_trash: bool = False,
           progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Delete the orphans found by a fresh scan; ``dry_run`` reports what would go and removes nothing.

    ``to_trash`` sends each file to the Recycle Bin instead of removing it; it is refused (``trash_unavailable``)
    when the bin cannot take the total, so a delete the person expected to be undoable never turns permanent.
    """
    found = scan(store)
    _refuse_if_blocked(found)
    blobs = Path(found["blobs_dir"])
    total = found["orphan_bytes"]
    if to_trash:
        _require_trash(blobs, total)
    done = 0
    freed = 0
    removed: list[str] = []
    failed: list[dict] = []
    for item in found["orphans"]:
        path = blobs / item["name"]
        if progress:
            progress(done, total, item["name"])
        if not dry_run:
            try:
                # Last look before the file goes: a blob a manifest names now is never removed.
                if not _still_unreferenced(Path(found["store"]), item["name"]):
                    raise OSError("a model manifest now names this file")
                if to_trash:
                    trash.send(path)
                else:
                    path.unlink()
            except OSError as exc:
                # One locked file must not stop the rest; it is reported and left in place.
                failed.append({"name": item["name"], "error": str(exc)})
                done += item["bytes"]
                continue
        removed.append(item["name"])
        freed += item["bytes"]
        done += item["bytes"]
    if progress:
        progress(total, total, "")
    return {"schema": SCHEMA, "action": "delete", "dry_run": dry_run, "trashed": to_trash, "count": len(removed),
            "freed_bytes": freed, "removed": removed, "failed": failed, "partial_skipped": found["partial_count"]}


# ---- unfinished copies: temp files of a move that was stopped before it could remove them -----------------------------

# The hub-folder record of temp files being written right now: {path: process id}. A canceled run is killed, so no
# ``except`` or ``finally`` runs; only a record written BEFORE the copy lets a later run find the half copy again.
COPIES_NAME = "unfinished_copies.json"
# The record file of this run, set by ``tracking_copies`` (None: nothing is recorded, as in a bare library call).
_copy_record: Path | None = None


def _copies_file(root: Path) -> Path:
    """Where the record of temp copies lives, beside the other model records of the hub."""
    return Path(root) / "models" / COPIES_NAME


def _read_copies(record: Path) -> dict[str, list[int]]:
    """The recorded temp files as {path: [pid, process start stamp]}; a missing or damaged record names none."""
    try:
        data = json.loads(record.read_text(encoding="utf-8"))
        return {str(k): [int(v[0]), int(v[1])] for k, v in data.items()}
    except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError):
        # Nothing unrecorded is ever removed, so reading less is the safe side.
        return {}


def _write_copies(record: Path, copies: dict[str, list[int]]) -> None:
    """Replace the record atomically; an empty one is removed."""
    if not copies:
        record.unlink(missing_ok=True)
        return
    record.parent.mkdir(parents=True, exist_ok=True)
    temp = record.with_name(f"{record.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(copies), encoding="utf-8")
    os.replace(temp, record)


def _note_copy(temp: Path, writing: bool) -> None:
    """Add *temp* to the record before it is written, or drop it once it is renamed or removed."""
    if _copy_record is None:
        return
    try:
        copies = _read_copies(_copy_record)
        if writing:
            copies[str(temp)] = [os.getpid(), _process_stamp(os.getpid()) or 0]
        else:
            copies.pop(str(temp), None)
        _write_copies(_copy_record, copies)
    except OSError:
        # The record is a safety net: failing to write it must never stop a copy.
        pass


@contextlib.contextmanager
def tracking_copies(root: Path):
    """Record every temp copy made inside this block under the hub folder *root*."""
    global _copy_record  # noqa: PLW0603 - one record per run, read by the copy helpers of two modules
    before = _copy_record
    _copy_record = _copies_file(root)
    try:
        yield
    finally:
        _copy_record = before


def _process_stamp(pid: int) -> int | None:
    """When process *pid* started (Windows file time), 0 when it runs but that cannot be read, None when it does not run.

    Why the start time and not only the id: Windows reuses ids, and a long-running service holding a dead copy's id
    would hide the half copy for as long as it runs. Windows is asked through OpenProcess: ``os.kill(pid, 0)`` there
    would END the process instead of testing it.
    """
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return None
        except OSError:
            return 0
        return 0
    import ctypes  # noqa: PLC0415 - Windows only
    from ctypes import wintypes  # noqa: PLC0415

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = k32.OpenProcess(0x1000, False, pid)
    if not handle:
        # 5 is access denied: the process exists but may not be looked at.
        return 0 if ctypes.get_last_error() == 5 else None
    try:
        code = wintypes.DWORD()
        # 259 is STILL_ACTIVE.
        if not k32.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:
            return None
        times = [wintypes.FILETIME() for _ in range(4)]
        if not k32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
            return 0
        return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
    finally:
        k32.CloseHandle(handle)


def _pid_alive(pid: int, stamp: int) -> bool:
    """True while the very process that wrote a temp file (same id AND start) still runs."""
    now = _process_stamp(pid)
    # An unreadable start on either side counts as the same process: a copy in progress is never removed.
    return now is not None and (not now or not stamp or now == stamp)


# Replaced by tests so no real process is asked about.
pid_alive: Callable[[int, int], bool] = _pid_alive


def unfinished_copies(root: Path) -> list[tuple[Path, int]]:
    """Recorded temp files whose writing run has ended and that are still on disk, as (path, size)."""
    found = []
    for text, (pid, stamp) in _read_copies(_copies_file(root)).items():
        path = Path(text)
        # Only a name this tool gives its temp files: an edited record can never point at a model file.
        if not path.name.endswith(MOVING_SUFFIX) or pid_alive(pid, stamp):
            continue
        try:
            if path.is_file() and not _is_link(path):
                found.append((path, path.stat().st_size))
        except OSError:
            continue
    return found


def clean_copies(root: Path, *, dry_run: bool = False) -> dict:
    """Remove the unfinished copies (their originals were never removed); what cannot go is reported and kept."""
    removed, freed = 0, 0
    failed: list[dict] = []
    for path, size in unfinished_copies(root):
        if not dry_run:
            try:
                _unlink_file(path)
            except FileNotFoundError:
                pass
            except OSError as exc:
                failed.append({"name": path.name, "path": str(path), "bytes": size, "reason": _reason(exc), "error": str(exc)})
                continue
        removed += 1
        freed += size
    if not dry_run:
        record = _copies_file(root)
        # Entries whose file is gone are dropped; running copies and failed removals stay on record.
        _write_copies(record, {k: v for k, v in _read_copies(record).items() if Path(k).exists() or pid_alive(*v)})
    return {"schema": SCHEMA, "action": "clean_copies", "dry_run": dry_run, "count": removed, "freed_bytes": freed,
            "failed": failed}


def copies_cause(root: Path, folder: Path) -> str:
    """Why *folder*'s blobs folder holds unfinished files, when this tool's own copies explain every one of them.

    ``copies``: each one is a recorded copy whose run has ended (Remove Unfinished Copies clears them). ``moving``: each
    one is recorded and at least one run is still writing. "" when any file is not a recorded copy (a real download may
    be running) or there is none. Why: the blocked sentence said "a download may be running" when the cause was a
    stopped move, so its fix (wait for the download) could never clear it.
    """
    blob_dir = Path(folder) / "blobs"
    try:
        partial = [p for p in blob_dir.iterdir() if p.is_file() and not BLOB_RE.match(p.name)]
    except OSError:
        # An unreadable folder: nothing can be said about its files, so the general sentence stays.
        return ""
    if not partial:
        return ""
    # One spelling per path (Windows ignores case), so a recorded copy matches the file the folder lists.
    recorded = {os.path.normcase(os.path.abspath(k)): v for k, v in _read_copies(_copies_file(root)).items()}
    running = False
    for path in partial:
        entry = recorded.get(os.path.normcase(os.path.abspath(path)))
        # One file the tool did not write: it may belong to a download, so the cause is not known to be a move.
        if entry is None:
            return ""
        running = running or pid_alive(*entry)
    return "moving" if running else "copies"


# ---- one change at a time: two hub runs never change model folders (or their records) together ----------------------

# The lock file in the hub folder. Its content is never read: the operating system's lock on it is what counts, and the
# system drops that lock when the process ends in any way, so a crashed run can never leave it stuck.
LOCK_NAME = "model_folders.lock"


def _lock_file(root: Path) -> Path:
    """Where the lock of model-folder changes lives, beside the records it protects."""
    return Path(root) / "models" / LOCK_NAME


def _try_lock(handle) -> bool:
    """Take the lock on *handle* without waiting; False when another process holds it."""
    if os.name == "nt":
        import msvcrt  # noqa: PLC0415 - Windows only

        handle.seek(0)
        try:
            # One byte at offset 0 is the whole lock; LK_NBLCK fails at once instead of retrying for ten seconds.
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl  # noqa: PLC0415 - POSIX only

    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(handle) -> None:
    """Release the lock taken by ``_try_lock`` (closing the file would release it too; this is the tidy path)."""
    try:
        if os.name == "nt":
            import msvcrt  # noqa: PLC0415

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl  # noqa: PLC0415

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        # Closing the handle right after this releases it in any case.
        pass


@contextlib.contextmanager
def changing_folders(root: Path):
    """Hold the one lock of model-folder changes for this block; ``Refused("folders_busy")`` when another run has it.

    Why: two runs (the dashboard and the extension, or two windows) could delete or move in the same folders at once,
    and each rewrites the leftovers and unfinished-copies records from what it read, so one would drop the other's
    entries. An operating-system lock (not a file that exists or not) is released by the system when the process ends,
    crash included, so it can never stay stuck.
    """
    path = _lock_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+b")  # noqa: SIM115 - held open for the whole block on purpose
    try:
        if not _try_lock(handle):
            # Refused before anything is read for change: the other run finishes on its own and this one is retried.
            raise Refused("folders_busy", "")
        try:
            yield
        finally:
            _unlock(handle)
    finally:
        handle.close()


def _copy_verified(src: Path, target: Path, on_bytes: Callable[[int], None]) -> None:
    """Copy *src* to *target* through a ``.moving`` name and check the size; raises OSError when it differs."""
    temp = target.with_name(target.name + MOVING_SUFFIX)
    _note_copy(temp, True)
    try:
        with src.open("rb") as r, temp.open("wb") as w:
            while True:
                chunk = r.read(CHUNK)
                if not chunk:
                    break
                w.write(chunk)
                on_bytes(len(chunk))
        # Verified before the name is final: a short copy is removed, never kept as a complete-looking blob.
        if temp.stat().st_size != src.stat().st_size:
            raise OSError(f"size differs after copy: {src.name}")
        os.replace(temp, target)
        _note_copy(temp, False)
    except OSError:
        # A full disk or a vanished source mid-copy left a half file on the destination: remove it, then report.
        temp.unlink(missing_ok=True)
        _note_copy(temp, False)
        raise


def _mkdir_tracked(folder: Path, created: list[str]) -> None:
    """``mkdir -p`` that notes, in *created*, every folder it really made (outermost first, once each).

    Why: Undo may remove only folders the Move made. A destination folder that already existed (empty or not) is the
    person's own and must survive an Undo, so the Move records exactly what it created instead of Undo guessing later.
    """
    missing: list[Path] = []
    probe = folder
    while not probe.exists() and probe.parent != probe:
        missing.append(probe)
        probe = probe.parent
    # One folder at a time, outermost first, noted right after it exists: a failure part-way (permissions, full disk)
    # still leaves the folders already made on record, so Undo can clean them up.
    for made in reversed(missing):
        made.mkdir(exist_ok=True)
        text = str(made)
        if text not in created:
            created.append(text)
    folder.mkdir(parents=True, exist_ok=True)


def move(store: Path, dest: Path, *, dry_run: bool = False,
         progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Move the orphans to *dest* (copy, verify the size, then remove the original)."""
    found = scan(store)
    _refuse_if_blocked(found)
    dest = Path(dest)
    _require_absolute(dest)
    check_destination(Path(found["store"]), dest, found["orphan_bytes"])
    blobs = Path(found["blobs_dir"])
    total = found["orphan_bytes"]
    state = {"done": 0}
    moved: list[str] = []
    failed: list[dict] = []
    # Folders this move creates (for Undo to remove again, and only these).
    created: list[str] = []
    if not dry_run:
        _mkdir_tracked(dest, created)
    for item in found["orphans"]:
        src = blobs / item["name"]
        if progress:
            progress(state["done"], total, item["name"])
        if dry_run:
            moved.append(item["name"])
            state["done"] += item["bytes"]
            continue

        def tick(n: int, name: str = item["name"]) -> None:
            """Count copied bytes and report them, so the bar moves inside a multi-gigabyte file."""
            state["done"] += n
            if progress:
                progress(state["done"], total, name)

        before = state["done"]
        try:
            _copy_verified(src, dest / item["name"], tick)
            # The original goes only after the copy's size matched, and only while no manifest names it.
            if not _still_unreferenced(Path(found["store"]), item["name"]):
                raise OSError("a model manifest now names this file; the copy was kept and the original left in place")
            src.unlink()
            moved.append(item["name"])
        except OSError as exc:
            # The original stays when anything failed; the count of what moved stays honest.
            failed.append({"name": item["name"], "error": str(exc)})
            state["done"] = before + item["bytes"]
    if progress:
        progress(total, total, "")
    done_names = set(moved)
    freed = sum(i["bytes"] for i in found["orphans"] if i["name"] in done_names)
    result = {"schema": SCHEMA, "action": "move", "dry_run": dry_run, "destination": str(dest), "count": len(moved),
              "freed_bytes": freed, "moved": moved, "failed": failed, "partial_skipped": found["partial_count"]}
    # What Undo Move needs to send exactly these files back (only what really moved, never a dry run).
    if moved and not dry_run:
        sizes = {i["name"]: i["bytes"] for i in found["orphans"]}
        result["journal"] = {"version": JOURNAL_VERSION, "kind": "orphans", "source": str(Path(found["store"])),
                             "dest": str(dest), "created_dirs": created,
                             "files": [{"from": f"blobs/{n}", "to": n, "bytes": sizes[n]} for n in moved]}
    return result


def unused_models(installed: list[dict], known: Callable[[str], bool], keep: set[str]) -> list[dict]:
    """Installed models neither kept (default, hub model) nor in the registry, as ``{tag, bytes}`` (largest first).

    *installed* is ``model_local.list_installed`` output, *known(tag)* says whether the registry lists the tag,
    *keep* holds lowercase tags that must stay. These are removed with the existing ``engines remove``, never by file.
    """
    rows = []
    for m in installed:
        tag = str(m.get("tag") or "")
        # A damaged manifest has no size and is not a model to offer for removal.
        if not tag or m.get("error") or tag.lower() in keep or known(tag):
            continue
        rows.append({"tag": tag, "bytes": m.get("size_bytes")})
    rows.sort(key=lambda r: (-(r["bytes"] or 0), r["tag"]))
    return rows


# ---- stores: every Ollama-shaped folder on the fixed drives (read only) ---------------------------------------------

# Folder names the shallow search never enters: system folders, caches and source trees hold no store worth finding.
SKIP_DIRS = frozenset({"windows", "$recycle.bin", "system volume information", "program files", "program files (x86)",
                       "programdata", "node_modules", ".git", "appdata", "recovery", "msocache"})
# How deep below a drive root the search looks (root, its children, their children): a stray store sits near the top.
SEARCH_DEPTH = 2
# Stop looking after this long or this many folders, and say so: a slow disk must never hang the page.
SEARCH_SECONDS = 8.0
SEARCH_MAX_DIRS = 20_000


def fixed_roots() -> list[Path]:
    """The roots to search: every fixed drive on Windows (not removable, network or optical), else home and /mnt."""
    if os.name == "nt":
        import ctypes  # noqa: PLC0415 - Windows only
        roots = []
        mask = ctypes.windll.kernel32.GetLogicalDrives()  # type: ignore[attr-defined]
        for i in range(26):
            letter = chr(ord("A") + i)
            # DRIVE_FIXED is 3.
            if mask & (1 << i) and ctypes.windll.kernel32.GetDriveTypeW(f"{letter}:\\") == 3:  # type: ignore[attr-defined]
                roots.append(Path(f"{letter}:\\"))
        return roots
    return [p for p in (Path.home(), Path("/mnt"), Path("/Volumes")) if p.is_dir()]


def looks_like_store(folder: Path) -> bool:
    """True when *folder* holds a ``manifests`` folder, or a ``blobs`` folder with a ``sha256-`` entry."""
    try:
        if (folder / "manifests").is_dir() or (folder / "manifests-v2").is_dir():
            return True
        blobs_dir = folder / "blobs"
        if blobs_dir.is_dir():
            with os.scandir(blobs_dir) as it:
                return any(e.name.startswith("sha256-") for e in it)
    except OSError:
        return False
    return False


def _is_link(path: Path) -> bool:
    """True for a symlink or a Windows junction (``os.walk`` follows junctions: only ``isjunction`` sees them)."""
    junction = getattr(os.path, "isjunction", None)
    return os.path.islink(path) or bool(junction and junction(path))


def find_link(parts: list[Path]) -> Path | None:
    """The first symlink or junction at or below any of *parts*, or None.

    Why: a link inside a model folder can point anywhere (another drive, the active store, a home folder).
    Walking it would list, delete or copy files that are not part of the store, so a store holding one is refused.
    """
    for part in parts:
        if _is_link(part):
            return part
        for dirpath, dirs, _names in os.walk(part):
            for d in dirs:
                if _is_link(Path(dirpath) / d):
                    return Path(dirpath) / d
    return None


def _walk(parts: list[Path]) -> list[tuple[Path, int, float]]:
    """Every file under *parts* as (path, size, mtime), from ONE stat per file (a vanished file is skipped).

    Why one stat: the folder's Updated day needs each file's mtime, and a second stat pass doubled the
    file-system calls on a large store (slow on a network disk).
    """
    files: list[tuple[Path, int, float]] = []
    for part in parts:
        for dirpath, dirs, names in os.walk(part):
            # Belt and braces beside find_link: a linked folder is never entered.
            dirs[:] = [d for d in dirs if not _is_link(Path(dirpath) / d)]
            for name in names:
                p = Path(dirpath) / name
                try:
                    st = p.stat()
                    files.append((p, st.st_size, st.st_mtime))
                except OSError:
                    continue
    return files


def _tree(parts: list[Path]) -> list[tuple[Path, int]]:
    """Every file under *parts* with its size (stat only; a file that vanishes mid-walk is skipped)."""
    return [(p, size) for p, size, _m in _walk(parts)]


def _iso_day(stamp: float) -> str:
    """Local calendar day (YYYY-MM-DD) of a POSIX timestamp: the short date the page shows."""
    return time.strftime("%Y-%m-%d", time.localtime(stamp))


def folder_created(folder: Path) -> float:
    """When *folder* was created, as a timestamp, per platform.

    ``st_birthtime`` is the real creation time wherever Python exposes it (macOS, BSDs, Windows from Python 3.12),
    so it is tried first. Without it, ``st_ctime`` is the creation time only on Windows (older Pythons; on Linux and
    macOS it is the inode change time, which moves on every rename or chmod and would mislabel the folder as new),
    so every other platform falls back to the modification time.
    """
    st = folder.stat()
    birth = getattr(st, "st_birthtime", None)
    if birth is not None:
        return float(birth)
    if sys.platform == "win32":
        return st.st_ctime
    return float(st.st_mtime)


def folder_updated(folder: Path, mtimes: list[float]) -> float:
    """The most recent modification among the files' *mtimes*, or the folder's own modification time when it holds none."""
    return max(mtimes) if mtimes else folder.stat().st_mtime


def where_label(folder: Path) -> dict:
    """Which disk holds *folder*, as data the page words: ``{kind, name}``.

    Why data and not a string: the words ("drive F:", "this Mac") are translated by the page. ``drive`` is a Windows
    drive letter; ``volume`` is a mounted macOS volume (``/Volumes/<name>``); ``boot`` is the macOS startup disk
    (everything outside /Volumes); ``none`` is any other platform, where no drive label applies.
    """
    text = str(folder)
    if sys.platform == "win32":
        letter = os.path.splitdrive(text)[0]
        # A network path (\\server\share) has no drive letter: splitdrive returns the whole UNC prefix, which the
        # page would print as "drive \\server\share". Only a letter-and-colon prefix is a drive.
        return {"kind": "drive", "name": letter} if letter and not letter.startswith(("\\\\", "//")) else {"kind": "none", "name": ""}
    if sys.platform == "darwin":
        parts = Path(text).parts
        # parts is ("/", "Volumes", "<name>", ...) for a mounted volume.
        if len(parts) >= 3 and parts[1] == "Volumes":
            return {"kind": "volume", "name": parts[2]}
        return {"kind": "boot", "name": ""}
    return {"kind": "none", "name": ""}


def store_row(folder: Path, active: bool) -> dict:
    """One store for the page: path, disk, size of its model folders, blob count, dates and the reasons to be careful."""
    from hub.pc_profile import model_store  # noqa: PLC0415 - shared folder helpers

    parts = model_store.store_parts(folder)
    walked = _walk(parts)
    files = [(p, size) for p, size, _m in walked]
    blob_dir = folder / "blobs"
    try:
        created = _iso_day(folder_created(folder))
        updated = _iso_day(folder_updated(folder, [m for _p, _s, m in walked]))
    except OSError:
        # An unreadable folder shows no dates rather than failing the whole scan.
        created = updated = None
    return {"path": str(folder), "drive": os.path.splitdrive(str(folder))[0] or str(folder)[:1], "where": where_label(folder),
            "created": created, "updated": updated, "active": active,
            "bytes": sum(s for _p, s in files),
            "blob_count": sum(1 for p, _s in files if p.parent == blob_dir),
            # An install folder (ollama.exe beside the store) keeps its program: only the model folders are ever touched.
            "holds_program": model_store.holds_program(folder), "in_project": model_store.inside_git_repo(folder),
            # The models it holds, by name (owner: "the UI needs to tell me those models"), from its own manifests.
            "models": _store_models().model_rows(folder)}


def _store_models():
    """The store_models module (imported on use: it imports this one)."""
    from hub.engines import store_models  # noqa: PLC0415

    return store_models


def discover(active: Path, extra: list | None = None, *, roots: list[Path] | None = None,
             clock: Callable[[], float] = time.monotonic, keep: list | None = None) -> tuple[list[dict], bool]:
    """Stores on this PC, the active one first and each path once; ``(rows, search_was_cut_short)``. Read only.

    *keep* names folders a failed run left recorded files in: they stay listed (``leftovers_only`` when nothing else
    would list them), so Remove Leftover Files is still offered after a new scan.
    """
    from hub.pc_profile import model_store  # noqa: PLC0415 - shared folder helpers

    found: list[Path] = []
    for raw in model_store.candidate_stores(active, list(extra or [])):
        # Known locations are listed when they hold a store (the active one always is, so a missing one shows).
        if model_store.same_folder(raw, active) or looks_like_store(raw):
            found.append(raw)
    started = clock()
    seen_dirs = 0
    cut = False

    def walk(folder: Path, depth: int) -> None:
        """Look at *folder*, then its subfolders until SEARCH_DEPTH; stops quietly when the budget is spent."""
        nonlocal seen_dirs, cut
        if cut:
            return
        if seen_dirs >= SEARCH_MAX_DIRS or clock() - started > SEARCH_SECONDS:
            cut = True
            return
        seen_dirs += 1
        if looks_like_store(folder) and not any(model_store.same_folder(folder, f) for f in found):
            found.append(folder)
        if depth >= SEARCH_DEPTH:
            return
        try:
            children = sorted(e.path for e in os.scandir(folder) if e.is_dir(follow_symlinks=False))
        except OSError:
            return
        for child in children:
            name = os.path.basename(child).lower()
            # System, cache and a store's own parts are never searched.
            if name in SKIP_DIRS or name in model_store.STORE_PARTS:
                continue
            walk(Path(child), depth + 1)

    for root in (roots if roots is not None else fixed_roots()):
        walk(Path(root), 0)
    # Fix: a folder holding only metadata files after a failed run was no longer a store to the search, so a new scan
    # dropped it and its Remove Leftover Files with it. Folders with recorded leftovers are listed whatever they hold.
    kept: list[Path] = []
    for raw in keep or []:
        p = Path(raw)
        # A linked folder is never listed (its files are elsewhere); one already found is listed once.
        if p.is_dir() and not _is_link(p):
            kept.append(p)
            if not any(model_store.same_folder(p, f) for f in found):
                found.append(p)
    rows = [store_row(p, model_store.same_folder(p, active)) for p in found]
    held = {r["path"] for r in rows if any(model_store.same_folder(r["path"], k) for k in kept)}
    for r in rows:
        # Listed only for its leftovers: the page offers Remove Leftover Files there, not a whole-folder Move or Delete.
        r["leftovers_only"] = r["path"] in held and not r["active"] and r["blob_count"] == 0 and not r["models"]
    # A non-active folder with manifests but no blobs frees nothing: left out so the list names only what matters,
    # unless a failed run's files are still recorded there.
    rows = [r for r in rows if r["active"] or r["blob_count"] > 0 or r["path"] in held]
    # The active store first, then the rest by size (the big stray ones are what the person looks for).
    rows.sort(key=lambda r: (not r["active"], -r["bytes"], r["path"].lower()))
    return rows, cut


# ---- ignored stores -------------------------------------------------------------------------------------------------

def _ignored_file(root: Path) -> Path:
    """Where the hub remembers stores the person chose to stop seeing."""
    return Path(root) / "models" / "ignored_stores.json"


def load_ignored(root: Path) -> list[str]:
    """Paths to hide; a missing or damaged file hides nothing (a hidden store is only a convenience)."""
    try:
        data = json.loads(_ignored_file(root).read_text(encoding="utf-8"))
        return [p for p in data.get("paths", []) if isinstance(p, str)]
    except (OSError, ValueError, AttributeError):
        return []


def ignore(root: Path, path: str) -> list[str]:
    """Remember *path* as ignored (once, compared as a folder); returns the new list."""
    from hub.pc_profile import model_store  # noqa: PLC0415

    paths = load_ignored(root)
    if not any(model_store.same_folder(path, p) for p in paths):
        paths.append(str(path))
        target = _ignored_file(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"paths": paths}, indent=2) + "\n", encoding="utf-8")
    return paths


def unignore(root: Path, path: str) -> list[str]:
    """Stop ignoring *path* (compared as a folder); returns the new list.

    Why: Ignore runs on one click (plan 9.8, undo not confirm), so its Undo must show the folder again. A path that
    is not in the list changes nothing (the list file is not rewritten), so a second Undo is harmless.
    """
    from hub.pc_profile import model_store  # noqa: PLC0415

    paths = load_ignored(root)
    kept = [p for p in paths if not model_store.same_folder(path, p)]
    # Only rewritten when something was taken out, so an Undo of nothing touches no file.
    if len(kept) != len(paths):
        target = _ignored_file(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"paths": kept}, indent=2) + "\n", encoding="utf-8")
    return kept


# ---- acting on a whole non-active store -----------------------------------------------------------------------------

def require_listed(folder: Path, active: Path, extra: list | None = None, *,
                   roots: list[Path] | None = None) -> None:
    """Refuse a ``--store`` the scan would not list (``not_listed``): only discovered stores may be acted on whole.

    Why: ``--store`` came straight from the command line, so any folder with a ``blobs`` or ``manifests``
    subfolder (another program's data, a drive root) could be named. Running the same discovery the scan runs
    and demanding a match means a path outside what the page showed is never touched, whatever it is typed as.
    """
    from hub.pc_profile import model_store  # noqa: PLC0415

    rows, _cut = discover(active, extra, roots=roots)
    if not any(model_store.same_folder(row["path"], folder) for row in rows):
        raise Refused("not_listed", str(folder))


def _check_store_target(folder: Path, active: Path, protect: list | None = None,
                        need_store: bool = True) -> list[Path]:
    """The model folders of a stray store that may be deleted or moved; raises ``Refused`` for anything unsafe.

    *protect* lists other folders Ollama may read (its next start's variable, the app's setting, the hub's chosen
    folder): the server log names only the store of the LAST start, so these count as in use too.
    """
    from hub.pc_profile import model_store  # noqa: PLC0415

    folder = Path(folder)
    # The store Ollama uses is never touched whole: only its unused blobs may go (delete/move without --store).
    if model_store.same_folder(folder, active) or any(model_store.same_folder(folder, p) for p in protect or [] if p):
        raise Refused("active_store", str(folder))
    # The folder itself is a link or junction: its files live elsewhere (possibly the store in use), so it is never
    # acted on. Checked before is_dir, which follows the link.
    if _is_link(folder):
        raise Refused("link_inside", str(folder))
    # ``need_store`` is off only for removing a failed run's recorded files, when blobs and manifests may be gone.
    if not folder.is_dir() or (need_store and not model_store.holds_store(folder)):
        raise Refused("not_a_store", str(folder))
    # A source project's folder holds code and history, never a store to clear.
    if model_store.inside_git_repo(folder):
        raise Refused("in_project", str(folder))
    parts = model_store.store_parts(folder)
    for part in parts:
        # Any model folder that is, holds or sits inside the active store's folders would damage it.
        if any(model_store.overlaps_store(part, s) for s in [active, *(protect or [])] if s):
            raise Refused("overlaps_active", str(part))
    # A link inside the store can lead anywhere; its target is not this store's to delete or move.
    link = find_link(parts)
    if link is not None:
        raise Refused("link_inside", str(link))
    # A program file inside a model folder (ollama.exe, a DLL) is not model data: the folder was not made by Ollama
    # for models alone, so nothing in it is removed. The install folder BESIDE the parts is fine: only parts are touched.
    for part in parts:
        if model_store.holds_program(part):
            raise Refused("program_inside", str(part))
    return parts


def _store_busy(folder: Path) -> None:
    """A stray store with partial files or just-written blobs may still be receiving a download: refuse."""
    found = scan(folder)
    if found["partial_count"]:
        raise Refused("busy", "partial")
    now = _clock()
    blob_dir = Path(folder) / "blobs"
    for blob in (blob_dir.glob("sha256-*") if blob_dir.is_dir() else []):
        try:
            # A finished pull writes its manifest last, so referenced and unreferenced blobs both count.
            if now - blob.stat().st_mtime < RECENT_SECONDS:
                raise Refused("busy", "recent")
        except OSError:
            continue


def _reason(exc: OSError) -> str:
    """The stable reason id of a failed removal (``locked``, ``denied``, ``missing``, ``other``): one rule, in store_models."""
    from hub.engines import store_models  # noqa: PLC0415 - store_models imports this module

    return store_models.reason_of(exc)


def _unlink_file(path: Path) -> None:
    """Remove one file, clearing a Windows read-only mark first when that is what refused it (store_models._unlink)."""
    from hub.engines import store_models  # noqa: PLC0415

    store_models._unlink(path)  # noqa: SLF001 - the one removal helper


def delete_store(folder: Path, active: Path, *, dry_run: bool = False, to_trash: bool = False,
                 protect: list | None = None, progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Delete a non-active store's model folders (never the folder itself, which may hold a program).

    ``to_trash`` sends each model folder to the Recycle Bin as one item (refused with ``trash_unavailable`` when
    the bin cannot take the whole size); otherwise the files are removed for good.
    """
    parts = _check_store_target(folder, active, protect)
    _store_busy(Path(folder))
    # Fix: blobs went first, so a locked manifest left a model listed whose files were already gone. Manifests now go
    # first; if any of them stays, the files it names are kept (``kept``) and the model still works.
    parts = sorted(parts, key=lambda p: p.name not in MANIFEST_DIRS)
    files = _tree(parts)
    total = sum(s for _p, s in files)
    done = 0
    failed: list[dict] = []
    kept: list[int] = []
    if to_trash:
        _require_trash(Path(folder), total)
        for part in parts:
            inside = [(p, s) for p, s in files if part in p.parents]
            if progress:
                progress(done, total, part.name)
            # A manifest folder that stayed: the other folders go as one item each, so they stay whole too.
            if part.name not in MANIFEST_DIRS and any(_in_manifests(Path(folder), f["path"]) for f in failed):
                kept.extend(s for _p, s in inside)
                done += sum(s for _p, s in inside)
                continue
            if not dry_run:
                try:
                    trash.send(part)
                except OSError as exc:
                    # The whole folder stays; each file in it is reported as left in place, with its path and the
                    # reason id, so the page can say why and ask who holds the files.
                    # Fix: every file of the part was reported as left even when the Shell had already moved some of
                    # them; only the files still on disk failed.
                    failed.extend({"name": p.name, "path": str(p), "error": str(exc), "bytes": s,
                                   "reason": _reason(exc)} for p, s in inside if os.path.lexists(p))
            done += sum(s for _p, s in inside)
    else:
        # Read once, after the last manifest: the blobs that must stay (empty when every manifest went).
        needed: set[str] | None = None
        for path, size in files:
            if progress:
                progress(done, total, path.name)
            if not _in_manifests(Path(folder), path):
                if needed is None:
                    needed = _still_needed(Path(folder)) if failed else set()
                # A blob (or its metadata file) of a manifest that could not be removed stays.
                if "*" in needed or path.name.removesuffix(".json") in needed:
                    kept.append(size)
                    done += size
                    continue
            if not dry_run:
                try:
                    _unlink_file(path)
                except FileNotFoundError:
                    # Already gone (removed meanwhile): the goal is met, so it is not a failure.
                    pass
                except OSError as exc:
                    # Kept with its path and reason id so the page can say why and who holds it (never silent).
                    failed.append({"name": path.name, "path": str(path), "error": str(exc), "bytes": size,
                                   "reason": _reason(exc)})
            done += size
        if not dry_run:
            _remove_empty(parts)
    if progress:
        progress(total, total, "")
    return {"schema": SCHEMA, "action": "delete", "target": "store", "path": str(folder), "dry_run": dry_run,
            "trashed": to_trash, "count": len(files) - len(failed) - len(kept),
            "freed_bytes": total - sum(f["bytes"] for f in failed) - sum(kept), "failed": failed}


def _in_manifests(folder: Path, path: Path | str) -> bool:
    """True when *path* is a manifest folder of *folder* or lies inside one."""
    rel = Path(path).relative_to(folder).parts
    return bool(rel) and rel[0] in MANIFEST_DIRS


def _still_needed(folder: Path) -> set[str]:
    """Blob names the manifests left in *folder* need; ``{"*"}`` (keep everything) when one of them cannot be read."""
    try:
        names, bad = referenced(folder)
    except OSError:
        return {"*"}
    return {"*"} if bad else names


def move_store(folder: Path, active: Path, dest: Path, *, dry_run: bool = False, protect: list | None = None,
               progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Move a non-active store's model folders under *dest* (copy, check each size, remove the original file)."""
    from hub.pc_profile import model_store  # noqa: PLC0415

    folder, dest = Path(folder), Path(dest)
    parts = _check_store_target(folder, active, protect)
    _store_busy(folder)
    _require_absolute(dest)
    files = _tree(parts)
    total = sum(s for _p, s in files)
    # The destination must be outside both stores, free of store folders of its own (no merging) and roomy enough.
    if model_store.same_folder(dest, folder) or model_store.folder_within(dest, folder):
        raise Refused("dest_inside_store", str(dest))
    if model_store.move_target_conflict(dest, [active, folder, *(protect or [])]):
        raise Refused("dest_conflict", str(dest))
    check_destination(folder, dest, total)
    state = {"done": 0}
    failed: list[dict] = []
    moved = 0
    # Relative paths (posix spelling, so the journal reads the same on every platform) of the files that really moved.
    moved_rel: list[str] = []
    # Files that failed to move stay in the original store; Undo must not mistake them for something added later.
    left_rel: list[str] = []
    # Size of each moved file (checked again by Undo) and the folders this move creates in the destination.
    moved_size: dict[str, int] = {}
    created: list[str] = []
    for path, size in files:
        rel = path.relative_to(folder)
        if progress:
            progress(state["done"], total, path.name)
        if dry_run:
            state["done"] += size
            moved += 1
            continue

        def tick(n: int, name: str = path.name) -> None:
            """Count copied bytes so the bar moves inside a multi-gigabyte file."""
            state["done"] += n
            if progress:
                progress(state["done"], total, name)

        before = state["done"]
        try:
            target = dest / rel
            _mkdir_tracked(target.parent, created)
            _copy_verified(path, target, tick)
            # The original goes only after the copy's size matched.
            path.unlink()
            moved += 1
            moved_rel.append(rel.as_posix())
            moved_size[rel.as_posix()] = size
        except OSError as exc:
            failed.append({"name": path.name, "error": str(exc), "bytes": size})
            left_rel.append(rel.as_posix())
            state["done"] = before + size
    if not dry_run:
        _remove_empty(parts)
    if progress:
        progress(total, total, "")
    result = {"schema": SCHEMA, "action": "move", "target": "store", "path": str(folder), "destination": str(dest),
              "dry_run": dry_run, "count": moved, "freed_bytes": total - sum(f["bytes"] for f in failed), "failed": failed}
    # What Undo Move needs to send exactly these files back (the same relative path on both sides).
    if moved_rel and not dry_run:
        result["journal"] = {"version": JOURNAL_VERSION, "kind": "store", "source": str(folder), "dest": str(dest),
                             "created_dirs": created,
                             "files": [{"from": r, "to": r, "bytes": moved_size[r]} for r in moved_rel], "known": left_rel}
    return result


# ---- Undo Move: send the last move back (the hub remembers only that one move) --------------------------------------

# Where the hub remembers the last move; one file in the folder that already holds ignored_stores.json. A new move
# overwrites it, so only the last move can be undone and nothing accumulates.
LAST_MOVE_NAME = "last_move.json"
# Record layout version. 1 (no ``version`` field) had no folder list and no sizes; 2 adds ``created_dirs`` and per-file
# ``bytes``. A record with a newer version than this build knows is refused, never guessed at.
JOURNAL_VERSION = 2
# Refusals after which the record can never apply, so it is removed (a retry could only get the same sentence).
UNDO_NEVER_APPLIES = frozenset({"undo_record_stale"})


def _last_move_file(root: Path) -> Path:
    """Where the hub keeps the record of the last move (replaced by every move, removed once undone)."""
    return Path(root) / "models" / LAST_MOVE_NAME


def _safe_rel(rel: object) -> bool:
    """True for a plain relative path inside its folder (no drive, no leading slash, no ``..``): a damaged or edited
    record must never make Undo write or remove files outside the two folders it names."""
    if not isinstance(rel, str) or not rel:
        return False
    parts = rel.split("/")
    return not any(p in ("", ".", "..") or ":" in p or "\\" in p for p in parts)


def _valid_journal(data: object) -> dict | None:
    """The record when it has the expected shape and every path is safe, else None (treated as no record)."""
    if not isinstance(data, dict) or data.get("kind") not in ("orphans", "store"):
        return None
    if not isinstance(data.get("source"), str) or not isinstance(data.get("dest"), str) or not data["source"] or not data["dest"]:
        return None
    files = data.get("files")
    if not isinstance(files, list) or not files:
        return None
    for item in files:
        if not isinstance(item, dict) or not _safe_rel(item.get("from")) or not _safe_rel(item.get("to")):
            return None
        # ``bytes`` is optional (older records have none); when present it must be a plain non-negative number.
        size = item.get("bytes")
        if size is not None and (isinstance(size, bool) or not isinstance(size, int) or size < 0):
            return None
    # ``created_dirs``: absolute folders the move made (version 2); a list of non-empty strings or absent.
    made = data.get("created_dirs", [])
    if not isinstance(made, list) or not all(isinstance(d, str) and d and Path(d).is_absolute() for d in made):
        return None
    # ``known``: files that may already sit in the original store without being "something new" (left behind by a
    # partly failed move, or restored by an earlier partial Undo). Optional; same safety rule as the file paths.
    known = data.get("known", [])
    if not isinstance(known, list) or not all(_safe_rel(k) for k in known):
        return None
    return data


def save_last_move(root: Path, journal: dict) -> None:
    """Remember *journal* as the one move that can be undone (replaces any earlier one).

    Written to a temp file beside the record, then swapped in with ``os.replace`` (atomic on Windows and macOS): a
    crash or full disk mid-write leaves the old record intact instead of a half-written one that reads as damaged.
    """
    target = _last_move_file(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    # A per-process name: the extension and a terminal may both save, and must not share one temp file.
    temp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        temp.write_text(json.dumps(journal, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, target)
    except OSError:
        # Do not leave the temp file behind; the caller decides what a failed save means.
        temp.unlink(missing_ok=True)
        raise


def load_last_move(root: Path) -> dict | None:
    """The remembered move, or None when there is none or the file is damaged (nothing to undo is the safe answer)."""
    try:
        return _valid_journal(json.loads(_last_move_file(root).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def clear_last_move(root: Path) -> None:
    """Forget the remembered move (it was undone, so a second Undo has nothing to send back)."""
    _last_move_file(root).unlink(missing_ok=True)


def _nearest_existing(path: Path) -> Path:
    """The folder itself or its closest parent that exists (free space and drive are read from it)."""
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    return probe


def _check_record(journal: dict) -> None:
    """Refuse a record this build cannot trust.

    ``undo_record_stale`` (a version below 1 or not a number, or folders that nest) can never become valid, so the
    caller removes the record. ``undo_record_newer`` (a version above ``JOURNAL_VERSION``) was written by a later build
    whose fields are not understood here; guessing could remove the wrong files, but the record is kept for that build.
    """
    version = journal.get("version", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise Refused("undo_record_stale", f"version {version}")
    # Newer than this build: a later build may read it, so it is refused but kept (never removed by an older build).
    if version > JOURNAL_VERSION:
        raise Refused("undo_record_newer", str(version))
    source, dest = Path(journal["source"]), Path(journal["dest"])
    # A record whose two folders contain one another does not describe a move this tool makes (its own checks refuse
    # that destination), so it was edited or came from elsewhere.
    if _inside(source, dest) or _inside(dest, source):
        raise Refused("undo_record_stale", str(dest))


def _chain_created(ancestor: Path, dest: Path, made: set[str]) -> bool:
    """True when *ancestor* and every folder between it and *dest* (inclusive) were recorded as created by the Move.

    Why: ``mkdir -p`` makes an unbroken chain down to the destination. A folder above the destination that is not
    part of such a chain pre-existed (or the record was edited), so it is never removed.
    """
    return str(dest) in made and all(str(p) in made for p in dest.parents if p == ancestor or ancestor in p.parents)


def _remove_created_dirs(journal: dict, source: Path, dest: Path) -> None:
    """Remove the folders the Move created in the destination, deepest first, and only while each is empty.

    Fix: Undo used to remove every empty parent folder between a restored file and the destination, which also
    removed empty folders that existed in the destination before the Move. Now only the folders the Move recorded
    can go, so a pre-existing empty folder survives. A record without the list (version 1) removes nothing.
    """
    made = set(journal.get("created_dirs", []))
    for text in sorted(made, key=len, reverse=True):
        folder = Path(text)
        # A folder must be the destination, one of its parents (made by ``mkdir -p``) or below it; never near the
        # source store, and never a link or a drive root.
        related = _inside(folder, dest) or (_inside(dest, folder) and _chain_created(folder, dest, made))
        if not related or _inside(folder, source) or _inside(source, folder) or folder.parent == folder or _is_link(folder):
            continue
        try:
            # rmdir only succeeds on an empty folder: anything the person put there since stays untouched.
            folder.rmdir()
        except OSError:
            continue


def undo_move(journal: dict, *, dry_run: bool = False, ollama_state: str = OLLAMA_STOPPED, in_use: list | None = None,
              progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Send the files of the remembered move back to where they came from (copy, check the size, remove the copy).

    Refuses, before anything is copied, when: the record is unusable (``undo_none``); the record is of an unknown
    version or its folders nest (``undo_record_stale``, removed by the caller); the moved files are gone from the
    destination (``undo_dest_missing``) or no longer have the recorded size (``undo_size_changed``); the original
    location is taken, that is a file is already there or a model folder of the original store holds files
    (``undo_source_taken``); Ollama is running and either folder is one it uses (``undo_in_use``), or its state
    could not be read (``undo_running_unknown``); the original drive is missing or full (``undo_source_missing``,
    ``undo_low_space``). Nothing is ever overwritten: a file already at the original path is a refusal, not a merge.
    """
    from hub.pc_profile import model_store  # noqa: PLC0415 - shared folder helpers

    journal = _valid_journal(journal)  # type: ignore[assignment]
    if journal is None:
        raise Refused("undo_none")
    _check_record(journal)
    source, dest = Path(journal["source"]), Path(journal["dest"])
    # (where the file is now, where it came from): the record says both per file, relative to its folder.
    pairs = [(dest.joinpath(*f["to"].split("/")), source.joinpath(*f["from"].split("/"))) for f in journal["files"]]
    present = [(cur, orig) for cur, orig in pairs if cur.is_file()]
    # The moved files were removed or the destination drive is gone: there is nothing to send back.
    if not dest.is_dir() or not present:
        raise Refused("undo_dest_missing", str(dest))
    # Original location taken: never overwrite or merge into something that is there now.
    for _cur, orig in present:
        if orig.exists():
            raise Refused("undo_source_taken", str(orig))
    if journal["kind"] == "store":
        # A whole-store move removed the emptied model folders; a file in one of them that this move did not put there
        # (a new pull) means the place is taken. Fix: files this very move left behind or an earlier partial Undo
        # restored are expected there, otherwise a retry after a partial Undo would be refused for its own files.
        expected = {f["from"] for f in journal["files"]} | set(journal.get("known", []))
        for name in sorted({f["from"].split("/")[0] for f in journal["files"]}):
            part = source / name
            if part.exists() and not part.is_dir():
                raise Refused("undo_source_taken", str(part))
            for found in (part.rglob("*") if part.is_dir() else []):
                if found.is_file() and found.relative_to(source).as_posix() not in expected:
                    raise Refused("undo_source_taken", str(found))
    # Ollama reads the folder while it runs: files must not move in or out from under it.
    # "Running" and "could not tell" both count as a server that may be reading the folder; only a clear "stopped"
    # lets the files move. The two get different sentences because their fixes differ (quit it, or wait and retry).
    if ollama_state != OLLAMA_STOPPED:
        folders = [Path(s) for s in (in_use or []) if s]
        for mine in (source, dest):
            if any(model_store.same_folder(mine, s) or model_store.folder_within(mine, s) or model_store.folder_within(s, mine)
                   for s in folders):
                raise Refused("undo_running_unknown" if ollama_state == OLLAMA_UNKNOWN else "undo_in_use", str(mine))
    # A file whose size differs from what the Move recorded was replaced or changed since: sending it back would put
    # something else at the original path. Kept on record (the person can put the original back and retry).
    recorded = {dest.joinpath(*f["to"].split("/")): f["bytes"] for f in journal["files"] if f.get("bytes") is not None}
    for cur, _orig in present:
        try:
            changed = cur in recorded and cur.stat().st_size != recorded[cur]
        except OSError:
            # Vanished between the check above and now: the per-file loop below reports it.
            changed = False
        if changed:
            raise Refused("undo_size_changed", str(cur))
    probe = _nearest_existing(source)
    if not probe.exists():
        raise Refused("undo_source_missing", str(source))
    total = sum(cur.stat().st_size for cur, _orig in present)
    free = _free_bytes(probe)
    # The copy needs room before the copy in the destination is removed.
    if free < total:
        raise Refused("undo_low_space", str(free))
    state = {"done": 0}
    # Bytes of the files that really came back (read before each copy is removed, so the size is still known).
    sizes = {"restored": 0}
    restored: list[str] = []
    failed: list[dict] = []
    here = {c for c, _o in present}
    # Files that are no longer in the destination: reported once, then dropped from the record (nothing can send them
    # back, and keeping them would make every later Undo fail on them).
    gone: set[str] = set()
    for cur, orig in pairs:
        if cur not in here:
            failed.append({"name": cur.name, "error": "not found in the destination"})
            gone.add(orig.relative_to(source).as_posix())
            continue
        if progress:
            progress(state["done"], total, cur.name)
        try:
            size = cur.stat().st_size
        except OSError as exc:
            # Fix: a file removed by another process mid-run aborted the whole undo and left the record stale;
            # it is now reported for itself and the rest continue.
            failed.append({"name": cur.name, "error": str(exc)})
            gone.add(orig.relative_to(source).as_posix())
            continue
        if dry_run:
            restored.append(orig.relative_to(source).as_posix())
            sizes["restored"] += size
            state["done"] += size
            continue

        def tick(n: int, name: str = cur.name) -> None:
            """Count copied bytes so the bar moves inside a multi-gigabyte file."""
            state["done"] += n
            if progress:
                progress(state["done"], total, name)

        before = state["done"]
        try:
            orig.parent.mkdir(parents=True, exist_ok=True)
            _copy_verified(cur, orig, tick)
            # The copy in the destination goes only after the restored file's size matched.
            cur.unlink()
            restored.append(orig.relative_to(source).as_posix())
            sizes["restored"] += size
        except OSError as exc:
            failed.append({"name": cur.name, "error": str(exc)})
            state["done"] = before + size
    # Once, after every file is handled: the folders the Move itself made go if empty (never pre-existing ones).
    if not dry_run:
        _remove_created_dirs(journal, source, dest)
    if progress:
        progress(total, total, "")
    done = set(restored)
    # Files still at the destination stay on record, so Undo Move can be tried again for them.
    remaining = [f for f in journal["files"] if f["from"] not in done and f["from"] not in gone]
    return {"schema": SCHEMA, "action": "undo_move", "dry_run": dry_run, "source": str(source), "destination": str(dest),
            "count": len(restored), "bytes": sizes["restored"], "failed": failed, "remaining": remaining,
            "restored": restored}


def _remove_empty(parts: list[Path]) -> None:
    """Remove the emptied model folders, deepest first; a folder that still holds a file (a failure) stays."""
    for part in parts:
        for dirpath, _dirs, _names in sorted(os.walk(part), key=lambda t: -len(t[0])):
            # A link is never removed here (find_link refused stores holding one; this keeps the rule local).
            if _is_link(Path(dirpath)):
                continue
            try:
                os.rmdir(dirpath)
            except OSError:
                continue
