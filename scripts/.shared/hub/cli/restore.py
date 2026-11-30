"""``restore`` subcommand: undo a run's file changes from its backup (WS09 item 13, plan 8.5).

Commands (``scripts/translate.py restore ...``)::

    restore <project>                          list the runs that have a backup
    restore <project> --run ID                 preview (nothing written)
    restore <project> --run ID --apply [--include-protected] [--reason TEXT]

``--json`` prints one ``restore.v1`` document instead of the text lines
(docs/contracts/restore.v1.md); the VS Code Review screen reads it.

``--key``, ``--locale`` and ``--resource`` narrow the preview and the apply.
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
from hub.write import restore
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


def run(args) -> int:
    """Run ``restore``; returns the exit code (1 when something could not be restored)."""
    hub = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, hub)
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        backup_root = args.backup_root if args.backup_root is not None else default_root()
        if args.run_id is None:
            # Applying without naming the run would guess which change to undo.
            if args.apply:
                _common.err(t("write.restore.apply_needs_run"))
                return _common.USAGE
            return _list(project, backup_root, args.json)
        backup = restore.load_run(backup_root, project.name, args.run_id)
        items = restore.plan(project, backup, keys=args.keys, locales=args.locales, resource=args.resource)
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
    # The JSON preview is one document, empty or not; the text lines below are not mixed into it.
    if args.json and not args.apply:
        _document(project.name, run=args.run_id, items=[_item(i) for i in items], refused=refused_text)
        return _common.OK
    if not items:
        if args.json:
            _document(project.name, run=args.run_id, restored=0, skipped=0,
                      summary=t("write.restore.nothing", run=args.run_id))
        else:
            _say(t("write.restore.nothing", run=args.run_id))
        return _common.OK
    if not args.json:
        _preview(items, args.include_protected)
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
    # Anything left that differs from before the run is a failure the owner must see.
    skipped = [i for i in items if i.status in (restore.CHANGED, restore.GONE, restore.BAD_BACKUP)
               or (i.status == restore.PROTECTED and not args.include_protected)]
    code = _common.FAILED if skipped or outcome.refused or outcome.verify else _common.OK
    done = t("write.restore.done", count=len(outcome.restored), run=run_id)
    if args.json:
        _document(project.name, run=args.run_id, restore_run=run_id, restored=len(outcome.restored),
                  skipped=len(skipped), refused=[{"key": i.key, "locale": i.locale, "reason": why}
                                                 for i, why in outcome.refused],
                  verify=list(outcome.verify), summary=done)
        return code
    for item, why in outcome.refused:
        _say(t("write.restore.refused", string=item.key, locale=item.locale, reason=why))
    for line in outcome.verify:
        _say(t("write.set.verify_failed", line=line))
    _say(done)
    if skipped:
        _say(t("write.restore.skipped", count=len(skipped)))
    return code
