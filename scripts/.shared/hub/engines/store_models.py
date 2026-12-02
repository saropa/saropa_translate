"""The models inside one Ollama folder, and deleting or moving some of them (``engines blobs --model``).

Why this exists: the "Ollama folders on this PC" list showed only a folder's size, so the owner could not tell what a
folder held or whether losing it mattered. Each folder now lists its models (names from its own manifests, hf.co ones
included), and the checked ones can be deleted or moved. Blobs are shared between models: a blob is removed only when
no model left in that folder names it.

Safety rules (each one is a refusal or a check in code):

* Only a folder the scan lists, never the store Ollama uses or any folder it may read next (``blobs._check_store_target``:
  links, program files, source projects and in-use folders are refused before anything is read for change).
* Every manifest of the folder must be readable: one unreadable manifest means shared blobs cannot be told apart.
* Move copies each blob through a ``.moving`` name, checks its size AND its sha256 against the blob's own name, and
  only then writes the manifest at the destination. The source of a model is removed only after all of that model's
  files are verified at the destination. A destination manifest that differs is never replaced without ``replace``.
* Nothing is silently partial: every result says which models went, which files remain and why each one failed.

Paths are ``pathlib`` throughout; Windows-only helpers (who holds a file, closing that program) return nothing or
refuse elsewhere.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import time
from collections.abc import Callable
from pathlib import Path

from hub.engines import blobs, trash
from hub.models import model_local

# The manifest folders Ollama has used; a model is the same relative path (host/namespace/repo/tag) in any of them.
MANIFEST_DIRS = blobs.MANIFEST_DIRS
# Newer Ollama keeps per-model data under ``metadata`` with the same relative path; moved and removed with the model.
METADATA_DIR = "metadata"
# Most files whose holders are asked for at once (Restart Manager takes a list; a huge one is slow and not needed).
HOLDER_FILES_MAX = 200
# How long a closed program gets to let go of its files before the retry (polled, not a fixed sleep).
CLOSE_WAIT_SECONDS = 5.0
# Programs never offered for closing: the editor that runs this screen, the shell, Python (the hub itself) and
# Windows' own processes. A file one of these holds gets a sentence (close it yourself) instead of a button.
NEVER_CLOSE = frozenset({"code.exe", "code - insiders.exe", "cursor.exe", "explorer.exe", "python.exe", "pythonw.exe",
                         "py.exe", "svchost.exe", "system", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe",
                         "lsass.exe", "smss.exe", "msmpeng.exe", "searchindexer.exe", "dwm.exe"})


# ---- seams: tests replace these -----------------------------------------------------------------------------------

def _rm_holders(paths: list[Path]) -> list[dict]:
    """Programs holding any of *paths* open, from Windows Restart Manager: ``[{pid, name, image}]``; [] elsewhere.

    Why Restart Manager: it is the documented way to ask "which process has this file open" without admin rights
    (the same API Explorer uses for "the file is open in ..."). Any failure answers [] (nothing named), never raises.
    """
    if os.name != "nt" or not paths:
        return []
    import ctypes  # noqa: PLC0415 - Windows only
    from ctypes import wintypes  # noqa: PLC0415

    class _UniqueProcess(ctypes.Structure):
        """RM_UNIQUE_PROCESS."""

        _fields_ = [("dwProcessId", wintypes.DWORD), ("ProcessStartTime", wintypes.FILETIME)]

    class _ProcessInfo(ctypes.Structure):
        """RM_PROCESS_INFO (app name 256 and service name 64 characters, as in RestartManager.h)."""

        _fields_ = [("Process", _UniqueProcess), ("strAppName", ctypes.c_wchar * 256),
                    ("strServiceShortName", ctypes.c_wchar * 64), ("ApplicationType", ctypes.c_int),
                    ("AppStatus", wintypes.ULONG), ("TSSessionId", wintypes.DWORD), ("bRestartable", wintypes.BOOL)]

    try:
        rm = ctypes.WinDLL("rstrtmgr")
        session = wintypes.DWORD()
        key = ctypes.create_unicode_buffer(64)
        if rm.RmStartSession(ctypes.byref(session), 0, key) != 0:
            return []
        try:
            names = [str(p) for p in paths[:HOLDER_FILES_MAX]]
            arr = (wintypes.LPCWSTR * len(names))(*names)
            if rm.RmRegisterResources(session, len(names), arr, 0, None, 0, None) != 0:
                return []
            needed, count, reasons = wintypes.UINT(0), wintypes.UINT(0), wintypes.DWORD(0)
            rc = rm.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), None, ctypes.byref(reasons))
            # 234 is ERROR_MORE_DATA: the first call only says how many entries there are.
            if rc == 234 and needed.value:
                infos = (_ProcessInfo * needed.value)()
                count = wintypes.UINT(needed.value)
                rc = rm.RmGetList(session, ctypes.byref(needed), ctypes.byref(count), infos, ctypes.byref(reasons))
            else:
                infos = (_ProcessInfo * 0)()
            if rc != 0:
                return []
            return [{"pid": int(infos[i].Process.dwProcessId), "name": infos[i].strAppName or "",
                     "image": _image_name(int(infos[i].Process.dwProcessId))} for i in range(count.value)]
        finally:
            rm.RmEndSession(session)
    except (OSError, AttributeError, ValueError):
        # No Restart Manager (very old Windows) or a call that failed: nothing can be named.
        return []


def _image_name(pid: int) -> str:
    """The program file name of process *pid* (``ollama.exe``), lower case; "" when it cannot be read."""
    if os.name != "nt":
        return ""
    import ctypes  # noqa: PLC0415 - Windows only
    from ctypes import wintypes  # noqa: PLC0415

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # PROCESS_QUERY_LIMITED_INFORMATION: enough for the image name, and allowed for most processes without admin.
    handle = k32.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if not k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return ""
        return Path(buf.value).name.lower()
    finally:
        k32.CloseHandle(handle)


def _end_process(pid: int, force: bool) -> None:
    """Ask process *pid* to close (``taskkill``), or end it when *force*; errors are left to the holder re-check."""
    import subprocess  # noqa: PLC0415 - only after the owner's explicit click

    args = ["taskkill", "/PID", str(pid)] + (["/F"] if force else [])
    # No console window; a hung taskkill must not hold the click forever.
    subprocess.run(args, check=False, capture_output=True, timeout=20,  # noqa: S603 - fixed program, numeric pid
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# Replaced by tests so no real process is ever asked about or closed.
holders_of: Callable[[list[Path]], list[dict]] = _rm_holders
end_process: Callable[[int, bool], None] = _end_process
_sleep: Callable[[float], None] = time.sleep


# ---- reading the models of one folder -----------------------------------------------------------------------------

def list_models(store: Path) -> list[dict]:
    """Every model in *store*: ``{tag, rel, manifests, digests, bytes, error}``, sorted by name.

    ``rel`` is the manifest's path below its manifest folder (host/namespace/repo/tag, posix spelling); ``manifests``
    the manifest files of every manifest folder holding it; ``digests`` the blob file names it needs; ``bytes`` the
    size of those blobs as the manifest states them. A manifest that cannot be read keeps the model with ``error``.
    """
    store = Path(store)
    found: dict[str, dict] = {}
    for folder in MANIFEST_DIRS:
        root = store / folder
        if not root.is_dir():
            continue
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            parts = path.relative_to(root).parts
            # Only host/namespace/repo/tag paths are model manifests (anything else is not a model Ollama lists).
            if len(parts) != 4:
                continue
            tag = _tag(parts)
            # One model may have a manifest in manifests/ (registry.ollama.ai) AND in manifests-v2/ (ollama.com): both
            # are the same model, so they are one row, and deleting or moving it handles both files.
            row = found.setdefault(tag.lower(), {"tag": tag, "rel": "/".join(parts), "manifests": [], "digests": set(),
                                                 "error": None})
            row["manifests"].append(path)
            try:
                # Manifest lists are followed into the manifests they name, so every blob the model needs is known.
                row["digests"] |= blobs.manifest_digests(store, path)
            except (OSError, ValueError, AttributeError) as exc:
                # Kept visible: an unreadable manifest blocks changes to this folder (shared blobs are unknown).
                row["error"] = str(exc) or "unreadable"
    rows = []
    for row in found.values():
        # The size on disk of the blobs it needs (a manifest list states no sizes, so the files are measured).
        sizes = []
        for d in row["digests"]:
            try:
                sizes.append((store / "blobs" / d).stat().st_size)
            except OSError:
                continue
        row["bytes"] = sum(sizes) if sizes else None
        rows.append(row)
    rows.sort(key=lambda r: r["tag"].lower())
    return rows


# Hosts Ollama uses for its own library: registry.ollama.ai (manifests/) and ollama.com (manifests-v2/). Both name the
# same models, so both get the short name Ollama itself shows ("qwen3.5:9b").
OLLAMA_HOSTS = ("registry.ollama.ai", "ollama.com")


def _tag(parts: tuple) -> str:
    """The name a person types for a manifest path, with Ollama's newer host spelled like its older one."""
    host, namespace, repo, tag = parts
    if host in OLLAMA_HOSTS:
        host = model_local.DEFAULT_HOST
    return model_local.display_tag(host, namespace, repo, tag)


def model_rows(store: Path) -> list[dict]:
    """The models of *store* for the page: ``{tag, bytes, error}`` (no paths, no digests). Read only."""
    try:
        return [{"tag": m["tag"], "bytes": m["bytes"], "error": bool(m["error"])} for m in list_models(store)]
    except OSError:
        # An unreadable folder lists no models rather than failing the whole scan.
        return []


def _pick(models: list[dict], tags: list[str]) -> list[dict]:
    """The listed models named by *tags* (case-insensitive); refuses an unreadable folder or an unknown name."""
    bad = [m for m in models if m["error"]]
    if bad:
        # One unreadable manifest: which blobs it shares is unknown, so nothing in the folder may change.
        raise blobs.Refused("unreadable", str(bad[0]["manifests"][0]))
    wanted = {t.lower() for t in tags}
    chosen = [m for m in models if m["tag"].lower() in wanted]
    missing = wanted - {m["tag"].lower() for m in chosen}
    if missing or not chosen:
        raise blobs.Refused("model_not_listed", ", ".join(sorted(missing)) or "-")
    return chosen


def _blob_bytes(store: Path, digests: set[str]) -> list[int]:
    """Sizes of the blobs of *digests* that exist in *store* (a missing one is simply not counted)."""
    out = []
    for d in digests:
        try:
            out.append((Path(store) / "blobs" / d).stat().st_size)
        except OSError:
            continue
    return out


def _blob_and_metadata_files(store: Path, digests: set[str]) -> list[tuple[Path, int]]:
    """The blob files of *digests* and their metadata files, as (path, size), blobs first; missing ones skipped."""
    blob_dir = Path(store) / "blobs"
    files = [(blob_dir / d, (blob_dir / d).stat().st_size) for d in sorted(digests) if (blob_dir / d).is_file()]
    return files + [(p, p.stat().st_size) for p in _metadata_of(store, digests)]


def _metadata_of(store: Path, digests: set[str]) -> list[Path]:
    """The ``metadata/<blob>.json`` files of *digests*: newer Ollama keeps one per blob, named after it."""
    folder = Path(store) / METADATA_DIR
    if not folder.is_dir() or blobs._is_link(folder):  # noqa: SLF001 - a linked metadata folder is never touched
        return []
    return sorted(p for p in (folder / f"{d}.json" for d in digests) if p.is_file())


# ---- failures, said plainly ---------------------------------------------------------------------------------------

def reason_of(exc: OSError) -> str:
    """A stable id for why a file could not be removed: ``locked``, ``denied``, ``missing`` or ``other``."""
    win = getattr(exc, "winerror", None)
    # 32 sharing violation, 33 lock violation: another program has the file open.
    if win in (32, 33):
        return "locked"
    if isinstance(exc, FileNotFoundError):
        return "missing"
    if isinstance(exc, PermissionError) or win == 5:
        return "denied"
    return "other"


def _unlink(path: Path) -> None:
    """Remove one file; a read-only file gets its read-only mark cleared and one more try.

    Why: on Windows a file with the read-only attribute cannot be deleted ("access denied") even by its owner.
    Clearing that one attribute is what Explorer does after asking; the delete was already confirmed on screen.
    """
    try:
        path.unlink()
    except PermissionError:
        mode = path.stat().st_mode
        # Only a read-only file is retried; any other denial is real and reported as it is.
        if mode & stat.S_IWRITE:
            raise
        os.chmod(path, mode | stat.S_IWRITE)
        path.unlink()


def holders(paths: list[Path]) -> list[dict]:
    """Programs holding *paths*, each once, with ``closable`` (False for the editor, Python and Windows itself)."""
    seen: dict[int, dict] = {}
    for h in holders_of([p for p in paths if p.exists()]):
        pid = int(h.get("pid") or 0)
        # Pid 0 is not a process; this process and its parent (the editor that runs the hub) are never closable.
        if pid <= 0 or pid in seen:
            continue
        image = str(h.get("image") or "").lower()
        closable = pid not in (os.getpid(), os.getppid()) and image not in NEVER_CLOSE and bool(image)
        seen[pid] = {"pid": pid, "name": str(h.get("name") or image or pid), "image": image, "closable": closable}
    return list(seen.values())


def close_holders(paths: list[Path], allowed: list[int]) -> list[dict]:
    """Close the programs holding *paths* whose pid the owner clicked (*allowed*); returns those still holding.

    Only a pid that the owner saw named AND that holds one of these files right now is closed, so a stale click can
    never end an unrelated program that reused the number. Each gets a normal close first, then (after up to
    CLOSE_WAIT_SECONDS) an end; a program in NEVER_CLOSE is never touched.
    """
    targets = [h for h in holders(paths) if h["pid"] in set(allowed) and h["closable"]]
    for force in (False, True):
        for h in targets:
            try:
                end_process(h["pid"], force)
            except (OSError, ValueError):
                # taskkill missing or timed out: the re-check below says whether the file is free now.
                pass
        waited = 0.0
        while waited < CLOSE_WAIT_SECONDS:
            left = {h["pid"] for h in holders(paths)}
            targets = [h for h in targets if h["pid"] in left]
            if not targets:
                return []
            _sleep(0.5)
            waited += 0.5
    return targets


# ---- delete --------------------------------------------------------------------------------------------------------

def _remove_files(files: list[tuple[Path, int]], *, to_trash: bool, dry_run: bool, progress, done: int, total: int,
                  failed: list[dict]) -> tuple[int, int]:
    """Remove *files* (path, size) one by one; failures are appended to *failed*. Returns (bytes done, bytes freed)."""
    freed = 0
    for path, size in files:
        if progress:
            progress(done, total, path.name)
        if not dry_run:
            try:
                if to_trash:
                    trash.send(path)
                else:
                    _unlink(path)
            except OSError as exc:
                why = reason_of(exc)
                # A file that is already gone is not a failure: the goal (it is not there) is met.
                if why != "missing":
                    failed.append({"name": path.name, "path": str(path), "bytes": size, "reason": why, "error": str(exc)})
                    done += size
                    continue
        freed += size
        done += size
    return done, freed


def _delete_leftovers(folder: Path, models: list[dict], parts: list[Path], *, to_trash: bool, dry_run: bool,
                      progress) -> dict:
    """Remove the blobs of *folder* that no model there names (what a partly failed delete or move left behind).

    Why: after a failure the models' manifests may be gone while some of their blobs stayed (held by a program). The
    model names no longer exist, so "try again" cannot name them; it removes exactly the unnamed blobs instead.
    """
    if any(m["error"] for m in models):
        # Unknown contents of one manifest: which blobs are unnamed cannot be told, so nothing is removed.
        raise blobs.Refused("unreadable", str(next(m for m in models if m["error"])["manifests"][0]))
    named = set().union(*[m["digests"] for m in models]) if models else set()
    blob_dir = folder / "blobs"
    unnamed = {p.name for p in blob_dir.iterdir() if p.is_file() and blobs.BLOB_RE.match(p.name)
               and p.name not in named} if blob_dir.is_dir() else set()
    # Each leftover blob goes with its metadata file.
    files = _blob_and_metadata_files(folder, unnamed)
    total = sum(s for _p, s in files)
    if to_trash and total:
        blobs._require_trash(folder, total)  # noqa: SLF001
    failed: list[dict] = []
    _done, freed = _remove_files(files, to_trash=to_trash, dry_run=dry_run, progress=progress, done=0, total=total,
                                 failed=failed)
    if not dry_run:
        blobs._remove_empty(parts)  # noqa: SLF001
    result = {"schema": blobs.SCHEMA, "action": "delete", "target": "leftovers", "path": str(folder), "dry_run": dry_run,
              "trashed": to_trash, "models": [], "remaining_models": [], "count": len(files) - len(failed),
              "freed_bytes": freed, "failed": failed}
    _attach_failure_facts(result, folder)
    return result


def delete_models(folder: Path, active: Path, tags: list[str], *, protect: list | None = None, to_trash: bool = False,
                  dry_run: bool = False, leftovers: bool = False,
                  progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Delete the models *tags* of a folder Ollama does not use, keeping every blob another model there still needs.

    Manifests go first, then the blobs only the deleted models named: a stop part-way leaves no model pointing at a
    missing blob. Checking every model is the whole-folder case and goes through ``blobs.delete_store``.
    """
    folder = Path(folder)
    parts = blobs._check_store_target(folder, active, protect)  # noqa: SLF001 - the one guard of whole-folder changes
    blobs._store_busy(folder)  # noqa: SLF001
    models = list_models(folder)
    if leftovers:
        # Retry after a partial failure: the models are already gone, only files no model there names are left.
        return _delete_leftovers(folder, models, parts, to_trash=to_trash, dry_run=dry_run, progress=progress)
    chosen = _pick(models, tags)
    # Every model checked: the whole folder goes (its unused blobs and empty folders too), through the existing path.
    if len(chosen) == len(models):
        result = blobs.delete_store(folder, active, dry_run=dry_run, to_trash=to_trash, protect=protect, progress=progress)
        result["models"] = [m["tag"] for m in chosen]
        result["remaining_models"] = []
        _attach_failure_facts(result, folder)
        return result
    picked = {m["tag"].lower() for m in chosen}
    # Every blob a model that stays still names is kept, whatever the deleted models also named.
    keep = set().union(*[m["digests"] for m in models if m["tag"].lower() not in picked])
    drop = sorted({d for m in chosen for d in m["digests"]} - keep)
    small = [(p, p.stat().st_size) for m in chosen for p in m["manifests"] if p.is_file()]
    total = sum(s for _p, s in small) + sum(_blob_bytes(folder, set(drop)))
    if to_trash:
        blobs._require_trash(folder, total)  # noqa: SLF001 - refuse rather than delete for good unasked
    failed: list[dict] = []
    done, freed_small = _remove_files(small, to_trash=to_trash, dry_run=dry_run, progress=progress, done=0,
                                      total=total, failed=failed)
    # A model whose manifest could not be removed is still installed: its blobs must stay, or it would break.
    still = {m["tag"] for m in chosen if any(f["path"] == str(p) for f in failed for p in m["manifests"])}
    if still:
        kept = set().union(*[m["digests"] for m in chosen if m["tag"] in still])
        drop = [d for d in drop if d not in kept]
    # Each dropped blob goes with its metadata file (newer Ollama keeps one per blob, named after it).
    blob_files = _blob_and_metadata_files(folder, set(drop))
    _done, freed_blobs = _remove_files(blob_files, to_trash=to_trash, dry_run=dry_run, progress=progress, done=done,
                                       total=total, failed=failed)
    if not dry_run:
        # Emptied model folders (host/namespace/repo) go; a folder that still holds a file stays.
        blobs._remove_empty([p for p in parts if p.name != "blobs"])  # noqa: SLF001
    if progress:
        progress(total, total, "")
    gone = [m["tag"] for m in chosen if m["tag"] not in still]
    result = {"schema": blobs.SCHEMA, "action": "delete", "target": "models", "path": str(folder), "dry_run": dry_run,
              "trashed": to_trash, "models": gone, "remaining_models": sorted(still),
              "count": len(small) + len(blob_files) - len(failed), "freed_bytes": freed_small + freed_blobs,
              "failed": failed}
    _attach_failure_facts(result, folder)
    return result


def _attach_failure_facts(result: dict, folder: Path) -> None:
    """Add what the page needs after a partial failure: bytes left, the main reason and who holds the files."""
    failed = result.get("failed") or []
    result["remaining_bytes"] = sum(int(f.get("bytes") or 0) for f in failed)
    if not failed:
        result["reason"] = ""
        result["holders"] = []
        return
    reasons = [f.get("reason") or reason_of(OSError(f.get("error"))) for f in failed]
    # The most common reason is the one the sentence names (all of them stay in the log).
    result["reason"] = max(set(reasons), key=reasons.count)
    paths = [Path(f["path"]) if f.get("path") else Path(folder) / "blobs" / f["name"] for f in failed]
    result["holders"] = holders(paths) if result["reason"] in ("locked", "denied") else []


# ---- move ----------------------------------------------------------------------------------------------------------

def _sha_ok(path: Path, name: str, size: int | None = None) -> bool:
    """True when *path* is a complete blob: its size matches (when known) and its sha256 is the one its name says."""
    try:
        if size is not None and path.stat().st_size != size:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(blobs.CHUNK), b""):
                digest.update(chunk)
    except OSError:
        return False
    return name == f"sha256-{digest.hexdigest()}"


def _copy_hashed(src: Path, target: Path, on_bytes: Callable[[int], None]) -> None:
    """Copy *src* to *target* through a ``.moving`` name, checking size and sha256 against the blob name; raises OSError."""
    temp = target.with_name(target.name + blobs.MOVING_SUFFIX)
    digest = hashlib.sha256()
    try:
        with src.open("rb") as r, temp.open("wb") as w:
            for chunk in iter(lambda: r.read(blobs.CHUNK), b""):
                w.write(chunk)
                digest.update(chunk)
                on_bytes(len(chunk))
        # Both checks before the name is final: a short or corrupt copy never looks like a complete blob.
        if temp.stat().st_size != src.stat().st_size:
            raise OSError(f"size differs after copy: {src.name}")
        if blobs.BLOB_RE.match(src.name) and src.name != f"sha256-{digest.hexdigest()}":
            raise OSError(f"content does not match its name (damaged source file): {src.name}")
        os.replace(temp, target)
    except OSError:
        temp.unlink(missing_ok=True)
        raise


def _copy_small(src: Path, target: Path) -> None:
    """Copy a manifest or metadata file through a temp name and check the bytes are identical; raises OSError."""
    data = src.read_bytes()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + blobs.MOVING_SUFFIX)
    try:
        temp.write_bytes(data)
        if temp.read_bytes() != data:
            raise OSError(f"copy differs: {src.name}")
        os.replace(temp, target)
    except OSError:
        temp.unlink(missing_ok=True)
        raise


def _check_move_dest(folder: Path, dest: Path) -> None:
    """Refuse a destination that is relative, overlaps the source, is a link, or sits in a source project."""
    from hub.pc_profile import model_store  # noqa: PLC0415

    blobs._require_absolute(dest)  # noqa: SLF001
    # Moving into the source itself (or a parent of it) would mix the two folders or move files onto themselves.
    if blobs._inside(dest, folder) or blobs._inside(folder, dest):  # noqa: SLF001
        raise blobs.Refused("dest_inside_store", str(dest))
    probe = blobs._nearest_existing(dest)  # noqa: SLF001
    # A link anywhere at the destination leads to a folder that was not chosen.
    if blobs._is_link(probe) or (probe == dest and blobs.find_link(model_store.store_parts(dest))):  # noqa: SLF001
        raise blobs.Refused("link_inside", str(dest))
    if model_store.inside_git_repo(dest):
        raise blobs.Refused("in_project", str(dest))


def move_models(folder: Path, active: Path, tags: list[str], dest: Path, *, protect: list | None = None,
                replace: bool = False, dry_run: bool = False,
                progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Move the models *tags* from a folder Ollama does not use into *dest* (usually the folder Ollama uses).

    Per model: every blob it needs is copied (or found already present and valid) and checked by size and sha256, then
    its manifest and metadata are written; only after that are its source files removed, and only the blobs no
    unmoved model still needs. A failure leaves that model's source untouched. Refuses before copying anything when
    the destination is unsafe, too full, or holds a different manifest of the same model (unless *replace*).
    """
    folder, dest = Path(folder), Path(dest)
    blobs._check_store_target(folder, active, protect)  # noqa: SLF001
    blobs._store_busy(folder)  # noqa: SLF001
    _check_move_dest(folder, dest)
    models = list_models(folder)
    chosen = _pick(models, tags)
    src_blobs, dst_blobs = folder / "blobs", dest / "blobs"
    # A different manifest of the same model at the destination: never overwritten unasked (the page asks inline).
    conflicts = []
    for m in chosen:
        for path in m["manifests"]:
            there = dest / path.relative_to(folder)
            try:
                if there.is_file() and there.read_bytes() != path.read_bytes():
                    conflicts.append(m["tag"])
                    break
            except OSError:
                conflicts.append(m["tag"])
                break
    if conflicts and not replace:
        raise blobs.Refused("manifest_conflict", ", ".join(conflicts))
    # The blobs to copy: those not already at the destination as a valid copy (size and hash both checked).
    needed = sorted({d for m in chosen for d in m["digests"]})
    missing_src = [d for d in needed if not (src_blobs / d).is_file()]
    if missing_src:
        # A model whose blob is missing here is broken in this folder; copying it would install a broken model.
        raise blobs.Refused("source_blob_missing", missing_src[0])
    sizes = {d: (src_blobs / d).stat().st_size for d in needed}
    present = {d for d in needed if (dst_blobs / d).is_file() and _sha_ok(dst_blobs / d, d, sizes[d])}
    to_copy = [d for d in needed if d not in present]
    total = sum(sizes[d] for d in to_copy)
    probe = blobs._nearest_existing(dest)  # noqa: SLF001
    if not probe.exists():
        raise blobs.Refused("dest_missing", str(dest))
    # Room for the copies plus a margin; the source is removed only afterward, so a same-drive move needs it too.
    free = blobs._free_bytes(probe)  # noqa: SLF001
    if free < total + blobs.KEEP_FREE_OTHER_DRIVE:
        raise blobs.Refused("dest_low_space", str(free))
    state = {"done": 0}
    copied_ok = set(present)
    failed: list[dict] = []
    if not dry_run:
        dst_blobs.mkdir(parents=True, exist_ok=True)
    for d in to_copy:
        if progress:
            progress(state["done"], total, d)
        if dry_run:
            state["done"] += sizes[d]
            copied_ok.add(d)
            continue

        def tick(n: int, name: str = d) -> None:
            """Count copied bytes so the bar moves inside a multi-gigabyte file."""
            state["done"] += n
            if progress:
                progress(state["done"], total, name)

        before = state["done"]
        try:
            _copy_hashed(src_blobs / d, dst_blobs / d, tick)
            copied_ok.add(d)
        except OSError as exc:
            failed.append({"name": d, "path": str(src_blobs / d), "bytes": sizes[d], "reason": reason_of(exc),
                           "error": str(exc)})
            state["done"] = before + sizes[d]
    moved: list[dict] = []
    not_moved: list[str] = []
    for m in chosen:
        # A model moves only when every blob it needs is verified at the destination.
        if not m["digests"] <= copied_ok:
            not_moved.append(m["tag"])
            continue
        try:
            if not dry_run:
                # Blob metadata first (one file per blob, named after it); one already at the destination is kept.
                for path in _metadata_of(folder, m["digests"]):
                    there = dest / path.relative_to(folder)
                    if not there.exists():
                        _copy_small(path, there)
                # The manifests last: only now does the model exist at the destination, complete and checked.
                for path in m["manifests"]:
                    _copy_small(path, dest / path.relative_to(folder))
            moved.append(m)
        except OSError as exc:
            failed.append({"name": m["tag"], "path": str(m["manifests"][0]), "bytes": 0, "reason": reason_of(exc),
                           "error": str(exc)})
            not_moved.append(m["tag"])
    # Source clean-up: the moved models' manifests, then the blobs no model left in the source still needs.
    left_in_source: list[dict] = []
    freed = 0
    if not dry_run and moved:
        removals = [(p, p.stat().st_size) for m in moved for p in m["manifests"] if p.is_file()]
        _d, freed_small = _remove_files(removals, to_trash=False, dry_run=False, progress=None, done=0, total=0,
                                        failed=left_in_source)
        # Re-read the source: what the remaining models name is kept (a blob shared with an unmoved model stays).
        try:
            after = list_models(folder)
            # An unreadable manifest now (written mid-move) means shared blobs are unknown: keep every moved blob.
            keep = set(needed) if any(r["error"] for r in after) else set().union(*[r["digests"] for r in after])
        except OSError:
            keep = set(needed)
        drop = {d for m in moved for d in m["digests"]} - keep
        # The blobs no unmoved model needs, each with its metadata file.
        files = _blob_and_metadata_files(folder, drop)
        _d, freed_blobs = _remove_files(files, to_trash=False, dry_run=False, progress=None, done=0, total=0,
                                        failed=left_in_source)
        freed = freed_small + freed_blobs
        blobs._remove_empty([folder / name for name in (*MANIFEST_DIRS, METADATA_DIR) if (folder / name).is_dir()])  # noqa: SLF001
    if progress:
        progress(total, total, "")
    result = {"schema": blobs.SCHEMA, "action": "move", "target": "models", "path": str(folder),
              "destination": str(dest), "dry_run": dry_run, "models": [m["tag"] for m in moved],
              "remaining_models": not_moved, "count": len(moved), "copied_bytes": state["done"],
              "already_there": len(present), "freed_bytes": freed, "failed": failed,
              # The models are at the destination, but some source files could not be removed (reported, not hidden).
              "left_in_source": left_in_source, "replaced": sorted(set(conflicts)) if replace else []}
    _attach_failure_facts(result, folder)
    if left_in_source and not failed:
        result["holders"] = holders([Path(f["path"]) for f in left_in_source])
    return result
