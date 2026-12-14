"""The models inside one Ollama folder, and deleting or moving some of them (``engines blobs --model``).

Why this exists: the "Ollama folders on this PC" list showed only a folder's size, so the owner could not tell what a
folder held or whether losing it mattered. Each folder now lists its models (names from its own manifests, hf.co ones
included), and the checked ones can be deleted or moved. Blobs are shared between models: a blob is removed only when
no model left in that folder names it.

Safety rules (each one is a refusal or a check in code):

* Only a folder the scan lists, never the store Ollama uses or any folder it may read next (``blobs._check_store_target``:
  links, program files, source projects and in-use folders are refused before anything is read for change).
* Every manifest of the folder must be readable: one unreadable manifest means shared blobs cannot be told apart.
* Manifests are expected at host/namespace/repo/tag. A file at another depth is treated as a manifest of unknown
  layout: what it names is never removed by a model change, and one that cannot be read blocks model changes.
- Move copies each blob through a ``.moving`` name, checks its size AND its sha256 against the blob's own name, and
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
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# The manifest folders Ollama has used; a model is the same relative path (host/namespace/repo/tag) in any of them.
MANIFEST_DIRS = blobs.MANIFEST_DIRS
# Newer Ollama keeps per-model data under ``metadata`` with the same relative path; moved and removed with the model.
METADATA_DIR = "metadata"
# Most files whose holders are asked for at once (Restart Manager takes a list; a huge one is slow and not needed).
HOLDER_FILES_MAX = 200
# How long a closed program gets to let go of its files before the retry (polled, not a fixed sleep).
CLOSE_WAIT_SECONDS = 5.0
# Files Windows and macOS drop into folders; at an unexpected depth they are not manifests and name nothing.
JUNK_NAMES = frozenset({"desktop.ini", "thumbs.db", ".ds_store"})
# The hub-folder record of the files a failed delete or move left behind, per folder: the only files a retry removes.
LEFTOVERS_NAME = "leftovers.json"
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
    done = subprocess.run(args, check=False, capture_output=True, timeout=20,  # noqa: S603 - fixed program, numeric pid
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    # The holder re-check still decides the outcome; a refusal's exit code and words are kept in errors.log.
    from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

    crash.note_exit(f"store_models end_process pid {pid} (force={force})", done)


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
            except (OSError, ValueError, AttributeError, TypeError) as exc:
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
    # A manifest file at an unexpected depth that cannot be read could name any blob, so no model of this folder can
    # be changed on its own: every row carries the error, which gives the page its whole-folder Move and Delete.
    unknown = _other_manifests(store)[2]
    if unknown:
        for row in rows:
            row["error"] = row["error"] or f"unreadable file list: {unknown[0]}"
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


def close_holders(paths: list[Path], allowed: list[int], forced: list[int] | None = None) -> list[dict]:
    """Close the programs holding *paths* whose pid the owner clicked; returns those still holding afterward.

    *allowed* get a normal close request only (the program may ask to save and stay open). *forced* are ended at once;
    that is a separate click whose button says unsaved work is lost. Only a pid that holds one of these files right
    now is touched, so a stale click can never end an unrelated program that reused the number; a program in
    NEVER_CLOSE is never touched.
    """
    force_set = set(forced or [])
    targets = [h for h in holders(paths) if h["pid"] in (set(allowed) | force_set) and h["closable"]]
    for h in targets:
        try:
            end_process(h["pid"], h["pid"] in force_set)
        except (OSError, ValueError) as exc:
            # taskkill missing or timed out: the re-check below says whether the file is free now.
            from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

            crash.note(f"store_models close_holders pid {h['pid']}", exc)
    waited = 0.0
    while targets and waited < CLOSE_WAIT_SECONDS:
        left = {h["pid"] for h in holders(paths)}
        targets = [h for h in targets if h["pid"] in left]
        if targets:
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
                # The Shell can report a refusal after it already moved the file: gone is done.
                why = "missing" if to_trash and not os.path.lexists(path) else reason_of(exc)
                # A file that is already gone is not a failure: the goal (it is not there) is met.
                if why != "missing":
                    failed.append({"name": path.name, "path": str(path), "bytes": size, "reason": why, "error": str(exc)})
                    done += size
                    continue
        freed += size
        done += size
    return done, freed


def _still_listed(folder: Path, chosen: list[dict]) -> set[str]:
    """The tags of *chosen* that *folder* still lists after a run; all of them when it cannot be read again."""
    try:
        left = {m["tag"].lower() for m in list_models(folder)}
    except OSError:
        return {m["tag"] for m in chosen}
    return {m["tag"] for m in chosen if m["tag"].lower() in left}


def _other_manifests(folder: Path) -> tuple[set[str], list[Path], list[Path]]:
    """Files in a manifest folder that are not host/namespace/repo/tag: ``(blobs they name, files, unreadable ones)``.

    Why: the model list shows only that layout, but a file at another depth may still be a manifest (a layout this
    version does not know). What it names is never removed by a model delete, move or leftovers retry; one that cannot
    be read blocks those changes. Known system files (``desktop.ini``) are not manifests.
    """
    names: set[str] = set()
    files: list[Path] = []
    bad: list[Path] = []
    for sub in MANIFEST_DIRS:
        root = Path(folder) / sub
        if not root.is_dir():
            continue
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            if len(path.relative_to(root).parts) == 4 or path.name.lower() in JUNK_NAMES:
                continue
            files.append(path)
            try:
                names |= blobs.manifest_digests(Path(folder), path)
            except (OSError, ValueError, AttributeError, TypeError):
                bad.append(path)
    return names, files, bad


def _other_references(folder: Path) -> set[str]:
    """Blobs named by manifest files of an unexpected layout; raises ``Refused`` when one of them cannot be read."""
    names, _files, bad = _other_manifests(folder)
    if bad:
        raise blobs.Refused("unreadable", str(bad[0]))
    return names


# ---- the record of a failed run's files ----------------------------------------------------------------------------

def _leftovers_file(root: Path) -> Path:
    """Where the hub remembers what failed runs left behind."""
    return Path(root) / "models" / LEFTOVERS_NAME


def _read_record(root: Path) -> dict:
    """The whole record; missing or damaged means nothing is recorded, so nothing may be removed as a leftover."""
    try:
        data = json.loads(_leftovers_file(root).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        # A record that exists but cannot be read raises instead, so a save never replaces it with less.
        return {}
    return data if isinstance(data, dict) else {}


def _record_key(folder: Path) -> str:
    """One spelling per folder: ``normcase`` folds case on Windows only.

    Fix: the key was also lower-cased everywhere, so on macOS and Linux two folders differing only in case shared one
    record, and the key could not be used as the folder's path again (``leftover_folders``). On Windows ``normcase``
    already lower-cases, so records written before this fix keep their key.
    """
    return os.path.normcase(os.path.abspath(folder)).rstrip("\\/")


def leftover_folders(root: Path) -> list[Path]:
    """Folders whose recorded leftovers are still on disk (the scan keeps listing them; read only)."""
    try:
        record = _read_record(root)
    except OSError:
        # An unreadable record lists nothing extra; the retry itself reports the record problem.
        return []
    out = []
    for key, held in record.items():
        folder = Path(key)
        if not isinstance(held, dict):
            continue
        try:
            if still_there(folder, {n: None for n in held if blobs.BLOB_RE.match(str(n))}):
                out.append(folder)
        except OSError:
            # A file that vanished or cannot be read while being looked at: the folder is simply not added.
            continue
    return out


def load_leftovers(root: Path, folder: Path) -> dict[str, str | None]:
    """The files the last failed run on *folder* left: ``{blob name: move destination, or None for a delete}``."""
    try:
        held = _read_record(root).get(_record_key(folder))
    except OSError:
        return {}
    if not isinstance(held, dict):
        return {}
    return {n: (d if isinstance(d, str) else None) for n, d in held.items() if blobs.BLOB_RE.match(n)}


def save_leftovers(root: Path, folder: Path, files: dict[str, str | None]) -> None:
    """Remember *files* as what *folder*'s last run left behind (empty: forget the folder)."""
    record = _read_record(root)
    if files:
        record[_record_key(folder)] = files
    elif record.pop(_record_key(folder), None) is None:
        return
    target = _leftovers_file(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, target)


def still_there(folder: Path, files: dict[str, str | None]) -> dict[str, str | None]:
    """The entries of *files* whose blob or metadata file is still in *folder* (the rest are done with)."""
    return {n: d for n, d in files.items() if _blob_and_metadata_files(Path(folder), {n})}


def _leftover_names(failed: list[dict], dest: Path | None) -> dict[str, str | None]:
    """The blob names behind *failed* entries (a metadata file counts for its blob), each with the move destination."""
    names = (str(f.get("name") or "").removesuffix(".json") for f in failed)
    return {n: (str(dest) if dest else None) for n in names if blobs.BLOB_RE.match(n)}


def _delete_leftovers(folder: Path, models: list[dict], parts: list[Path], wanted: dict[str, str | None], *,
                      to_trash: bool, dry_run: bool, progress, on_check) -> dict:
    """Remove the recorded files *wanted* of a failed run, and only while no model in *folder* names them.

    Why a record and not "every unnamed blob": a folder can hold files that were unused long before the failed run,
    and the person confirmed only the chosen models. A file left by a Move goes only while the copy at the destination
    it was moved to still matches its sha256.
    """
    if any(m["error"] for m in models):
        # Unknown contents of one manifest: which blobs are unnamed cannot be told, so nothing is removed.
        raise blobs.Refused("unreadable", str(next(m for m in models if m["error"])["manifests"][0]))
    if not wanted:
        raise blobs.Refused("leftovers_unknown", str(folder))
    named = set().union(_other_references(folder), *[m["digests"] for m in models])
    blob_dir = folder / "blobs"
    # Recorded, still unnamed, in recorded order.
    unnamed = [n for n in sorted(wanted) if n not in named]
    files = _blob_and_metadata_files(folder, set(unnamed))
    total = sum(s for _p, s in files)
    if to_trash and total:
        blobs._require_trash(folder, total)  # noqa: SLF001
    failed: list[dict] = []
    freed = 0
    done = 0
    removed = 0
    check_total = sum(s for p, s in files if p.parent == blob_dir and wanted.get(p.name))
    checked = {"done": 0}
    unverified: set[str] = set()
    for path, size in files:
        name = path.name.removesuffix(".json")
        dest = wanted.get(name)
        if name in unverified:
            continue
        if dest and path.parent == blob_dir and not dry_run:
            # Hashed immediately before this one file is removed: the shortest possible gap.
            if not _good_copy(path, Path(dest) / "blobs" / name, name, size,
                              _ticker(on_check, checked, check_total, name, "verify")):
                unverified.add(name)
                failed.append({"name": name, "path": str(path), "bytes": size, "reason": "unverified",
                               "error": "the copy at the destination does not match"})
                continue
        before = len(failed)
        done, got = _remove_files([(path, size)], to_trash=to_trash, dry_run=dry_run, progress=progress, done=done,
                                  total=total, failed=failed)
        freed += got
        # Counted one by one: a file skipped because its blob's copy did not verify is neither removed nor failed.
        removed += len(failed) == before
    if not dry_run:
        blobs._remove_empty(parts)  # noqa: SLF001
    result = {"schema": blobs.SCHEMA, "action": "delete", "target": "leftovers", "path": str(folder), "dry_run": dry_run,
              "trashed": to_trash, "models": [], "remaining_models": [], "count": removed,
              "freed_bytes": freed, "failed": failed,
              # What is still left of the record: the next retry removes exactly these.
              "leftover_files": {n: wanted[n] for n in _leftover_names(failed, None)}}
    _attach_failure_facts(result, folder)
    return result


def _preflight_models(folder: Path, tags: list[str], closing: set[int]) -> list[dict] | None:
    """The chosen models, refused now if they cannot be changed; None when only a program in *closing* is in the way.

    An unreadable file is tolerated only while one of the programs about to be closed holds it. Any other refusal
    must happen before a program is closed and its unsaved work lost for nothing.
    """
    try:
        chosen = _pick(list_models(folder), tags)
        _other_references(folder)
    except blobs.Refused as exc:
        if exc.code == "unreadable" and closing & {h["pid"] for h in holders([Path(exc.detail)])}:
            return None
        raise
    return chosen


def check_delete(folder: Path, active: Path, tags: list[str], *, protect: list | None = None,
                 to_trash: bool = False, leftovers: dict | None = None, closing: set[int] | None = None) -> None:
    """The refusals of a model delete or leftovers retry that can be known before any program is closed.

    Changes nothing. *leftovers* is the failed run's record when only its files are to be removed.
    """
    folder = Path(folder)
    if leftovers is not None and not leftovers:
        raise blobs.Refused("leftovers_unknown", str(folder))
    blobs._check_store_target(folder, active, protect, need_store=leftovers is None)  # noqa: SLF001
    blobs._store_busy(folder)  # noqa: SLF001
    if leftovers is None and _preflight_models(folder, tags, closing or set()) is None:
        return
    if to_trash:
        need = (_chosen_bytes(folder, tags) if leftovers is None
                else sum(s for _p, s in _blob_and_metadata_files(folder, set(leftovers))))
        blobs._require_trash(folder, need)  # noqa: SLF001


def _chosen_bytes(folder: Path, tags: list[str]) -> int:
    """About how much a delete of *tags* sends away; used only to ask the Recycle Bin before a program is closed."""
    wanted = {t.lower() for t in tags}
    models = list_models(folder)
    # Fix: with every model checked the run goes through the whole-folder delete, which asks the bin for the whole
    # folder (unused files included). Asking here for less let a program be closed and the run then be refused.
    if models and wanted >= {m["tag"].lower() for m in models} and not _other_manifests(folder)[1]:
        from hub.pc_profile import model_store  # noqa: PLC0415

        return sum(s for _p, s in blobs._tree(model_store.store_parts(folder)))  # noqa: SLF001
    return sum(m["bytes"] or 0 for m in models if m["tag"].lower() in wanted)


def delete_models(folder: Path, active: Path, tags: list[str], *, protect: list | None = None, to_trash: bool = False,
                  dry_run: bool = False, leftovers: dict[str, str | None] | None = None,
                  progress: Callable[[int, int, str], None] | None = None,
                  on_check: Callable[[int, int, str, str], None] | None = None) -> dict:
    """Delete the models *tags* of a folder Ollama does not use, keeping every blob another model there still needs.

    Manifests go first, then the blobs only the deleted models named: a stop part-way leaves no model pointing at a
    missing blob. Checking every model is the whole-folder case and goes through ``blobs.delete_store``.
    """
    folder = Path(folder)
    # The one guard of whole-folder changes (a leftovers retry may find the store parts already gone).
    parts = blobs._check_store_target(folder, active, protect, need_store=leftovers is None)  # noqa: SLF001
    blobs._store_busy(folder)  # noqa: SLF001
    models = list_models(folder)
    if leftovers is not None:
        # Retry after a partial failure: only the files that run recorded, and only while no model names them.
        return _delete_leftovers(folder, models, parts, leftovers, to_trash=to_trash, dry_run=dry_run,
                                 progress=progress, on_check=on_check)
    chosen = _pick(models, tags)
    other, other_files, _bad = _other_manifests(folder)
    # Every model checked: the whole folder goes (its unused blobs and empty folders too), through the existing path.
    # Not when a manifest of another layout is there: the whole-folder path would remove it and the blobs it names.
    if len(chosen) == len(models) and not other_files:
        result = blobs.delete_store(folder, active, dry_run=dry_run, to_trash=to_trash, protect=protect, progress=progress)
        # Fix: every model was reported as deleted even when its manifest stayed. What is still listed is what remains.
        still_tags = _still_listed(folder, chosen) if result["failed"] else set()
        result["models"] = [m["tag"] for m in chosen if m["tag"] not in still_tags]
        result["remaining_models"] = sorted(still_tags)
        result["leftover_files"] = _leftover_names(result["failed"], None)
        _attach_failure_facts(result, folder)
        return result
    picked = {m["tag"].lower() for m in chosen}
    # Every blob a model that stays still names is kept, whatever the deleted models also named.
    keep = set().union(other, *[m["digests"] for m in models if m["tag"].lower() not in picked])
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
              "failed": failed, "leftover_files": _leftover_names(failed, None),
              # Manifest files of another layout stay, with what they name; the verdict says so.
              "kept_unlisted": len(other_files)}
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
    if result.get("trashed"):
        # The Shell's error says little: the bin is asked again (full or switched off since the plan?), and when it
        # would still take the files, whoever holds them is the reason.
        plan = trash.plan(Path(folder), result["remaining_bytes"])
        if plan["mode"] != "trash":
            result["trash_reason"] = plan["reason"]
        elif not result["holders"]:
            result["holders"] = holders(paths)
            if result["holders"]:
                result["reason"] = "locked"


# ---- move ----------------------------------------------------------------------------------------------------------

def _ticker(on_check, state: dict, total: int, name: str, stage: str) -> Callable[[int], None] | None:
    """A byte counter that reports hashing progress as *stage* (``present`` or ``verify``); None when nobody listens."""
    if on_check is None:
        return None

    def tick(n: int) -> None:
        """Add the bytes just hashed and report done of total."""
        state["done"] += n
        on_check(state["done"], total, name, stage)

    return tick


def _sha_ok(path: Path, name: str, size: int | None = None, on_bytes: Callable[[int], None] | None = None) -> bool:
    """True when *path* is a complete blob: its size matches (when known) and its sha256 is the one its name says."""
    try:
        if size is not None and path.stat().st_size != size:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(blobs.CHUNK), b""):
                digest.update(chunk)
                if on_bytes:
                    on_bytes(len(chunk))
    except OSError:
        return False
    return name == f"sha256-{digest.hexdigest()}"


def _good_copy(src: Path, copy: Path, name: str, size: int, on_bytes: Callable[[int], None] | None = None) -> bool:
    """True when *copy* is a real, separate and matching copy of blob *name*, so *src* may be removed.

    A link at the copy or its folder, or a path that resolves to the source itself, is not a copy: hashing it would
    read the source, and removing the source would leave nothing.
    """
    if blobs._is_link(copy) or blobs._is_link(copy.parent):  # noqa: SLF001
        return False
    if os.path.normcase(os.path.realpath(copy)) == os.path.normcase(os.path.realpath(src)):
        return False
    return _sha_ok(copy, name, size, on_bytes)


def _copy_hashed(src: Path, target: Path, on_bytes: Callable[[int], None]) -> None:
    """Copy *src* to *target* through a ``.moving`` name, checking size and sha256 against the blob name; raises OSError."""
    temp = target.with_name(target.name + blobs.MOVING_SUFFIX)
    digest = hashlib.sha256()
    blobs._note_copy(temp, True)  # noqa: SLF001 - recorded before writing, so a canceled run's half copy is found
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
        blobs._note_copy(temp, False)  # noqa: SLF001
    except OSError:
        temp.unlink(missing_ok=True)
        blobs._note_copy(temp, False)  # noqa: SLF001
        raise


def _copy_small(src: Path, target: Path) -> None:
    """Copy a manifest or metadata file through a temp name and check the bytes are identical; raises OSError."""
    data = safe_read.read_bytes(src, "store_models._copy_small")
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + blobs.MOVING_SUFFIX)
    blobs._note_copy(temp, True)  # noqa: SLF001
    try:
        temp.write_bytes(data)
        if temp.read_bytes() != data:
            raise OSError(f"copy differs: {src.name}")
        os.replace(temp, target)
        blobs._note_copy(temp, False)  # noqa: SLF001
    except OSError:
        temp.unlink(missing_ok=True)
        blobs._note_copy(temp, False)  # noqa: SLF001
        raise


def _size_is(path: Path, size: int) -> bool:
    """True when *path* is a file of exactly *size* bytes right now."""
    try:
        return path.is_file() and path.stat().st_size == size
    except OSError:
        return False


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
        # Destination refusals have their own ids: their fix is "choose another folder", unlike a bad source.
        raise blobs.Refused("dest_link", str(dest))
    if model_store.inside_git_repo(dest):
        raise blobs.Refused("dest_in_project", str(dest))


def _check_writable(dest: Path) -> None:
    """Refuse a destination that cannot take new files: a probe file is created and removed where copies would go."""
    for name in ("blobs", "manifests"):
        folder = blobs._nearest_existing(dest / name)  # noqa: SLF001
        probe = folder / f".saropa-write-check-{os.getpid()}"
        try:
            with probe.open("xb"):
                pass
            probe.unlink()
        except OSError as exc:
            raise blobs.Refused("dest_not_writable", str(folder)) from exc


def _conflicts(folder: Path, dest: Path, chosen: list[dict]) -> list[str]:
    """Models of *chosen* with a different (or unreadable) manifest of the same path at the destination."""
    found = []
    for m in chosen:
        for path in m["manifests"]:
            there = dest / path.relative_to(folder)
            try:
                if there.is_file() and there.read_bytes() != path.read_bytes():
                    found.append(m["tag"])
                    break
            except OSError:
                found.append(m["tag"])
                break
    return found


def _require_space(dest: Path, need: int) -> None:
    """Refuse a destination that is missing or lacks room for *need* bytes plus the margin."""
    probe = blobs._nearest_existing(dest)  # noqa: SLF001
    if not probe.exists():
        raise blobs.Refused("dest_missing", str(dest))
    # The source is removed only afterward, so a same-drive move needs the room too.
    free = blobs._free_bytes(probe)  # noqa: SLF001
    if free < need + blobs.KEEP_FREE_OTHER_DRIVE:
        raise blobs.Refused("dest_low_space", str(free))


def check_move(folder: Path, active: Path, tags: list[str], dest: Path, *, protect: list | None = None,
               replace: bool = False, closing: set[int] | None = None) -> None:
    """Everything that would refuse a move and can be known before a program is closed; changes nothing.

    No hashing here: a destination file of the right size counts as present (the move itself hashes it).
    """
    folder, dest = Path(folder), Path(dest)
    blobs._check_store_target(folder, active, protect)  # noqa: SLF001
    blobs._store_busy(folder)  # noqa: SLF001
    _check_move_dest(folder, dest)
    _check_writable(dest)
    chosen = _preflight_models(folder, tags, closing or set())
    if chosen is None:
        # The very program about to be closed is why a source file cannot be read: the move checks again after it.
        _require_space(dest, 0)
        return
    conflicts = _conflicts(folder, dest, chosen)
    if conflicts and not replace:
        raise blobs.Refused("manifest_conflict", ", ".join(conflicts))
    need = 0
    for d in {d for m in chosen for d in m["digests"]}:
        src, there = folder / "blobs" / d, dest / "blobs" / d
        try:
            size = src.stat().st_size
        except FileNotFoundError:
            if there.is_file():
                continue
            raise blobs.Refused("source_blob_missing", d) from None
        if not _size_is(there, size):
            need += size
    _require_space(dest, need)


def move_models(folder: Path, active: Path, tags: list[str], dest: Path, *, protect: list | None = None,
                replace: bool = False, dry_run: bool = False,
                progress: Callable[[int, int, str], None] | None = None,
                on_check: Callable[[int, int, str, str], None] | None = None) -> dict:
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
    # Manifests of another layout stay in the source, with what they name.
    other, other_files, _bad = _other_manifests(folder)
    if not dry_run:
        _check_writable(dest)
    # A different manifest of the same model at the destination: never overwritten unasked (the page asks inline).
    conflicts = _conflicts(folder, dest, chosen)
    if conflicts and not replace:
        raise blobs.Refused("manifest_conflict", ", ".join(conflicts))
    needed = sorted({d for m in chosen for d in m["digests"]})
    sizes: dict[str, int] = {}
    for d in needed:
        # A blob missing here may already be at the destination (an interrupted or partly refused earlier move); its
        # hash below decides. Missing in both places means the model is broken, and copying it would install it so.
        for path in (src_blobs / d, dst_blobs / d):
            if path.is_file():
                sizes[d] = path.stat().st_size
                break
        else:
            raise blobs.Refused("source_blob_missing", d)
    # The blobs to copy: those not already at the destination as a valid copy (size and hash both checked, with progress
    # because hashing gigabytes takes as long as copying them). A link never counts: it may point back at the source.
    there = [d for d in needed if (dst_blobs / d).is_file() and not blobs._is_link(dst_blobs / d)]  # noqa: SLF001
    hashed, hash_total = {"done": 0}, sum(sizes[d] for d in there)
    present = {d for d in there if _sha_ok(dst_blobs / d, d, sizes[d], _ticker(on_check, hashed, hash_total, d, "present"))}
    lost_both = [d for d in needed if d not in present and not (src_blobs / d).is_file()]
    if lost_both:
        raise blobs.Refused("source_blob_missing", lost_both[0])
    to_copy = [d for d in needed if d not in present]
    total = sum(sizes[d] for d in to_copy)
    _require_space(dest, total)
    # ``done`` drives the progress bar (a failed file still counts as handled); ``copied`` is what really arrived.
    state = {"done": 0, "copied": 0}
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
            state["copied"] += sizes[d]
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
            state["copied"] += sizes[d]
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
                # Looked at again just before the model is made to exist there: a long copy gives Ollama (it removes
                # unused blobs when it starts) or a clean-up time to take a copied file, and the source goes next.
                lost = [d for d in sorted(m["digests"]) if not _size_is(dst_blobs / d, sizes[d])]
                if lost:
                    raise OSError(f"no longer at the destination after the copy: {lost[0]}")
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
    restored: set[str] = set()
    if not dry_run and moved:
        removals: list[tuple[Path, int]] = []
        # The manifest bytes are held, so a model can be listed here again if its copy turns out to be bad.
        saved: dict[Path, bytes] = {}
        for p in (p for m in moved for p in m["manifests"] if p.is_file()):
            try:
                saved[p] = p.read_bytes()
                removals.append((p, len(saved[p])))
            except OSError as exc:
                # Not readable now (held since it was copied): it stays, and so do the files it names.
                left_in_source.append({"name": p.name, "path": str(p), "bytes": 0, "reason": reason_of(exc),
                                       "error": str(exc)})
        _d, freed_small = _remove_files(removals, to_trash=False, dry_run=False, progress=None, done=0, total=0,
                                        failed=left_in_source)
        # Re-read the source: what the remaining models name is kept (a blob shared with an unmoved model stays).
        try:
            after = list_models(folder)
            # An unreadable manifest now (written mid-move) means shared blobs are unknown: keep every moved blob.
            unknown = any(r["error"] for r in after)
            keep = set(needed) if unknown else set().union(
                other, _other_references(folder), *[r["digests"] for r in after])
        except (OSError, blobs.Refused):
            unknown, keep = True, set(needed)
        if unknown:
            # Fix: the moved models' files stayed while the move reported full success. Each is reported and recorded.
            left_in_source.extend({"name": d, "path": str(src_blobs / d), "bytes": sizes[d], "reason": "other",
                                   "error": "a model file list in the source cannot be read"}
                                  for d in sorted({d for m in moved for d in m["digests"]}) if (src_blobs / d).is_file())
        drop = {d for m in moved for d in m["digests"]} - keep
        freed = freed_small
        # Largest first: the longest hashes run before anything small is waiting on them.
        order = sorted((d for d in drop if (src_blobs / d).is_file()), key=lambda d: -sizes[d])
        checked, check_total = {"done": 0}, sum(sizes[d] for d in order)
        for d in order:
            if d in keep:
                continue
            # The copy is hashed immediately before its original is removed, one file at a time: nothing else happens
            # between the last byte read there and the unlink here.
            if not _good_copy(src_blobs / d, dst_blobs / d, d, sizes[d],
                              _ticker(on_check, checked, check_total, d, "verify")):
                left_in_source.append({"name": d, "path": str(src_blobs / d), "bytes": sizes[d], "reason": "unverified",
                                       "error": "the copy at the destination does not match"})
                # Every model needing this blob is listed here again and keeps its remaining files; Try Again accepts
                # the files already removed (they are at the destination) and copies the bad one again.
                for m in moved:
                    if d in m["digests"]:
                        restored.add(m["tag"])
                        keep |= m["digests"]
                        for path in m["manifests"]:
                            if path in saved and not path.exists():
                                try:
                                    path.parent.mkdir(parents=True, exist_ok=True)
                                    path.write_bytes(saved[path])
                                except OSError as exc:
                                    # The model is complete at the destination; only its entry here could not return.
                                    left_in_source.append({"name": path.name, "path": str(path), "bytes": 0,
                                                           "reason": reason_of(exc), "error": str(exc)})
                continue
            _d, got = _remove_files(_blob_and_metadata_files(folder, {d}), to_trash=False, dry_run=False, progress=None,
                                    done=0, total=0, failed=left_in_source)
            freed += got
        blobs._remove_empty([folder / name for name in (*MANIFEST_DIRS, METADATA_DIR) if (folder / name).is_dir()])  # noqa: SLF001
    if progress:
        progress(total, total, "")
    # Fix: a model whose source manifest could not be removed is still installed here, so it is not reported as moved;
    # it stays listed and Try Again moves it again (its files are already at the destination, only the source goes).
    stuck = {f["path"] for f in left_in_source}
    done_tags = [m["tag"] for m in moved if m["tag"] not in restored and not any(str(p) in stuck for p in m["manifests"])]
    not_moved += [m["tag"] for m in moved if m["tag"] not in done_tags]
    result = {"schema": blobs.SCHEMA, "action": "move", "target": "models", "path": str(folder),
              "destination": str(dest), "dry_run": dry_run, "models": done_tags,
              "remaining_models": not_moved, "count": len(done_tags), "copied_bytes": state["copied"],
              "already_there": len(present), "freed_bytes": freed, "failed": failed,
              # The models are at the destination, but some source files could not be removed (reported, not hidden).
              "left_in_source": left_in_source, "replaced": sorted(set(conflicts)) if replace else [],
              # Source files a retry may remove (each only while its copy at ``dest`` still matches).
              "leftover_files": _leftover_names(left_in_source, dest),
              "unverified": sum(1 for f in left_in_source if f["reason"] == "unverified"),
              "kept_unlisted": len(other_files)}
    _attach_failure_facts(result, folder)
    if left_in_source and not failed:
        result["holders"] = holders([Path(f["path"]) for f in left_in_source])
    return result
