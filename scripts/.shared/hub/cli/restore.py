"""``restore`` subcommand: undo a run's file changes from its backup (WS09 item 13, plan 8.5).

Commands (``scripts/translate.py restore ...``)::

    restore <project>                          list the runs that have a backup
    restore <project> --run ID                 preview (nothing written)
    restore <project> --run ID --apply [--include-protected] [--reason TEXT]

``--json`` prints one ``restore.v1`` document instead of the text lines
(docs/contracts/restore.v1.md); the VS Code Review screen reads it.

``--key``, ``--locale`` and ``--resource`` narrow the preview and the apply.
A locale file the run created is removed again after the apply when it
holds no value any more (plan 9.8: Undo of Create Regional English), and
only without those filters, since a narrowed restore leaves other values.
Values go back through ``commit_value`` (``hub.write.restore``); a value
changed since the run is left alone, and a protected value needs
``--include-protected``. ``--apply`` writes only into a registered project
with an approved migration (D30), like ``redo restore``.
"""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from hub.l10n import t
from hub.memory._jsonl import StoreReadError
from hub.project_config import ConfigError
from hub.repair import engine as repair_engine
from hub.settings import registry
from hub.write import file_undo, restore
from hub.write.backup import BackupError, default_root
from hub.write.commit import ProjectRef

from . import _common

NAME = "restore"
HELP = "write.restore.help"


def configure(parser) -> None:
    """Arguments of ``restore``."""
    parser.add_argument("project", help=t("write.set.opt.project"))
    parser.add_argument("--run", dest="run_id", metavar="ID", default=None, help=t("write.restore.opt.run"))
    parser.add_argument("--apply", action="store_true", help=t("write.restore.opt.apply"))
    parser.add_argument("--key", dest="keys", action="append", default=[], help=t("write.restore.opt.key"))
    parser.add_argument("--locale", dest="locales", action="append", default=[], help=t("write.restore.opt.locale"))
    parser.add_argument("--resource", metavar="PATH", default=None, help=t("write.restore.opt.resource"))
    parser.add_argument("--include-protected", dest="include_protected", action="store_true",
                        help=t("write.restore.opt.include_protected"))
    parser.add_argument("--singular", action="store_true", help=t("write.restore.opt.singular"))
    parser.add_argument("--reason", default=None, help=t("write.set.opt.reason"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("write.set.opt.backup_root"))
    parser.add_argument("--json", action="store_true", help=t("write.restore.opt.json"))


def new_run_id() -> str:
    """A restore run id: time plus a short random part (a safe folder name for its backups)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"restore-{stamp}-{uuid.uuid4().hex[:8]}"


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _shown(value: str | None) -> str:
    """A value for a report line; a missing value is named, not shown as "None"."""
    return t("write.restore.no_value") if value is None else repr(value)


def _document(project: str, **fields: object) -> None:
    """One ``restore.v1`` document on stdout."""
    _common.print_json({"schema": "restore.v1", "project": project, **fields})


def _item(item: restore.Item) -> dict:
    """One string of a preview as JSON (the project-relative path only)."""
    return {"resource": item.resource, "key": item.key, "locale": item.locale, "status": item.status,
            "current": item.current, "before": item.before}


def _list(project: ProjectRef, backup_root: Path, as_json: bool) -> int:
    """Without ``--run``: the runs that have a backup, newest first."""
    runs = restore.list_runs(backup_root, project.name)
    if as_json:
        # UTC with an offset, so the screen shows the reader's own local time.
        _document(project.name, runs=[{"run": run.run_id, "files": list(run.files),
                                       "saved_at": datetime.fromtimestamp(run.saved_at, timezone.utc).isoformat()}
                                      for run in runs])
        return _common.OK
    if not runs:
        _say(t("write.restore.no_runs", project=project.name))
        return _common.OK
    for run in runs:
        when = datetime.fromtimestamp(run.saved_at).strftime("%Y-%m-%d %I:%M %p")
        _say(t("write.restore.run_row", run=run.run_id, when=when, files=", ".join(run.files)))
    return _common.OK


def _preview(items: list[restore.Item], include_protected: bool) -> None:
    """One line per string the run wrote, with what an apply would do."""
    for item in items:
        status = item.status
        # With the flag, a protected value is part of the apply and is shown as such.
        if status == restore.PROTECTED and include_protected:
            status = "protected_included"
        _say(t("write.restore.row", status=t(f"write.restore.status.{status}"), string=item.key,
               locale=item.locale, path=item.resource, current=_shown(item.current), before=_shown(item.before)))


def _file_run(args, target: _common.Target, hub: Path, backup_root: Path) -> int:
    """Undo of a whole-file run (``hub.write.file_undo``): check, or with ``--apply`` put the files back.

    The string filters (--key, --locale, --resource) do not apply: the run replaced whole files, so only the
    whole run can be undone. The same write gate as every other write comes first.
    """
    # A run that changed only the tool's own settings copy writes nothing into the project, so its Undo needs no
    # approval, as the change itself did not (Overview's Remove Language works on an unapproved project too).
    refusal = repair_engine.write_refusal(target, hub)         if file_undo.touches_project(backup_root, target.name, args.run_id) else None
    refused_text = None
    if refusal:
        key = "protected_folder" if refusal == repair_engine.REFUSED_PROTECTED else "not_approved"
        refused_text = t(f"write.restore.{key}", project=target.name)
    # A refused apply writes nothing; the preview still shows what Undo would do, and why it cannot now.
    if refused_text and args.apply:
        _common.err(refused_text)
        return _common.USAGE
    try:
        result = file_undo.undo(backup_root, target.name, Path(target.root), args.run_id, apply=args.apply)
    except BackupError as exc:
        _common.err(t("write.restore.backup_error", error=str(exc)))
        return _common.USAGE
    except OSError as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return _common.USAGE
    files = ", ".join(result.files)
    if result.refused == file_undo.CHANGED:
        summary = t("write.undo.changed", files=", ".join(result.changed), run=args.run_id)
    elif result.refused:
        summary = t(f"write.undo.{result.refused}", run=args.run_id)
    elif args.apply:
        # Singular-correct: "1 files are back" read as a bug, so one file has its own sentence.
        summary = t("write.undo.done_one" if len(result.files) == 1 else "write.undo.done",
                    count=len(result.files), run=args.run_id)
    else:
        summary = t("write.undo.preview", files=files, run=args.run_id)
    if args.json:
        # The same restore.v1 document, with the whole-file fields (docs/contracts/restore.v1.md).
        _document(target.name, run=args.run_id, kind="files", files=list(result.files),
                  restored=len(result.restored) + len(result.removed) if args.apply and not result.refused else 0,
                  refused_reason=result.refused, changed=list(result.changed), summary=summary,
                  **({"refused": refused_text} if not args.apply else {}))
    elif result.refused:
        _common.err(summary)
    else:
        _say(summary)
        # The preview also says when an apply would be refused by the write gate.
        if refused_text:
            _say(refused_text)
    # Anything not undone is a failure the person must see (exit 1), like a skipped value of a string restore.
    return _common.FAILED if result.refused else _common.OK


def _singular(args, project: ProjectRef, items: list[restore.Item], refused_text: str | None) -> int:
    """``--singular``: put back only the singular wording the run dropped, keeping the run's other changes.

    Fix (bug: contacts plural_singular_text_dropped_by_redo): a whole-run restore also undid the run's good
    translations in the same files. Preview without ``--apply``; with it, one write run (its own id, backed
    up) that the same Undo (``restore --run <that id>``) takes back. Nothing is written when the project is
    not approved for writes.
    """
    recoveries, skipped = restore.recover_singular(items)
    previews = [{"resource": r.item.resource, "key": r.item.key, "locale": r.item.locale,
                 "current": r.item.current, "after": r.value} for r in recoveries]
    needs = [{"resource": i.resource, "key": i.key, "locale": i.locale, "reason": why} for i, why in skipped]
    if not args.apply:
        if args.json:
            _document(project.name, run=args.run_id, kind="singular", items=previews, needs_words=needs,
                      refused=refused_text)
            return _common.OK
        for rec in recoveries:
            _say(t("write.restore.singular.row", string=rec.item.key, locale=rec.item.locale,
                   path=rec.item.resource, current=_shown(rec.item.current), after=_shown(rec.value)))
        for entry in needs:
            _say(t("write.restore.singular.needs_words", string=entry["key"], locale=entry["locale"],
                   path=entry["resource"]))
        _say(refused_text or t("write.restore.singular.preview_done", count=len(recoveries)))
        return _common.OK
    if refused_text:
        _common.err(refused_text)
        return _common.USAGE
    if not recoveries:
        # Nothing to write: say so instead of opening an empty run.
        if args.json:
            _document(project.name, run=args.run_id, kind="singular", restored=0, needs_words=needs,
                      summary=t("write.restore.singular.nothing", run=args.run_id))
        else:
            _say(t("write.restore.singular.nothing", run=args.run_id))
        return _common.OK
    run_id = new_run_id()
    reason = args.reason or f"singular wording put back from the backup of run {args.run_id}"
    try:
        outcome = restore.apply_recoveries(project, recoveries, source_run=args.run_id, run_id=run_id,
                                           reason=reason)
    except BackupError as exc:
        # No backup, no write (invariant 4).
        _common.err(t("write.set.backup_error", error=str(exc)))
        return _common.USAGE
    except (StoreReadError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return _common.USAGE
    done = t("write.restore.singular.done", count=len(outcome.restored), run=run_id)
    code = _common.FAILED if outcome.refused or outcome.verify else _common.OK
    if args.json:
        _document(project.name, run=args.run_id, kind="singular", restore_run=run_id, restored=len(outcome.restored),
                  needs_words=needs, refused=[{"key": i.key, "locale": i.locale, "reason": why}
                                              for i, why in outcome.refused],
                  verify=list(outcome.verify), summary=done)
        return code
    for item, why in outcome.refused:
        _say(t("write.restore.refused", string=item.key, locale=item.locale, reason=why))
    for line in outcome.verify:
        _say(t("write.set.verify_failed", line=line))
    _say(done)
    return code


def run(args) -> int:
    """Run ``restore``; returns the exit code (1 when something could not be restored)."""
    hub = _common.hub_root(args)
    try:
        # A registered name resolves first (as ``manifest`` names it), so a whole-file write is found by the
        # same name, with or without a .saropa/translate/ folder.
        target = _common.resolve_project(args.project, hub)
        backup_root = args.backup_root if args.backup_root is not None else default_root()
        # A whole-file run (the Flutter text list) has no catalog values: it is undone file by file, and
        # needs no project settings (ProjectRef.load) at all.
        if args.run_id is not None and file_undo.is_file_run(backup_root, target.name, args.run_id):
            return _file_run(args, target, hub, backup_root)
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        if args.run_id is None:
            # Applying without naming the run would guess which change to undo.
            if args.apply:
                _common.err(t("write.restore.apply_needs_run"))
                return _common.USAGE
            return _list(project, backup_root, args.json)
        backup = restore.load_run(backup_root, project.name, args.run_id)
        items = restore.plan(project, backup, keys=args.keys, locales=args.locales, resource=args.resource)
        # A narrowed restore leaves other values in a created file, so only a whole-run restore removes files.
        narrowed = bool(args.keys or args.locales or args.resource)
        created = [] if narrowed else restore.created_files(project, backup)
        refusal = repair_engine.write_refusal(target, hub)
    except BackupError as exc:
        _common.err(t("write.restore.backup_error", error=str(exc)))
        return _common.USAGE
    except (LookupError, registry.RegistryError, ConfigError, StoreReadError, OSError, ValueError,
            RuntimeError) as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return _common.USAGE
    refused_text = None
    if refusal:
        key = "protected_folder" if refusal == repair_engine.REFUSED_PROTECTED else "not_approved"
        refused_text = t(f"write.restore.{key}", project=target.name)
    # The singular recovery works on the same items but writes its own, smaller change.
    if args.singular:
        return _singular(args, project, items, refused_text)
    # The JSON preview is one document, empty or not; the text lines below are not mixed into it.
    if args.json and not args.apply:
        _document(project.name, run=args.run_id, items=[_item(i) for i in items], refused=refused_text,
                  created=created)
        return _common.OK
    if not items and not created:
        if args.json:
            _document(project.name, run=args.run_id, restored=0, skipped=0,
                      summary=t("write.restore.nothing", run=args.run_id))
        else:
            _say(t("write.restore.nothing", run=args.run_id))
        return _common.OK
    if not args.json:
        _preview(items, args.include_protected)
        for path in created:
            _say(t("write.restore.created_row", path=path))
    if not args.apply:
        # The preview says up front when an apply would be refused.
        if refused_text:
            _say(refused_text)
        _say(t("write.restore.preview_done"))
        return _common.OK
    if refused_text:
        _common.err(refused_text)
        return _common.USAGE
    run_id = new_run_id()
    reason = args.reason or f"restored from the backup of run {args.run_id}"
    try:
        outcome = restore.apply(project, items, source_run=args.run_id, run_id=run_id, reason=reason,
                                include_protected=args.include_protected)
    except BackupError as exc:
        # No backup, no write (invariant 4).
        _common.err(t("write.set.backup_error", error=str(exc)))
        return _common.USAGE
    except (StoreReadError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return _common.USAGE
    # The values are back: a file the run created that now holds none is removed, so the project has the
    # files it had before the run (plan 9.8). One that holds later values is kept and named.
    removed: list[str] = []
    kept: list[str] = []
    if created:
        try:
            removed, kept = restore.remove_created(project, backup, apply=True)
        except OSError as exc:
            _common.err(t("write.config.error", error=str(exc)))
            return _common.USAGE
    # An undone run of the helper's rule-made English is remembered, or the next idle check writes it again.
    from daemon import rule_english  # noqa: PLC0415 - loaded only for such a run

    if args.run_id.endswith(rule_english.RUN_SUFFIX):
        try:
            rule_english.after_undo(project, hub, args.run_id,
                                    [i for i in items if i.status not in (restore.CHANGED, restore.GONE,
                                                                          restore.BAD_BACKUP)], created)
        except (OSError, ValueError, RuntimeError) as exc:
            # The values are back already: the Undo succeeded, only the hold-back did not.
            _common.err(t("write.restore.rule_hold_failed", error=str(exc)))
    # Anything left that differs from before the run is a failure the owner must see.
    skipped = [i for i in items if i.status in (restore.CHANGED, restore.GONE, restore.BAD_BACKUP)
               or (i.status == restore.PROTECTED and not args.include_protected)]
    # A kept created file is not a failure: it holds values written after the run, which Undo never takes.
    code = _common.FAILED if skipped or outcome.refused or outcome.verify else _common.OK
    done = t("write.restore.done", count=len(outcome.restored), run=run_id)
    if args.json:
        # Fix (plan 9.8, the screens' shared Undo): when every text was changed after the run, nothing could
        # be put back, yet the document said only "Restored 0 values", so a screen's Undo stayed offered and
        # refused the same way on every click. It now names the cause as a whole-file run does
        # (refused_reason "changed", with the sentence that says what to do), so Undo is withdrawn.
        later = [i for i in skipped if i.status in (restore.CHANGED, restore.GONE)]
        all_later = (not outcome.restored and not removed and not outcome.refused and bool(later)
                     and len(later) == len(skipped))
        summary = (t("write.undo.changed", files=", ".join(sorted({i.resource for i in later})), run=args.run_id)
                   if all_later else done)
        # A created file that stays is named in the sentence, so the screen says why the file is still there.
        if kept and not all_later:
            summary = f"{summary} {t('write.restore.kept_file', path=', '.join(kept))}"
        _document(project.name, run=args.run_id, restore_run=run_id, restored=len(outcome.restored),
                  skipped=len(skipped), refused=[{"key": i.key, "locale": i.locale, "reason": why}
                                                 for i, why in outcome.refused],
                  verify=list(outcome.verify), summary=summary, removed_files=removed, kept_files=kept,
                  **({"refused_reason": "changed"} if all_later else {}))
        return code
    for item, why in outcome.refused:
        _say(t("write.restore.refused", string=item.key, locale=item.locale, reason=why))
    for line in outcome.verify:
        _say(t("write.set.verify_failed", line=line))
    _say(done)
    for path in removed:
        _say(t("write.restore.removed_file", path=path))
    for path in kept:
        _say(t("write.restore.kept_file", path=path))
    if skipped:
        _say(t("write.restore.skipped", count=len(skipped)))
    return code
