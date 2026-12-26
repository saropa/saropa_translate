"""Rule-made English for the background helper: what the rules still have to write, and writing it (no model).

Why: the helper's jobs were given regional English (en-GB and the like), which
the job's model plan leaves out, so every such text was set aside and the
project was queued again. Those texts are now left out of the model work and
made here by the same rule path the ``variants`` command uses.

A value the write path refuses is remembered in the hub folder, so it does not
queue another job at every idle check.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from pathlib import Path

from hub.variants import generate
from hub.write.commit import ProjectRef, end_run

_log = logging.getLogger(__name__)

# The backup run of a job's rule-made English is the job id with this ending.
RUN_SUFFIX = "-v"


def _refused_file(hub_root: Path, name: str) -> Path:
    """Where the refused rule values of project *name* are kept (the hub folder, never the project)."""
    return Path(hub_root) / "daemon" / "rule_refused" / f"{name}.json"


def _refused(hub_root: Path | None, name: str) -> set[tuple]:
    """The remembered refusals; empty when none were saved or the file cannot be read."""
    if hub_root is None:
        return set()
    try:
        return {tuple(x) for x in json.loads(_refused_file(hub_root, name).read_text(encoding="utf-8"))}
    except (OSError, ValueError, TypeError):
        # A lost list only means the refused values are tried once more.
        return set()


def _undone_file(hub_root: Path, name: str) -> Path:
    """Where the rule runs of project *name* that were undone are listed."""
    return Path(hub_root) / "daemon" / "rule_undone" / f"{name}.json"


def _undone(hub_root: Path, name: str) -> set[str]:
    """The run ids already undone; empty when none were saved or the file cannot be read."""
    try:
        return {str(x) for x in json.loads(_undone_file(hub_root, name).read_text(encoding="utf-8"))}
    except (OSError, ValueError, TypeError):
        # A lost list only offers an Undo again; the restore itself then says nothing is left.
        return set()


def undoable_run(hub_root: Path, name: str, backup_root: Path | None = None) -> str | None:
    """The newest backup run of rule-made English (``<job id>-v``) that has not been undone, or None."""
    from hub.write import backup, restore  # noqa: PLC0415 - the write layer, loaded on use

    try:
        runs = restore.list_runs(backup_root or backup.default_root(), name)
    except OSError:
        return None
    done = _undone(hub_root, name)
    # Only the newest: an older run's values were built on by a newer one.
    newest = next((r.run_id for r in runs if r.run_id.endswith(RUN_SUFFIX)), None)
    return newest if newest and newest not in done else None


def after_undo(project: ProjectRef, hub_root: Path, run_id: str, items: Sequence, created: Sequence) -> None:
    """Remember that *run_id* was undone, so the next idle check does not write the same values again.

    The values the rules would now write for the restored texts are held back like refused ones. A changed
    English text gives a new value, which is written; ``variants`` (Regional English) ignores the list.
    """
    taken = {(i.key, i.locale) for i in items}
    plan = generate.plan_variants(project, sorted({locale for _key, locale in taken}))
    held = {(w.ref.path, w.key, w.locale, w.value) for w in plan.writes if (w.key, w.locale) in taken}
    # A language file the run created and the Undo removed is not created again either.
    if created:
        held |= {(path, "", locale, "") for path, locale in plan.missing_files}
    _remember(hub_root, project.name, held)
    file = _undone_file(hub_root, project.name)
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(sorted(_undone(hub_root, project.name) | {run_id})), encoding="utf-8")
    except OSError:
        _log.exception("could not save the undone rule run of %s", project.name)


def pending_locales(project: ProjectRef, hub_root: Path | None, only: Sequence[str] = ()) -> list[str]:
    """Rule-made locales with a value or a file the rules would still write; reads only.

    A missing text whose English needs no respelling is not pending: the rules never write it, so counting it
    would queue a job at every idle check.
    """
    plan = generate.plan_variants(project, only)
    refused = _refused(hub_root, project.name)
    # The value is part of the key: a changed rule or English text is a new value and is tried again.
    found = {w.locale for w in plan.writes if (w.ref.path, w.key, w.locale, w.value) not in refused}
    found |= {locale for path, locale in plan.missing_files if (path, "", locale, "") not in refused}
    return sorted(found)


def make(project: ProjectRef, hub_root: Path, only: Sequence[str], run_id: str) -> int:
    """Write the rule-made values of the *only* locales (backed up under *run_id*); returns the number written."""
    # An empty *only* means "every locale" to plan_variants, which is not what an empty job scope asks here.
    if not only:
        return 0
    plan = generate.plan_variants(project, only)
    refused: set[tuple] = set()
    if plan.missing_refs:
        _created, not_created = generate.create_missing(project, plan, run_id)
        refused |= {(path, "", locale, "") for path, locale, _why in not_created}
        # Planned again: the plan made before the files existed holds no values for them.
        plan = generate.plan_variants(project, only)
    result = generate.apply_plan(project, plan, run_id)
    # The run-end check re-reads every written value and restores a bad one.
    restored = end_run(run_id).restored
    for line in restored:
        _log.warning("run %s: %s", run_id, line)
    values = {(w.ref.path, w.key, w.locale): w.value for w in plan.writes}
    refused |= {(path, key, locale, values[(path, key, locale)]) for path, key, locale, _why in result.refused}
    _remember(hub_root, project.name, refused)
    return result.written


def _remember(hub_root: Path, name: str, refused: set[tuple]) -> None:
    """Add *refused* to the project's saved list; a failed save is logged, never fatal."""
    if not refused:
        return
    file = _refused_file(hub_root, name)
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(sorted(_refused(hub_root, name) | refused)), encoding="utf-8")
    except OSError:
        _log.exception("could not save the refused rule values of %s", name)
