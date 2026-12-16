"""Move Ollama's logs and downloads to another folder: move ``%LOCALAPPDATA%\\Ollama`` and leave a junction.

Why the whole folder and a junction: Ollama has no setting or variable for its log or update-download paths (both are
built from ``%LOCALAPPDATA%``), and moving only ``updates_v2`` breaks its updater, which renames the downloaded
installer into the parent folder (a rename cannot cross drives).

A move (``engines ollama-data-move --to FOLDER``), in order:

1. Check everything that can refuse (``plan``). A refusal changes nothing and names its fix.
2. Quit Ollama (its log and database files are locked while it runs).
3. Copy the folder to FOLDER and compare file count and sizes.
4. Rename the original to a backup beside it, and put an NTFS junction at the old path.
5. Start Ollama and wait until it answers.

Any failure puts the original folder back and starts Ollama again. A journal is written before each step, so a run that
was stopped part way is repaired by ``--recover``. The backup stays until the person deletes it (``--delete-copy``).

Undo (``--undo``) copies the folder back from where the junction points (so nothing written since the move is lost),
checks it, replaces the junction with it and restarts Ollama. Nothing here ever deletes *through* a junction:
``remove_tree`` removes a link as a link.

Every function that touches the PC is a field of ``Machine``; tests pass fakes and temp folders.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from hub.pc_profile import model_store

SCHEMA = "engines-ollama-data-move.v1"
# The folder's name under %LOCALAPPDATA%.
FOLDER_NAME = "Ollama"
# Names added to the original's name: the kept backup of a move, and the copy Undo builds before it swaps it in.
BACKUP_MARK = ".before-move-"
RESTORE_MARK = ".restoring"
STRAY_MARK = ".stray-"
# Room asked for beyond the folder's own size: Ollama writes logs again as soon as it starts.
SPACE_MARGIN_BYTES = 200_000_000
# How long to wait for Ollama to answer after it is started, and how often to ask.
START_WAIT_S = 60.0
START_POLL_S = 1.0
_CHUNK = 1 << 20
# Journal states of a move and of an undo, in the order they are reached.
STATE_QUIT, STATE_COPYING, STATE_SWAPPING, STATE_SWAPPED = "quit", "copying", "swapping", "swapped"
OP_MOVE, OP_UNDO = "move", "undo"
# Ollama's own server logs in its folder: ``server.log`` (current) and ``server-N.log`` (rotated). Whole-name match, so
# nothing like "server-notes.log" is ever taken for one. app*/upgrade* logs and every other file stay where they are.
SERVER_LOG = re.compile(r"server(?:-\d+)?\.log", re.IGNORECASE)
# The folder (inside the tool's logs folder) the moved server logs go to.
SERVER_LOGS_DIR = "ollama_server_logs"
# Suffix of a log being copied across drives; a leftover one is an unfinished copy and is replaced next run.
LOG_PARTIAL = ".moving"
JOURNAL_NAME = "journal.json"
RECORD_NAME = "record.json"


class Refused(Exception):
    """Refused before anything changed: a stable ``code`` (page and tests) and the ``detail`` it names."""

    def __init__(self, code: str, detail: str = "") -> None:
        """Keep the code and detail; the message is the code, so a stray print still says what refused."""
        super().__init__(code)
        self.code = code
        self.detail = detail


class Failed(Exception):
    """Stopped after something changed: ``code`` names the step, ``detail`` the cause."""

    def __init__(self, code: str, detail: str = "", recovered: bool | None = None) -> None:
        """*recovered*: True when the earlier layout is back and Ollama answers, False when Finish Recovery is needed."""
        super().__init__(code)
        self.code = code
        self.detail = detail
        self.recovered = recovered


@dataclass
class Machine:
    """Everything done to the PC beyond plain file work, one callable each, so tests replace them with fakes."""

    # A ``hub.setup.items.ProcessController``: lists and ends programs (only Ollama's exact names are ever ended).
    controller: object
    # Start Ollama the way the Start Ollama button does.
    start: Callable[[], None]
    # True when the Ollama server answers.
    server_up: Callable[[], bool]
    # True while a translation job runs or cannot be ruled out.
    job_running: Callable[[], bool]
    # Names of the models loaded now (None when the server does not answer).
    loaded_names: Callable[[], list[str] | None]
    # Free bytes on the drive of a path (None when unknown).
    free_bytes: Callable[[Path], int | None]
    # True for a folder on a local fixed NTFS drive, the only kind a junction may safely point to.
    local_ntfs: Callable[[Path], bool]
    # make_junction(target, link): put a junction at *link* that points to *target*.
    make_junction: Callable[[Path, Path], None]
    # True while another program holds a file so that it cannot be deleted.
    locked: Callable[[Path], bool]
    # Wait between polls (tests pass a no-op), the clock for elapsed time and the time of day.
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = field(default=lambda: datetime.now().astimezone())


def default_source(environ: dict | None = None) -> Path | None:
    """``%LOCALAPPDATA%\\Ollama``, or None where there is no such variable (not Windows)."""
    base = (os.environ if environ is None else environ).get("LOCALAPPDATA")
    return Path(base) / FOLDER_NAME if base else None


# ---- links and trees ------------------------------------------------------------------------------------------------


def is_link(path: Path | str) -> bool:
    """True for a junction or a symbolic link (the thing itself, whether or not its target exists)."""
    # isjunction is Python 3.12+; a junction is not reported by islink, so both are asked.
    junction = getattr(os.path, "isjunction", None)
    return os.path.islink(path) or bool(junction and junction(path))


def link_target(path: Path) -> Path | None:
    """Where a link points, without Windows' long-path prefix; None when *path* is not a link or cannot be read."""
    if not is_link(path):
        return None
    try:
        text = os.readlink(path)
    except OSError:
        return None
    # Junctions read back with a long-path prefix ahead of the drive letter, which the screens and
    # comparisons should not see. (Worded without a sample path: the packaging check refuses any
    # drive path in a shipped file, and a literal example here failed it.)
    for prefix in ("\\\\?\\", "\\??\\"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    return Path(text)


def remove_link(path: Path) -> None:
    """Remove a junction or link itself; what it points to is never touched."""
    # A junction (and a Windows directory symlink) is removed with rmdir; a POSIX symlink with unlink.
    if sys.platform == "win32" and os.path.isdir(path):
        os.rmdir(path)
    else:
        os.unlink(path)


def remove_tree(path: Path) -> None:
    """Delete a folder and its files without ever following a junction or link: a link is removed as a link."""
    if is_link(path):
        remove_link(path)
        return
    with os.scandir(path) as entries:
        listed = list(entries)
    for entry in listed:
        child = Path(entry.path)
        # Checked before is_dir: a junction answers "directory" and would otherwise be emptied through.
        if is_link(child):
            remove_link(child)
        elif entry.is_dir(follow_symlinks=False):
            remove_tree(child)
        else:
            _unlink(child)
    os.rmdir(path)


def _unlink(path: Path) -> None:
    """Delete one file; a read-only one is made writable first (Windows refuses to delete it otherwise)."""
    try:
        os.unlink(path)
    except PermissionError:
        os.chmod(path, stat.S_IWRITE)
        os.unlink(path)


def manifest(root: Path) -> tuple[dict[str, int], list[str]]:
    """Every file under *root* as {relative path: size}, and the links found inside (never followed).

    *root* itself may be a junction (it is listed through it). OSError when a folder cannot be read, because a
    partial listing must never pass as a verified copy.
    """
    files: dict[str, int] = {}
    links: list[str] = []
    pending = [""]
    while pending:
        rel = pending.pop()
        with os.scandir(root / rel if rel else root) as entries:
            for entry in entries:
                name = f"{rel}/{entry.name}" if rel else entry.name
                if is_link(entry.path):
                    links.append(name)
                elif entry.is_dir(follow_symlinks=False):
                    pending.append(name)
                else:
                    # The path's own stat, not the scan's cached one, which Windows may report stale for open files.
                    files[name] = os.stat(entry.path).st_size
    return files, links


def copy_tree(source: Path, target: Path, on_bytes: Callable[[int], None]) -> None:
    """Copy every folder and file of *source* into *target* with its times; links are refused by ``plan``."""
    target.mkdir(parents=True, exist_ok=True)
    with os.scandir(source) as entries:
        listed = list(entries)
    for entry in listed:
        src, dst = Path(entry.path), target / entry.name
        # A link that appeared after the check: stop rather than copy through it.
        if is_link(src):
            raise OSError(f"a link is inside the folder: {src}")
        if entry.is_dir(follow_symlinks=False):
            copy_tree(src, dst, on_bytes)
            continue
        with src.open("rb") as r, dst.open("xb") as w:
            while True:
                chunk = r.read(_CHUNK)
                if not chunk:
                    break
                w.write(chunk)
                on_bytes(len(chunk))
        shutil.copystat(src, dst)


def _verify(source: Path, copy: Path) -> None:
    """``Failed("verify")`` unless the copy holds the same files with the same sizes."""
    want, _ = manifest(source)
    got, _ = manifest(copy)
    if want != got:
        differ = sorted(k for k in set(want) | set(got) if want.get(k) != got.get(k))
        raise Failed("verify", f"{len(want)} files expected, {len(got)} copied; first difference: {differ[0]}")


# ---- the tool's own records -----------------------------------------------------------------------------------------


def _save(path: Path, data: dict) -> None:
    """Write a record through a temp file and an atomic swap, so a crash never leaves half of one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def _load(path: Path) -> dict | None:
    """A saved record, or None when there is none or it is damaged."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_journal(state_dir: Path) -> dict | None:
    """The record of an unfinished move or undo, or None."""
    data = _load(Path(state_dir) / JOURNAL_NAME)
    # Only a record that names the operation and both folders can guide a recovery.
    if not data or data.get("op") not in (OP_MOVE, OP_UNDO) or not data.get("source") or not data.get("target"):
        return None
    return data


def _save_journal(state_dir: Path, journal: dict, state: str) -> None:
    """Record the step about to be taken, before it is taken."""
    journal["state"] = state
    _save(Path(state_dir) / JOURNAL_NAME, journal)


def _clear_journal(state_dir: Path) -> None:
    """Forget the unfinished operation (it finished or was undone)."""
    (Path(state_dir) / JOURNAL_NAME).unlink(missing_ok=True)


def copies(state_dir: Path) -> list[str]:
    """The old copies this tool left behind that still exist (backups of a move, the far copy after an undo)."""
    data = _load(Path(state_dir) / RECORD_NAME) or {}
    return [p for p in data.get("copies") or [] if isinstance(p, str) and os.path.isdir(p) and not is_link(p)]


def _set_copies(state_dir: Path, paths: list[str]) -> None:
    """Replace the list of old copies."""
    _save(Path(state_dir) / RECORD_NAME, {"schema": SCHEMA, "copies": paths})


def _add_copy(state_dir: Path, path: Path) -> None:
    """Remember one old copy, once."""
    kept = [p for p in copies(state_dir) if not model_store.same_folder(p, path)]
    _set_copies(state_dir, [*kept, str(path)])


def _drop_copy(state_dir: Path, path: Path) -> None:
    """Forget one old copy (deleted, or put back into use)."""
    _set_copies(state_dir, [p for p in copies(state_dir) if not model_store.same_folder(p, path)])


# ---- Ollama ---------------------------------------------------------------------------------------------------------


def quit_ollama(machine: Machine) -> None:
    """End the running Ollama (exact program names only) and wait until it is gone; ``Failed("quit")`` otherwise."""
    from hub.setup.items import FixRefused  # noqa: PLC0415
    from hub.setup.restart import quit_ollama as quit_all  # noqa: PLC0415

    try:
        quit_all(machine.controller, sleep=machine.sleep, clock=machine.clock)
    except FixRefused as exc:
        raise Failed("quit", "Ollama could not be closed") from exc
    except OSError as exc:
        raise Failed("quit", str(exc)) from exc


def start_ollama(machine: Machine) -> bool:
    """Start Ollama and wait until it answers; False when it never does."""
    try:
        machine.start()
    except OSError:
        return False
    deadline = machine.clock() + START_WAIT_S
    while True:
        if machine.server_up():
            return True
        if machine.clock() >= deadline:
            return False
        machine.sleep(START_POLL_S)


def busy_refusal(machine: Machine) -> None:
    """``Refused`` while quitting Ollama would end work: a translation job, or a model loaded now."""
    if machine.job_running():
        raise Refused("job_running")
    loaded = machine.loaded_names()
    if loaded:
        raise Refused("model_loaded", ", ".join(loaded))


# ---- checks ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Plan:
    """What a move would do: the two folders and the room needed and found."""

    source: str
    target: str
    size_bytes: int
    need_bytes: int
    free_bytes: int | None


def _nearest_existing(path: Path) -> Path | None:
    """*path* or its closest existing parent (a new folder is judged by the drive it will be made on)."""
    for p in (path, *path.parents):
        if p.exists():
            return p
    return None


def _check_target(source: Path, text: str, machine: Machine, is_protected: Callable[[Path], bool],
                  in_project: Callable[[Path], bool]) -> Path:
    """The destination as a clean absolute path, or ``Refused`` naming what is wrong with it."""
    text = (text or "").strip().rstrip("\\/")
    target = Path(text)
    # A relative path would land wherever the tool runs; a drive root has no folder of its own.
    if not text or not target.is_absolute() or target == Path(target.anchor):
        raise Refused("target_not_absolute", text)
    if model_store.same_folder(target, source):
        raise Refused("target_same", text)
    if model_store.folder_within(target, source):
        raise Refused("target_inside_old", text)
    if model_store.folder_within(source, target):
        raise Refused("target_holds_old", text)
    # A link as the destination would chain two links, and its drive could not be judged.
    if is_link(target) or (target.exists() and not target.is_dir()):
        raise Refused("target_not_folder", text)
    if target.is_dir():
        try:
            if next(iter(target.iterdir()), None) is not None:
                raise Refused("target_not_empty", text)
        except OSError as exc:
            raise Refused("target_not_writable", text) from exc
    if is_protected(target):
        raise Refused("target_protected", text)
    if in_project(target):
        raise Refused("target_in_project", text)
    base = _nearest_existing(target)
    if base is None or not machine.local_ntfs(base):
        raise Refused("target_not_local_ntfs", text)
    if not os.access(base, os.W_OK):
        raise Refused("target_not_writable", text)
    return target


def plan(source: Path | None, target_text: str, *, machine: Machine, is_protected: Callable[[Path], bool],
         in_project: Callable[[Path], bool], windows: bool) -> Plan:
    """Every check a move makes before it changes anything; ``Refused`` with the first problem. Read only."""
    if not windows:
        raise Refused("not_windows")
    if source is None or not os.path.lexists(source):
        raise Refused("no_source", str(source or ""))
    # Already moved: the way forward is Undo, then a new move.
    if is_link(source):
        raise Refused("source_linked", str(link_target(source) or ""))
    if not source.is_dir():
        raise Refused("no_source", str(source))
    target = _check_target(source, target_text, machine, is_protected, in_project)
    try:
        files, links = manifest(source)
    except OSError as exc:
        raise Refused("source_unreadable", str(exc)) from exc
    # A link inside the folder would be copied as its contents or lost: neither is a move.
    if links:
        raise Refused("source_has_links", str(source / links[0]))
    size = sum(files.values())
    need = size + SPACE_MARGIN_BYTES
    free = machine.free_bytes(_nearest_existing(target) or target)
    if free is not None and free < need:
        raise Refused("target_low_space", f"{need}|{free}")
    busy_refusal(machine)
    return Plan(source=str(source), target=str(target), size_bytes=size, need_bytes=need, free_bytes=free)


# ---- move -----------------------------------------------------------------------------------------------------------

# report(step, done_bytes, total_bytes): one call per step, and per chunk while copying.
Report = Callable[[str, int | None, int | None], None]


def _counted(report: Report, total: int) -> Callable[[int], None]:
    """A copy progress callback that adds up the chunks."""
    done = [0]

    def add(n: int) -> None:
        """One more chunk written."""
        done[0] += n
        report("copy", done[0], total)

    return add


def run_move(machine: Machine, the_plan: Plan, state_dir: Path, report: Report) -> dict:
    """The move, after the click; the result facts, or ``Failed`` with whether the original layout is back."""
    source, target = Path(the_plan.source), Path(the_plan.target)
    # Checked again at the moment of the quit: a translation may have started since the check.
    busy_refusal(machine)
    stamp = machine.now().strftime("%Y%m%d-%H%M%S")
    backup = source.with_name(source.name + BACKUP_MARK + stamp)
    journal = {"schema": SCHEMA, "op": OP_MOVE, "source": str(source), "target": str(target), "backup": str(backup),
               "target_existed": target.is_dir()}
    _save_journal(state_dir, journal, STATE_QUIT)
    step = "quit"
    try:
        report(step, None, None)
        quit_ollama(machine)
        step = "copy"
        _save_journal(state_dir, journal, STATE_COPYING)
        copy_tree(source, target, _counted(report, the_plan.size_bytes))
        step = "verify"
        report(step, None, None)
        _verify(source, target)
        step = "link"
        report(step, None, None)
        _save_journal(state_dir, journal, STATE_SWAPPING)
        # Renaming on the same drive is instant and keeps the original whole until the person deletes it.
        os.rename(source, backup)
        machine.make_junction(target, source)
        _save_journal(state_dir, journal, STATE_SWAPPED)
        step = "start"
        report(step, None, None)
        if not start_ollama(machine):
            raise Failed("start", str(source))
    except (Failed, OSError) as exc:
        code = exc.code if isinstance(exc, Failed) else step
        detail = exc.detail if isinstance(exc, Failed) else str(exc)
        raise Failed(code, detail, recovered=_roll_back_move(machine, journal, state_dir)) from exc
    _add_copy(state_dir, backup)
    _clear_journal(state_dir)
    return {"source": str(source), "target": str(target), "backup": str(backup), "size_bytes": the_plan.size_bytes}


def _discard_partial(original: Path, target: Path, existed: bool) -> None:
    """Remove from *target* only the files that also exist in the intact original (the ones the move copied)."""
    if not target.is_dir() or is_link(target):
        return
    files, _links = manifest(original)
    for rel in files:
        copied = target / rel
        if copied.is_file() and not is_link(copied):
            _unlink(copied)
    # Emptied folders go, deepest first; one that still holds something stays with it.
    for base, _dirs, _files in sorted(os.walk(target), key=lambda w: len(w[0]), reverse=True):
        if Path(base) == target and existed:
            continue
        try:
            os.rmdir(base)
        except OSError:
            continue


def _unchanged(machine: Machine, journal: dict, state_dir: Path) -> bool:
    """Ollama could not be closed: when no step had changed a file, forget the run and see that Ollama answers."""
    # Past the quit step files may be half moved, so the journal stays for Finish Recovery.
    if journal.get("state") != STATE_QUIT or not start_ollama(machine):
        return False
    _clear_journal(state_dir)
    return True


def _roll_back_move(machine: Machine, journal: dict, state_dir: Path) -> bool:
    """Put the original folder back and start Ollama; True when done (journal cleared), else Finish Recovery."""
    source, target, backup = Path(journal["source"]), Path(journal["target"]), Path(journal["backup"])
    try:
        quit_ollama(machine)
    except Failed:
        # Nothing on disk had changed yet: there is nothing to repair, only Ollama to leave running.
        return _unchanged(machine, journal, state_dir)
    try:
        if backup.is_dir() and not is_link(backup):
            if is_link(source):
                remove_link(source)
            elif source.is_dir():
                # Something made a new folder at the old path meanwhile: empty goes, anything else is set aside.
                if any(source.iterdir()):
                    os.rename(source, source.with_name(source.name + STRAY_MARK + machine.now().strftime("%H%M%S")))
                else:
                    os.rmdir(source)
            os.rename(backup, source)
        # Only with the real original in its place may the copy be removed; otherwise the copy may be all there is.
        if is_link(source) or not source.is_dir():
            return False
        # Stopped before the copy began: nothing was written to the destination.
        if journal.get("state") != STATE_QUIT:
            _discard_partial(source, target, bool(journal.get("target_existed")))
    except (Failed, OSError):
        return False
    if not start_ollama(machine):
        return False
    _clear_journal(state_dir)
    return True


# ---- undo -----------------------------------------------------------------------------------------------------------


def _backup_for(state_dir: Path, source: Path) -> Path | None:
    """The newest kept backup of *source*, or None."""
    prefix = source.name + BACKUP_MARK
    found = sorted((Path(p) for p in copies(state_dir) if Path(p).name.startswith(prefix)), key=lambda p: p.name)
    return found[-1] if found else None


@dataclass(frozen=True)
class UndoPlan:
    """What Undo would do: where the files are, where they go back, and whether the backup has to stand in."""

    source: str
    target: str
    staging: str
    from_backup: bool
    size_bytes: int


def plan_undo(source: Path | None, state_dir: Path, *, machine: Machine, windows: bool) -> UndoPlan:
    """Every check Undo makes before it changes anything. Read only."""
    if not windows:
        raise Refused("not_windows")
    target = link_target(source) if source is not None else None
    if source is None or target is None:
        raise Refused("not_moved", str(source or ""))
    # The far folder is gone (drive unplugged, folder deleted): only the backup can bring the files back.
    if not target.is_dir():
        backup = _backup_for(state_dir, source)
        if backup is None:
            raise Refused("target_missing", str(target))
        busy_refusal(machine)
        return UndoPlan(str(source), str(target), str(backup), True, 0)
    staging = source.with_name(source.name + RESTORE_MARK)
    if os.path.lexists(staging):
        raise Refused("restore_folder_exists", str(staging))
    try:
        files, links = manifest(target)
    except OSError as exc:
        raise Refused("source_unreadable", str(exc)) from exc
    if links:
        raise Refused("source_has_links", str(target / links[0]))
    size = sum(files.values())
    free = machine.free_bytes(source.parent)
    if free is not None and free < size + SPACE_MARGIN_BYTES:
        raise Refused("undo_low_space", f"{size + SPACE_MARGIN_BYTES}|{free}")
    busy_refusal(machine)
    return UndoPlan(str(source), str(target), str(staging), False, size)


def run_undo(machine: Machine, the_plan: UndoPlan, state_dir: Path, report: Report) -> dict:
    """Move the files back; the result facts, or ``Failed`` with whether the junction layout is back."""
    source, target, staging = Path(the_plan.source), Path(the_plan.target), Path(the_plan.staging)
    busy_refusal(machine)
    journal = {"schema": SCHEMA, "op": OP_UNDO, "source": str(source), "target": str(target), "staging": str(staging),
               "from_backup": the_plan.from_backup}
    _save_journal(state_dir, journal, STATE_QUIT)
    step = "quit"
    try:
        report(step, None, None)
        quit_ollama(machine)
        if not the_plan.from_backup:
            step = "copy"
            _save_journal(state_dir, journal, STATE_COPYING)
            copy_tree(target, staging, _counted(report, the_plan.size_bytes))
            step = "verify"
            report(step, None, None)
            _verify(target, staging)
        step = "link"
        report(step, None, None)
        _save_journal(state_dir, journal, STATE_SWAPPING)
        # Removes the junction only; the files it points to stay.
        remove_link(source)
        os.rename(staging, source)
        _save_journal(state_dir, journal, STATE_SWAPPED)
        step = "start"
        report(step, None, None)
        if not start_ollama(machine):
            raise Failed("start", str(source))
    except (Failed, OSError) as exc:
        code = exc.code if isinstance(exc, Failed) else step
        detail = exc.detail if isinstance(exc, Failed) else str(exc)
        raise Failed(code, detail, recovered=_roll_back_undo(machine, journal, state_dir)) from exc
    return _finish_undo(journal, state_dir)


def _finish_undo(journal: dict, state_dir: Path) -> dict:
    """Record what Undo left behind and clear the journal."""
    if journal.get("from_backup"):
        # The backup is the live folder again, so it is no longer an old copy.
        _drop_copy(state_dir, Path(journal["staging"]))
        left = None
    else:
        left = journal["target"]
        _add_copy(state_dir, Path(left))
    _clear_journal(state_dir)
    return {"source": journal["source"], "target": journal["target"], "left": left,
            "from_backup": bool(journal.get("from_backup"))}


def _roll_back_undo(machine: Machine, journal: dict, state_dir: Path) -> bool:
    """Put the junction back and start Ollama; True when done (journal cleared), else Finish Recovery."""
    source, target, staging = Path(journal["source"]), Path(journal["target"]), Path(journal["staging"])
    from_backup = bool(journal.get("from_backup"))
    try:
        quit_ollama(machine)
    except Failed:
        return _unchanged(machine, journal, state_dir)
    try:
        if not from_backup:
            # The swap had happened: set the restored folder aside again.
            if source.is_dir() and not is_link(source) and not os.path.lexists(staging):
                os.rename(source, staging)
            if not os.path.lexists(source):
                machine.make_junction(target, source)
            # The half copy goes only once the junction leads to the intact far folder.
            if is_link(source) and target.is_dir() and staging.is_dir():
                remove_tree(staging)
        elif not os.path.lexists(source):
            # The backup was not swapped in and the junction is gone: the backup is the only copy, so use it.
            os.rename(staging, source)
    except (Failed, OSError):
        return False
    if not start_ollama(machine):
        return False
    _clear_journal(state_dir)
    return True


def recover(machine: Machine, state_dir: Path) -> dict:
    """Repair after a run that was stopped part way: a move is rolled back; an undo is finished or rolled back."""
    journal = load_journal(state_dir)
    if journal is None:
        return {"recovered": "nothing"}
    source = Path(journal["source"])
    if journal["op"] == OP_MOVE:
        if not _roll_back_move(machine, journal, state_dir):
            raise Failed("recover", journal["source"])
        return {"recovered": "move_rolled_back", "source": journal["source"], "target": journal["target"]}
    swapped = journal.get("state") in (STATE_SWAPPING, STATE_SWAPPED) and source.is_dir() and not is_link(source)
    # The restored folder is already in place: only the start was left.
    if swapped:
        quit_ollama(machine)
        if not start_ollama(machine):
            raise Failed("recover", str(source))
        _finish_undo(journal, state_dir)
        return {"recovered": "undo_finished", "source": journal["source"], "target": journal["target"]}
    if not _roll_back_undo(machine, journal, state_dir):
        raise Failed("recover", str(source))
    return {"recovered": "undo_rolled_back", "source": journal["source"], "target": journal["target"]}


def delete_copy(source: Path | None, path_text: str, state_dir: Path) -> dict:
    """Delete one old copy this tool recorded (never the folder in use); cannot be undone."""
    wanted = Path(path_text)
    match = next((p for p in copies(state_dir) if model_store.same_folder(p, wanted)), None)
    # Only a folder the tool itself recorded can be deleted: a typed path is refused.
    if match is None:
        raise Refused("not_a_copy", path_text)
    if load_journal(state_dir) is not None:
        raise Refused("unfinished", path_text)
    if source is not None:
        live = link_target(source) or source
        # The folder Ollama reads now (the junction's target included) is never deleted.
        if model_store.same_folder(live, match) or model_store.same_folder(source, match):
            raise Refused("copy_in_use", match)
    files, _links = manifest(Path(match))
    try:
        remove_tree(Path(match))
    except OSError as exc:
        raise Failed("delete", str(exc)) from exc
    _drop_copy(state_dir, Path(match))
    return {"deleted": match, "freed_bytes": sum(files.values())}


# ---- server logs: out of the system drive -------------------------------------------------------------------------


def server_logs_dest() -> Path:
    """Where moved Ollama server logs go: ``ollama_server_logs`` inside the tool's logs folder (never the system drive)."""
    import log_layout  # noqa: PLC0415 - scripts/.shared; the one rule for the tool's logs folder

    return log_layout.hub_reports() / SERVER_LOGS_DIR


def tool_server_log_bytes() -> int:
    """Bytes of Ollama server logs now in the tool's logs folder: the moved ones and the ones a start wrote there.

    Why: the size line of "Ollama program and its logs" must follow the logs to their new home, or it would read
    zero after the move and hide the multi-gigabyte files. Read only; an unreadable folder counts as zero.
    """
    import log_layout  # noqa: PLC0415

    total = 0
    reports = log_layout.hub_reports()
    try:
        moved = reports / SERVER_LOGS_DIR
        if moved.is_dir():
            total += sum(e.stat().st_size for e in os.scandir(moved) if e.is_file(follow_symlinks=False))
        # A start through the tool writes ``<day>/<stamp>_ollama_serve.log``: one level of day folders, bounded.
        for day in os.scandir(reports) if reports.is_dir() else []:
            if day.is_dir(follow_symlinks=False):
                total += sum(e.stat().st_size for e in os.scandir(day.path)
                             if e.is_file(follow_symlinks=False) and e.name.endswith("_ollama_serve.log"))
    except OSError:
        # A folder that vanished mid-read: report what was counted so far.
        pass
    return total


def _unique_name(dest: Path, name: str, mtime: int) -> Path:
    """A free name in *dest* for a log whose own name is taken by a different file (Ollama reuses server-1.log)."""
    stem, dot, ext = name.rpartition(".")
    candidate = dest / f"{stem}.{mtime}.{ext}" if dot else dest / f"{name}.{mtime}"
    n = 1
    # A counter only when even the time-stamped name is taken: nothing at the destination is ever overwritten.
    while candidate.exists():
        n += 1
        candidate = dest / f"{stem}.{mtime}-{n}.{ext}"
    return candidate


def move_server_logs(source: Path | None, dest: Path, locked: Callable[[Path], bool],
                     on_bytes: Callable[[int], None] | None = None) -> dict:
    """Move Ollama's ``server*.log`` files from *source* to *dest*, one file at a time. Never touches anything else.

    Per file: copy to ``<name>.moving`` in *dest* (two handles open at most), compare sizes, rename into place, then
    delete the source. A file another program holds (the running Ollama's current log) is skipped and reported. A
    failed or short copy leaves the source whole. Idempotent: a destination holding the same size and time (an earlier
    finished copy whose delete failed) only lets the source go, and a second run finds nothing left to do.

    Returns ``{"moved": [{path, bytes}], "locked": [...], "failed": [{path, bytes, error}], "linked": bool}``;
    ``linked`` is True when *source* is a junction (an earlier whole-folder move): the logs already live elsewhere.
    """
    out: dict = {"moved": [], "locked": [], "failed": [], "linked": False}
    if source is None or not os.path.lexists(source):
        return out
    # After a whole-folder move the files already sit on the target drive; copying them again would only duplicate.
    if is_link(source):
        out["linked"] = True
        return out
    try:
        with os.scandir(source) as entries:
            names = sorted(e.name for e in entries if SERVER_LOG.fullmatch(e.name) and e.is_file(follow_symlinks=False))
    except OSError as exc:
        out["failed"].append({"path": str(source), "bytes": 0, "error": str(exc)})
        return out
    for name in names:
        src = Path(source) / name
        try:
            size = src.stat().st_size
        except OSError:
            # Vanished between the listing and now (Ollama rotated it): nothing to move.
            continue
        row = {"path": str(src), "bytes": size}
        # Checked before any copy: copying a file Ollama is still writing would verify short and waste the time.
        if locked(src):
            out["locked"].append(row)
            continue
        try:
            _move_one_log(src, size, dest, on_bytes or (lambda _n: None))
        except PermissionError:
            # Taken by a program between the check and the delete; the verified copy stays and the next run retries.
            out["locked"].append(row)
        except OSError as exc:
            out["failed"].append({**row, "error": str(exc)})
        else:
            out["moved"].append(row)
    return out


def _move_one_log(src: Path, size: int, dest: Path, on_bytes: Callable[[int], None]) -> None:
    """Copy one log into *dest*, verify its size, then delete the source; OSError leaves the source whole."""
    dest.mkdir(parents=True, exist_ok=True)
    mtime = int(src.stat().st_mtime)
    final = dest / src.name
    if final.exists():
        # The same size and time: an earlier run copied it and could not delete the source. Only the delete is left.
        same = final.stat().st_size == size and int(final.stat().st_mtime) == mtime
        if same:
            _unlink(src)
            return
        final = _unique_name(dest, src.name, mtime)
    partial = final.with_name(final.name + LOG_PARTIAL)
    try:
        with src.open("rb") as r, partial.open("wb") as w:
            while True:
                chunk = r.read(_CHUNK)
                if not chunk:
                    break
                w.write(chunk)
                on_bytes(len(chunk))
        shutil.copystat(src, partial)
        # A short copy (disk full, drive removed) must never be taken for the log, or deleting the source loses it.
        if partial.stat().st_size != size or src.stat().st_size != size:
            raise OSError("the copy does not match the original in size")
        os.replace(partial, final)
    except OSError:
        # The unfinished copy goes; the source is untouched, so nothing is lost.
        partial.unlink(missing_ok=True)
        raise
    # Only a verified copy lets the source go.
    _unlink(src)


def restart_through_tool(machine: Machine, source: Path | None, dest: Path) -> dict:
    """Quit the running Ollama, move its server logs, start it again through the tool (its output goes to the tool's logs).

    Why in this order: the current ``server.log`` of a tray-started Ollama is locked until it quits, and the start that
    follows writes to the tool's logs folder instead of the system drive. Refused while a job runs or a model is loaded.
    ``started`` False: Ollama did not answer and the caller offers Start Ollama.
    """
    busy_refusal(machine)
    quit_ollama(machine)
    result = move_server_logs(source, dest, machine.locked)
    result["started"] = start_ollama(machine)
    return result


# ---- the live machine (LOCAL-VERIFY: only the owner's Windows PC confirms these) ------------------------------------


def _local_ntfs(path: Path) -> bool:
    """True when *path* is on a local fixed drive formatted NTFS (not a network share, USB stick or FAT drive)."""
    if sys.platform != "win32":
        return False
    import ctypes  # noqa: PLC0415 - Windows only

    drive = os.path.splitdrive(os.path.abspath(path))[0]
    # A network path has no drive letter.
    if len(drive) != 2:
        return False
    root = drive + "\\"
    # 3 is DRIVE_FIXED.
    if ctypes.windll.kernel32.GetDriveTypeW(root) != 3:
        return False
    name = ctypes.create_unicode_buffer(64)
    if not ctypes.windll.kernel32.GetVolumeInformationW(root, None, 0, None, None, None, name, len(name)):
        return False
    return name.value.upper() == "NTFS"


def make_junction(target: Path, link: Path) -> None:
    """Create an NTFS junction at *link* pointing to *target* (no administrator rights needed)."""
    import _winapi  # noqa: PLC0415 - Windows only

    _winapi.CreateJunction(str(target), str(link))


def file_locked(path: Path) -> bool:
    """True when another program holds *path* open in a way that blocks deleting it. Changes nothing."""
    if sys.platform != "win32":
        return False
    import ctypes  # noqa: PLC0415 - Windows only
    from ctypes import wintypes  # noqa: PLC0415

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                   wintypes.DWORD, wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    # Ask for DELETE access while sharing everything: it fails only when a holder does not allow deletion.
    handle = kernel.CreateFileW(str(path), 0x00010000, 0x7, None, 3, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        # 32 is ERROR_SHARING_VIOLATION; 5 is access denied: either way it cannot be deleted now.
        return ctypes.get_last_error() in (5, 32)
    kernel.CloseHandle(handle)
    return False


def _free(path: Path) -> int | None:
    """Free bytes on the drive of *path*, or None when it cannot be read."""
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None


def real_machine(root: Path, start_argv: list[str] | None) -> Machine:
    """The live machine. *start_argv* is the command Start Ollama runs on this PC."""
    from hub.engines import commands  # noqa: PLC0415
    from hub.engines.ollama import OllamaError, OllamaReader, OllamaUnavailable  # noqa: PLC0415
    from hub.setup.live import WindowsProcessController, job_running_probe  # noqa: PLC0415

    reader = OllamaReader()

    def ask(call):
        """One read of the local server; None when it does not answer."""
        try:
            return call()
        except (OllamaError, OllamaUnavailable, OSError):
            return None

    def loaded() -> list[str] | None:
        """Names of the loaded models."""
        rows = ask(reader.loaded)
        return None if rows is None else sorted(str(m.get("name") or m.get("model")) for m in rows)

    def start() -> None:
        """Start Ollama detached, with the saved variables, as the Start Ollama button does."""
        if not start_argv:
            raise OSError("no command to start Ollama was found")
        commands.detached_starter(list(start_argv), lambda _line: None)

    return Machine(controller=WindowsProcessController(), start=start,
                   server_up=lambda: ask(reader.version) is not None, job_running=job_running_probe(root),
                   loaded_names=loaded, free_bytes=_free, local_ntfs=_local_ntfs, make_junction=make_junction,
                   locked=file_locked)
