"""The agent access setting ``agents.access`` (owner ruling D36, WS25 task 3).

One setting decides what an LLM agent (Claude Code, Claude desktop, VS Code
agents, Codex, Cursor) may do through the MCP server ``translate.py mcp``:

| Level | Read and preview tools | Act tools (run, write) |
|---|---|---|
| ``off`` | none: the server lists no tools | none |
| ``read`` | yes | not listed |
| ``ask`` | yes | make a proposal; it runs only after a click on Approve |
| ``user_directed`` (default) | yes | act; the agent client's approval prompt is the user's direction |
| ``unattended`` | yes | act without a person, inside the project's caps |

Where it lives (contract C15): the shared section ``shared.agents``
(``{"access": "<level>"}``) and, per project, ``settings.agents``
(``{"access": null | "<level>", "unattended": null | caps}``). A project's
own ``access`` wins over the shared one. ``unattended`` needs caps on that
project (``max_strings``, ``max_gpu_hours``, ``window``): no project has
them until the user sets them, so ``unattended`` is off for every project
until the user picks one (D36).

A damaged settings file never widens access: the level is then ``read``.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

OFF = "off"
READ = "read"
ASK = "ask"
USER_DIRECTED = "user_directed"
UNATTENDED = "unattended"
# Narrowest first: the order the setting screens list them in.
LEVELS: tuple[str, ...] = (OFF, READ, ASK, USER_DIRECTED, UNATTENDED)
DEFAULT = USER_DIRECTED
# Used when the settings cannot be read: reads stay possible, nothing acts.
ON_DAMAGE = READ
SECTION = "agents"
# Levels at which act tools carry out the change themselves (ask makes a proposal instead).
ACTING = frozenset({USER_DIRECTED, UNATTENDED})
# Levels that list the read and preview tools.
READING = frozenset({READ, ASK, USER_DIRECTED, UNATTENDED})
# The cap fields of an unattended project and the job windows a cap may name.
CAP_FIELDS = ("max_strings", "max_gpu_hours", "window")
CAP_WINDOWS = ("idle", "overnight")
SHARED_DEFAULT: dict = {"access": DEFAULT}
PROJECT_DEFAULT: dict = {"access": None, "unattended": None}


def _level_problems(value: object, where: str, *, nullable: bool) -> list[str]:
    """Problems of one level value (null allowed only for a project's own override)."""
    if value is None and nullable:
        return []
    if value not in LEVELS:
        allowed = ", ".join(LEVELS) + (", or null to use the shared level" if nullable else "")
        return [f"{where}: must be one of {allowed}"]
    return []


def _caps_problems(value: object, where: str) -> list[str]:
    """Problems of the unattended caps: positive strings and GPU hours, an idle or overnight window."""
    # Null: no caps, so unattended is refused for this project (the default).
    if value is None:
        return []
    if not isinstance(value, Mapping):
        return [f"{where}: must be an object with max_strings, max_gpu_hours and window, or null"]
    problems = [f"{where}.{k}: unknown key" for k in value if k not in CAP_FIELDS]
    strings = value.get("max_strings")
    # Every cap is required: an unattended agent is never unbounded.
    if not (isinstance(strings, int) and not isinstance(strings, bool) and strings >= 1):
        problems.append(f"{where}.max_strings: must be a whole number of 1 or more")
    hours = value.get("max_gpu_hours")
    if not (isinstance(hours, (int, float)) and not isinstance(hours, bool) and 0 < hours <= 24):
        problems.append(f"{where}.max_gpu_hours: must be a number above 0 and at most 24")
    if value.get("window") not in CAP_WINDOWS:
        problems.append(f"{where}.window: must be one of {', '.join(CAP_WINDOWS)}")
    return problems


def check_shared(value: object, where: str) -> list[str]:
    """Validator of ``shared.agents`` (hub.settings.fields)."""
    if not isinstance(value, Mapping):
        return [f"{where}: must be an object with access"]
    problems = [f"{where}.{k}: unknown key" for k in value if k != "access"]
    return problems + _level_problems(value.get("access", DEFAULT), f"{where}.access", nullable=False)


def check_project(value: object, where: str) -> list[str]:
    """Validator of a project's ``settings.agents`` (hub.settings.fields)."""
    if not isinstance(value, Mapping):
        return [f"{where}: must be an object with access and unattended"]
    problems = [f"{where}.{k}: unknown key" for k in value if k not in ("access", "unattended")]
    problems += _level_problems(value.get("access"), f"{where}.access", nullable=True)
    return problems + _caps_problems(value.get("unattended"), f"{where}.unattended")


@dataclass(frozen=True)
class Caps:
    """The limits an unattended agent job of one project runs under."""

    max_strings: int
    max_gpu_hours: float
    window: str


@dataclass(frozen=True)
class Access:
    """The access in force for one project (or the hub, with no project).

    Fields:
        level: one of ``LEVELS``.
        caps: the project's unattended caps, or None (unattended refused).
        damaged: the settings could not be read; the level is ``ON_DAMAGE``.
    """

    level: str
    caps: Caps | None = None
    damaged: bool = False

    @property
    def lists_reads(self) -> bool:
        """True when the read and preview tools are listed."""
        return self.level in READING

    @property
    def lists_acts(self) -> bool:
        """True when the act tools are listed (as proposals under ask)."""
        return self.level in (ASK, *ACTING)

    @property
    def proposes(self) -> bool:
        """True when an act tool makes a proposal instead of acting."""
        return self.level == ASK

    @property
    def effective(self) -> str:
        """The level an agent job is checked against (``daemon.schema.check_owner``).

        A level whose act tools are refused right now (``unattended``
        without caps) counts as ``read``, so no agent job passes under it.
        """
        return self.level if self.act_refusal() is None else READ

    def act_refusal(self) -> str | None:
        """Why an act tool may not act now (None when it may act or propose)."""
        if self.level in (OFF, READ):
            return f"agents.access is {self.level}"
        # D36: unattended runs only inside caps the user set for the project.
        if self.level == UNATTENDED and self.caps is None:
            return "agents.access is unattended but this project has no unattended caps"
        return None


def _caps(value: object) -> Caps | None:
    """Caps from a stored, already validated value."""
    if not isinstance(value, Mapping) or _caps_problems(value, "caps"):
        return None
    return Caps(int(value["max_strings"]), float(value["max_gpu_hours"]), str(value["window"]))


def resolve(shared: Mapping | None, project: Mapping | None = None) -> Access:
    """The access from the stored ``shared.agents`` and a project's ``settings.agents``."""
    shared = shared if isinstance(shared, Mapping) else SHARED_DEFAULT
    level = shared.get("access", DEFAULT)
    # A stored value that fails the validator is treated as damage, never as a wider level.
    if check_shared(shared, "shared.agents"):
        return Access(ON_DAMAGE, damaged=True)
    caps = None
    if project is not None:
        if not isinstance(project, Mapping) or check_project(project, "settings.agents"):
            return Access(ON_DAMAGE, damaged=True)
        level = project.get("access") or level
        caps = _caps(project.get("unattended"))
    return Access(level, caps)


def for_project(root: Path | str | None, project: str | None = None) -> Access:
    """The access in force at hub root *root* for *project* (the shared level when None)."""
    from hub import settings  # noqa: PLC0415 - loaded on use; the settings package imports this module
    try:
        shared = settings.stored_section(root, SECTION)
        own = settings.stored_section(root, SECTION, project=project) if project else None
    except settings.SettingsError:
        # A damaged file narrows access instead of failing open.
        return Access(ON_DAMAGE, damaged=True)
    return resolve(shared, own)
