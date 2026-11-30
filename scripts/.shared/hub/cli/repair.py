"""``repair <project>``: safe mechanical repairs of broken translations.

Command (``scripts/translate.py repair ...``)::

    repair <project> --preview --json [--select FILE] [--locale TAG]   # repair.v1
    repair <project> --apply --select FILE --json                      # repair-apply.v1

Stub: the command line is declared so callers and screens can be built
against it; it does nothing yet and exits 2. The JSON it will print is
specified in ``docs/contracts/``.
"""
from __future__ import annotations

from hub.l10n import t

from . import _common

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
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("repair.opt.locale"))
    parser.add_argument("--json", action="store_true", help=t("repair.opt.json"))


def run(args) -> int:
    """Not built yet: say so and exit 2, so no caller mistakes it for a result."""
    _common.err(t("repair.not_built"))
    return _common.USAGE
