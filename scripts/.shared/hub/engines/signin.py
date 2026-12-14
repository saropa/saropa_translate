"""Start the Ollama server when this user signs in (Windows, per user, no admin rights).

The entry is one value under the user's own ``Run`` key, named for this tool.
Only that value is ever written or removed. It runs ``signin_launch.py`` with
``pythonw.exe`` (no window), from a copy in the user's settings folder; the
launcher starts the same command Start Ollama runs, which loads no model, and
records whether the server answered. Turning the switch off removes the value
and the three files of that folder.

Other things that start Ollama are looked for and never touched: ``Run``
values, Startup folders, scheduled tasks that run at sign-in or at boot, and
services that start with Windows. While one is found, no second entry is added.
Tasks and services are read only (``schtasks /query``, registry reads); a source
that cannot be read is named in the state, so the person can look themselves.

Windows can turn an entry off without removing it (Task Manager, Settings >
Apps > Startup); that choice is read and said, never overridden.

Not detected: entries whose name and command do not say Ollama, tasks started
only by a timer or an event, and tasks this user may not see. Reading and
writing go through a ``Startup`` object, so tests use a fake; ``live`` is the
one that touches this PC.
"""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from hub.engines import signin_launch
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# The one value name this tool writes and removes.
OUR_NAME = "SaropaTranslateOllama"
USER, MACHINE = "user", "machine"
# Where an entry lives: a Run value, a file in a Startup folder, a scheduled task or a service.
RUN, FOLDER, TASK, SERVICE = "run", "folder", "task", "service"
# The sources that may fail on their own without hiding the rest (named in the state's ``unreadable``).
TASKS, SERVICES = "tasks", "services"

# States of the switch.
UNSUPPORTED, UNREADABLE, NO_PROGRAM = "unsupported", "unreadable", "no_program"
NO_LAUNCHER, TOO_LONG = "no_launcher", "too_long"
OFF, ON, ON_STALE, ON_DISABLED = "off", "on", "on_stale", "on_disabled"
OTHER, OTHER_DISABLED, ON_AND_OTHER = "other", "other_disabled", "on_and_other"
# What a screen may offer.
TURN_ON, TURN_OFF = "on", "off"
# Under the user's settings folder: the launcher's copy, its configuration and its record.
FOLDER_NAME = "signin"
SCRIPT_NAME = "signin_launch.py"
# Windows runs no longer command line from a ``Run`` value.
RUN_LIMIT = 260
# The interpreter with no console window.
WINDOWLESS = "pythonw.exe"
# A record still "checking" this long after its wait ran out belongs to a launcher that never finished.
UNFINISHED_GRACE_S = 60
UNFINISHED, DAMAGED = "unfinished", "damaged"
# The listing of every scheduled task; a hung one must not hold the status check.
TASK_QUERY = ("/query", "/xml", "ONE")
TASK_TIMEOUT_S = 15


class Startup(Protocol):
    """This user's and this PC's sign-in entries."""

    def run_values(self, scope: str) -> dict[str, str]:
        """``Run`` values of *scope* as name to command line."""

    def folder_files(self, scope: str) -> list[str]:
        """File names in the Startup folder of *scope*."""

    def enabled(self, scope: str, kind: str, name: str) -> bool:
        """False when Windows has the entry turned off."""

    def tasks(self) -> list[tuple[str, str]]:
        """Scheduled tasks that run at sign-in or boot, as name and command; OSError when unreadable."""

    def services(self) -> list[tuple[str, str]]:
        """Services that start with Windows, as name and command; OSError when unreadable."""

    def set_run(self, name: str, command: str) -> None:
        """Write one value under the user's ``Run`` key."""

    def delete_run(self, name: str) -> None:
        """Remove one value of the user's ``Run`` key."""


class Refused(Exception):
    """A change this module declines; ``state`` is what it found."""

    def __init__(self, state: dict):
        """Keep the state, so the caller words the reason."""
        super().__init__(state["state"])
        self.state = state


def command_line(argv: list[str]) -> str:
    """*argv* as a command line: the program always quoted, so a path with spaces starts."""
    return " ".join([f'"{argv[0]}"', *(f'"{a}"' if " " in a else a for a in argv[1:])])


def windowless(executable: str) -> str | None:
    """The ``pythonw.exe`` beside *executable*, or None when this Python has none."""
    candidate = Path(executable).with_name(WINDOWLESS)
    return str(candidate) if executable and candidate.is_file() else None


@dataclass(frozen=True)
class Launch:
    """What the entry is to run: the launcher's folder, the Start command, the server's port, ``pythonw.exe``."""

    folder: Path
    program: list[str] | None
    port: int
    python: str | None

    def line(self) -> str | None:
        """The ``Run`` value; None while something it needs is missing or Windows would not run it."""
        problem, line = self._line()
        return None if problem else line

    def problem(self) -> str | None:
        """The state naming why no entry can be written, or None."""
        return self._line()[0]

    def _line(self) -> tuple[str | None, str | None]:
        """The problem state or the command line."""
        if not self.program:
            return NO_PROGRAM, None
        if not self.python:
            return NO_LAUNCHER, None
        line = command_line([self.python, "-I", str(self.folder / SCRIPT_NAME)])
        return (TOO_LONG, None) if len(line) > RUN_LIMIT else (None, line)

    def _config(self) -> dict:
        """What ``launch.json`` holds."""
        return {"argv": list(self.program or []), "port": self.port}

    def current(self) -> bool:
        """True when the files on disk are the ones this version would write."""
        try:
            script = (self.folder / SCRIPT_NAME).read_bytes()
            config = json.loads((self.folder / signin_launch.CONFIG_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return script == safe_read.read_bytes(Path(signin_launch.__file__), "signin.current") and config == self._config()

    def install(self) -> None:
        """Write the launcher and its configuration; an older record goes, since it is another entry's."""
        self.folder.mkdir(parents=True, exist_ok=True)
        _replace(self.folder / SCRIPT_NAME, safe_read.read_bytes(Path(signin_launch.__file__), "signin.install"))
        _replace(self.folder / signin_launch.CONFIG_NAME, json.dumps(self._config()).encode("utf-8"))
        (self.folder / signin_launch.LAST_NAME).unlink(missing_ok=True)

    def remove(self) -> None:
        """Delete this tool's own three files, and the folder once empty; anything else in it stays."""
        for name in (SCRIPT_NAME, signin_launch.CONFIG_NAME, signin_launch.LAST_NAME):
            (self.folder / name).unlink(missing_ok=True)
        try:
            self.folder.rmdir()
        except OSError:
            # Not empty or never made: nothing of ours is left in it either way.
            pass


def _replace(target: Path, data: bytes) -> None:
    """Write *data* to *target* in one step, so a sign-in never runs half a file."""
    temp = target.with_name(target.name + ".tmp")
    temp.write_bytes(data)
    os.replace(temp, target)


def last_start(folder: Path, now: datetime | None = None) -> dict | None:
    """The launcher's newest record as ``{time, result, already, wait_s, detail}``; None when it never ran."""
    try:
        text = (folder / signin_launch.LAST_NAME).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError):
        return _record("", DAMAGED)
    try:
        doc = json.loads(text)
        when = datetime.fromisoformat(doc["time"])
        result, wait_s = str(doc["result"]), int(doc["wait_s"])
        if result not in (signin_launch.CHECKING, signin_launch.ANSWERED, signin_launch.NO_ANSWER,
                          signin_launch.START_FAILED) or when.tzinfo is None:
            raise ValueError(result)
    except (ValueError, KeyError, TypeError):
        return _record("", DAMAGED)
    # A launcher ended by a sign-out or a crash never replaces "checking".
    if result == signin_launch.CHECKING and ((now or datetime.now(timezone.utc)) - when).total_seconds() > wait_s + UNFINISHED_GRACE_S:
        result = UNFINISHED
    return _record(doc["time"], result, bool(doc.get("already")), wait_s, str(doc.get("detail") or ""))


def _record(when: str, result: str, already: bool = False, wait_s: int = 0, detail: str = "") -> dict:
    """One last-start document."""
    return {"time": when, "result": result, "already": already, "wait_s": wait_s, "detail": detail}


def others(startup: Startup) -> tuple[list[dict], list[str]]:
    """Everything else that starts Ollama (``{name, scope, kind, enabled}``) and the sources not read."""
    found: list[dict] = []

    def add(name: str, scope: str, kind: str, enabled: bool) -> None:
        """One found entry."""
        found.append({"name": name, "scope": scope, "kind": kind, "enabled": enabled})

    for scope in (USER, MACHINE):
        for name, command in startup.run_values(scope).items():
            # Ours is told apart by its name alone; its own name also says Ollama.
            if name == OUR_NAME and scope == USER:
                continue
            if "ollama" in f"{name} {command}".lower():
                add(name, scope, RUN, startup.enabled(scope, RUN, name))
        for name in startup.folder_files(scope):
            if "ollama" in name.lower():
                add(name, scope, FOLDER, startup.enabled(scope, FOLDER, name))
    unreadable = []
    for source, kind, read in ((TASKS, TASK, startup.tasks), (SERVICES, SERVICE, startup.services)):
        try:
            rows = read()
        except OSError:
            # Said in the state; the sources that could be read still count.
            unreadable.append(source)
            continue
        for name, command in rows:
            if "ollama" in f"{name} {command}".lower():
                add(name, MACHINE, kind, True)
    return found, unreadable


def _state(state: str, command: str | None = None, found: list[dict] | None = None,
           actions: tuple[str, ...] = (), *, runs: str | None = None, unreadable: list[str] | None = None,
           last: dict | None = None) -> dict:
    """One state document."""
    return {"state": state, "command": command, "runs": runs, "others": found or [], "unreadable": unreadable or [],
            "actions": list(actions), "last": last}


def read_state(startup: Startup | None, launch: Launch | None, now: datetime | None = None) -> dict:
    """What happens at sign-in now. *startup* None: this system has no support; *launch*: what we would add."""
    if startup is None or launch is None:
        return _state(UNSUPPORTED)
    try:
        mine = startup.run_values(USER).get(OUR_NAME)
        found, unreadable = others(startup)
        mine_enabled = mine is None or startup.enabled(USER, RUN, OUR_NAME)
    except OSError:
        return _state(UNREADABLE)
    wanted = launch.line()
    facts = {"runs": command_line(launch.program) if launch.program else None, "unreadable": unreadable,
             # A record belongs to an entry: without ours there is no last start to speak of.
             "last": last_start(launch.folder, now) if mine is not None else None}
    if mine is not None:
        if any(e["enabled"] for e in found):
            return _state(ON_AND_OTHER, mine, found, (TURN_OFF,), **facts)
        if not mine_enabled:
            return _state(ON_DISABLED, mine, found, (TURN_OFF,), **facts)
        # Another command, an older launcher or other settings: Update Entry writes the current ones.
        if wanted != mine or not launch.current():
            return _state(ON_STALE, mine, found, (TURN_ON, TURN_OFF) if wanted else (TURN_OFF,), **facts)
        return _state(ON, mine, found, (TURN_OFF,), **facts)
    if found:
        return _state(OTHER if any(e["enabled"] for e in found) else OTHER_DISABLED, wanted, found, **facts)
    if wanted is None:
        return _state(launch.problem() or NO_PROGRAM, **facts)
    return _state(OFF, wanted, found, (TURN_ON,), **facts)


def turn_on(startup: Startup | None, launch: Launch | None) -> dict:
    """Write (or update) this tool's entry; ``Refused`` when the state does not allow it."""
    before = read_state(startup, launch)
    # Already as asked: nothing to write.
    if before["state"] == ON:
        return before
    if TURN_ON not in before["actions"]:
        raise Refused(before)
    # The files first: an entry must never point at a launcher that is not there yet.
    launch.install()
    startup.set_run(OUR_NAME, launch.line())
    # Read back, so the answer is what the PC now holds.
    return read_state(startup, launch)


def turn_off(startup: Startup | None, launch: Launch | None) -> dict:
    """Remove this tool's entry and its files; every other entry stays."""
    before = read_state(startup, launch)
    if before["state"] in (UNSUPPORTED, UNREADABLE):
        raise Refused(before)
    if startup.run_values(USER).get(OUR_NAME) is not None:
        startup.delete_run(OUR_NAME)
    # The entry first: files without an entry are harmless, an entry without files is not.
    launch.remove()
    return read_state(startup, launch)


def parse_tasks(text: str) -> list[tuple[str, str]]:
    """The tasks of ``schtasks /query /xml ONE`` that run at sign-in or boot, as name and command.

    Read with patterns, not an XML parser: the listing declares an encoding its bytes do not have.
    Disabled tasks and disabled triggers start nothing and are left out.
    """
    if "<Tasks" not in text:
        raise OSError("the task list was not in the expected form")
    found = []
    for name, body in re.findall(r"<!--\s*(\\.*?)\s*-->\s*(<Task\b.*?</Task>)", text, re.DOTALL):
        settings = re.search(r"<Settings>(.*?)</Settings>", body, re.DOTALL)
        if settings and "<Enabled>false</Enabled>" in settings.group(1):
            continue
        triggers = re.findall(r"<(LogonTrigger|BootTrigger)\b(?:[^>]*/>|[^>]*>(.*?)</\1>)", body, re.DOTALL)
        if not any("<Enabled>false</Enabled>" not in inner for _kind, inner in triggers):
            continue
        words = re.findall(r"<(?:Command|Arguments)>(.*?)</(?:Command|Arguments)>", body, re.DOTALL)
        found.append((html.unescape(name).lstrip("\\"), html.unescape(" ".join(words))))
    return found


class WindowsStartup:
    """The real entries (LOCAL-VERIFY: only the owner's Windows PC can confirm it).

    *registry* is the ``winreg`` module, or a fake; *environ* gives the Startup folders;
    *run* is ``subprocess.run``, or a fake, for the task listing.
    """

    _RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
    _RUN_32 = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
    _APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
    _FOLDER = Path("Microsoft") / "Windows" / "Start Menu" / "Programs" / "Startup"
    _SERVICES = r"SYSTEM\CurrentControlSet\Services"
    # The service start type "automatic"; manual and disabled services start nothing by themselves.
    _AUTO_START = 2

    def __init__(self, registry=None, environ=None, run=None):
        """Use the real registry and environment unless a test gives others."""
        if registry is None:
            import winreg as registry  # noqa: PLC0415 - Windows only
        self.reg = registry
        self.env = os.environ if environ is None else environ
        self.run = run

    def _hive(self, scope: str):
        """The registry root of *scope*."""
        return self.reg.HKEY_CURRENT_USER if scope == USER else self.reg.HKEY_LOCAL_MACHINE

    def _values(self, scope: str, path: str) -> dict:
        """Every value of one key; empty when the key does not exist."""
        try:
            key = self.reg.OpenKey(self._hive(scope), path)
        except FileNotFoundError:
            return {}
        with key:
            count = self.reg.QueryInfoKey(key)[1]
            rows = [self.reg.EnumValue(key, i) for i in range(count)]
        return {name: data for name, data, _kind in rows}

    def run_values(self, scope: str) -> dict[str, str]:
        """The ``Run`` values; the machine's include the 32-bit key."""
        found = dict(self._values(scope, self._RUN_32)) if scope == MACHINE else {}
        found.update(self._values(scope, self._RUN))
        return {name: str(data) for name, data in found.items()}

    def folder_files(self, scope: str) -> list[str]:
        """Names in the Startup folder of *scope*."""
        base = self.env.get("APPDATA" if scope == USER else "PROGRAMDATA")
        if not base:
            return []
        try:
            return sorted(p.name for p in (Path(base) / self._FOLDER).iterdir())
        except FileNotFoundError:
            return []

    def enabled(self, scope: str, kind: str, name: str) -> bool:
        """Windows records a turned-off entry with an odd first byte under ``StartupApproved``."""
        keys = ("StartupFolder",) if kind == FOLDER else ("Run", "Run32")
        for sub in keys:
            data = self._values(scope, rf"{self._APPROVED}\{sub}").get(name)
            if isinstance(data, bytes) and data:
                return data[0] % 2 == 0
        # No record: Windows runs it.
        return True

    def tasks(self) -> list[tuple[str, str]]:
        """Scheduled tasks this user can list that run at sign-in or boot (read only)."""
        root = self.env.get("SystemRoot")
        # The system's own program by full path, so nothing on PATH or in the current folder stands in.
        program = str(Path(root) / "System32" / "schtasks.exe") if root else "schtasks"
        try:
            done = (self.run or subprocess.run)(
                [program, *TASK_QUERY], capture_output=True, timeout=TASK_TIMEOUT_S, check=False, text=True,
                # The listing comes in the console's code page; no window for it.
                encoding="oem" if os.name == "nt" else "utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired as exc:
            raise OSError("the task list took too long") from exc
        if done.returncode != 0:
            raise OSError((done.stderr or "").strip() or "Windows did not list its scheduled tasks and gave no reason")
        return parse_tasks(done.stdout or "")

    def services(self) -> list[tuple[str, str]]:
        """Services that start with Windows, with their program (and the one a service wrapper runs)."""
        hive = self.reg.HKEY_LOCAL_MACHINE
        with self.reg.OpenKey(hive, self._SERVICES) as key:
            names = [self.reg.EnumKey(key, i) for i in range(self.reg.QueryInfoKey(key)[0])]
        found = []
        for name in names:
            path = rf"{self._SERVICES}\{name}"
            try:
                values = self._values(MACHINE, path)
                if values.get("Start") != self._AUTO_START:
                    continue
                # A wrapper such as NSSM names the program it runs one level down.
                wrapped = self._values(MACHINE, rf"{path}\Parameters").get("Application", "")
            except OSError:
                # Some services deny reading; only one that names Ollama leaves the answer incomplete.
                if "ollama" in name.lower():
                    raise
                continue
            found.append((name, f"{values.get('DisplayName', '')} {values.get('ImagePath', '')} {wrapped}"))
        return found

    def set_run(self, name: str, command: str) -> None:
        """Write one value of the user's ``Run`` key."""
        with self.reg.CreateKey(self.reg.HKEY_CURRENT_USER, self._RUN) as key:
            self.reg.SetValueEx(key, name, 0, self.reg.REG_SZ, command)

    def delete_run(self, name: str) -> None:
        """Remove one value of the user's ``Run`` key."""
        with self.reg.OpenKey(self.reg.HKEY_CURRENT_USER, self._RUN, 0, self.reg.KEY_SET_VALUE) as key:
            self.reg.DeleteValue(key, name)


def live(platform: str) -> Startup | None:
    """This PC's entries, or None where the switch is not supported."""
    return WindowsStartup() if platform == "windows" else None
