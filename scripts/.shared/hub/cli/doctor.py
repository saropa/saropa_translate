"""``doctor --config <project>``: configuration check of one project (WS07 task 6, calls WS06).

Runs every registered configuration rule (contract C8,
``hub.configcheck.run``) over the project's tree, read only, and prints
the findings most severe first; ``--json`` prints them as C5
``config_findings``. Exit 1 when any finding is reported, so a publish
script can stop on it.
"""
from __future__ import annotations

from hub.l10n import t
from hub.settings import registry

from . import _common
from . import audit as audit_cmd

NAME = "doctor"
HELP = "cli.doctor.help"


def configure(parser) -> None:
    """``--config <project>`` (registered name or folder) and ``--json``."""
    parser.add_argument("--config", required=True, metavar="PROJECT", help=t("audit.opt.project"))
    parser.add_argument("--json", action="store_true", help=t("cli.doctor.opt.json"))


def run(args) -> int:
    """Check one project's configuration; 0 clean, 1 findings or unreadable root, 2 unknown project."""
    root = _common.hub_root(args)
    try:
        target = _common.resolve_project(args.config, root)
    except (LookupError, registry.RegistryError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    try:
        found = audit_cmd.doctor_findings(target.root, target.name)
    except FileNotFoundError:
        _common.err(t("cli.doctor.no_root", project=target.name))
        return _common.FAILED
    if args.json:
        _common.print_json(found)
    elif not found:
        print(t("cli.doctor.clean", project=target.name))
    else:
        for item in found:
            print(t("cli.doctor.line", severity=item["severity"], rule=item["rule_id"],
                    evidence=item["evidence"], detail=item["detail"]))
        print(t("cli.doctor.count", project=target.name, count=len(found)))
    return _common.FAILED if found else _common.OK
