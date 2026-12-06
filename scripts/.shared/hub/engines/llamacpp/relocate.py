"""Moving the installed llama.cpp program to the folder it belongs in, and remembering where it is.

Why this exists: the program was installed in the hub folder on the system
drive while the model files moved next to Ollama's models. The two now share
one folder resolution (``places``), so an existing install has to follow, and
it must stay findable when the folder setting changes.

Rules:

* **Copy, verify, then remove.** The files of ``bin`` are copied into a
  staging folder at the destination, compared by size and sha256, and the
  copy is asked for its build number; only then is it renamed to ``bin``.
  The old files are removed last, one by one, only the ones that were copied.
* **A failure leaves the old install working.** Nothing at the source is
  touched before the new copy is complete. The failure is recorded, so the
  screen says it with its fix after the next status read.
* **Never while llama-server runs** from either folder, or when the running
  programs cannot be listed.
* **The record** (``<hub folder>/engines/llamacpp_program.json``) names the
  folder that holds the program, the last failed move, and old files a move
  could not remove (``leftover``). It writes nothing else.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from hub.pc_profile import model_store

from . import build, files

SCHEMA = "llamacpp-program.v1"
# Where the record lives under the hub folder.
RECORD = ("engines", "llamacpp_program.json")
# The staging folder beside the destination's ``bin``; a name of ours, so a stopped copy can be cleared.
STAGING = "bin.moving"
# Room kept free on the destination drive beyond the program itself.
SPARE_BYTES = 2 * 10 ** 8
CHUNK = 1024 * 1024

# Result codes. The screens word them; the CLI words them with ``llamacpp.move.<code>``.
MOVED = "moved"
CURRENT = "current"
NOT_INSTALLED = "not_installed"
RUNNING = "running"
UNKNOWN_PROCESSES = "processes_unknown"
BUSY = "busy"
ROOM = "room"
OCCUPIED = "occupied"
FAILED = "failed"
LEFTOVER = "leftover"
# Codes that mean the move did what was asked.
DONE_CODES = (MOVED, CURRENT, NOT_INSTALLED)

# The paths of running llama-server programs ("" for one whose path cannot be read); None when they cannot be listed.
Lister = Callable[[], "list[str] | None"]
# progress(bytes done, bytes total, file name)
Progress = Callable[[int, int, str], None]


def running_servers() -> list[str] | None:
    """The real lister: every running ``llama-server`` program's path (Windows only; tests replace this)."""
    if os.name != "nt":
        # The program is only installed on Windows; elsewhere nothing can be vouched for.
        return None
    import subprocess  # noqa: PLC0415 - tests inject a lister; _hub_env blocks subprocesses
    # One line per process, "pid|path": a process whose path Windows withholds still shows, with an empty path.
    script = ("$ErrorActionPreference='Stop'; Get-CimInstance Win32_Process -Filter \"Name='llama-server.exe'\" | "
              "ForEach-Object { \"$($_.ProcessId)|$($_.ExecutablePath)\" }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],  # noqa: S603, S607
                             capture_output=True, text=True, timeout=60, check=False,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return [line.split("|", 1)[1].strip() for line in (out.stdout or "").splitlines() if "|" in line]


def blocker(folders: list[Path], lister: Lister) -> str | None:
    """Why the program files in *folders* must not be touched now (a code), or None."""
    paths = lister()
    if paths is None:
        return UNKNOWN_PROCESSES
    for path in paths:
        # An unreadable path could be ours; a program elsewhere (Ollama's own server) does not block.
        if not path or any(model_store.folder_within(path, folder / "bin") for folder in folders):
            return RUNNING
    return None


# ---- the record ------------------------------------------------------------------------------


@dataclass
class Record:
    """What the record file holds.

    Fields:
        folder: the folder whose ``bin`` holds the program, as last installed or moved.
        error: the last failed move (``code``, ``to`` and its facts), or None.
        leftover: old files still to remove (``folder``, ``files``), or None.
    """

    folder: str | None = None
    error: dict | None = None
    leftover: dict | None = None


def record_path(hub_root: Path) -> Path:
    """Where the record is."""
    return hub_root.joinpath(*RECORD)


def _safe_name(name: object) -> bool:
    """True for a relative file name that cannot point outside ``bin``."""
    if not isinstance(name, str) or not name:
        return False
    path = Path(name)
    return not path.is_absolute() and not path.drive and ".." not in path.parts


def load(hub_root: Path) -> Record:
    """The record; an absent or damaged file reads as empty (the folders are then searched)."""
    try:
        data = json.loads(record_path(hub_root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Record()
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        return Record()
    folder = data.get("folder") if isinstance(data.get("folder"), str) else None
    error = data.get("error") if isinstance(data.get("error"), dict) else None
    left = data.get("leftover") if isinstance(data.get("leftover"), dict) else None
    # A leftover list is used to delete files, so anything odd in it drops the whole entry.
    if left is not None and not (isinstance(left.get("folder"), str) and Path(left["folder"]).is_absolute()
                                 and isinstance(left.get("files"), list) and all(map(_safe_name, left["files"]))):
        left = None
    return Record(folder, error, left)


def save(hub_root: Path, record: Record) -> None:
    """Write the record whole (a temporary file, then a rename)."""
    path = record_path(hub_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps({"schema": SCHEMA, "folder": record.folder, "error": record.error,
                                "leftover": record.leftover}, indent=2), encoding="utf-8")
    os.replace(temp, path)


def remember(hub_root: Path, folder: Path) -> None:
    """Note that *folder* holds the program; a leftover or failure noted earlier is kept."""
    record = load(hub_root)
    record.folder = str(folder)
    save(hub_root, record)


def leftover_files(record: Record, program: Path) -> list[Path]:
    """The old files still on disk that a move or upgrade left behind; never any of the program in use."""
    left = record.leftover
    if not left or model_store.same_folder(left["folder"], program):
        return []
    return [p for p in (Path(left["folder"]) / "bin" / name for name in left["files"]) if p.is_file()]


# ---- copying and removing --------------------------------------------------------------------


def program_files(folder: Path) -> list[str]:
    """Every file of the program in ``folder/bin``, as names relative to ``bin``."""
    root = folder / "bin"
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()) if root.is_dir() else []


def _digest(path: Path) -> str:
    """The sha256 of the file at *path*, read in pieces."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def copy_file(src: Path, dest: Path) -> None:
    """Copy one program file with its times (tests replace this to damage or refuse a copy)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def _copy_all(src: Path, staging: Path, names: list[str], progress: Progress | None) -> None:
    """Copy *names* from ``src/bin`` into *staging* and check each by size and sha256; OSError when one differs."""
    sizes = {name: (src / "bin" / name).stat().st_size for name in names}
    total, done = sum(sizes.values()), 0
    for name in names:
        original, copy = src / "bin" / name, staging / name
        copy_file(original, copy)
        # Verified before anything depends on it: a short or changed copy never replaces a working program.
        if copy.stat().st_size != sizes[name] or _digest(copy) != _digest(original):
            raise OSError(f"the copy of {name} differs from the original")
        done += sizes[name]
        if progress:
            progress(done, total, name)


def _rmdir_if_empty(folder: Path) -> None:
    """Remove *folder* when nothing is in it; a folder with anything left stays."""
    try:
        folder.rmdir()
    except OSError:
        # Not empty, missing or held open: leaving it costs nothing.
        pass


def remove_files(folder: Path, names: list[str], hub_root: Path) -> list[str]:
    """Delete exactly *names* from ``folder/bin`` and the folders that end up empty; the names that stayed."""
    root = folder / "bin"
    kept = []
    for name in names:
        try:
            (root / name).unlink(missing_ok=True)
        except OSError:
            # Held open or protected: kept on the list so the screen can offer the removal again.
            kept.append(name)
    # Deepest first, so a parent is empty by the time it is tried.
    for sub in sorted((p for p in root.rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)):
        _rmdir_if_empty(sub)
    _rmdir_if_empty(root)
    # The release archives' folder is the hub's; it is only removed when the install left nothing in it.
    _rmdir_if_empty(folder / "downloads")
    # The tool's own default folder goes too once empty; a folder a person chose is never removed.
    if model_store.same_folder(folder, files.default_folder(hub_root)):
        _rmdir_if_empty(folder)
    return kept


def discard(hub_root: Path, old: Path, names: list[str], program: Path, lister: Lister) -> list[str]:
    """Remove the replaced program in *old* now that *program* holds it, and record what stayed.

    Nothing is removed while a server from *old* runs; every name then counts as stayed.
    """
    kept = list(names) if blocker([old], lister) else remove_files(old, names, hub_root)
    record = load(hub_root)
    record.folder, record.error = str(program), None
    record.leftover = {"folder": str(old), "files": kept} if kept else None
    save(hub_root, record)
    return kept


# ---- the move --------------------------------------------------------------------------------


@dataclass
class Result:
    """What a move did.

    Fields:
        code: one of the result codes.
        folder: where the program is now.
        facts: what the sentence needs (``to``, ``detail``, ``need_gb``, ``free_gb``, ``old``).
        recorded: True when the record holds this failure, so the status will report it.
    """

    code: str
    folder: Path
    facts: dict = field(default_factory=dict)
    recorded: bool = False

    @property
    def ok(self) -> bool:
        """True when nothing is left to do."""
        return self.code in DONE_CODES


def _fail(hub_root: Path, code: str, program: Path, target: Path, **facts) -> Result:
    """Record a failed move so the screen says it, and return it."""
    facts["to"] = str(target)
    record = load(hub_root)
    record.folder, record.error = str(program), {"code": code, **facts}
    try:
        save(hub_root, record)
    except OSError:
        # The hub folder refuses the note: the caller still says the failure, it only will not be remembered.
        return Result(code, program, facts)
    return Result(code, program, facts, recorded=True)


def _clean_leftover(hub_root: Path, program: Path, lister: Lister) -> Result:
    """Nothing to move: remove what an earlier move or upgrade could not, or say all is in place."""
    record = load(hub_root)
    stale = leftover_files(record, program)
    if not stale:
        # A recorded failure about a move that is no longer needed would only mislead later.
        if record.error or record.leftover or record.folder != str(program):
            record.folder, record.error, record.leftover = str(program), None, None
            save(hub_root, record)
        return Result(CURRENT, program)
    old = Path(record.leftover["folder"])
    why = blocker([old], lister)
    if why:
        return Result(why, program, {"old": str(old)})
    kept = discard(hub_root, old, record.leftover["files"], program, lister)
    if kept:
        return Result(LEFTOVER, program, {"old": str(old)}, recorded=True)
    return Result(MOVED, program, {"old": str(old)})


def _move(source: Path, target: Path, hub_root: Path, lister: Lister, runner: build.Runner,
          free_bytes: Callable[[Path], "int | None"], progress: Progress | None) -> Result:
    """Copy the program from *source* to *target*, verify it, switch over and remove the old files."""
    why = blocker([source, target], lister)
    if why:
        return _fail(hub_root, why, source, target)
    destination = target / "bin"
    record = load(hub_root)
    # Files an earlier move could not remove from the destination are ours to clear before moving back.
    if record.leftover and model_store.same_folder(record.leftover["folder"], target):
        remove_files(target, record.leftover["files"], hub_root)
    # Anything else in a bin folder there is not ours to overwrite.
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        return _fail(hub_root, OCCUPIED, source, target, detail=str(destination))
    names = program_files(source)
    need = sum((source / "bin" / n).stat().st_size for n in names) + SPARE_BYTES
    free = free_bytes(target)
    if free is not None and free < need:
        return _fail(hub_root, ROOM, source, target, need_gb=round(need / 1e9, 1), free_gb=round(free / 1e9, 1))
    staging = target / STAGING
    try:
        # A copy stopped part way earlier is started over: nothing in it was verified.
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True)
        _copy_all(source, staging, names, progress)
        before = build.probe(files.server_exe(source), runner)[0]
        after, said = build.probe(staging / build.exe_name(), runner)
        # A copy that cannot say its build where the original can is not a working program.
        if before is not None and after != before:
            raise OSError(f"the copied llama-server does not report build {before}: {said.strip()[:200]}")
        # A server started while copying must not see its program change under it.
        why = blocker([source, target], lister)
        if why:
            shutil.rmtree(staging, ignore_errors=True)
            return _fail(hub_root, why, source, target)
        if destination.is_dir():
            destination.rmdir()
        staging.replace(destination)
        # The note comes before the removal: a stop in between leaves two copies and a known one in use.
        record = load(hub_root)
        record.folder, record.error, record.leftover = str(target), None, {"folder": str(source), "files": names}
        save(hub_root, record)
    except OSError as exc:
        shutil.rmtree(staging, ignore_errors=True)
        return _fail(hub_root, FAILED, source, target, detail=str(exc))
    kept = discard(hub_root, source, names, target, lister)
    if kept:
        return Result(LEFTOVER, target, {"old": str(source), "to": str(target)}, recorded=True)
    return Result(MOVED, target, {"old": str(source), "to": str(target)})


def move(program: Path, target: Path, hub_root: Path, *, free_bytes: Callable[[Path], "int | None"],
         lister: Lister = running_servers, runner: build.Runner = build.subprocess_runner,
         progress: Progress | None = None) -> Result:
    """Bring the program in *program* to *target*; with nothing to move, remove old files still listed.

    One change at a time (the lock of model-folder changes), so two windows cannot move over each other.
    """
    from hub.engines import blobs  # noqa: PLC0415 - the shared folder lock, loaded only for a change

    try:
        with blobs.changing_folders(hub_root):
            if not files.server_exe(program).is_file():
                return Result(NOT_INSTALLED, target)
            if model_store.same_folder(program, target):
                return _clean_leftover(hub_root, program, lister)
            return _move(program, target, hub_root, lister, runner, free_bytes, progress)
    except blobs.Refused:
        return Result(BUSY, program, {"to": str(target)})
    except OSError as exc:
        # The lock or a folder could not be read at all: nothing was changed.
        return _fail(hub_root, FAILED, program, target, detail=str(exc))
