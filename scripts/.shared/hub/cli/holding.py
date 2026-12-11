"""``holding``: translated texts waiting to be saved, and those held back (docs/contracts/holding.v1.md).

Every engine answer is stored in the project's holding database before it is
written (``hub.translate.holding``). This command shows it and acts on it::

    holding <project> [--json]       counts, texts a stopped run left unsaved, held texts (read only)
    holding <project> --write [--json]   audit and save those unsaved texts now (no model; backup and Undo)
    holding <project> --set-aside [--json]   move a damaged holding file aside and start a new one

Exit codes: 0 done (a damaged file is part of the status document); 1 the
file cannot be used, or the run-end check put a text back; 2 usage, config or
approval refusal.
"""
from __future__ import annotations

from pathlib import Path

from hub import causes
from hub.l10n import t
from hub.project_config import ConfigError
from hub.settings import registry
from hub.translate import holding, holding_store, runner
from hub.write.backup import BackupError
from hub.write.commit import ProjectRef, end_run

from . import _common
from . import run as run_cli

NAME = "holding"
HELP = "engine.holding.help"
SCHEMA = "holding.v1"
# The error code of the document when the file cannot be used.
DAMAGED = "holding_damaged"


def configure(parser) -> None:
    """The project and at most one action."""
    parser.add_argument("project", help=t("engine.run.opt.project"))
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--write", action="store_true", help=t("engine.holding.opt.write"))
    action.add_argument("--set-aside", dest="set_aside", action="store_true", help=t("engine.holding.opt.set_aside"))
    parser.add_argument("--json", action="store_true", help=t("engine.holding.opt.json"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("engine.run.opt.backup_root"))


def document(project: str, store: holding_store.HoldingStore) -> dict:
    """The holding.v1 status of *project*; reads only, and creates no file."""
    out = {"schema": SCHEMA, "project": project, "file": str(store.path),
           "counts": dict.fromkeys(holding_store.STATES, 0), "waiting": [], "held": [], "error": None}
    # A project no run has translated yet has no file: everything is zero.
    if not store.path.exists():
        return out
    try:
        out["counts"] = store.counts()
        # Only rows of stopped processes: a running translation saves its own.
        out["waiting"] = [{"resource": r.resource, "key": r.key, "locale": r.locale, "model": r.model,
                           "created_at": r.created_at} for r in store.pending(mine_only=False)]
        out["held"] = [{"resource": r.resource, "key": r.key, "locale": r.locale, "reason": r.reason,
                        "way_out": r.way_out, "findings": r.hard, "suggestion": r.suggestion} for r in store.held()]
    except holding_store.HoldingError as exc:
        out["error"] = {"code": DAMAGED, "message": t("engine.holding.damaged", error=exc.detail),
                        "file": str(exc.path)}
    return out


def _status(args, project: str, store: holding_store.HoldingStore) -> int:
    """Print the status."""
    data = document(project, store)
    if args.json:
        _common.print_json(data)
        return _common.OK
    if data["error"]:
        run_cli.report_holding_error(holding_store.HoldingError(store.path, data["error"]["message"]), project,
                                     getattr(args, "settings_dir", None))
        return _common.FAILED
    counts = data["counts"]
    print(t("engine.holding.status", waiting=len(data["waiting"]), held=counts[holding_store.HELD],
            saved=counts[holding_store.MIGRATED]))
    for row in data["waiting"]:
        print(t("engine.holding.waiting_row", resource=row["resource"], string=row["key"], locale=row["locale"]))
    for row in data["held"]:
        print(t("engine.holding.held_row", resource=row["resource"], string=row["key"], locale=row["locale"],
                reason=row["reason"] or ""))
    return _common.OK


def _write(args, target, root) -> int:
    """``--write``: save what stopped runs left, through the same audit and write path as a run."""
    refusal = _common.write_refusal(target, root)
    if refusal:
        _common.err(refusal)
        return _common.USAGE
    try:
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        store = holding_store.HoldingStore.open(root, project.name)
        run_id = run_cli.new_run_id()
        done = holding.recover(project, store, run_id)
        report = end_run(run_id)
    except holding_store.HoldingError as exc:
        run_cli.report_holding_error(exc, target.name, getattr(args, "settings_dir", None))
        return _common.FAILED
    except (BackupError, ConfigError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("engine.run.error", error=str(exc)))
        return _common.USAGE
    outcomes = [{"resource": row.resource, "key": row.key, "locale": row.locale, "outcome": outcome,
                 "detail": detail} for row, outcome, detail in done]
    written = sum(1 for o in outcomes if o["outcome"] == runner.WRITTEN)
    held = sum(1 for o in outcomes if o["outcome"] == runner.PARKED)
    refused = sum(1 for o in outcomes if o["outcome"] == runner.REFUSED)
    summary = t("engine.holding.saved", written=written, held=held, refused=refused)
    if written:
        run_cli.record_run(root, project)
    # Undo only for a run that changed a file and whose writes stayed.
    backup_run = run_id if written and not report.restored else None
    if args.json:
        _common.print_json({**document(project.name, store), "outcomes": outcomes, "backup_run": backup_run,
                            "summary": summary})
    else:
        for row, outcome, detail in done:
            run_cli._print_item(row, outcome, detail)  # noqa: SLF001 - the line a run prints per text
        for line in report.restored:
            print(t("engine.run.restored", line=line))
        print(summary)
        if backup_run:
            print(t("engine.run.preview.undo_hint", project=project.name, run=backup_run))
    return _common.FAILED if report.restored else _common.OK


def _set_aside(args, project: str, store: holding_store.HoldingStore) -> int:
    """``--set-aside``: rename the file (never delete it), so the next run starts a new one."""
    moved = None
    if store.path.exists():
        try:
            moved = store.set_aside()
        except holding_store.HoldingError as exc:
            run_cli.report_holding_error(exc, project, getattr(args, "settings_dir", None))
            return _common.FAILED
    summary = t("engine.holding.set_aside", file=str(moved)) if moved else t("engine.holding.nothing_to_set_aside")
    if args.json:
        _common.print_json({**document(project, store), "moved_to": str(moved) if moved else None,
                            "summary": summary})
    else:
        print(summary)
    return _common.OK


def run(args) -> int:
    """Run ``holding``; returns the exit code."""
    root = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.project, root)
        store = holding_store.HoldingStore.at(root, target.name)
    except (LookupError, registry.RegistryError, ConfigError, OSError, ValueError, RuntimeError) as exc:
        causes.report_handled(exc)
        _common.err(t("engine.run.error", error=str(exc)))
        return _common.USAGE
    if args.write:
        return _write(args, target, root)
    if args.set_aside:
        return _set_aside(args, target.name, store)
    return _status(args, target.name, store)
