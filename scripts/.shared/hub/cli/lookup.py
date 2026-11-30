"""``lookup``: one text in every language of a project, for hover in code.

Command (``scripts/translate.py lookup ...``)::

    lookup --serve --project <folder>   # JSON lines: one request in, one reply out

Stub: the command line is declared so callers and screens can be built
against it; it does nothing yet and exits 2. The JSON it will print is
specified in ``docs/contracts/``.
"""
from __future__ import annotations

from hub.l10n import t

from . import _common

NAME = "lookup"
HELP = "lookup.help"


def configure(parser) -> None:
    """Serve mode and the project folder."""
    parser.add_argument("--serve", action="store_true", required=True, help=t("lookup.opt.serve"))
    parser.add_argument("--project", required=True, metavar="FOLDER", help=t("lookup.opt.project"))


def run(args) -> int:
    """Not built yet: say so and exit 2, so no caller mistakes it for a result."""
    _common.err(t("lookup.not_built"))
    return _common.USAGE
