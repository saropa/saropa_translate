"""``health <folder>``: the unified project check, printed as ``project-check.v1``.

Command (``scripts/translate.py health ...``)::

    health <folder> --json [--incremental] [--doctor]

Stub: the command line is declared so callers and screens can be built
against it; it does nothing yet and exits 2. The JSON it will print is
specified in ``docs/contracts/``.
"""
from __future__ import annotations

from hub.l10n import t

from . import _common

NAME = "health"
HELP = "health.help"


def configure(parser) -> None:
    """The folder to check and the output options."""
    parser.add_argument("folder", help=t("health.opt.folder"))
    parser.add_argument("--json", action="store_true", help=t("health.opt.json"))
    parser.add_argument("--incremental", action="store_true", help=t("health.opt.incremental"))
    parser.add_argument("--doctor", action="store_true", help=t("health.opt.doctor"))


def run(args) -> int:
    """Not built yet: say so and exit 2, so no caller mistakes it for a result."""
    _common.err(t("health.not_built"))
    return _common.USAGE
