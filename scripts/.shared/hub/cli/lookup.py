"""``lookup``: one text in every language of a project, for hover in code.

Command (``scripts/translate.py lookup ...``)::

    lookup --serve --project <folder>   # JSON lines: one request in, one reply out

Read only. The request and reply lines are specified in
``docs/contracts/lookup.md``. End of input exits 0; a ``--project`` that is
not a folder exits 2.
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub.l10n import t

from . import _common

NAME = "lookup"
HELP = "lookup.help"


def configure(parser) -> None:
    """Serve mode and the project folder."""
    parser.add_argument("--serve", action="store_true", required=True, help=t("lookup.opt.serve"))
    parser.add_argument("--project", required=True, metavar="FOLDER", help=t("lookup.opt.project"))


def run(args) -> int:
    """Answer requests from stdin until it ends; 2 when the project is not a folder."""
    folder = Path(args.project)
    if not folder.is_dir():
        _common.err(t("lookup.error.no_folder", folder=args.project))
        return _common.USAGE
    # Imported here so listing the commands stays quick.
    from hub import lookup  # noqa: PLC0415

    # UTF-8 whatever the console code page is; real streams only (tests pass in-memory ones).
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    index = lookup.ProjectIndex(folder, _common.hub_root(args), warn=_common.err)
    lookup.serve(index, sys.stdin, sys.stdout, _common.err)
    return _common.OK
