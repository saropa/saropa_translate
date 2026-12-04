"""A project's after-run steps and the owner's enabling of them on this PC (UI plan 9.6).

The steps come from the project's settings (``after_run``); whether each may
run comes from this PC's record, ``<data>/after_run/enabled.json``, which only
the owner's own act changes (``hub.cli.after_run``: a confirm click or a
typed yes, never an agent session).

Why a record per PC and not a switch in the settings file: the settings file
travels with the project (git, a copied folder), so whoever can write it could
otherwise make this PC run any command. The record keeps a digest of what was
enabled (the command, the folder and the irreversible mark); when the file
changes any of them, the step reads as changed and stays off until the owner
enables it again. "Run automatically" lives in the same record for the same
reason: the opt-in is the owner's, on this PC.

The last result of each step is kept beside it (``results.json``) so a screen
shows done or failed, when, and the log, without running anything.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from hub import project_config
from hub.project_config import AfterRunStep, ConfigError
from hub.project_config._io import JsonFileError, read_object, write_json_atomic
from hub.settings import paths, registry

# The tool's data subfolder for everything this package keeps.
DATA_FOLDER = "after_run"
ENABLED_FILE = "enabled.json"
RESULTS_FILE = "results.json"
ENABLED_SCHEMA = "after-run-enabled.v1"
RESULTS_SCHEMA = "after-run-results.v1"


@dataclass(frozen=True)
class Project:
    """One project folder as this package sees it.

    ``error`` is the settings problem that keeps the steps from being read
    (None when they were read, or when the project has no settings at all).
    ``approved`` is the owner's Allow Changes for the project (D30): it decides
    whether the step logs may go into the project's own ``reports`` folder.
    """

    folder: Path
    name: str
    steps: tuple[AfterRunStep, ...]
    error: str | None
    approved: bool
    registered: bool

    def step(self, name: str) -> AfterRunStep | None:
        """The step called *name* (case does not matter, as in the settings check), or None."""
        wanted = name.strip().casefold()
        return next((s for s in self.steps if s.name.casefold() == wanted), None)


def data_folder(hub: Path) -> Path:
    """``<data>/after_run``: the enabled record, the results, the locks and the logs of unapproved projects."""
    return Path(hub) / DATA_FOLDER


def folder_key(folder: Path) -> str:
    """The record's key for a project folder: its full path, folded the way this OS compares paths.

    Keyed by folder, not registry name: the folder is where the command runs,
    and a second registration of the same folder must not lose the owner's choice.
    """
    return os.path.normcase(str(Path(folder).resolve()))


def command_text(step: AfterRunStep) -> str:
    """The step's command as one line a person reads (a list of arguments is quoted the Windows way)."""
    # A project script (18b) is shown as "python <script> <args>": the Python is chosen on this PC and shown
    # beside it on the card, so the settings' part of what runs is what this line says.
    if step.script is not None:
        return subprocess.list2cmdline(["python", step.script, *step.args])
    # A command line is shown exactly as written; a list is joined so the card shows what runs.
    if isinstance(step.command, str):
        return step.command
    return subprocess.list2cmdline(list(step.command))


def digest(folder: Path, step: AfterRunStep) -> str:
    """What the owner enabled, as one digest: command, folder and the irreversible mark (and 18b's fields when set).

    The mark is included because removing it would drop the inline confirm of
    an upload; the folder because the same file copied elsewhere is another
    place to run in. The note and exit-code words are not: they change what
    the card says, never what runs.
    """
    command = step.command if isinstance(step.command, str) or step.command is None else list(step.command)
    fields: dict = {"command": command, "folder": folder_key(folder), "irreversible": step.irreversible}
    # Work item 18b's fields join the digest only when set, so a step enabled before them keeps its digest and
    # stays enabled. Each changes what runs (the script, its arguments, its folder) or when it runs by itself
    # (when), so a change needs enabling again. requires_python is left out: it can only stop a run.
    extra = {"script": step.script, "args": list(step.args), "cwd": step.cwd,
             "when": step.when if step.when != "after" else None}
    fields.update({k: v for k, v in extra.items() if v})
    payload = json.dumps(fields, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _entry(hub: Path, folder: Path) -> registry.RegisteredProject | None:
    """The registry entry of *folder*, matched by path (two projects may share a folder name)."""
    wanted = folder_key(folder)
    return next((p for p in registry.load(hub) if folder_key(p.path) == wanted), None)


def load_project(hub: Path, folder: Path) -> Project:
    """Read *folder*'s steps: the project's own settings file first, else the tool's copy.

    The same order a translation run reads (``project_config.load``), so a
    step added only to the tool's copy of a project with its own file takes
    effect after Save to Project, like every other project setting.
    """
    folder = Path(folder).resolve()
    entry = _entry(hub, folder)
    name = entry.name if entry else folder.name
    held = paths.hub_config_file(hub, entry.name) if entry else None
    approved = bool(entry and entry.migration_approved)
    # No settings anywhere: a project the tool has not set up has no steps, which is not an error.
    if project_config.config_path(folder) is None and not (held and held.is_file()):
        return Project(folder, name, (), None, approved, entry is not None)
    try:
        config = project_config.load(folder, name, fallback=held)
    except ConfigError as exc:
        # The settings cannot be used: no step is offered, and the screen shows why.
        return Project(folder, name, (), "; ".join(exc.problems), approved, entry is not None)
    return Project(folder, name, config.after_run, None, approved, entry is not None)


# ---- the owner's record on this PC ---------------------------------------------------


def _read(path: Path, schema: str) -> dict:
    """``{"schema": ..., "projects": {folder key: {...}}}``; an absent file is the empty record.

    A damaged record raises ``JsonFileError``: guessing would either enable a
    step the owner never enabled or forget one the owner did.
    """
    data = read_object(path, label=f"{DATA_FOLDER}/{path.name}")
    if data is None:
        return {"schema": schema, "projects": {}}
    # Another schema or shape is damage, refused for the same reason.
    if data.get("schema") != schema or not isinstance(data.get("projects"), dict):
        raise JsonFileError(f"{DATA_FOLDER}/{path.name}: not an {schema} record")
    return data


def _now() -> str:
    """The local time with its offset, to the second (the screens show it in 12-hour form)."""
    return _dt.datetime.now().astimezone().replace(microsecond=0).isoformat()


def enabled_record(hub: Path, folder: Path) -> dict:
    """``{step name folded: {"name", "digest", "auto", "enabled_at"}}`` of one folder."""
    data = _read(data_folder(hub) / ENABLED_FILE, ENABLED_SCHEMA)
    found = data["projects"].get(folder_key(folder))
    return found if isinstance(found, dict) else {}


def _write_record(hub: Path, folder: Path, record: dict) -> None:
    """Replace one folder's part of the enabled record (atomic write; other folders kept)."""
    path = data_folder(hub) / ENABLED_FILE
    data = _read(path, ENABLED_SCHEMA)
    # No step left enabled: the folder's entry goes, so the file lists only real choices.
    if record:
        data["projects"][folder_key(folder)] = record
    else:
        data["projects"].pop(folder_key(folder), None)
    write_json_atomic(path, data)


def state(hub: Path, project: Project, step: AfterRunStep) -> dict:
    """``{"enabled", "changed", "auto"}`` of one step on this PC.

    ``changed`` means the owner enabled it, but the settings now say something
    else; it is then not enabled, and "run automatically" is off until enabled again.
    """
    kept = enabled_record(hub, project.folder).get(step.name.casefold())
    # Never enabled on this PC.
    if not isinstance(kept, dict):
        return {"enabled": False, "changed": False, "auto": False}
    same = kept.get("digest") == digest(project.folder, step)
    return {"enabled": same, "changed": not same, "auto": same and kept.get("auto") is True}


def enable(hub: Path, project: Project, step: AfterRunStep) -> None:
    """Record the owner's enabling of *step* as it reads now; "run automatically" starts off.

    Enabling again after a change also starts with automatic runs off: the
    owner turned them on for the old command, not for this one.
    """
    record = enabled_record(hub, project.folder)
    record[step.name.casefold()] = {"name": step.name, "digest": digest(project.folder, step), "auto": False,
                                    "enabled_at": _now()}
    _write_record(hub, project.folder, record)


def disable(hub: Path, project: Project, name: str) -> bool:
    """Forget the enabling of the step called *name*; True when there was one to forget.

    Works by name even when the step is gone from the settings, so a removed
    step's record can still be cleared.
    """
    record = enabled_record(hub, project.folder)
    removed = record.pop(name.strip().casefold(), None) is not None
    # Nothing was enabled: the file is left as it is.
    if removed:
        _write_record(hub, project.folder, record)
    return removed


def set_auto(hub: Path, project: Project, step: AfterRunStep, on: bool) -> bool:
    """Turn "run automatically after a run" on or off; False when the step is not enabled as it reads now."""
    record = enabled_record(hub, project.folder)
    kept = record.get(step.name.casefold())
    # Only an enabled, unchanged step can run by itself: the opt-in covers the command the owner saw.
    if not isinstance(kept, dict) or kept.get("digest") != digest(project.folder, step):
        return False
    kept["auto"] = bool(on)
    _write_record(hub, project.folder, record)
    return True


# ---- last results --------------------------------------------------------------------


def last_results(hub: Path, folder: Path) -> dict:
    """``{step name folded: result}`` of one folder: the last run of each step on this PC."""
    try:
        data = _read(data_folder(hub) / RESULTS_FILE, RESULTS_SCHEMA)
    except JsonFileError:
        # The results only inform the card; a damaged file shows "not run yet" rather than stopping the list.
        return {}
    found = data["projects"].get(folder_key(folder))
    return found if isinstance(found, dict) else {}


def record_result(hub: Path, folder: Path, result: dict) -> None:
    """Keep *result* as the last run of its step (``result["name"]``)."""
    path = data_folder(hub) / RESULTS_FILE
    try:
        data = _read(path, RESULTS_SCHEMA)
    except JsonFileError:
        # A damaged results file is replaced: it holds no choice of the owner's, only past outcomes.
        data = {"schema": RESULTS_SCHEMA, "projects": {}}
    rows = data["projects"].setdefault(folder_key(folder), {})
    rows[str(result["name"]).casefold()] = result
    write_json_atomic(path, data)
