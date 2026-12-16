"""``format_json <project>``: check and format the project's JSON language files now, outside a run (Setup > Languages, Format Files).

Command (``scripts/translate.py format_json ...``)::

    format_json <project> --json                  # format-json.v1: check, format the files that differ, write a backup
    format_json <project> --json --check-only     # the check alone, nothing written

The same pass a run's clean-up and Repair make (``hub.write.json_format.check_and_format``), started by hand. An
explicit click is an explicit intent, so it formats even when the project's ``format_json`` setting is off (the
setting only decides the automatic pass); the check always runs. The same gates hold: only files the project's
settings list, never the English file, never a read-only project, and only a registered project whose changes were
allowed (otherwise the check still runs and the refusal is the answer's ``refused``). One whole-file backup per pass;
``restore <project> --run ID --apply`` undoes it while nobody changed the files since. No model runs.

Documents: ``docs/contracts/format-json.v1.md``. Exit: 0 done (also when nothing differed or files failed the check: they are in the
document), 1 writing was refused or could not be backed up, 2 unknown project or bad settings.
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub import project_config
from hub.l10n import t
from hub.settings import registry
from hub.write import json_format
from hub.write.commit import ProjectRef

from . import _common

NAME = "format_json"
HELP = "write.format_json.help"

SCHEMA = "format-json.v1"


def configure(parser) -> None:
    """The project, the check-only switch and the output form."""
    parser.add_argument("project", help=t("write.format_json.opt.project"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("write.format_json.opt.locale"))
    # Without a write there is nothing to undo: the same pass, read only.
    parser.add_argument("--check-only", dest="check_only", action="store_true", help=t("write.format_json.opt.check_only"))
    parser.add_argument("--json", action="store_true", help=t("write.format_json.opt.json"))
    # As in duplicate_keys: tests pass their own root; the default is the per-machine folder.
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("write.format_json.opt.backup_root"))


def run(args) -> int:
    """Check, and format unless refused or --check-only; 0 done, 1 failing files or refused, 2 unknown project."""
    try:
        target = _common.resolve_project(args.project, _common.hub_root(args))
        # A project registered with its settings in the hub folder has no file of its own.
        config = project_config.load(target.root, target.name, fallback=target.hub_config)
        project = ProjectRef(config.name, Path(target.root), config, args.backup_root)
    except (LookupError, registry.RegistryError, project_config.ConfigError, OSError, ValueError) as exc:
        _common.err(t("write.format_json.error.config", error=str(exc)))
        return _common.USAGE
    refused = None
    if not args.check_only:
        # The approval gate: a project whose changes were not allowed is checked but never written; the reason is said.
        refused = _common.write_refusal(target, _common.hub_root(args))
    report = json_format.check_and_format(project, args.locale or None, fmt=not args.check_only and refused is None)
    doc = {"schema": SCHEMA, "project": project.name, "check_only": bool(args.check_only), **report.row(),
           "backup": report.backup, "notes": list(report.notes), "refused": refused}
    if args.json:
        _common.print_json(doc)
    else:
        for line in json_format.console_lines(report, project.name, name_duplicates=True):
            sys.stdout.write(line + "\n")
        if refused:
            sys.stdout.write(refused + "\n")
    # A failing file is a finding the check reports (the pass itself worked, and the screen words it per file); only a
    # refused or failed write is a failed command, so the screen's run does not show a failure for a clean check.
    return _common.FAILED if (refused or report.error) else _common.OK
