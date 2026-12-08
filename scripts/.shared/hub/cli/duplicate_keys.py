"""``duplicate_keys <project> --file PATH``: remove the duplicate texts of one language file (owner bug report, contacts).

Command (``scripts/translate.py duplicate_keys ...``)::

    duplicate_keys <project> --file lib/l10n/app_ar.arb --json           # duplicate-keys.v1, writes nothing
    duplicate_keys <project> --file lib/l10n/app_ar.arb --apply --json   # the same document, written

A key listed more than once with the same value keeps one copy; a key listed
with different values is removed everywhere, with its ``@key`` metadata, so
the next run translates it again (``hub.write.duplicate_keys``). Without
``--apply`` nothing is written. ``--apply`` writes only a language file the
project settings list (never the English file), only into a registered project
whose changes the owner approved, with a whole-file backup whose run
``restore <project> --run ID --apply`` undoes. No model runs.

The Translate screen's Remove Duplicate Texts runs ``--apply --json`` on the
row of the language the run skipped. Documents: ``docs/contracts/duplicate-keys.v1.md``.
Exit: 0 done (or nothing to do), 1 refused or not written, 2 unknown project or bad settings.
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub import project_config
from hub.l10n import t
from hub.settings import registry
from hub.write import duplicate_keys as engine
from hub.write.backup import BackupError, default_root
from hub.write.commit import ProjectRef

from . import _common

NAME = "duplicate_keys"
HELP = "write.duplicate_keys.help"

SCHEMA = "duplicate-keys.v1"


def configure(parser) -> None:
    """The project, the file, and whether to write."""
    parser.add_argument("project", help=t("write.duplicate_keys.opt.project"))
    parser.add_argument("--file", required=True, metavar="PATH", help=t("write.duplicate_keys.opt.file"))
    # Leaving the flag out writes nothing: a console reader sees the change before making it.
    parser.add_argument("--apply", action="store_true", help=t("write.duplicate_keys.opt.apply"))
    parser.add_argument("--json", action="store_true", help=t("write.duplicate_keys.opt.json"))
    # As in plural_forms: tests pass their own root; the default is the per-machine folder.
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("write.duplicate_keys.opt.backup_root"))


def _say(text: str) -> None:
    """One line of text output (without --json)."""
    sys.stdout.write(text + "\n")


def _document(result: engine.Result | None, file: str, applied: bool, refused: str | None = None) -> dict:
    """duplicate-keys.v1: what was (or would be) kept once and removed, and the backup run Undo restores."""
    plan = result.plan if result else engine.Plan()
    return {"schema": SCHEMA, "file": result.file if result else file, "locale": result.locale if result else None,
            "applied": applied, "written": bool(result and result.written),
            "collapsed": list(plan.collapsed), "removed": list(plan.removed), "meta_removed": list(plan.meta_removed),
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
        _common.err(t("write.duplicate_keys.error.config", error=str(exc)))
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
    except engine.DuplicateFixError as exc:
        return _refuse(args, t("write.duplicate_keys.error.refused", error=str(exc)))
    except (BackupError, PermissionError, OSError) as exc:
        # No backup, a protected folder or a held file: nothing (or the backup only) was made, the file is unchanged.
        return _refuse(args, t("write.duplicate_keys.error.write", error=str(exc)))
    return _finish(args, result, applied=True)


def _preview(args, project: ProjectRef) -> engine.Result | str:
    """The plan of the file without writing; the refusal sentence when the fix does not take this file."""
    try:
        return engine.preview(project, args.file)
    except engine.DuplicateFixError as exc:
        return t("write.duplicate_keys.error.refused", error=str(exc))


def _refuse(args, sentence: str) -> int:
    """Say why nothing was written: the JSON document carries it in ``refused``, the console on stderr."""
    if args.json:
        _common.print_json(_document(None, args.file, applied=bool(args.apply), refused=sentence))
    _common.err(sentence)
    return _common.FAILED


def _finish(args, result: engine.Result | str, applied: bool) -> int:
    """Print the document or the lines: what is kept once, what is removed, and where the backup is."""
    # A preview that was refused comes back as its sentence.
    if isinstance(result, str):
        return _refuse(args, result)
    if args.json:
        _common.print_json(_document(result, args.file, applied))
        return _common.OK
    plan = result.plan
    # Nothing listed twice: said plainly, so a person does not wonder whether the fix ran.
    if not plan.collapsed and not plan.removed:
        _say(t("write.duplicate_keys.none", file=result.file))
        return _common.OK
    lead = "write.duplicate_keys.done" if applied else "write.duplicate_keys.would"
    _say(t(lead, file=result.file, collapsed=len(plan.collapsed), removed=len(plan.removed)))
    # Each text by its ID, so the console shows exactly what changes.
    if plan.collapsed:
        _say(t("write.duplicate_keys.collapsed_list", keys=", ".join(plan.collapsed)))
    if plan.removed:
        _say(t("write.duplicate_keys.removed_list", keys=", ".join(plan.removed)))
    if plan.meta_removed:
        _say(t("write.duplicate_keys.meta_list", keys=", ".join(plan.meta_removed)))
    # Where the file can be put back from, and how; only when something was written.
    if result.written and result.backup:
        _say(t("write.duplicate_keys.backup", path=result.backup))
    if result.written and result.backup_run:
        _say(t("write.duplicate_keys.undo", run=result.backup_run, project=args.project))
    for note in result.notes:
        _say(t("write.duplicate_keys.no_undo", error=note))
    # A preview ends with how to make the change.
    if not applied:
        _say(t("write.duplicate_keys.apply_hint"))
    return _common.OK
