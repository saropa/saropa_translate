"""``repair <project>``: safe mechanical repairs of broken translations (WOW 2).

Command (``scripts/translate.py repair ...``)::

    repair <project> --preview --json [--select FILE] [--locale TAG]   # repair.v1
    repair <project> --apply --select FILE --json                      # repair-apply.v1
    repair <project> --revert-repeats --preview|--apply [--select FILE] --json

No model runs. ``--preview`` reads only. ``--apply`` writes the selected
repairs through ``commit_value`` with a backup, and only into a registered
project whose writes the owner approved (D30); a protected folder is
never written. The repairs are worked out again on apply, so an id from an
older preview whose text changed is refused, never written.

Exit codes and documents: ``docs/contracts/repair.v1.md`` and
``docs/contracts/repair-apply.v1.md``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from hub import causes, project_config
from hub.l10n import t
from hub.repair import engine, retranslate, revert
from hub.settings import registry
from hub.translate import runner
from hub.write import duplicate_keys, json_format
from hub.write.backup import BackupError, default_root
from hub.write.commit import ProjectRef

from . import _common
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

NAME = "repair"
HELP = "repair.help"


def configure(parser) -> None:
    """The project, preview or apply, and which problems."""
    parser.add_argument("project", help=t("repair.opt.project"))
    # Exactly one of the two: nothing is ever written by leaving a flag out.
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true", help=t("repair.opt.preview"))
    mode.add_argument("--apply", action="store_true", help=t("repair.opt.apply"))
    parser.add_argument("--select", metavar="FILE", help=t("repair.opt.select"))
    # Not a repair of the text but a bulk removal, so the app shows English (no model). One kind at a time: wrong-script
    # translations, or repeated and runaway texts no rule can collapse (the next run translates those again).
    revert = parser.add_mutually_exclusive_group()
    revert.add_argument("--revert-script", dest="revert_script", action="store_true", help=t("repair.opt.revert_script"))
    revert.add_argument("--revert-repeats", dest="revert_repeats", action="store_true", help=t("repair.opt.revert_repeats"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("repair.opt.locale"))
    parser.add_argument("--json", action="store_true", help=t("repair.opt.json"))
    # Not in the contract: tests and the storage profile pass their own root,
    # as ``set`` does; the default is the per-machine data folder.
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("repair.opt.backup_root"))


def read_select(path: str) -> list[str]:
    """The ids in a select file: a UTF-8 JSON list of strings. ValueError or OSError when it is not."""
    data = safe_read.read_json(Path(path), "repair.read_select", encoding="utf-8")
    # Anything but a list of strings could select the wrong rows; refuse it whole.
    if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
        raise ValueError(t("repair.error.select_shape"))
    return data


def _load(args):
    """(target, project) for the project argument; raises on an unknown project or bad config."""
    target = _common.resolve_project(args.project, _common.hub_root(args))
    # A project registered with its settings in the hub folder has no file of its own.
    config = project_config.load(target.root, target.name, fallback=target.hub_config)
    return target, ProjectRef(config.name, Path(target.root), config, args.backup_root)


def _say(text: str) -> None:
    """One line of text output (without --json)."""
    sys.stdout.write(text + "\n")


def run(args) -> int:
    """Preview or apply; returns the exit code of the contract."""
    # --apply writes only what was chosen: without a selection there is nothing to write.
    if args.apply and not args.select:
        _common.err(t("repair.error.select_needed"))
        return _common.USAGE
    select = None
    if args.select:
        try:
            select = read_select(args.select)
        except (OSError, ValueError) as exc:
            _common.err(t("repair.error.select", file=args.select, error=str(exc)))
            return _common.USAGE
    try:
        target, project = _load(args)
    except (LookupError, registry.RegistryError, project_config.ConfigError, OSError, ValueError) as exc:
        _common.err(t("repair.error.config", error=str(exc)))
        return _common.USAGE
    # Revert has its own preview and apply: same selection file and documents, other rows and action.
    if args.revert_script or args.revert_repeats:
        return _revert_apply(args, target, project, select or []) if args.apply else _revert_preview(args, project)
    if args.apply:
        return _apply(args, target, project, select or [])
    return _preview(args, target, project, select)


def _revert_preview(args, project: ProjectRef) -> int:
    """repair-revert.v1: the wrong-script translations a revert would take back to English; writes nothing."""
    try:
        rows = engine.scan(project, args.locale or None, _common.hub_root(args))
    except engine.ScanError as exc:
        _common.err(t("repair.error.read", error=str(exc)))
        return _common.FAILED
    doc = revert.preview(rows, revert.revertable_repeats if args.revert_repeats else revert.revertable)
    if args.json:
        _common.print_json(doc)
        return _common.OK
    for row in doc["reverts"]:
        _say(t("repair.revert.row", locale=row["locale"], text_id=row["key"], before=row["before"]))
    _say(t("repair.revert.preview_summary", count=len(doc["reverts"])))
    return _common.OK


def _revert_apply(args, target, project: ProjectRef, select: list[str]) -> int:
    """repair-apply.v1: remove the selected wrong-script translations (backup kept; refused whole when not allowed)."""
    refusal = engine.write_refusal(target, _common.hub_root(args))
    if refusal is not None:
        return _print_apply(args, engine.refuse_all(select, refusal))
    try:
        # Known before any write: no backup root means no write at all (invariant 4).
        backup_root = project.backup_root if project.backup_root is not None else default_root()
        rows = engine.scan(project, args.locale or None, _common.hub_root(args))
        # Repeated texts are picked and recorded as their own kind; wrong-script ones keep their own pick and reason.
        doc = (revert.apply(project, rows, select, Path(backup_root), pick=revert.revertable_repeats,
                            reason=revert.REPEAT_REASON) if args.revert_repeats
               else revert.apply(project, rows, select, Path(backup_root)))
    except BackupError as exc:
        _common.err(t("repair.error.backup", error=str(exc)))
        return _common.USAGE
    except engine.ScanError as exc:
        # Nothing was written: the files were read before the first write.
        _common.err(t("repair.error.read", error=str(exc)))
        return _common.USAGE
    return _print_apply(args, doc)


def _preview(args, target, project: ProjectRef, select: list[str] | None) -> int:
    """repair.v1: what could be repaired; writes nothing."""
    unreadable: list = []
    try:
        # This run's hub folder: a read-only project's accepted findings are kept there. A language file that cannot
        # be read is skipped (owner bug report, contacts) and named below, never read as "nothing to repair".
        rows = engine.scan(project, args.locale or None, _common.hub_root(args), unreadable=unreadable)
    except engine.ScanError as exc:
        # The English file or a resource cannot be read: no language can be compared, so nothing is offered.
        _common.err(t("repair.error.read", error=str(exc)))
        return _common.FAILED
    # Owner decision: a duplicate is fixed by Repair, never skipped. The preview writes nothing: with changes allowed
    # the file keeps its duplicate_keys cause (Repair fixes it first); without, it becomes duplicate_keys_not_allowed.
    duplicate_keys.settle(project, unreadable,
                          duplicate_keys.Policy(engine.write_refusal(target, _common.hub_root(args)) is None, False))
    result = engine.plan(rows, select)
    skipped = causes.skipped_rows(unreadable)
    # The screen's card names each skipped language once, with its fix (causes.ts languages_skipped).
    causes.report_skipped(skipped)
    # The check of the language files always runs in the Problems process; a preview only reads (fmt False), so it
    # names the files that fail and writes nothing. Formatting happens on apply.
    files = json_format.check_and_format(project, args.locale or None, fmt=False)
    causes.report_files_checked(files.row(), "repair")
    if args.json:
        doc = result.as_dict()
        # retranslate (additive, hardening 2c): the texts the card's Retranslate sends, planned by the run itself, so
        # "N need retranslation" is what `run --level failed` takes after the safe repairs. Only for a whole preview:
        # a selection (--select) asks about chosen problems, not about a run.
        if select is None:
            try:
                doc["retranslate"] = retranslate.after_safe_repairs(
                    retranslate.run_rows(project, _common.hub_root(args), args.locale or None), doc["repairs"])
            except Exception as exc:  # noqa: BLE001 - any planning failure only leaves the count unknown
                # The card then says the number is not counted yet; the preview itself is still whole.
                doc["retranslate_error"] = str(exc)
        # unreadable (additive to repair.v1): the languages left out, one row each (causes.skipped_rows).
        # Only when a language was left out, so a readable project's document is exactly as before.
        # files (additive): the language files that fail the check, only when one does.
        _common.print_json({**doc, **({"unreadable": skipped} if skipped else {}),
                            **({"files": files.row()} if files.invalid else {})})
        return _common.OK
    _say_skipped(skipped, preview=True)
    for line in json_format.console_lines(files, project.name) if files.invalid else []:
        _say(line)
    for repair in result.repairs:
        # "text_id", not "key": t() takes the catalog key as its own first argument.
        _say(t("repair.preview.row", locale=repair.row.ref.locale, text_id=repair.row.entry.key,
               before=repair.row.entry.value or "", after=repair.fix.after))
    _say(t("repair.preview.summary", repairs=len(result.repairs), skipped=len(result.skipped)))
    return _common.OK


def _apply(args, target, project: ProjectRef, select: list[str]) -> int:
    """repair-apply.v1: write the selected repairs, or refuse them all when the project may not be written."""
    refusal = engine.write_refusal(target, _common.hub_root(args))
    if refusal is not None:
        return _print_apply(args, engine.refuse_all(select, refusal))
    try:
        # Known before any write: no backup root means no write at all (invariant 4).
        backup_root = project.backup_root if project.backup_root is not None else default_root()
        # The same acceptances as the preview, so apply works out the same repairs. An unreadable language is skipped,
        # as in the preview: its selected repairs are refused as no longer offered, the other languages are written.
        unreadable: list = []
        rows = engine.scan(project, args.locale or None, _common.hub_root(args), unreadable=unreadable)
        # Owner decision: a language file with duplicate texts is fixed first (backup kept for Undo), then read
        # again, so its language is no longer skipped. Changes are allowed here (the refusal above returned).
        fixed = duplicate_keys.settle(project, unreadable, duplicate_keys.Policy(True, True, Path(backup_root)))
        if fixed:
            unreadable = []
            rows = engine.scan(project, args.locale or None, _common.hub_root(args), unreadable=unreadable)
        doc = engine.apply(project, rows, select, Path(backup_root))
    except BackupError as exc:
        _common.err(t("repair.error.backup", error=str(exc)))
        return _common.USAGE
    except engine.ScanError as exc:
        # Nothing was written: the files were read before the first write.
        _common.err(t("repair.error.read", error=str(exc)))
        return _common.USAGE
    skipped = causes.skipped_rows(unreadable)
    causes.report_skipped(skipped)
    fixed_rows = duplicate_keys.fixed_rows(fixed)
    # One notice per fixed file, so the card shows its result line and Undo.
    causes.report_fixed(fixed_rows)
    # The check always runs and the formatting follows the project's "format translation files" choice (default on),
    # after the repairs, so the files read the way the tool writes them. A failure here never undoes the repairs.
    own = runner.project_settings(_common.hub_root(args), project.name)
    files = json_format.check_and_format(project, args.locale or None, fmt=json_format.enabled(own),
                                         backup_root=Path(backup_root))
    causes.report_files_checked(files.row(), "repair")
    # unreadable (additive to repair-apply.v1): the languages this apply could not read and left alone.
    # duplicates_fixed (additive): the files fixed before repairing, with their backup run. Each only when non-empty,
    # as in the preview.
    doc = {**doc, **({"unreadable": skipped} if skipped else {}), **({"duplicates_fixed": fixed_rows} if fixed_rows else {}),
           **({"files": files.row()} if not files.quiet else {})}
    if not args.json:
        for line in json_format.console_lines(files, project.name):
            _say(line)
        _say_fixed(fixed_rows, project.name)
        _say_skipped(skipped)
    return _print_apply(args, doc)


def _say_fixed(rows: list[dict], project: str) -> None:
    """One console line per file Repair fixed first, with its removed texts and the Undo command."""
    for row in rows:
        _say(t("write.duplicate_keys.done", file=row["file"], collapsed=len(row["collapsed"]), removed=len(row["removed"])))
        if row["removed"]:
            _say(t("write.duplicate_keys.removed_list", keys=", ".join(row["removed"])))
        if row["backup_run"]:
            _say(t("write.duplicate_keys.undo", run=row["backup_run"], project=project))


def _say_skipped(skipped: list[dict], preview: bool = False) -> None:
    """One console line per language left out because its file cannot be read, with the error."""
    for row in skipped:
        # Owner decision: a duplicate is not skipped. Still listed in a preview, Repair fixes it first.
        # After an apply a duplicate still listed is one whose fix failed, so it is skipped like any unreadable file.
        if preview and row["code"] == "duplicate_keys":
            _say(t("repair.duplicates_row", locale=row["locale"], file=row["file"]))
            continue
        _say(t("repair.skipped_row", locale=row["locale"], file=row["file"], detail=row["detail"]))


def _print_apply(args, doc: dict) -> int:
    """Print the apply document (JSON or lines); exit 1 when anything was refused."""
    if args.json:
        _common.print_json(doc)
    else:
        for row in doc["refused"]:
            _say(t("repair.apply.refused_row", id=row["id"], reason=row["reason"]))
        _say(t("repair.apply.summary", written=len(doc["written"]), refused=len(doc["refused"])))
        # The backup is where the files can be put back from; only when something was written.
        if doc["backup"]:
            _say(t("repair.apply.backup", path=doc["backup"]))
    return _common.FAILED if doc["refused"] else _common.OK
