"""``legacy_import <project> <source-folder> list|preview|apply``: one-time imports from an old project's data files.

Commands (``scripts/translate.py legacy_import ...``)::

    legacy_import <project> <source-folder> list --json                          # legacy-import.v1, read only
    legacy_import <project> <source-folder> preview [--kind K ...] --json        # what would happen, writes nothing
    legacy_import <project> <source-folder> apply [--kind K ...] --json          # writes; running it again adds nothing

The source folder is an OLD project (contacts is the model) whose data files are read at their known relative paths
(``hub.imports``): its known-bad ledger, manual overrides, allowed-identical lists, English variant lists, glossary
and brand names. Nothing in it is ever written or run. A file that is missing is reported in plain words and the
rest still runs. Each kind brings its data into the hub: the settings kinds into the project's settings copy under
the data folder (Save to Project then carries them into the project; ``restore --run ID --apply`` undoes the
import), the known-bad ledger into the project's own store (needs the owner's approval of the project), the manual
overrides into a converted file for the existing ``import`` command (which does the catalog write).

Exit codes: 0 done (``list`` and ``preview`` always, when they could run); 1 ``apply`` left something for a person
(a blocked kind, a refused write, an unreadable file or entry; the document is still printed); 2 usage (the source
is not a folder, unknown project, unreadable registry). Documents: ``docs/contracts/legacy_import.v1.md``.
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub import imports
from hub.imports import service
from hub.imports._base import DEFAULT_MAX_ITEMS, Context
from hub.l10n import t
from hub.settings import registry

from . import _common

NAME = "legacy_import"
HELP = "legacy_import.help"


def configure(parser) -> None:
    """The project, the old project's folder, the action and its options."""
    parser.add_argument("project", help=t("legacy_import.opt.project"))
    parser.add_argument("source", help=t("legacy_import.opt.source"))
    parser.add_argument("action", choices=service.ACTIONS, help=t("legacy_import.opt.action"))
    # Repeatable, or several ids after one flag; without it every kind runs.
    parser.add_argument("--kind", dest="kinds", action="extend", nargs="+", choices=imports.ids(), metavar="KIND",
                        default=None, help=t("legacy_import.opt.kind", kinds=", ".join(imports.ids())))
    parser.add_argument("--json", action="store_true", help=t("legacy_import.opt.json"))
    parser.add_argument("--max-items", dest="max_items", type=int, default=DEFAULT_MAX_ITEMS, metavar="N",
                        help=t("legacy_import.opt.max_items"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("legacy_import.opt.backup_root"))


def _say(text: str) -> None:
    """One line of text output (without --json)."""
    sys.stdout.write(text + "\n")


def _text(doc: dict) -> None:
    """The document for a person at a console: each kind with its state, counts and what to do about problems."""
    for row in doc["kinds"]:
        _say(f"{row['title']}: {row['summary']}")
        for file in row["files"]:
            # A file that cannot be used says what happened and what to do, in the same place.
            if file["state"] != "found":
                _say("  " + " ".join((file["what"], file["why"], file["do"])))
        for group in row.get("groups", []):
            _say(f"  {group['count']}: " + " ".join((group["what"], group["why"], group["do"])))
        for name in ("blocked", "apply_blocked"):
            if row.get(name):
                _say("  " + " ".join((row[name]["what"], row[name]["why"], row[name]["do"])))
    if doc["action"] != service.LIST:
        _say(doc["summary"])


def run(args) -> int:
    """Run one action; see the module text for the exit codes."""
    source = Path(args.source)
    if not source.is_dir():
        _common.err(t("legacy_import.error.not_folder", folder=args.source))
        return _common.USAGE
    try:
        hub = _common.hub_root(args)
        target = _common.resolve_project(args.project, hub)
    except (LookupError, registry.RegistryError) as exc:
        _common.err(t("legacy_import.error.project", detail=str(exc)))
        return _common.USAGE
    ctx = Context(source=source, project=target.name, root=target.root, hub=hub, hub_config=target.hub_config,
                  max_items=max(1, args.max_items))
    # The write gate asks about the project as it was named: only a registered name can carry an approval.
    ctx.extras["target"] = target
    wanted = list(dict.fromkeys(args.kinds)) if args.kinds else list(imports.ids())
    kinds = [imports.get(k) for k in wanted]
    try:
        if args.action == service.LIST:
            doc = service.list_document(ctx, kinds)
        else:
            doc = service.run(ctx, kinds, apply=args.action == service.APPLY, backup_root=args.backup_root)
    except OSError as exc:
        # A folder that cannot be read at all (permissions, a drive that went away).
        _common.err(t("legacy_import.error.read", folder=args.source, detail=exc.strerror or type(exc).__name__))
        return _common.USAGE
    applying = args.action == service.APPLY
    # A refused write also tells the screens the cause, so each can offer its fix (Allow Changes).
    if applying and any(row.get("apply_blocked") and row["counts"]["add"] for row in doc["kinds"]):
        _common.write_refusal(target, hub)
    if args.json:
        _common.print_json(doc)
    else:
        _text(doc)
    # list and preview only describe; apply fails when something is left for a person.
    return _common.FAILED if applying and doc["attention"] else _common.OK
