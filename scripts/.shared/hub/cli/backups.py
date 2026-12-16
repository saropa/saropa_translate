"""``backups``: keep the newest backups of each project and backup type (all kinds the tool makes) and remove the older ones (owner ruling: default 5, minimum 1).

Command (``scripts/translate.py backups ...``)::

    backups [--keep N] [--keep-run ID ...]                 preview: what would stay and what would go
    backups --apply [--keep N] [--keep-run ID ...] [--json]  remove the older backups

The same pass runs by itself after each backup is made (``hub.write.backup_retention.after_backup``); this
command is the manual button (Setup > Settings > Folders) and the way to clear the backups that piled up
before the limit existed. ``--keep`` defaults to the saved setting (``shared.backups.keep``, default 5).
``--keep-run`` names a backup an Undo on screen still points to: it stays whatever its age.

The limit applies per project and per backup type (``projconf-save``, ``levels``, ``always-remove``, ...).
Only whole backup folders with the tool's own run name are removed (never anything else in the backup folder);
the newest backup of a project always stays; a file that cannot be removed stays and is named in the answer.
``--json`` prints one ``backups.v1`` document (docs/contracts/backups.v1.md). Exit: 0 done (a file left in place is named in the
answer), 2 bad arguments. No model runs.
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub.l10n import t
from hub.write import backup_retention as retention
from hub.write.backup import default_root, safe_name

from . import _common

NAME = "backups"
HELP = "write.backups.help"
SCHEMA = "backups.v1"


def configure(parser) -> None:
    """Arguments of ``backups``."""
    parser.add_argument("--keep", type=int, default=None, metavar="N", help=t("write.backups.opt.keep"))
    # Repeatable: every backup an Undo on screen points to.
    parser.add_argument("--keep-run", dest="keep_runs", action="append", default=[], metavar="PROJECT/ID",
                        help=t("write.backups.opt.keep_run"))
    parser.add_argument("--apply", action="store_true", help=t("write.backups.opt.apply"))
    parser.add_argument("--json", action="store_true", help=t("write.backups.opt.json"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("write.set.opt.backup_root"))


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _size(n: int) -> str:
    """A byte count in plain units (one decimal; MB and KB below 1 GB)."""
    gb = 1_000_000_000
    if n >= gb:
        return f"{n / gb:.1f} GB"
    return f"{n / 1_000_000:.1f} MB" if n >= 1_000_000 else f"{n / 1000:.0f} KB"


def _protected(items: list[str]) -> dict[str, frozenset[str]]:
    """``--keep-run PROJECT/ID`` values as project -> run ids; a malformed one is a usage error."""
    found: dict[str, set[str]] = {}
    for item in items:
        project, _sep, run = item.partition("/")
        # Both halves must be safe folder names, so a value can never name a path outside the backup folder.
        found.setdefault(safe_name(project, "project name"), set()).add(safe_name(run, "run id"))
    return {name: frozenset(runs) for name, runs in found.items()}


def run(args) -> int:
    """Preview or apply the retention pass over every project's backups."""
    root = Path(args.backup_root) if args.backup_root is not None else default_root()
    try:
        protect = _protected(args.keep_runs)
    except OSError as exc:
        _common.err(t("write.backups.error.keep_run", error=str(exc)))
        return _common.USAGE
    # The saved setting unless the caller chose a number; the setting lives beside the default backup folder.
    keep = retention.clamp_keep(args.keep) if args.keep is not None else (
        retention.configured_keep(root.parent) if args.backup_root is None else retention.DEFAULT_KEEP)
    results = retention.prune_all(root, keep, protect, apply=args.apply)
    removed = sum(len(r.removed) for r in results)
    kept = sum(len(r.kept) for r in results)
    freed = sum(r.freed_bytes for r in results)
    skipped = [item for r in results for item in r.skipped]
    if args.apply:
        summary = t("write.backups.done", kept=kept, removed=removed, freed=_size(freed))
    else:
        summary = t("write.backups.preview", kept=kept, removed=removed)
    if args.json:
        _common.print_json({"schema": SCHEMA, "applied": bool(args.apply), "keep": keep, "folder": str(root),
                            "kept": kept, "removed": removed, "freed_bytes": freed, "skipped": skipped,
                            "projects": [r.as_dict() for r in results], "summary": summary})
    else:
        _say(summary)
        for item in skipped:
            _say(t("write.backups.skipped", path=item["path"], reason=item["reason"]))
    # A file left in place (open in another program) is a result the answer names, not a failed command: the
    # rest was cleaned and the next pass retries it, so the screen can show the counts and the skipped paths.
    return _common.OK
