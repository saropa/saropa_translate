"""``manifest`` subcommand: rebuild a project's ARB translation manifest locally (never uploads or publishes).

Commands (``scripts/translate.py manifest ...``)::

    manifest <project> [--check | --dry-run] [--arb-dir DIR] [--template FILE]
    manifest <project> --check --json

``<project>`` is a registered project name or any project folder: the layout
comes from the options, so no hub config is needed. The manifest is written
to ``<arb-dir>/manifest.json`` only when its content (apart from the time
stamp) differs. ``--check`` writes nothing and exits 1 when it is stale.
A write needs a project named by its registered name whose changes the
owner approved (``hub.write.approval``); a folder is only ever checked.

Exit codes: 0 current or written; 1 ``--check`` found it stale; 2 usage,
file error, or a project that may not be written.
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub.l10n import t
from hub.settings import registry
from hub.write import arb_manifest

from . import _common

NAME = "manifest"
HELP = "write.manifest.help"
EXIT_OK, EXIT_STALE, EXIT_USAGE = _common.OK, _common.FAILED, _common.USAGE


def configure(parser) -> None:
    """Arguments of ``manifest``."""
    parser.add_argument("project", help=t("write.set.opt.project"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help=t("write.manifest.opt.check"))
    mode.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("write.manifest.opt.dry_run"))
    parser.add_argument("--json", action="store_true", help=t("write.manifest.opt.json"))
    # No defaults here: left out, arb_manifest.layout reads the project's l10n.yaml (the
    # contacts layout stays the default when its folder holds ARB files).
    parser.add_argument("--arb-dir", dest="arb_dir", metavar="DIR", default=None,
                        help=t("write.manifest.opt.arb_dir"))
    parser.add_argument("--template", metavar="FILE", default=None,
                        help=t("write.manifest.opt.template"))


def _target(args) -> _common.Target:
    """The project: a registered name wins, else the argument as a folder (which is never written)."""
    entry = registry.find(registry.load(_common.hub_root(args)), args.project)
    if entry is not None:
        return _common.Target(entry.name, Path(entry.path), True)
    folder = Path(args.project)
    # A plain folder needs no hub config to be read, but it carries no approval (registered=False).
    if folder.is_dir():
        return _common.Target(folder.resolve().name, folder, False)
    raise LookupError(t("cli.error.no_project", project=args.project))


def run(args) -> int:
    """Run ``manifest``; returns the exit code."""
    # JSON is a read-only report: without --check a plain run would write and answer with no verdict.
    if args.json and not args.check:
        _common.err(t("write.manifest.json_needs_check"))
        return EXIT_USAGE
    try:
        target = _target(args)
        root = Path(target.root)
        folder, template = arb_manifest.layout(root, args.arb_dir, args.template)
        out = folder / arb_manifest.MANIFEST_NAME
        fresh = arb_manifest.build(folder, template)
        stale = arb_manifest.differences(arb_manifest.current(out), fresh)
        # Only a plain run writes, and only when something other than the time changed.
        if stale and not args.check and not args.dry_run:
            # Fix: the manifest was written into any folder or registered project, approved or not.
            # Writing it now needs the owner's approval (hub.write.approval); --check stays read only.
            refusal = _common.write_refusal(target, _common.hub_root(args))
            if refusal:
                _common.err(refusal)
                return EXIT_USAGE
            arb_manifest.write(out, fresh)
    except (LookupError, registry.RegistryError, arb_manifest.ManifestError, OSError, ValueError) as exc:
        _common.err(t("write.manifest.error", error=str(exc)))
        return EXIT_USAGE
    # The document of docs/contracts/manifest-check.v1.md; the exit code is --check's.
    if args.json:
        _common.print_json({"schema": "manifest-check.v1", "stale": bool(stale), "locales": len(fresh["locales"]),
                            "differences": stale})
        return EXIT_STALE if stale else EXIT_OK
    if not stale:
        sys.stdout.write(t("write.manifest.current", count=len(fresh["locales"])) + "\n")
        return EXIT_OK
    items = ", ".join(stale)
    if args.check or args.dry_run:
        sys.stdout.write(t("write.manifest.stale", items=items) + "\n")
        return EXIT_STALE if args.check else EXIT_OK
    sys.stdout.write(t("write.manifest.written", count=len(fresh["locales"]), items=items) + "\n")
    return EXIT_OK
