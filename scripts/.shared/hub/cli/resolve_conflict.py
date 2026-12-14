"""``resolve_conflict <project> --file PATH``: resolve the git conflict markers of one language file (owner bug report, contacts).

Command (``scripts/translate.py resolve_conflict ...``)::

    resolve_conflict <project> --file lib/l10n/app_bn.arb --json           # resolve-conflict.v1, writes nothing
    resolve_conflict <project> --file lib/l10n/app_bn.arb --apply --json   # the same document, written

For each conflict block one side of every differing text is kept by rule (``hub.write.conflict_markers``); the texts
a rule could not settle with confidence are listed with both versions. Without ``--apply`` nothing is written.
``--apply`` writes only a language file the project settings list (never the English file), only into a
registered project whose changes the owner approved, with a whole-file backup whose run
``restore <project> --run ID --apply`` undoes. The file is never written when the result would still be invalid
JSON. The git merge itself is not touched: the person finishes or aborts it and stages the file. No model runs.

The Problems screen's Resolve Conflict runs this command. Documents: ``docs/contracts/resolve-conflict.v1.md``.
Exit: 0 done (or nothing to do), 1 refused or not written, 2 unknown project or bad settings.
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub import project_config
from hub.l10n import t
from hub.settings import registry
from hub.write import conflict_markers as engine
from hub.write.backup import BackupError, default_root
from hub.write.commit import ProjectRef

from . import _common

NAME = "resolve_conflict"
HELP = "write.resolve_conflict.help"

SCHEMA = "resolve-conflict.v1"


def configure(parser) -> None:
    """The project, the file, and whether to write."""
    parser.add_argument("project", help=t("write.resolve_conflict.opt.project"))
    parser.add_argument("--file", required=True, metavar="PATH", help=t("write.resolve_conflict.opt.file"))
    # Leaving the flag out writes nothing: the screen shows the choices before making them.
    parser.add_argument("--apply", action="store_true", help=t("write.resolve_conflict.opt.apply"))
    parser.add_argument("--json", action="store_true", help=t("write.resolve_conflict.opt.json"))
    # As in duplicate_keys: tests pass their own root; the default is the per-machine folder.
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("write.resolve_conflict.opt.backup_root"))


def _say(text: str) -> None:
    """One line of text output (without --json)."""
    sys.stdout.write(text + "\n")


def _choice_row(choice: engine.Choice) -> dict:
    """One decided text as a JSON row: both versions are always present, so nothing is hidden."""
    return {"key": choice.key, "chosen": choice.chosen, "reason": choice.reason, "ours": choice.ours,
            "theirs": choice.theirs, "english": choice.english, "line": choice.line}


def _document(result: engine.Result | None, file: str, applied: bool, refused: str | None = None) -> dict:
    """resolve-conflict.v1: what was (or would be) kept, what needs a person, and the backup run Undo restores."""
    plan = result.plan if result else engine.Plan()
    return {"schema": SCHEMA, "file": result.file if result else file, "locale": result.locale if result else None,
            "applied": applied, "written": bool(result and result.written), "blocks": plan.blocks,
            "decided": [_choice_row(c) for c in plan.choices],
            "needs_person": [_choice_row(c) for c in plan.needs_person],
            "only_ours": plan.only_ours, "only_theirs": plan.only_theirs, "same": plan.same,
            "refused": refused, "backup": result.backup if result else None,
            "backup_run": result.backup_run if result else None}


def run(args) -> int:
    """Preview or apply; 0 done, 1 refused or not written, 2 unknown project or bad settings."""
    try:
        target = _common.resolve_project(args.project, _common.hub_root(args))
        # A project registered with its settings in the hub folder has no file of its own.
        config = project_config.load(target.root, target.name, fallback=target.hub_config)
        project = ProjectRef(config.name, Path(target.root), config, args.backup_root)
    except (LookupError, registry.RegistryError, project_config.ConfigError, OSError, ValueError) as exc:
        _common.err(t("write.resolve_conflict.error.config", error=str(exc)))
        return _common.USAGE
    if not args.apply:
        return _finish(args, _preview(args, project), applied=False)
    # The approval gate first: a project the owner did not approve is never written, and the reason is the answer.
    refusal = _common.write_refusal(target, _common.hub_root(args))
    if refusal is not None:
        return _refuse(args, refusal)
    try:
        # Known before any write: no backup root means no write at all (invariant 4).
        backup_root = project.backup_root if project.backup_root is not None else default_root()
        result = engine.apply(project, args.file, Path(backup_root))
    except engine.ConflictFixError as exc:
        return _refuse(args, t("write.resolve_conflict.error.refused", error=str(exc)))
    except (BackupError, PermissionError, OSError) as exc:
        # No backup, a protected folder or a held file: nothing (or the backup only) was made, the file is unchanged.
        return _refuse(args, t("write.resolve_conflict.error.write", error=str(exc)))
    return _finish(args, result, applied=True)


def _preview(args, project: ProjectRef) -> engine.Result | str:
    """The plan of the file without writing; the refusal sentence when the fix does not take this file."""
    try:
        return engine.preview(project, args.file)
    except engine.ConflictFixError as exc:
        return t("write.resolve_conflict.error.refused", error=str(exc))


def _refuse(args, sentence: str) -> int:
    """Say why nothing was written: the JSON document carries it in ``refused``, the console on stderr."""
    if args.json:
        _common.print_json(_document(None, args.file, applied=bool(args.apply), refused=sentence))
    _common.err(sentence)
    return _common.FAILED


def _finish(args, result: engine.Result | str, applied: bool) -> int:
    """Print the document or the lines: how many conflicts, the texts that need a person, and where the backup is."""
    # A preview that was refused comes back as its sentence.
    if isinstance(result, str):
        return _refuse(args, result)
    if args.json:
        _common.print_json(_document(result, args.file, applied))
        return _common.OK
    plan = result.plan
    # No marker: said plainly, so a person does not wonder whether the fix ran.
    if not plan.blocks:
        _say(t("write.resolve_conflict.none", file=result.file))
        return _common.OK
    lead = "write.resolve_conflict.done" if applied else "write.resolve_conflict.would"
    _say(t(lead, file=result.file, blocks=plan.blocks, decided=len(plan.choices), person=len(plan.needs_person)))
    # Every text that needs a person, with both versions: nothing is hidden on the console either.
    for choice in plan.needs_person:
        _say(t("write.resolve_conflict.person_row", key=choice.key, ours=choice.ours, theirs=choice.theirs))
    if result.written and result.backup:
        _say(t("write.resolve_conflict.backup", path=result.backup))
    if result.written and result.backup_run:
        _say(t("write.resolve_conflict.undo", run=result.backup_run, project=args.project))
    for note in result.notes:
        _say(t("write.resolve_conflict.no_undo", error=note))
    if applied:
        _say(t("write.resolve_conflict.next_step"))
    else:
        _say(t("write.resolve_conflict.apply_hint"))
    return _common.OK
