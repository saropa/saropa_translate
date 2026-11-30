"""``render``: one translation filled with sample values, per plural form.

Command (``scripts/translate.py render ...``)::

    render --serve                    # JSON lines: one request in, one reply out
    render --json --request FILE      # one request

Stub: the command line is declared so callers and screens can be built
against it; it does nothing yet and exits 2. The JSON it will print is
specified in ``docs/contracts/``.
"""
from __future__ import annotations

from hub.l10n import t

from . import _common

NAME = "render"
HELP = "render.help"


def configure(parser) -> None:
    """Serve mode or a single request file."""
    # One long-lived process, or one request from a file; never both.
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--serve", action="store_true", help=t("render.opt.serve"))
    mode.add_argument("--request", metavar="FILE", help=t("render.opt.request"))
    parser.add_argument("--json", action="store_true", help=t("render.opt.json"))


def run(args) -> int:
    """Not built yet: say so and exit 2, so no caller mistakes it for a result."""
    _common.err(t("render.not_built"))
    return _common.USAGE
