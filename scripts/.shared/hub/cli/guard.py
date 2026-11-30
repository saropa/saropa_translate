"""``guard <folder>``: the check that runs before every commit of a project.

Command (``scripts/translate.py guard ...``)::

    guard <folder> status|install|remove [--preview] --json   # guard.v1

Stub: the command line is declared so callers and screens can be built
against it; it does nothing yet and exits 2. The JSON it will print is
specified in ``docs/contracts/``.
"""
from __future__ import annotations

from hub.l10n import t

from . import _common

NAME = "guard"
HELP = "guard.help"
# What can be asked of the commit check (contract C-D).
ACTIONS = ("status", "install", "remove")


def configure(parser) -> None:
    """The folder, the action and the output options."""
    parser.add_argument("folder", help=t("guard.opt.folder"))
    parser.add_argument("action", choices=ACTIONS, help=t("guard.opt.action"))
    parser.add_argument("--preview", action="store_true", help=t("guard.opt.preview"))
    parser.add_argument("--json", action="store_true", help=t("guard.opt.json"))


def run(args) -> int:
    """Not built yet: say so and exit 2, so no caller mistakes it for a result."""
    _common.err(t("guard.not_built"))
    return _common.USAGE
