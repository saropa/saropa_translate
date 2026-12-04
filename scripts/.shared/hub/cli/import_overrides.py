"""``import`` subcommand: take a file of manual overrides in as ``manual`` provenance (hub plan 7.6).

Commands (``scripts/translate.py import ...``)::

    import <project> <file> [--origin person|ai] [--dry-run] [--json] [--backup-root DIR]

The module is not called ``import.py`` because that is a Python keyword, so
``import`` is the entry table's alias of ``import_overrides``.
``--dry-run`` writes nothing at all. The rules per string are in
``hub.write.import_overrides``. A real import writes only into a project
named by its registered name whose changes the owner approved
(``hub.write.approval``). ``--origin`` says who wrote the answers (UI plan
4.7a R-P10): ``person`` (default, the owner's own text) or ``ai`` (machine
text, never recorded as the owner's). ``--json`` lists every row that needs
a person by text ID with a plain reason, and what a write changes, so a
screen can show the check before the write; a real run carries its
``run_id`` for ``restore --run``.

Exit codes: 0 every row is imported (or would be); 1 some rows need the
owner (orphan keys, drift, conflicts, refused values, unknown languages);
2 usage, config or file error, or a project that may not be written. An
error part-way through writing also exits 2, after reporting what was
already done and restored.
"""
from __future__ import annotations

import sys
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from hub.adapters.base import AdapterError
from hub.l10n import t
from hub.project_config import ConfigError
from hub.settings import registry
from hub.write import import_overrides as overrides
from hub.write.backup import BackupError
from hub.write.commit import ProjectRef

from . import _common

# Same as the module name (the entry table requires it); translate.py offers "import" as an alias.
NAME = "import_overrides"
HELP = "write.import.help"
EXIT_OK, EXIT_ATTENTION, EXIT_USAGE = _common.OK, _common.FAILED, _common.USAGE


def configure(parser) -> None:
    """Arguments of ``import``."""
    parser.add_argument("project", help=t("write.set.opt.project"))
    parser.add_argument("file", type=Path, help=t("write.import.opt.file"))
    # Default person: existing callers (Review's Import Corrections) keep their meaning; the screen
    # that imports AI answers passes --origin ai.
    parser.add_argument("--origin", choices=overrides.ORIGINS, default=overrides.ORIGIN_PERSON,
                        help=t("write.import.opt.origin"))
    parser.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("write.import.opt.dry_run"))
    parser.add_argument("--json", action="store_true", help=t("write.import.opt.json"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("write.set.opt.backup_root"))


def new_run_id() -> str:
    """A run id: time plus a short random part (a safe folder name for backups)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"import-{stamp}-{uuid.uuid4().hex[:8]}"


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _problems(items) -> list[dict]:
    """The rows that need the owner, as plain data: text ID, file, row and a plain reason (R-P10)."""
    # reason is the plain sentence for the status; detail keeps the exact cause (the value found,
    # the failed check), so a refused row is never only counted.
    return [{"status": i.status, "locale": i.decision.locale, "key": i.decision.key,
             "path": i.ref.path if i.ref else None, "resource": i.decision.resource, "row": i.decision.row,
             "reason": t(f"write.import.reason.{i.status}"), "detail": i.detail}
            for i in items if i.status in overrides.ATTENTION]


def _changes(items, current: dict) -> list[dict]:
    """What the import writes or records, per file: text ID, the text now and the answer (R-P10 preview)."""
    return [{"status": i.status, "locale": i.decision.locale, "key": i.decision.key, "path": i.ref.path,
             "row": i.decision.row, "from": current.get((i.ref.path, i.decision.key)), "to": i.decision.value}
            for i in items if i.status in (overrides.APPLY, overrides.RECORD)]


def _current_values(project, items) -> dict:
    """The text each planned file holds now, read before a write so the preview shows the old text."""
    wanted = {(i.ref.path, i.decision.key) for i in items if i.status in (overrides.APPLY, overrides.RECORD)}
    out: dict = {}
    # Nothing to write: skip reading the catalogs a second time.
    if not wanted:
        return out
    found, _english = overrides._files(project)
    for _res, ref, _keys, entries in found:
        for key, entry in (entries or {}).items():
            if (ref.path, key) in wanted:
                out[(ref.path, key)] = entry.value
    return out


def run(args) -> int:
    """Run ``import``; returns the exit code."""
    restored: list[str] = []
    current: dict = {}
    run_id: str | None = None
    interrupted: overrides.ImportInterrupted | None = None
    try:
        root = _common.hub_root(args)
        target = _common.resolve_project(args.project, root)
        # Fix: an import wrote values into any registered project, approved or not. A real import
        # now needs the owner's approval of the project (hub.write.approval); a dry run only reads.
        refusal = None if args.dry_run else _common.write_refusal(target, root)
        if refusal:
            _common.err(refusal)
            return EXIT_USAGE
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        items = overrides.plan(project, overrides.load(args.file), args.origin)
        # The old texts are read before any write, so the report shows what each write replaced.
        current = _current_values(project, items)
        if not args.dry_run:
            run_id = new_run_id()
            items, restored = overrides.apply(project, items, run_id, args.origin)
    except overrides.ImportInterrupted as exc:
        # Part of the work is on disk: report it below instead of returning only the error.
        interrupted, items, restored = exc, exc.done, exc.restored
        _common.err(t("write.import.error", error=str(exc)))
    except (LookupError, registry.RegistryError, ConfigError, overrides.OverrideFileError, AdapterError,
            BackupError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.import.error", error=str(exc)))
        return EXIT_USAGE
    counts = dict(Counter(i.status for i in items))
    problems = _problems(items)
    if args.json:
        report = {"schema": "import.v1", "project": project.name, "dry_run": args.dry_run,
                  "origin": args.origin, "counts": counts, "problems": problems,
                  "changes": _changes(items, current), "restored": restored}
        # Only a real run that wrote a text has a backup to restore from (restore --run, the screen's Undo).
        # Fix: a run that only recorded or wrote nothing named its run id too, and Undo on it failed with
        # "no backup of run"; with no file changed there is nothing to put back, so no run id is offered.
        if run_id is not None and any(i.status == overrides.APPLY for i in items):
            report["run_id"] = run_id
        # Only an interrupted run has these two.
        if interrupted is not None:
            report.update(error=str(interrupted), not_attempted=interrupted.not_attempted)
        _common.print_json(report)
    else:
        _say(t("write.import.origin", origin=args.origin))
        for row in problems:
            # The plain reason first, then the exact cause when there is one.
            detail = " ".join(x for x in (row["reason"], row["detail"]) if x)
            _say(t("write.import.problem", status=row["status"], string=row["key"], locale=row["locale"],
                   detail=detail))
        for status, count in sorted(counts.items()):
            _say(t("write.import.count", status=status, count=count))
        for line in restored:
            _say(t("write.set.verify_failed", line=line))
        if args.dry_run:
            _say(t("write.import.dry_run_done"))
        if interrupted is not None:
            _say(t("write.import.interrupted", count=interrupted.not_attempted))
    # An interrupted run is an error, whatever the completed rows look like.
    if interrupted is not None:
        return EXIT_USAGE
    return EXIT_ATTENTION if problems or restored else EXIT_OK
