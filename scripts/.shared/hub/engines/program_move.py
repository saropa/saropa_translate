"""Move the Ollama PROGRAM folder on Windows by reinstalling it into a new folder (owner choice "Automatic move").

What a move does, after the person's confirmation click (``engines ollama-move --to FOLDER``):

1. Check everything that can refuse (``plan``): the new folder, free space, model folders or other files inside the old
   program folder, a translation that may be running. A refusal changes nothing and names its fix.
2. Download the official installer (``INSTALLER_URL``) with progress, into the tool's own data folder.
3. Check its Authenticode signature: valid, and signed by ``SIGNER_ORG``. Anything else stops here.
4. Quit Ollama (exact program names only, ``hub.setup.restart.quit_ollama``).
5. Run the installer silently with ``/DIR="<new folder>"``.
6. Start Ollama from the new folder and check it answers, lists the same models and runs from there.
7. Only then point the user PATH and the Startup shortcut at the new folder (the installer leaves both on the old one).

Installer facts this relies on (official sources; docs/CLI_REFERENCE.md lists them with links and what is unverified):

* Inno Setup, per user (``PrivilegesRequired=lowest``); ``/DIR`` is documented in Ollama's docs/windows.md.
* A reinstall does not uninstall the old copy; ``[InstallDelete]`` touches only the NEW folder's ``lib\\ollama``.
* The uninstaller deletes ``%LOCALAPPDATA%\\Programs\\Ollama`` WHOLE (hard-coded), whatever folder was installed.
  That is why a model folder (or any other file) inside the old program folder refuses the move: the old copy's
  uninstaller, or a later cleanup of the old folder, could take it. Model folders are never moved or deleted here.
* The installer appends the new folder to the user PATH and never removes the old entry, which stays first.
* The Startup shortcut is made by the app on first run, from ``{app}\\lib\\Ollama.lnk``, and is not updated later.

Recovery: a journal is written before Ollama is quit. A run that stops part way (a Stop click ends this process
without warning) leaves it, and ``--recover`` starts a working Ollama again: the new copy when it was fully installed,
else the old one, which this module never changes. The old program files stay where they were.

Every function that touches the PC is a field of ``Machine``; tests pass fakes and never download, run or quit anything.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from hub.pc_profile import model_store

SCHEMA = "engines-ollama-move.v1"
# The official download link (Ollama's download page links it). It redirects to the newest GitHub release asset.
INSTALLER_URL = "https://ollama.com/download/OllamaSetup.exe"
# Hosts the download may end on after redirects (https only). Anything else is refused before a byte is kept.
ALLOWED_HOSTS = ("ollama.com", "github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com")
# The organization in the signing certificate. Ollama's own updater refuses an installer signed by anyone else.
SIGNER_ORG = "Ollama Inc."
# Used for the free-space check before the download says its real size (v0.40.19 was 1.95 GB).
INSTALLER_BYTES_ASSUMED = 2_000_000_000
# The smallest room asked for in the new folder when the old install could not be measured.
MIN_INSTALL_BYTES = 3_000_000_000
# Room asked for beyond the old install's measured size (a newer version can be larger).
INSTALL_MARGIN = 1.2
# What the installer puts in its folder (ollama.iss [Files] and [Icons]), plus Inno's uninstaller files.
# Anything else at the top of the old folder is someone's own file and refuses the move.
INSTALL_ENTRIES = ("ollama app.exe", "ollama.exe", "lib", "app.ico")
INSTALL_PATTERNS = ("unins*.exe", "unins*.dat", "unins*.msg")
# The two programs that must be in the new folder before it counts as installed.
REQUIRED_FILES = ("ollama.exe", "ollama app.exe")
# How deep the old folder is searched for a model folder (blobs or manifests) nested inside it.
STORE_SEARCH_DEPTH = 3
# Most offending paths a refusal names (the rest are counted).
LIST_MAX = 5
# How long to wait for the new server to answer after it is started, and how often to ask.
START_WAIT_S = 60.0
START_POLL_S = 1.0
# Journal states, in order. "quit" and later mean Ollama may be stopped and --recover has work to do.
STATE_DOWNLOADING, STATE_QUIT, STATE_INSTALLED, STATE_STARTED = "downloading", "quit", "installed", "started"
JOURNAL_NAME = "ollama_move.json"
INSTALLER_NAME = "OllamaSetup.exe"
PART_SUFFIX = ".part"


class Refused(Exception):
    """A move refused before anything changed: a stable ``code`` (page and tests) and the ``detail`` it names."""

    def __init__(self, code: str, detail: str = "") -> None:
        """Keep the code and detail; the message is the code, so a stray print still says what refused."""
        super().__init__(code)
        self.code = code
        self.detail = detail


class Failed(Exception):
    """A move that stopped after it changed something: ``code`` names the step, ``detail`` the cause."""

    def __init__(self, code: str, detail: str = "", recovered: bool | None = None) -> None:
        """Keep the code and detail (same shape as ``Refused``), and whether the old Ollama runs again.

        *recovered*: None when Ollama was never stopped (nothing to recover), True when the old copy was started again
        and answers, False when it could not be (the journal stays, and Finish Recovery is the fix).
        """
        super().__init__(code)
        self.code = code
        self.detail = detail
        self.recovered = recovered


@dataclass
class Machine:
    """Everything a move does to the PC, one callable each, so tests replace them all with fakes.

    ``real_machine`` builds the live set. Fields left None are treated as "cannot do this here", which refuses.
    """

    # Network: download *url* into *dest* (written whole); calls on_bytes(done, total|None). Returns the final URL.
    fetch: Callable[[str, Path, Callable[[int, int | None], None]], str] | None = None
    # Authenticode of a file: {"status": "Valid", "subject": "CN=..., O=..."}.
    signature: Callable[[Path], dict] | None = None
    # Running programs as (pid, image name), and ending one by pid.
    processes: Callable[[], list[tuple[int, str]]] | None = None
    terminate: Callable[[int], None] | None = None
    # Run the installer command line (one string, Windows quoting) to its end; returns the exit code.
    run_installer: Callable[[str], int] | None = None
    # Start a program detached (Ollama's tray app).
    spawn: Callable[[list[str]], None] | None = None
    # Ollama's answers: the version (None while it does not answer), installed and loaded model names.
    server_version: Callable[[], str | None] | None = None
    model_names: Callable[[], list[str] | None] | None = None
    loaded_names: Callable[[], list[str] | None] | None = None
    # Folders of the running ollama*.exe programs (empty when Windows would not say).
    running_paths: Callable[[], list[str]] | None = None
    # The user PATH as (value, registry type) and writing it back with the same type.
    read_user_path: Callable[[], tuple[str, int] | None] | None = None
    write_user_path: Callable[[str, int], None] | None = None
    # The Startup folder shortcut Ollama makes on first run.
    startup_link: Callable[[], Path | None] | None = None
    # True while a translation job runs or cannot be ruled out.
    job_running: Callable[[], bool] | None = None
    # Free bytes on the drive of a path (None when unknown).
    free_bytes: Callable[[Path], int | None] | None = None
    # Wait between polls (tests pass a no-op) and the clock for elapsed time.
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = field(default=lambda: datetime.now().astimezone())


# ---- reading the folders (no change) --------------------------------------------------------------------------------


def is_install_entry(name: str) -> bool:
    """True when a top-level name in the program folder is one the installer puts there."""
    low = name.lower()
    # Exact names first (the programs, lib, the icon), then the uninstaller's numbered files.
    return low in INSTALL_ENTRIES or any(fnmatch.fnmatchcase(low, p) for p in INSTALL_PATTERNS)


def holds_install(folder: Path | str) -> bool:
    """True when *folder* holds both Ollama programs (the server and the tray app)."""
    p = Path(folder)
    return all((p / name).is_file() for name in REQUIRED_FILES)


def _tree_bytes(path: Path) -> int:
    """Total size of the files under *path* (a file counts itself); unreadable parts count as 0."""
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    for base, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += (Path(base) / name).stat().st_size
            except OSError:
                # A file that vanished or is locked does not stop the measure; the margin covers it.
                continue
    return total


def install_bytes(old_dir: Path) -> int:
    """Size of the installer's own files in the old folder (what the new folder needs room for, before the margin)."""
    try:
        entries = list(old_dir.iterdir())
    except OSError:
        return 0
    return sum(_tree_bytes(e) for e in entries if is_install_entry(e.name))


def stores_inside(old_dir: Path, known: Iterable) -> list[str]:
    """Model folders at or below *old_dir*: the known ones (active, named, chosen, default) and any found on disk.

    The disk search goes STORE_SEARCH_DEPTH levels down and skips ``lib`` (the installer's own runtime libraries),
    so a store the tool has never heard of is still found before the move could put it at risk.
    """
    found: list[str] = []

    def add(path) -> None:
        """Keep a folder once (case and trailing separator ignored)."""
        if path and not any(model_store.same_folder(path, f) for f in found):
            found.append(str(path))

    for store in known:
        # A known store counts when it IS the old folder or sits inside it.
        if store and (model_store.same_folder(store, old_dir) or model_store.folder_within(store, old_dir)):
            add(store)
    # The old folder itself may hold blobs and manifests next to ollama.exe.
    if model_store.holds_store(old_dir):
        add(old_dir)
    level = [old_dir]
    for _depth in range(STORE_SEARCH_DEPTH):
        nxt: list[Path] = []
        for folder in level:
            try:
                children = [c for c in folder.iterdir() if c.is_dir()]
            except OSError:
                continue
            for child in children:
                # lib is the installer's; a store is never put there, and walking it is slow.
                if folder == old_dir and child.name.lower() == "lib":
                    continue
                if model_store.holds_store(child):
                    add(child)
                else:
                    nxt.append(child)
        level = nxt
    return found


def other_files(old_dir: Path, stores: list[str]) -> list[str]:
    """Top-level entries of the old folder that are neither the installer's nor a model folder (someone's own files)."""
    try:
        entries = sorted(old_dir.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return []
    out = []
    for e in entries:
        # Installer files are expected; model folders are reported by their own refusal, not twice.
        if is_install_entry(e.name):
            continue
        if any(model_store.same_folder(e, s) or model_store.folder_within(s, e) for s in stores):
            continue
        out.append(str(e))
    return out


def _listed(paths: list[str]) -> str:
    """The first LIST_MAX paths, then "and N more" as a plain count (the page shows the sentence as is)."""
    head = ", ".join(paths[:LIST_MAX])
    rest = len(paths) - LIST_MAX
    return f"{head} (+{rest})" if rest > 0 else head


def _nearest_existing(path: Path) -> Path | None:
    """*path* or its closest existing parent (a new folder is measured and tested on the drive it will be made on)."""
    for p in (path, *path.parents):
        if p.exists():
            return p
    return None


def _writable(path: Path) -> bool:
    """True when new files can be made where *path* will be (read-only check: nothing is written)."""
    base = _nearest_existing(path)
    return base is not None and base.is_dir() and os.access(base, os.W_OK)


def same_drive(a: Path, b: Path) -> bool:
    """True when two paths are on the same drive (Windows drive letter or UNC share), case ignored."""
    return a.drive.lower() == b.drive.lower()


@dataclass(frozen=True)
class Plan:
    """What a move would do, from ``plan``: the folders, the room needed and found, and the models listed now."""

    old_dir: str
    target: str
    need_bytes: int
    free_bytes: int | None
    download_dir: str
    download_need: int
    download_free: int | None
    models: list[str] | None


def check_target(old_dir: Path, target_text: str, *, stores: list, is_protected: Callable[[Path], bool],
                 in_project: Callable[[Path], bool]) -> Path:
    """The new folder as a clean absolute path, or ``Refused`` naming what is wrong with it.

    Rules: absolute; not the old folder, not inside it and not holding it; empty or not there yet; not in a source
    project or a protected folder; not inside (or holding) a model folder; writable.
    """
    text = (target_text or "").strip().rstrip("\\/")
    target = Path(text)
    # A relative path would land wherever the tool happens to run; a bare drive root has no folder of its own.
    if not text or not target.is_absolute() or target == Path(target.anchor):
        raise Refused("target_not_absolute", text)
    # The installer's quoting cannot carry a double quote (Windows forbids it in names anyway).
    if '"' in text:
        raise Refused("target_not_absolute", text)
    if model_store.same_folder(target, old_dir):
        raise Refused("target_same", text)
    if model_store.folder_within(target, old_dir):
        raise Refused("target_inside_old", text)
    if model_store.folder_within(old_dir, target):
        raise Refused("target_holds_old", text)
    if target.exists() and not target.is_dir():
        raise Refused("target_not_folder", text)
    if target.is_dir():
        try:
            # Any entry at all: the installer would mix its files with someone else's.
            if next(iter(target.iterdir()), None) is not None:
                raise Refused("target_not_empty", text)
        except OSError as exc:
            raise Refused("target_not_writable", text) from exc
    if is_protected(target):
        raise Refused("target_protected", text)
    if in_project(target):
        raise Refused("target_in_project", text)
    for store in stores:
        # A program folder inside a model folder (or holding one) would be counted as part of the store.
        if store and (model_store.same_folder(store, target) or model_store.folder_within(target, store)
                      or model_store.folder_within(store, target)):
            raise Refused("target_in_store", text)
    if not _writable(target):
        raise Refused("target_not_writable", text)
    return target


def plan(old_dir: Path | None, target_text: str, *, machine: Machine, stores: list, download_dir: Path,
         is_protected: Callable[[Path], bool], in_project: Callable[[Path], bool], windows: bool) -> Plan:
    """Every check a move makes before it changes anything; ``Refused`` with the first problem, else the ``Plan``.

    Read only: nothing is downloaded, written, quit or started. The order puts what the person can fix outside the
    card last, so the first refusal shown is the one a click on this card can clear where possible.
    """
    if not windows:
        raise Refused("not_windows")
    if old_dir is None or not holds_install(old_dir):
        raise Refused("not_installed", str(old_dir or ""))
    target = check_target(old_dir, target_text, stores=stores, is_protected=is_protected, in_project=in_project)
    inside = stores_inside(old_dir, stores)
    # Never lose models: the old folder's uninstaller or a later cleanup could take a store kept inside it.
    if inside:
        raise Refused("models_inside", _listed(inside))
    others = other_files(old_dir, inside)
    # Someone's own files in the program folder are at the same risk as models.
    if others:
        raise Refused("other_files", _listed(others))
    free_of = machine.free_bytes or (lambda _p: None)
    need = max(int(install_bytes(old_dir) * INSTALL_MARGIN), MIN_INSTALL_BYTES)
    base = _nearest_existing(target)
    free = free_of(base) if base else None
    download_need = INSTALLER_BYTES_ASSUMED
    # Installer and new folder on one drive: both must fit at once.
    if same_drive(target, download_dir):
        need_total = need + download_need
    else:
        need_total = need
    if free is not None and free < need_total:
        raise Refused("target_low_space", f"{need_total}|{free}")
    dl_base = _nearest_existing(download_dir)
    download_free = free_of(dl_base) if dl_base else None
    if download_free is not None and download_free < download_need:
        raise Refused("download_low_space", f"{download_need}|{download_free}")
    # A model may be in use right now: quitting Ollama would end that translation.
    if machine.job_running is not None and machine.job_running():
        raise Refused("job_running")
    loaded = machine.loaded_names() if machine.loaded_names else None
    if loaded:
        raise Refused("model_loaded", ", ".join(loaded))
    models = machine.model_names() if machine.model_names else None
    return Plan(old_dir=str(old_dir), target=str(target), need_bytes=need_total, free_bytes=free,
                download_dir=str(download_dir), download_need=download_need, download_free=download_free, models=models)


# ---- the journal (what --recover reads) ------------------------------------------------------------------------------


def journal_path(state_dir: Path) -> Path:
    """Where the record of an unfinished move lives (the tool's own data folder)."""
    return Path(state_dir) / JOURNAL_NAME


def save_journal(state_dir: Path, record: dict) -> None:
    """Write the record through a temp file and an atomic swap, so a crash never leaves half a record."""
    target = journal_path(state_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, target)


def load_journal(state_dir: Path) -> dict | None:
    """The record of an unfinished move, or None (none, or damaged: a damaged record cannot guide a recovery)."""
    try:
        data = json.loads(journal_path(state_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    # Only a record with both folders and a known state can say what to start.
    if not isinstance(data, dict) or not data.get("old_dir") or not data.get("target") or data.get("state") not in (
            STATE_DOWNLOADING, STATE_QUIT, STATE_INSTALLED, STATE_STARTED):
        return None
    return data


def clear_journal(state_dir: Path) -> None:
    """Forget the unfinished move (it finished, or was recovered)."""
    journal_path(state_dir).unlink(missing_ok=True)


# ---- the steps that change things (after the click) ------------------------------------------------------------------


def installer_line(installer: Path, target: Path, log: Path) -> str:
    """The installer's command line: silent, no restart, into *target*, with its own log.

    One string, not an argument list: Inno Setup reads ``/DIR="x"`` with the quotes inside the switch, which the usual
    list-to-command-line quoting does not produce for a path with spaces.
    """
    return (f'"{installer}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /NOCANCEL '
            f'/DIR="{target}" /LOG="{log}"')


_ORG = re.compile(r'(?:^|,\s*)O=("?)(.+?)\1(?=,|$)')


def signer_org(subject: str) -> str | None:
    """The organization (O=) of a certificate subject such as ``CN="Ollama Inc.", O="Ollama Inc.", C=US``."""
    m = _ORG.search(subject or "")
    return m.group(2).strip() if m else None


def check_signature(machine: Machine, installer: Path) -> str:
    """``Failed`` unless the file carries a valid Authenticode signature from SIGNER_ORG; returns the subject."""
    if machine.signature is None:
        raise Failed("signature", "no signature reader")
    found = machine.signature(installer) or {}
    status = str(found.get("status") or "")
    subject = str(found.get("subject") or "")
    # Valid means: signed, the file unchanged since, and a certificate chain Windows trusts.
    if status != "Valid":
        raise Failed("signature", status or "unsigned")
    if signer_org(subject) != SIGNER_ORG:
        raise Failed("signature", subject or "no signer")
    return subject


def quit_ollama(machine: Machine) -> list[int]:
    """End the running Ollama (exact names, tray app first) and wait until it is gone; ``Failed`` otherwise."""
    from hub.setup.items import FixRefused  # noqa: PLC0415
    from hub.setup.restart import quit_ollama as quit_all  # noqa: PLC0415

    if machine.processes is None or machine.terminate is None:
        raise Failed("quit", "no process control")

    class _Controller:
        """The restart module's controller shape over this machine's two callables."""

        def list_processes(self) -> list[tuple[int, str]]:
            """Running programs."""
            return machine.processes()

        def terminate(self, pid: int) -> None:
            """End one program."""
            machine.terminate(pid)

    try:
        return quit_all(_Controller(), sleep=machine.sleep, clock=machine.clock)
    except FixRefused as exc:
        raise Failed("quit", str(exc)) from exc


def start_from(machine: Machine, folder: Path) -> str | None:
    """Start the tray app in *folder* and wait until the server answers; its version, or None when it never did."""
    if machine.spawn is None or machine.server_version is None:
        return None
    try:
        machine.spawn([str(folder / "ollama app.exe")])
    except OSError:
        return None
    deadline = machine.clock() + START_WAIT_S
    while True:
        version = machine.server_version()
        if version is not None:
            return version
        if machine.clock() >= deadline:
            return None
        machine.sleep(START_POLL_S)


def path_without(value: str, old_dir: Path, new_dir: Path) -> str:
    """The PATH value with every entry for the old folder removed and the new folder present once.

    Entries are compared as folders (case, trailing separator and %VARIABLES% ignored), so only the old Ollama entry
    goes; every other entry stays in its place and spelling.
    """
    parts = [p for p in value.split(";") if p.strip()]
    kept = [p for p in parts if not model_store.same_folder(p, old_dir)]
    # The installer adds the new folder; added here too in case it did not, at the end like the installer does.
    if not any(model_store.same_folder(p, new_dir) for p in kept):
        kept.append(str(new_dir))
    return ";".join(kept)


def fix_path(machine: Machine, old_dir: Path, new_dir: Path) -> dict:
    """Point the user PATH at the new folder; returns {"changed", "before"} (before is kept for the log)."""
    if machine.read_user_path is None or machine.write_user_path is None:
        return {"changed": False, "before": None}
    found = machine.read_user_path()
    if found is None:
        return {"changed": False, "before": None}
    value, kind = found
    new_value = path_without(value, old_dir, new_dir)
    if new_value == value:
        return {"changed": False, "before": value}
    machine.write_user_path(new_value, kind)
    return {"changed": True, "before": value}


def fix_startup(machine: Machine, new_dir: Path, backup_dir: Path) -> str:
    """Point the Startup shortcut at the new folder: ``replaced``, ``none`` (there was none) or ``kept`` (no new one).

    Only an existing shortcut is replaced (the person's choice not to start Ollama at sign-in stays), and the old one
    is copied into the tool's data folder first, never left beside it where Windows would run it too.
    """
    link = machine.startup_link() if machine.startup_link else None
    if link is None or not link.is_file():
        return "none"
    fresh = new_dir / "lib" / "Ollama.lnk"
    if not fresh.is_file():
        return "kept"
    backup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(link, backup_dir / f"Ollama.lnk.{machine.now().strftime('%Y%m%d-%H%M%S')}.bak")
    shutil.copy2(fresh, link)
    return "replaced"


def running_from(machine: Machine, folder: Path) -> bool | None:
    """True when every running Ollama program is in *folder*, False when one is elsewhere, None when unknown."""
    paths = machine.running_paths() if machine.running_paths else []
    if not paths:
        return None
    return all(model_store.same_folder(Path(p).parent, folder) for p in paths)


def size_text(n: int | None) -> str:
    """Bytes as the page words them: GB with one decimal (MB under 1 GB)."""
    n = int(n or 0)
    return f"{n / 1e9:.1f} GB" if n >= 1_000_000_000 else f"{n / 1e6:.0f} MB"


def clock_text(when: datetime) -> str:
    """A time on the 12-hour clock ("2:03 PM"), without a leading zero."""
    return when.strftime("%I:%M %p").lstrip("0")


def elapsed_text(seconds: float) -> str:
    """Elapsed time as "45 s" or "3 min 5 s" (time spent, never an estimate)."""
    s = int(max(0, seconds))
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def download(machine: Machine, state_dir: Path, report: Callable[[int, int | None, float], None]) -> Path:
    """Fetch the installer into the data folder (``.part`` until whole); ``Failed("download")`` on any problem.

    A leftover ``.part`` from a stopped run is removed first, so a half file is never run. The final URL must be
    https on an allowed host (the official link redirects to GitHub's release storage).
    """
    if machine.fetch is None:
        raise Failed("download", "no download")
    folder = Path(state_dir)
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / (INSTALLER_NAME + PART_SUFFIX)
    final = folder / INSTALLER_NAME
    part.unlink(missing_ok=True)
    final.unlink(missing_ok=True)
    started = machine.clock()
    try:
        url = machine.fetch(INSTALLER_URL, part, lambda done, total: report(done, total, machine.clock() - started))
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise Failed("download", str(exc)) from exc
    if not allowed_url(url):
        part.unlink(missing_ok=True)
        raise Failed("download", url)
    os.replace(part, final)
    return final


def allowed_url(url: str) -> bool:
    """True for an https address on one of ALLOWED_HOSTS (or a subdomain of one)."""
    from urllib.parse import urlparse  # noqa: PLC0415

    p = urlparse(url or "")
    host = (p.hostname or "").lower()
    return p.scheme == "https" and any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)


def finish(machine: Machine, old_dir: Path, new_dir: Path, state_dir: Path, models_before: list[str] | None) -> dict:
    """Start the new copy, check it, then move PATH and the Startup shortcut over; the run's result facts.

    ``Failed("start")`` when the new server never answers or runs from elsewhere; ``Failed("models")`` when it lists
    fewer models than before (the PATH and shortcut are not changed then, so the old copy is still the one found).
    """
    version = start_from(machine, new_dir)
    if version is None:
        raise Failed("start", str(new_dir))
    where = running_from(machine, new_dir)
    if where is False:
        raise Failed("start", str(new_dir))
    models_after = machine.model_names() if machine.model_names else None
    # Every model listed before must still be listed: the program moved, the model folder did not.
    if models_before is not None and models_after is not None:
        missing = sorted(set(models_before) - set(models_after))
        if missing:
            raise Failed("models", ", ".join(missing))
    path = fix_path(machine, old_dir, new_dir)
    startup = fix_startup(machine, new_dir, Path(state_dir) / "backup")
    return {"version": version, "running_checked": where is True, "models_after": models_after,
            "path_changed": path["changed"], "path_before": path["before"], "startup": startup}


def recover(machine: Machine, journal: dict, state_dir: Path) -> dict:
    """Bring Ollama back after a move stopped part way: the new copy when it is whole, else the old one.

    The old program folder is never changed by a move, so starting it again is always possible while its files are
    there. Returns {"started": "new"|"old"|None, "version", ...}; the journal is cleared once something runs.
    """
    old_dir, new_dir = Path(journal["old_dir"]), Path(journal["target"])
    # Stopped before Ollama was quit: nothing to bring back, only the record and a half download to drop.
    if journal.get("state") == STATE_DOWNLOADING:
        (Path(state_dir) / (INSTALLER_NAME + PART_SUFFIX)).unlink(missing_ok=True)
        clear_journal(state_dir)
        return {"started": None, "version": machine.server_version() if machine.server_version else None,
                "facts": None}
    # Something may still run (the stopped run got as far as starting it): end it first, so one copy runs.
    quit_ollama(machine)
    if journal.get("state") in (STATE_INSTALLED, STATE_STARTED) and holds_install(new_dir):
        try:
            facts = finish(machine, old_dir, new_dir, state_dir, journal.get("models"))
            clear_journal(state_dir)
            return {"started": "new", "version": facts["version"], "facts": facts}
        except Failed:
            # The new copy does not work: fall back to the old one below.
            quit_ollama(machine)
    version = start_from(machine, old_dir)
    if version is None:
        raise Failed("recover", str(old_dir))
    clear_journal(state_dir)
    return {"started": "old", "version": version, "facts": None}


def _back_to_old(machine: Machine, old_dir: Path, state_dir: Path) -> bool:
    """After a failed step: end whatever runs, start the old copy again; True when it answers (journal cleared)."""
    try:
        quit_ollama(machine)
    except Failed:
        # Could not end a half-started new copy: starting the old one beside it would leave two servers.
        return False
    if start_from(machine, old_dir) is None:
        return False
    clear_journal(state_dir)
    return True


def run_move(machine: Machine, the_plan: Plan, state_dir: Path,
             report: Callable[[str, int | None, int | None, float], None]) -> dict:
    """The move itself, after the confirmation click and the owner go-ahead; the result facts, or ``Failed``.

    *report(step, done, total, elapsed_s)* is called for each step and for the download's bytes. Order matters for
    safety: nothing outside the tool's data folder changes before the signature is checked, and PATH and the Startup
    shortcut change only after the new copy answers with every model.
    """
    old_dir, target, state = Path(the_plan.old_dir), Path(the_plan.target), Path(state_dir)
    record = {"schema": SCHEMA, "state": STATE_DOWNLOADING, "old_dir": str(old_dir), "target": str(target),
              "models": the_plan.models, "started_at": machine.now().isoformat(timespec="seconds")}
    save_journal(state, record)
    try:
        installer = download(machine, state, lambda done, total, s: report("download", done, total, s))
        report("verify", None, None, 0.0)
        subject = check_signature(machine, installer)
        # A translation could have started while the installer downloaded: checked again just before the quit.
        if machine.job_running is not None and machine.job_running():
            raise Refused("job_running")
        loaded = machine.loaded_names() if machine.loaded_names else None
        if loaded:
            raise Refused("model_loaded", ", ".join(loaded))
    except (Failed, Refused):
        # Ollama was never touched: drop the download and the record; the old copy keeps running as it was.
        (state / INSTALLER_NAME).unlink(missing_ok=True)
        (state / (INSTALLER_NAME + PART_SUFFIX)).unlink(missing_ok=True)
        clear_journal(state)
        raise
    record["state"] = STATE_QUIT
    save_journal(state, record)
    report("quit", None, None, 0.0)
    try:
        quit_ollama(machine)
    except Failed as exc:
        # Some programs may have ended: start the old copy again so a working Ollama is left.
        raise Failed(exc.code, exc.detail, recovered=_back_to_old(machine, old_dir, state)) from exc
    report("install", None, None, 0.0)
    log = state / "installer.log"
    try:
        code = machine.run_installer(installer_line(installer, target, log)) if machine.run_installer else -1
    except OSError as exc:
        raise Failed("install", str(exc), recovered=_back_to_old(machine, old_dir, state)) from exc
    # A clean exit is not enough: both programs must be in the new folder.
    if code != 0 or not holds_install(target):
        raise Failed("install", f"exit {code}", recovered=_back_to_old(machine, old_dir, state))
    record["state"] = STATE_INSTALLED
    save_journal(state, record)
    report("start", None, None, 0.0)
    try:
        facts = finish(machine, old_dir, target, state, the_plan.models)
    except Failed as exc:
        raise Failed(exc.code, exc.detail, recovered=_back_to_old(machine, old_dir, state)) from exc
    clear_journal(state)
    # The installer is spent; keeping 2 GB of it helps nobody (a new move downloads the newest one).
    installer.unlink(missing_ok=True)
    return {**facts, "signer": subject, "installer_log": str(log), "old_dir": str(old_dir), "target": str(target)}


# ---- the live machine (LOCAL-VERIFY: only the owner's Windows PC confirms these) -------------------------------------

# Generic client name for the download (no personal or project details are sent).
_USER_AGENT = "saropa-translate"
_CHUNK = 1 << 20
_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW
# PowerShell reads the file path from this variable, so no path is ever pasted into a script.
_SIG_ENV = "SAROPA_SIGNATURE_FILE"
_SIG_SCRIPT = ("$s = Get-AuthenticodeSignature -LiteralPath $env:SAROPA_SIGNATURE_FILE; "
               "[pscustomobject]@{status=[string]$s.Status; subject=[string]$s.SignerCertificate.Subject} "
               "| ConvertTo-Json -Compress")
_PATHS_SCRIPT = ("Get-Process -Name 'ollama','ollama app' -ErrorAction SilentlyContinue | "
                 "ForEach-Object { $_.Path } | Where-Object { $_ }")


def _fetch(url: str, dest: Path, on_bytes: Callable[[int, int | None], None]) -> str:
    """Download *url* into *dest* over https, refusing a redirect to any host not in ALLOWED_HOSTS before reading."""
    import urllib.request  # noqa: PLC0415 - only a clicked move goes online

    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as resp:  # noqa: S310 - https URL checked below
        final = resp.geturl()
        # The redirect target is known before the body is read: a wrong host keeps nothing.
        if not allowed_url(final):
            raise OSError(f"download redirected to an unexpected address: {final}")
        length = resp.headers.get("Content-Length")
        total = int(length) if length and length.isdigit() else None
        done = 0
        with open(dest, "wb") as out:
            while True:
                chunk = resp.read(_CHUNK)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                on_bytes(done, total)
        # A short body (dropped connection) is a failed download, never a smaller installer.
        if total is not None and done != total:
            raise OSError(f"download ended at {done} of {total} bytes")
    return final


def _powershell(script: str, env: dict | None = None) -> str:
    """Run one PowerShell command (no profile, no window) and return its output; OSError when it fails."""
    import subprocess  # noqa: PLC0415

    # Fix: PowerShell writes redirected output in the console's OEM code page, not UTF-8, so non-ASCII paths were
    # decoded wrong. The script sets its output encoding to UTF-8 first, which the decode below then matches.
    script = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; " + script
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],  # noqa: S603, S607
                         capture_output=True, text=True, timeout=60, creationflags=_NO_WINDOW,
                         # Decode as UTF-8 with replacement: the locale code page (cp1252) crashed on byte 0xd7.
                         encoding="utf-8", errors="replace",
                         env={**os.environ, **(env or {})}, check=False)
    if out.returncode != 0:
        # The program's own last line says why; an exit number would not (UI guide 7.15).
        why = (out.stderr or "").strip().splitlines()
        raise OSError(why[-1] if why else "Windows PowerShell failed and gave no reason")
    return out.stdout or ""


def _signature(path: Path) -> dict:
    """The file's Authenticode status and signer subject, as Windows reports them."""
    try:
        data = json.loads(_powershell(_SIG_SCRIPT, {_SIG_ENV: str(path)}) or "{}")
    except (OSError, ValueError):
        # No answer is treated as "not valid": the installer is not run.
        return {"status": "Unknown", "subject": ""}
    return data if isinstance(data, dict) else {"status": "Unknown", "subject": ""}


def _run_installer(line: str) -> int:
    """Run the installer to its end (it shows no window with /VERYSILENT); its exit code."""
    import subprocess  # noqa: PLC0415

    return subprocess.run(line, check=False, creationflags=_NO_WINDOW).returncode  # noqa: S603 - built by installer_line


def _running_paths() -> list[str]:
    """Full paths of the running Ollama programs (empty when Windows would not say)."""
    try:
        return [ln.strip() for ln in _powershell(_PATHS_SCRIPT).splitlines() if ln.strip()]
    except OSError:
        return []


def _read_user_path() -> tuple[str, int] | None:
    """The user PATH from the registry with its value type (REG_SZ or REG_EXPAND_SZ), or None when unset."""
    import winreg  # noqa: PLC0415 - Windows only

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, kind = winreg.QueryValueEx(key, "Path")
    except OSError:
        return None
    return (str(value), int(kind))


def _write_user_path(value: str, kind: int) -> None:
    """Write the user PATH with the same type, then tell running programs the environment changed."""
    import ctypes  # noqa: PLC0415 - Windows only
    import winreg  # noqa: PLC0415

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "Path", 0, kind, value)
    # WM_SETTINGCHANGE "Environment" to every top window, so new terminals see the new PATH without a sign-out.
    result = ctypes.c_ulong()
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, ctypes.byref(result))


def _startup_link() -> Path | None:
    """The Startup folder's Ollama shortcut (made by the app on its first run)."""
    appdata = os.environ.get("APPDATA")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Ollama.lnk" if appdata else None


def _free(path: Path) -> int | None:
    """Free bytes on the drive of *path*, or None when it cannot be read."""
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None


def real_machine(root: Path) -> Machine:
    """The live machine: real downloads, processes, registry and Ollama. Used only by ``engines ollama-move``."""
    from hub.engines.ollama import OllamaError, OllamaReader, OllamaUnavailable  # noqa: PLC0415
    from hub.setup.live import SubprocessRunner, WindowsProcessController, job_running_probe  # noqa: PLC0415

    reader = OllamaReader()
    controller = WindowsProcessController()

    def ask(call):
        """One read of the local server; None when it does not answer."""
        try:
            return call()
        except (OllamaError, OllamaUnavailable, OSError):
            return None

    def version() -> str | None:
        """The server's version, or None while it does not answer."""
        found = ask(reader.version)
        return None if found is None else str(found.get("version") or "")

    def names(call) -> Callable[[], list[str] | None]:
        """Model names from a list call (installed or loaded), or None when the server does not answer."""
        def read() -> list[str] | None:
            rows = ask(call)
            return None if rows is None else sorted(str(m.get("name") or m.get("model")) for m in rows)
        return read

    return Machine(fetch=_fetch, signature=_signature, processes=controller.list_processes,
                   terminate=controller.terminate, run_installer=_run_installer, spawn=SubprocessRunner().spawn,
                   server_version=version, model_names=names(reader.models), loaded_names=names(reader.loaded),
                   running_paths=_running_paths, read_user_path=_read_user_path, write_user_path=_write_user_path,
                   startup_link=_startup_link, job_running=job_running_probe(root), free_bytes=_free)
