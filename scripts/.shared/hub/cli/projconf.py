"""``projconf <folder>``: read and change a project's translation settings.

Command (``scripts/translate.py projconf ...``)::

    projconf <folder> show --json
    projconf <folder> change --op OP --value V --json
    projconf <folder> save --preview|--apply --json

Stub: the command line is declared so callers and screens can be built
against it; it does nothing yet and exits 2. The JSON it will print is
specified in ``docs/contracts/``.
"""
from __future__ import annotations

from hub.l10n import t

from . import _common

NAME = "projconf"
HELP = "projconf.help"
# The changes ``change --op`` accepts (contract C-D).
CHANGE_OPS = ("add-locale", "remove-locale", "add-dnt", "remove-dnt", "add-english-only",
              "remove-english-only", "set-source")


def configure(parser) -> None:
    """The folder, then show, change or save."""
    parser.add_argument("folder", help=t("projconf.opt.folder"))
    actions = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    show = actions.add_parser("show", help=t("projconf.show.help"))
    show.add_argument("--json", action="store_true", help=t("projconf.opt.json"))
    change = actions.add_parser("change", help=t("projconf.change.help"))
    change.add_argument("--op", required=True, choices=CHANGE_OPS, help=t("projconf.opt.op"))
    change.add_argument("--value", required=True, help=t("projconf.opt.value"))
    change.add_argument("--json", action="store_true", help=t("projconf.opt.json"))
    save = actions.add_parser("save", help=t("projconf.save.help"))
    # Exactly one of the two: a save without a flag must not write into the project.
    mode = save.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true", help=t("projconf.opt.preview"))
    mode.add_argument("--apply", action="store_true", help=t("projconf.opt.apply"))
    save.add_argument("--json", action="store_true", help=t("projconf.opt.json"))


def run(args) -> int:
    """Not built yet: say so and exit 2, so no caller mistakes it for a result."""
    _common.err(t("projconf.not_built"))
    return _common.USAGE
