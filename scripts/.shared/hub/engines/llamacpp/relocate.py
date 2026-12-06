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
  screen says it with its fix after the next status read; its detail starts
  with the step that failed. A record that refuses the note after the copy
  became ``bin`` takes the rename back, so the old install stays the one.
* **Never while llama-server runs** from either folder, or when the running
  programs cannot be listed.
* **The record** (``<hub folder>/engines/llamacpp_program.json``) names the
  folder that holds the program, the last failed move, every folder still
  holding old files a move could not remove (``leftovers``, one entry per
  folder, so a later move never forgets an earlier one) and the folders model
  files were found in or downloaded to (``model_folders``, searched by
  ``places`` so a changed folder never hides files already on disk). It
  writes nothing else. Model folders are noted by download, folder change
  and move, never by a status read; a noted folder that is gone or on an
  absent drive is skipped when read (``present_model_folders``) and a gone
  one is dropped at the next write.
* **Removing an old copy** (``move`` with nothing to move) has its own result
  codes (``CLEANED``, ``CLEAN_RUNNING``, ``CLEAN_UNKNOWN``, ``CLEAN_KEPT``):
  a cleanup is not a move, and its sentences name Remove Old Copy.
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
# The staging folder beside the destination's ``bin``; cleared only when it carries the tool's marker (or is empty).
STAGING = files.STAGING_MOVING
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
# Cleanup codes (Remove Old Copy): fix for the cleanup reporting "moved" / "not moved" and a terminal command.
CLEANED = "cleaned"
CLEAN_RUNNING = "clean_running"
CLEAN_UNKNOWN = "clean_processes_unknown"
CLEAN_KEPT = "clean_kept"
# A blocker code turned into the cleanup's own code, so the sentence is about the old copy, not a move.
_CLEAN_BLOCKED = {RUNNING: CLEAN_RUNNING, UNKNOWN_PROCESSES: CLEAN_UNKNOWN}
# The step a FAILED move stopped at, the start of its detail (fix, review: the detail gave only the OS text).
STEP_CLEAR = "clearing the stopped copy"
STEP_COPY = "copying"
STEP_BUILD = "checking the copy's build"
STEP_RMDIR = "removing the empty bin folder"
STEP_REPLACE = "renaming the copy to bin"
STEP_RECORD = "writing the record"
# Codes that mean the move or cleanup did what was asked.
DONE_CODES = (MOVED, CURRENT, NOT_INSTALLED, CLEANED)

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
    # Fix: PowerShell wrote in the console code page and Python decoded in another, so a path with non-ASCII letters
    # came back garbled and never matched the folder it runs from. Both ends now use UTF-8.
    script = ("[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; $ErrorActionPreference='Stop'; "
              "Get-CimInstance Win32_Process -Filter \"Name='llama-server.exe'\" | "
              "ForEach-Object { \"$($_.ProcessId)|$($_.ExecutablePath)\" }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],  # noqa: S603, S607
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                             check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return parse_servers(out.stdout or "")


def parse_servers(text: str) -> list[str]:
    """The paths in the lister's "pid|path" lines; a path that did not decode cleanly reads as unreadable ("")."""
    paths = []
    for line in text.splitlines():
        # Lines without the separator are PowerShell noise, not processes.
        if "|" not in line:
            continue
        path = line.split("|", 1)[1].strip()
        # A replacement character means the bytes were not UTF-8: the path cannot be vouched for, so it blocks.
        paths.append("" if "�" in path else path)
    return paths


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
        leftovers: old files still to remove, one ``{"folder", "files"}`` entry per folder.
        model_folders: folders model files were found in or downloaded to (searched again by ``places``).
    """

    folder: str | None = None
    error: dict | None = None
    # Fix: one ``leftover`` entry was overwritten by the next move or install, so earlier old files were forgotten.
    leftovers: list[dict] = field(default_factory=list)
    model_folders: list[str] = field(default_factory=list)

    def leftover_for(self, folder: Path | str) -> dict | None:
        """The leftover entry of *folder*, or None."""
        return next((e for e in self.leftovers if model_store.same_folder(e["folder"], folder)), None)

    def set_leftover(self, folder: Path | str, names: list[str]) -> None:
        """Replace the entry of *folder* with *names*; no names drops the entry."""
        self.leftovers = [e for e in self.leftovers if not model_store.same_folder(e["folder"], folder)]
        # An entry with nothing to remove would only keep a warning up with nothing behind it.
        if names:
            self.leftovers.append({"folder": str(folder), "files": sorted(set(names))})


def record_path(hub_root: Path) -> Path:
    """Where the record is."""
    return hub_root.joinpath(*RECORD)


def _safe_name(name: object) -> bool:
    """True for a relative file name that cannot point outside ``bin``."""
    if not isinstance(name, str) or not name:
        return False
    path = Path(name)
    return not path.is_absolute() and not path.drive and ".." not in path.parts


def _valid_leftover(entry: object) -> bool:
    """True for a leftover entry that is safe to delete files by: an absolute folder and plain file names."""
    return (isinstance(entry, dict) and isinstance(entry.get("folder"), str) and Path(entry["folder"]).is_absolute()
            and isinstance(entry.get("files"), list) and all(map(_safe_name, entry["files"])))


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
    raw = data.get("leftovers") if isinstance(data.get("leftovers"), list) else []
    # A record written before the list held one ``leftover`` entry; it is read as a list of one.
    if isinstance(data.get("leftover"), dict):
        raw = [*raw, data["leftover"]]
    # A leftover list is used to delete files, so anything odd in an entry drops that entry.
    leftovers = [{"folder": e["folder"], "files": list(e["files"])} for e in raw if _valid_leftover(e)]
    models = data.get("model_folders") if isinstance(data.get("model_folders"), list) else []
    # Only absolute paths are searched: a relative one would resolve against whatever folder the hub started in.
    model_folders = [p for p in models if isinstance(p, str) and Path(p).is_absolute()]
    return Record(folder, error, leftovers, model_folders)


def save(hub_root: Path, record: Record) -> None:
    """Write the record whole (a temporary file, then a rename)."""
    path = record_path(hub_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps({"schema": SCHEMA, "folder": record.folder, "error": record.error,
                                "leftovers": record.leftovers, "model_folders": record.model_folders},
                               indent=2), encoding="utf-8")
    os.replace(temp, path)


def remember(hub_root: Path, folder: Path) -> None:
    """Note that *folder* holds the program; leftovers, failures and model folders noted earlier are kept."""
    record = load(hub_root)
    record.folder = str(folder)
    save(hub_root, record)


def _drive_present(path: Path, seen: dict[str, bool]) -> bool:
    """True when the drive (or share) of *path* is there; each drive is asked once per call through *seen*."""
    anchor = path.anchor
    if anchor not in seen:
        try:
            seen[anchor] = Path(anchor).exists() if anchor else False
        except OSError:
            # A drive that cannot even be asked is treated as absent: its folders are skipped, never forgotten.
            seen[anchor] = False
    return seen[anchor]


def present_model_folders(record: Record) -> list[str]:
    """The noted model folders that exist now: a removed folder or an unplugged drive is skipped (read only).

    Fix: a noted folder that was deleted, or sits on a drive not plugged in, was searched on every status read and
    could surface as a place for model files. Skipping costs one existence check per drive and per folder, and
    changes no file, so a status read stays read-only and a drive plugged in again is searched again.
    """
    seen: dict[str, bool] = {}
    out = []
    for folder in record.model_folders:
        path = Path(folder)
        try:
            # The drive first: a missing drive answers at once, where a folder check on it may wait.
            if _drive_present(path, seen) and path.is_dir():
                out.append(folder)
        except OSError:
            # Unreadable now: skipped for this read only.
            continue
    return out


def _gone_model_folders(record: Record) -> list[str]:
    """The noted model folders that are gone for good: their drive is there, the folder is not.

    A folder on an absent drive is kept: the drive may be plugged in again with the downloaded files on it.
    """
    seen: dict[str, bool] = {}
    gone = []
    for folder in record.model_folders:
        path = Path(folder)
        try:
            if _drive_present(path, seen) and not path.exists():
                gone.append(folder)
        except OSError:
            # Unreadable is not gone: kept.
            continue
    return gone


def remember_models(hub_root: Path, folders: list[Path]) -> None:
    """Note that *folders* hold model files, so they are still searched after a folder change.

    Fix: after Ollama's model folder or the chosen folder changed, files already downloaded were no longer found
    and the whole download was offered again. Called by download, folder change and move, never by the status.
    Noted folders that no longer exist on a drive that is there are dropped at the same write (no file deleted).
    Writes only when something changed.
    """
    record = load(hub_root)
    gone = _gone_model_folders(record)
    kept = [f for f in record.model_folders if f not in gone]
    new = [f for f in folders if not any(model_store.same_folder(f, known) for known in kept)]
    # Nothing new and nothing gone: the file is left as it is.
    if not new and not gone:
        return
    record.model_folders = [*kept, *(str(f) for f in new)]
    save(hub_root, record)


def leftover_entries(record: Record, program: Path) -> list[dict]:
    """The leftover entries with old files still on disk; never the folder of the program in use."""
    out = []
    for entry in record.leftovers:
        # The program in use is never treated as old files, whatever an older note says.
        if model_store.same_folder(entry["folder"], program):
            continue
        present = [n for n in entry["files"] if (Path(entry["folder"]) / "bin" / n).is_file()]
        if present:
            out.append({"folder": entry["folder"], "files": present})
    return out


def leftover_files(record: Record, program: Path) -> list[Path]:
    """The old files still on disk that moves or upgrades left behind; never any of the program in use."""
    return [Path(e["folder"]) / "bin" / n for e in leftover_entries(record, program) for n in e["files"]]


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
    earlier = record.leftover_for(old)
    # Names an earlier move noted for the same folder and this one did not cover stay listed while still on disk;
    # other folders' entries are untouched (fix: a later move overwrote them).
    prior = [n for n in (earlier["files"] if earlier else []) if n not in names and (old / "bin" / n).is_file()]
    record.set_leftover(old, [*prior, *kept])
    try:
        save(hub_root, record)
    except OSError:
        # Fix (review): a refused write here escaped to move(), which reported FAILED ("still works where it is")
        # after the old files were already gone. The record written before the removal already names the program's
        # folder and lists every name of *old*; leftover_entries reads only the names still on disk, so that older
        # note stays true and the files that stayed are still offered for removal.
        pass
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
    """Nothing to move: remove what earlier moves or upgrades could not (every folder noted), or say all is in place.

    Fix: the cleanup reported "moved" or "not moved" and named a terminal command; it now has its own codes, whose
    sentences name Remove Old Copy.
    """
    record = load(hub_root)
    entries = leftover_entries(record, program)
    if not entries:
        # A recorded failure about a move that is no longer needed would only mislead later.
        if record.error or record.leftovers or record.folder != str(program):
            record.folder, record.error, record.leftovers = str(program), None, []
            save(hub_root, record)
        return Result(CURRENT, program)
    olds = [Path(e["folder"]) for e in entries]
    # One check for every old folder: a server running from any of them stops the whole cleanup.
    why = blocker(olds, lister)
    if why:
        return Result(_CLEAN_BLOCKED.get(why, why), program, {"old": "; ".join(map(str, olds))})
    stayed = [str(Path(e["folder"])) for e in entries if discard(hub_root, Path(e["folder"]), e["files"], program, lister)]
    if stayed:
        return Result(CLEAN_KEPT, program, {"old": "; ".join(stayed)}, recorded=True)
    return Result(CLEANED, program, {"old": "; ".join(map(str, olds))})


def _note_moved(hub_root: Path, source: Path, target: Path, names: list[str]) -> OSError | None:
    """Note that *target* holds the program and *names* in *source* are old; the refusal, or None when written.

    The note comes before the removal: a stop in between leaves two copies and a known one in use.
    Fix: the source is added to the list of leftovers; other folders' entries are kept, not overwritten.
    """
    try:
        record = load(hub_root)
        record.folder, record.error = str(target), None
        earlier = record.leftover_for(source)
        record.set_leftover(source, [*(earlier["files"] if earlier else []), *names])
        save(hub_root, record)
    except OSError as exc:
        # Returned, not raised: the caller decides between taking the rename back and keeping the new copy.
        return exc
    return None


def _unnoted(hub_root: Path, source: Path, target: Path, destination: Path, names: list[str], lister: Lister,
             refused: OSError) -> Result:
    """The record refused the note after the copy became bin: take the rename back, so the old install stays the one.

    Why a rollback: without the note the old copy could not be listed for Remove Old Copy, and the record would
    still name the old folder. Taken back, nothing changed, so FAILED ("still works where it is") is true again.
    When even the rename back is refused, the verified copy stays in use (``places`` looks in the target first) and
    the old copy is removed as a move would; nothing can be noted, so the result is not ``recorded``.
    """
    detail = f"{STEP_RECORD}: {refused}"
    staging = target / STAGING
    try:
        destination.replace(staging)
    except OSError:
        # The new copy cannot be taken back: it is the program now, and the old one goes as after any move.
        files.unmark(destination)
        # A server started from the old folder keeps every file; the rest is removed name by name.
        kept = list(names) if blocker([source], lister) else remove_files(source, names, hub_root)
        return Result(LEFTOVER if kept else MOVED, target, {"old": str(source), "to": str(target), "detail": detail})
    # Still marked, so a copy that cannot be deleted now is cleared by the next move instead of refused as foreign.
    shutil.rmtree(staging, ignore_errors=True)
    return _fail(hub_root, FAILED, source, target, detail=detail)


def _move(source: Path, target: Path, hub_root: Path, lister: Lister, runner: build.Runner,
          free_bytes: Callable[[Path], "int | None"], progress: Progress | None) -> Result:
    """Copy the program from *source* to *target*, verify it, switch over and remove the old files."""
    why = blocker([source, target], lister)
    if why:
        return _fail(hub_root, why, source, target)
    destination = target / "bin"
    record = load(hub_root)
    # Files an earlier move could not remove from the destination are ours to clear before moving back.
    earlier = record.leftover_for(target)
    if earlier:
        kept = remove_files(target, earlier["files"], hub_root)
        # Fix: the note kept naming files already removed; it now lists only what is still there.
        record.set_leftover(target, kept)
        save(hub_root, record)
    # Anything else in a bin folder there is not ours to overwrite.
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        return _fail(hub_root, OCCUPIED, source, target, detail=str(destination))
    # Fix (data loss): a bin.moving (or bin.new, bin.old) the tool did not make was deleted as a stopped copy. Such a
    # folder is refused as occupied and left as it is.
    foreign = files.foreign_bin(target)
    if foreign is not None:
        return _fail(hub_root, OCCUPIED, source, target, detail=str(foreign))
    names = program_files(source)
    need = sum((source / "bin" / n).stat().st_size for n in names) + SPARE_BYTES
    free = free_bytes(target)
    if free is not None and free < need:
        return _fail(hub_root, ROOM, source, target, need_gb=round(need / 1e9, 1), free_gb=round(free / 1e9, 1))
    staging = target / STAGING
    # The step under way, named in a failure's detail (fix, review: "failed" gave only the OS text, so the person
    # could not tell a refused copy from a refused rename).
    step = STEP_CLEAR
    try:
        # A copy stopped part way earlier is started over: nothing in it was verified. It is the tool's own (marked
        # or empty; anything else was refused above), so it may be cleared.
        if staging.exists():
            shutil.rmtree(staging)
        step = STEP_COPY
        # Marked, so the next move knows this folder is the tool's.
        files.mark_staging(staging)
        _copy_all(source, staging, names, progress)
        step = STEP_BUILD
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
        # An empty bin left at the destination (checked above) makes way for the verified copy.
        if destination.is_dir():
            step = STEP_RMDIR
            destination.rmdir()
        step = STEP_REPLACE
        staging.replace(destination)
    except OSError as exc:
        # Nothing at the source was touched and the copy never became bin: the old install still works.
        shutil.rmtree(staging, ignore_errors=True)
        return _fail(hub_root, FAILED, source, target, detail=f"{step}: {exc}")
    # From here the verified copy is bin at the destination, and places finds the target's program first.
    # Fix (review): the record write sat in the same try as the copy, so a refused write after the rename reported
    # FAILED ("still works where it is") while the copy was live, and the old copy was neither removed nor listed.
    # The write now has its own outcome: noted, the move goes on; refused, the rename is taken back (_unnoted).
    refused = _note_moved(hub_root, source, target, names)
    if refused is not None:
        # Before the marker goes: a rolled-back folder that cannot be deleted at once stays the tool's own.
        return _unnoted(hub_root, source, target, destination, names, lister, refused)
    # The folder is bin now, no longer staging: the marker goes, so bin holds only the program's files.
    files.unmark(destination)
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
