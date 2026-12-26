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

A write keeps a backup of the old file first (``hub.write.file_undo``) and
names its run, so ``restore <project> --run ID --apply`` undoes it (plan 6b:
backup plus Undo instead of a confirm). No backup, no write.
``--json`` on a write prints the same document with ``written`` and
``backup_run``, so the screen can offer Undo for exactly that run.
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub.l10n import t
from hub.settings import registry
from hub.write import arb_manifest, file_undo
from hub.write.backup import BackupError, default_root

from . import _common

# The backup run ids of this command start with this word, so the backup list names what wrote them.
RUN_PREFIX = "manifest"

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
    # Tests and the storage profile pass their own folder; the default is the per-machine backup root.
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("write.set.opt.backup_root"))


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
    # JSON is a report of a check or of a write; a dry run already says everything in its text line.
    if args.json and args.dry_run:
        _common.err(t("write.manifest.json_needs_check"))
        return EXIT_USAGE
    # The run whose backup undoes this write; None when nothing was written.
    backup_run = None
    try:
        target = _target(args)
        root = Path(target.root)
        # A project with no Flutter text has no list: that is an answer, not a missing file.
        if not arb_manifest.has_text_list(root, args.arb_dir, args.template):
            return _no_list(args)
        folder, template = arb_manifest.layout(root, args.arb_dir, args.template)
        # The screen words a lost English file itself (with its Choose button), so it gets the path as data.
        if args.json and args.check and not template.is_file():
            return _missing_template(root, template)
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
            backup_run = _write_with_backup(args, target, root, out, fresh)
    except BackupError as exc:
        # Fix (plan 6b): the write had no backup, so it could not be undone. Now no backup means no write.
        _common.err(t("write.manifest.backup_error", error=str(exc)))
        return EXIT_USAGE
    except (LookupError, registry.RegistryError, arb_manifest.ManifestError, OSError, ValueError) as exc:
        _common.err(t("write.manifest.error", error=str(exc)))
        return EXIT_USAGE
    # The document of docs/contracts/manifest-check.v1.md; the exit code is --check's.
    if args.json:
        document = {"schema": "manifest-check.v1", "stale": bool(stale), "locales": len(fresh["locales"]),
                    "differences": stale}
        if not args.check:
            # A write's document says whether it wrote (a stale list that was not refused above) and which
            # backup run undoes it (None when nothing was written or the Undo record could not be kept).
            document.update(written=bool(stale), backup_run=backup_run)
            _common.print_json(document)
            return EXIT_OK
        _common.print_json(document)
        return EXIT_STALE if stale else EXIT_OK
    if not stale:
        sys.stdout.write(t("write.manifest.current", count=len(fresh["locales"])) + "\n")
        return EXIT_OK
    items = ", ".join(stale)
    if args.check or args.dry_run:
        sys.stdout.write(t("write.manifest.stale", items=items) + "\n")
        return EXIT_STALE if args.check else EXIT_OK
    sys.stdout.write(t("write.manifest.written", count=len(fresh["locales"]), items=items) + "\n")
    # The run id is what restore needs to undo this write; without an Undo record stderr already said why.
    if backup_run:
        sys.stdout.write(t("write.manifest.backup", run=backup_run) + "\n")
    return EXIT_OK


def _no_list(args) -> int:
    """Report that the project has no Flutter text list; nothing is read or written."""
    if args.json:
        document = {"schema": "manifest-check.v1", "applies": False, "stale": False, "locales": 0, "differences": []}
        # A write's document keeps its two extra fields, so its reader never finds them absent.
        if not args.check:
            document.update(written=False, backup_run=None)
        _common.print_json(document)
    else:
        sys.stdout.write(t("write.manifest.no_list") + "\n")
    return EXIT_OK


def _missing_template(root: Path, template: Path) -> int:
    """The ``--check --json`` answer for an expected English file that is not there (exit 2)."""
    # Project-relative when it can be, so the screen's sentence stays short and its link still resolves.
    try:
        shown = template.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        shown = str(template)
    _common.print_json({"schema": "manifest-check.v1", "applies": True, "stale": False, "locales": 0,
                        "differences": [], "missing_template": shown})
    # The same file error on stderr, for the check's log.
    _common.err(t("write.manifest.error", error=t("write.manifest.template_missing", file=shown)))
    return EXIT_USAGE


def _write_with_backup(args, target: _common.Target, root: Path, out: Path, fresh: dict) -> str | None:
    """Back up the old manifest, write the new one, record what was written; returns the backup run id.

    The manifest path is stored project-relative, because the backup folder mirrors the project. A manifest
    outside the project (an absolute --arb-dir elsewhere) has no such path, so it is refused instead of
    written without a backup (BackupError from the path check).
    """
    try:
        rel = out.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as exc:
        raise BackupError(f"{out} is outside the project, so no backup can be kept") from exc
    backup_root = args.backup_root if args.backup_root is not None else default_root()
    run = file_undo.start(backup_root, target.name, root, [rel], RUN_PREFIX)
    arb_manifest.write(out, fresh)
    try:
        file_undo.finish(run)
    except BackupError as exc:
        # The list is written, but without the record Undo cannot tell a later change from this one, so no
        # Undo is offered. Said on stderr with its fix; the write itself still succeeded.
        _common.err(t("write.manifest.no_undo", error=str(exc)))
        return None
    return run.run_id
