"""Contract C16 types: setup items, fix results and the context a check or fix runs in.

Why a separate module: the configuration screens (WS08, WS13) and the CLI
read these types without importing the checks or the fixers, so the shape
of an item lives in one place.

C16 as written in the WS22 plan is ``item_id``, ``state``, ``detail``,
``preview``, ``needs_admin`` and ``download_bytes``. This module adds
``params`` (placeholder values for the ``detail`` catalog key),
``instructions`` (rendered lines for items the hub does not fix itself),
``fix_kind`` and ``fix_args`` (what ``apply`` runs). The additions are
recorded in the plan's "Open items found".
"""
from __future__ import annotations

import datetime as _dt
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

from hub.l10n import Localizer

# Item states, one place for each literal (C16).
OK = "ok"
FIXABLE = "fixable"
INSTRUCTIONS = "instructions"
UNKNOWN = "unknown"
STATES = (OK, FIXABLE, INSTRUCTIONS, UNKNOWN)

# Fix kinds the hub applies itself after the click (plan "Fix kinds").
CREATE_FOLDER = "create_folder"
WRITE_SETTING = "write_setting"
SET_USER_ENV = "set_user_env"
DOWNLOAD_MODEL = "download_model"
# Install or upgrade a tool with the system package manager (winget on
# Windows), the way the old translation scripts provisioned what they needed.
RUN_INSTALLER = "run_installer"
# Start the Ollama server (the old scripts ran ``ollama serve`` when it was down).
START_OLLAMA = "start_ollama"
# Quit the running Ollama (tray app and server) and start it again, so it reads a changed variable.
RESTART_OLLAMA = "restart_ollama"
# Point the old Ollama app's settings.json (modelLocation) at the store in use, after a backup copy.
UPDATE_LEGACY_SETTINGS = "update_legacy_settings"
# The neutral "using the automatic pick" note offers Make Default. The Setup screen runs the existing
# ``engines make-default`` (stores the choice and keeps the replaced one for Go Back); ``setup fix`` never
# applies it, so it is not a member of FIX_KINDS. It downloads and starts nothing.
MAKE_DEFAULT = "make_default"
FIX_KINDS = (CREATE_FOLDER, WRITE_SETTING, SET_USER_ENV, DOWNLOAD_MODEL, RUN_INSTALLER,
             START_OLLAMA, RESTART_OLLAMA, UPDATE_LEGACY_SETTINGS)

# Who confirmed a fix. "click": the setup screen button. "cli": the owner
# answered the typed prompt of ``setup fix``. Nothing else applies a fix.
CONFIRMATIONS = ("click", "cli")

class Step(str):
    """One instruction line; ``copy_text`` is the literal the person pastes, or None for plain prose.

    Why a ``str`` subclass: instruction lines are compared, joined and printed as text in many
    places (CLI, tests, the profile gaps), so a step must stay a string. The marker rides on the
    line itself, so the one place that writes a line also says whether it is pasteable: a command,
    a folder path or an environment variable name. Every screen draws Copy only when it is set;
    a prose step ("Click Apply.") has nothing to paste and so no Copy button.
    """

    copy_text: str | None = None

    def __new__(cls, text: str, copy_text: str | None = None) -> "Step":
        """Build the line; *copy_text* None marks a step that is an instruction, not pasteable text."""
        obj = super().__new__(cls, text)
        obj.copy_text = copy_text
        return obj


def steps_as_dicts(lines: list[str]) -> list[dict]:
    """The wire form of instruction lines: ``{"text", "copy"}`` where copy is the pasteable literal or None."""
    # A plain str (a line from code that predates the marker) is prose: no Copy is drawn for it.
    return [{"text": str(line), "copy": getattr(line, "copy_text", None)} for line in lines]


State = Literal["ok", "fixable", "instructions", "unknown"]
Confirmation = Literal["click", "cli"]


@dataclass(frozen=True)
class SetupItem:
    """One line of the setup screen (C16).

    Fields:
        item_id: stable id; a WS18 gap id or a check id below, with
            ``:<target>`` when one check yields several items (one per model).
        state: ``ok``, ``fixable`` (the hub can fix it after a click),
            ``instructions`` (the user acts, the hub shows how) or
            ``unknown`` (the evidence is missing).
        detail: catalog key (WS21, area ``setup``), never raw text.
        params: values for the placeholders of *detail*.
        preview: rendered lines, one per change the fix will make; empty
            unless *state* is ``fixable``.
        instructions: rendered lines the user follows; set for
            ``instructions`` items, empty otherwise.
        needs_admin: True when the change needs administrator rights; such
            an item is always ``instructions``, never fixed by the hub.
        download_bytes: size of a model download, shown before the click.
        fix_kind: one of ``FIX_KINDS`` for a fixable item, else None.
        fix_args: the arguments ``apply`` passes to that fixer.
        facts: rendered lines saying what the check read; shown, never followed.
        neutral: True for an ``ok`` item that only informs that something could not be
            checked; no screen counts it as a warning or as passed.
    """

    item_id: str
    state: State
    detail: str
    params: dict = field(default_factory=dict)
    preview: list[str] = field(default_factory=list)
    instructions: list[str] = field(default_factory=list)
    needs_admin: bool = False
    download_bytes: int | None = None
    fix_kind: str | None = None
    fix_args: dict = field(default_factory=dict)
    facts: list[str] = field(default_factory=list)
    neutral: bool = False

    def __post_init__(self) -> None:
        """Make every instruction line a ``Step``, so each one answers "is this pasteable?".

        Why here: lines come from many builders; a plain string is prose (copy_text None), and a
        builder that marked a literal keeps its mark. The frozen item is set through object.__setattr__.
        """
        object.__setattr__(self, "instructions",
                           [line if isinstance(line, Step) else Step(line) for line in self.instructions])

    def as_dict(self) -> dict:
        """JSON-ready form for the screens and ``setup check --json``."""
        data = {"item_id": self.item_id, "state": self.state, "detail": self.detail,
                "params": dict(self.params), "preview": list(self.preview),
                "instructions": [str(line) for line in self.instructions],
                "steps": steps_as_dicts(self.instructions), "needs_admin": self.needs_admin,
                "download_bytes": self.download_bytes, "fix_kind": self.fix_kind}
        # Sent only where they say something, so the other items keep their shape.
        if self.facts:
            data["facts"] = list(self.facts)
        if self.neutral:
            data["neutral"] = True
        return data


@dataclass(frozen=True)
class FixResult:
    """What ``apply`` did.

    Fields:
        item_id: the item asked for.
        applied: True only when the change was made.
        reason: catalog key saying why (done, refused, failed).
        params: values for *reason*'s placeholders.
        changes: the preview lines that were carried out (empty when refused).
        log_record: the JSON record appended to the fix log, or None.
        follow_up: what the fix could check afterwards (the Restart Ollama proof of the model
            folder: ``{"state", "folder", "expected"}``), or None. Rendered by
            ``hub.setup.restart.follow_up_line`` so every surface shows the same words.
    """

    item_id: str
    applied: bool
    reason: str
    params: dict = field(default_factory=dict)
    changes: list[str] = field(default_factory=list)
    log_record: dict | None = None
    follow_up: dict | None = None


class EnvWriter(Protocol):
    """Sets a user-scope environment variable (Windows: HKCU\\Environment)."""

    def set_user(self, name: str, value: str) -> None:
        """Store *value* for *name* in the user scope; raise OSError on failure."""


class PullClient(Protocol):
    """The hub's Ollama client, as far as a model download needs it.

    Tests use a fake; the real binding belongs to the engine workstream
    (WS10) and is not in this repository yet.
    """

    def pull(self, tag: str) -> None:
        """Download *tag* into the active model store; raise on failure."""


class CommandRunner(Protocol):
    """Runs the commands of installer and start fixes (tests use a fake).

    LOCAL-VERIFY: the real runner (``hub.setup.live.SubprocessRunner``) starts
    processes, so only the owner's PC can confirm it.
    """

    def run(self, argv: list[str]) -> int:
        """Run *argv* to completion and return its exit code."""

    def spawn(self, argv: list[str]) -> None:
        """Start *argv* detached (it keeps running after the hub exits); raise on failure."""


class FixRefused(Exception):
    """A fixer that declines to act for a reason the person can act on (a job is running, say).

    Why not a plain failure: ``apply`` turns this into a "Not applied" outcome with a plain
    sentence (catalog key *reason*), not the generic "failed (ErrorName)" line, and logs it.
    """

    def __init__(self, reason: str, params: dict | None = None):
        """*reason*: catalog key (area ``setup``); *params*: its placeholder values."""
        super().__init__(reason)
        self.reason = reason
        self.params = dict(params or {})


class ProcessController(Protocol):
    """Lists and ends running programs, for the Restart Ollama fix (tests use a fake).

    LOCAL-VERIFY: the real one (``hub.setup.live.WindowsProcessController``) ends real
    processes, so only the owner's PC can confirm it. It only does what it is told: the
    choice of which program names may be ended lives in ``hub.setup.restart``.
    """

    def list_processes(self) -> list[tuple[int, str]]:
        """Every running program as ``(process id, executable name)``."""

    def terminate(self, pid: int) -> None:
        """End the process *pid*; raise OSError when it cannot be ended."""


def _utc_now() -> str:
    """Current time in UTC, ISO 8601, for log records."""
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


@dataclass
class SetupContext:
    """Everything a check or fix needs besides the profile and settings.

    Every writer is optional. A check whose writer is missing yields an
    ``instructions`` item instead of a ``fixable`` one, so the screen never
    offers a button that cannot work.

    Fields:
        localizer: renders preview and instruction lines (area ``setup``).
        platform_name: ``windows`` or ``macos``; defaults to the profile's.
        key_status: C13 ``key_status`` (WS20); None leaves key checks unknown.
        settings_writer: C15 change request ``(key, value)`` (WS07); None
            turns setting fixes into instructions.
        env_writer: user-scope variable writer; None turns those fixes into
            instructions.
        pull_client: model download client; None turns downloads into
            instructions with the ``ollama pull`` command.
        log_path: JSON-lines file every applied fix is appended to; without
            it no fix is applied (each change must be reviewable).
        registry: model registry entries (for download sizes); None reads
            nothing and leaves sizes unknown.
        clock: returns the time stamp for log records (tests pass a fixed one).
        command_runner: runs installer and start commands; None turns those
            fixes into instructions with the same command.
        which: finds a program on PATH (``winget``); None means none is found.
        ollama_up: live "is the Ollama server answering" probe; it returns
            None when it could not ask. None (or a None answer) leaves the
            server check unknown.
        upgrade_available: package id to the newer version the package manager
            offers, or None; set only when the user asked to check for updates.
        process_controller: lists and ends running programs; None means no
            Restart Ollama button is offered (the step stays an instruction).
        job_running: True while a translation job is running (or cannot be ruled
            out); the restart refuses then. None counts as "no job known".
        live_user_env: returns the User-scope variables as the registry holds them now;
            the restart copies the OLLAMA_ ones into the environment the new Ollama inherits.
        server_start: reads Ollama's own server log: ``(marker of the newest start, model folder it
            printed)``, ``(None, None)`` when there is no start line. None leaves the restart without
            the "which folder is it using" proof (the Done line then says only that it restarted).
        verify_wait: ``(sleep, clock)`` the proof waits with; None uses the real ones (tests pass fakes).
    """

    localizer: Localizer
    platform_name: str | None = None
    key_status: Callable[[str], str] | None = None
    settings_writer: Callable[[str, object], None] | None = None
    env_writer: EnvWriter | None = None
    pull_client: PullClient | None = None
    log_path: Path | None = None
    registry: list[dict] | None = None
    clock: Callable[[], str] = _utc_now
    command_runner: CommandRunner | None = None
    which: Callable[[str], str | None] | None = None
    ollama_up: Callable[[], bool | None] | None = None
    # Told checks made and the most there will be while a started server is waited for.
    start_progress: Callable[[int, int], None] | None = None
    upgrade_available: Callable[[str], str | None] | None = None
    process_controller: ProcessController | None = None
    job_running: Callable[[], bool] | None = None
    live_user_env: Callable[[], dict] | None = None
    server_start: Callable[[], tuple[str | None, str | None]] | None = None
    verify_wait: tuple[Callable[[float], None], Callable[[], float]] | None = None

    def t(self, key: str, **params: object) -> str:
        """Shortcut for ``localizer.t``."""
        return self.localizer.t(key, **params)
