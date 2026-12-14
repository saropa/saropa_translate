"""The project's settings as the importers see them, and the one write that keeps Save to Project and Undo working.

The settings kinds (allowed texts, English variants, glossary, brands, key classes) never write a settings file
by hand. They read the settings in force through the loader of ``projconf`` (the tool's copy, else the project's
file, else what detection finds), change a working copy, and this module writes the result the way a
``projconf change`` does: validated by the project config schema, into the tool's own copy under the data folder
(never into the project folder), after a backup of that copy that ``restore --run ID --apply`` puts back. The copy is
what Save to Project later carries into the project (its keys are in ``projconf.MANAGED``).

All settings kinds of one run share one write and one run id, so one Undo takes back the whole import.
"""
from __future__ import annotations

import copy
from pathlib import Path

from hub import project_config
from hub.cli import projconf
from hub.project_config._io import write_json_atomic
from hub.settings import paths
from hub.write import file_undo
from hub.write.backup import BackupError, default_root

from ._base import Context, blocked

# Backup run prefix: the backup list names the kind of write by it.
RUN_PREFIX = "legacy-import"


def load(ctx: Context) -> None:
    """Fill ``ctx.settings`` with a working copy of the settings in force, or ``ctx.settings_error`` with the cause.

    No language is seeded and nothing is detected into a file here: an import brings in the old project's data
    and must not also decide the new project's language list.
    """
    state = projconf._load(ctx.hub, ctx.root.resolve())  # noqa: SLF001 - the one loader of a project's settings
    ctx.extras["settings_state"] = state
    if state.unreadable:
        # A damaged settings file or copy: nothing can be merged into it safely.
        ctx.settings_error = "settings_unreadable"
        ctx.extras["settings_problem"] = "; ".join(str(p) for p in state.problem.get("problems", []))
        return
    found = projconf._detected(ctx.root.resolve())  # noqa: SLF001
    before = projconf._working(state, found)  # noqa: SLF001
    ctx.extras["settings_before"] = before
    ctx.settings = copy.deepcopy(before)


def blocked_for(ctx: Context) -> dict | None:
    """The ``blocked`` marker a settings kind returns when the settings cannot be read, else None."""
    if ctx.settings is not None:
        return None
    return blocked(ctx.settings_error or "settings_unreadable", ctx.extras.get("settings_problem", ""))


def commit(ctx: Context, backup_root: Path | None) -> dict:
    """Write the working settings of ``ctx`` as the tool's copy; returns ``{changed, run_id?, needs_save?}``.

    Raises ``project_config.ConfigError`` when the result would not pass the schema (nothing is written) and
    ``BackupError`` when the backup cannot be made (no backup, no write; the copy is left as it was).
    """
    state = ctx.extras["settings_state"]
    before = ctx.extras["settings_before"]
    data = ctx.settings
    # Nothing was added (a second run, or only entries already present): no write, no backup, no run to undo.
    if data == before:
        return {"changed": False}
    # Checked before it is kept, so the copy is never one the audit refuses.
    project_config.parse(data, state.name, label=projconf.NAME)
    name = projconf._register(state)  # noqa: SLF001 - registers the folder in the data folder the first time
    held = paths.hub_config_file(ctx.hub, name)
    root = backup_root if backup_root is not None else default_root()
    # The copy (or its absence) is backed up first; the run names what Undo puts back.
    run = file_undo.start(root, name, state.folder, [], RUN_PREFIX, {projconf.HUB_COPY_LABEL: held})
    # Back to what the project holds: there is nothing unsaved, so no copy (as a change does).
    if data == state.saved:
        held.unlink(missing_ok=True)
        state.held = None
    else:
        write_json_atomic(held, data)
        state.held = data
    result: dict = {"changed": True, "needs_save": projconf._needs_save(state, "legacy-import", "")}  # noqa: SLF001
    try:
        file_undo.finish(run)
        result["run_id"] = run.run_id
    except BackupError:
        # Written, but without the record Undo cannot tell a later change from this one: no run id is offered.
        result["run_id"] = None
    return result
