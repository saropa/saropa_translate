"""``scan``: on-demand read-only scan of registered projects to one C5 file (WS07 task 5, plan 8.1).

``scan [--project p ...] [--locale l ...] [--scope catalogs,cache,database]``.
Only the ``catalogs`` scope exists so far: the cache and database scopes
need the translation memory (WS12), so asking for them prints a note and
the catalogs are scanned. Inactive projects are skipped unless named.
"""
from __future__ import annotations

from hub import audit as _audit
from hub import causes
from hub import project_config
from hub.l10n import t
from hub.settings import registry

from . import _common
from . import audit as audit_cmd

NAME = "scan"
HELP = "cli.scan.help"
SCOPES = ("catalogs", "cache", "database")
AVAILABLE_SCOPES = ("catalogs",)


def configure(parser) -> None:
    """Filters and output options (``--out``, ``--stdout`` as for ``audit``)."""
    parser.add_argument("--project", action="append", default=[], metavar="NAME", help=t("cli.scan.opt.project"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("cli.scan.opt.locale"))
    parser.add_argument("--scope", default="catalogs", help=t("cli.scan.opt.scope"))
    parser.add_argument("--out", metavar="FILE", help=t("audit.opt.out"))
    parser.add_argument("--stdout", action="store_true", help=t("audit.opt.stdout"))


def run(args) -> int:
    """Scan; 0 when written, 1 when a project cannot be read, 2 for bad options."""
    root = _common.hub_root(args)
    scopes = [s.strip() for s in args.scope.split(",") if s.strip()]
    unknown = [s for s in scopes if s not in SCOPES]
    if unknown or not scopes:
        _common.err(t("cli.scan.error.scope", scopes=", ".join(unknown) or "-", known=", ".join(SCOPES)))
        return _common.USAGE
    for scope in scopes:
        # Say plainly which scopes were not scanned, never imply they were.
        if scope not in AVAILABLE_SCOPES:
            print(t("cli.scan.scope_unavailable", scope=scope))
    if "catalogs" not in scopes:
        return _common.USAGE
    try:
        projects = registry.load(root)
    except registry.RegistryError as exc:
        _common.err(str(exc))
        return _common.FAILED
    named = set(args.project)
    missing = sorted(named - {p.name for p in projects})
    if missing:
        _common.err(t("cli.error.no_project", project=", ".join(missing)))
        return _common.USAGE
    # Named projects are scanned even when inactive; otherwise active ones only.
    chosen = [p for p in projects if p.name in named] if named else [p for p in projects if p.active]
    if not chosen:
        # Fix: projects start excluded, and with none included this said "No projects registered", which was
        # false and named no way out. Say which case it is, each with the command (or screen) that clears it.
        if projects:
            print(t("cli.scan.none_included", projects=", ".join(p.name for p in projects)))
            # The exit code stays 0, so a screen learns from this line that nothing was checked.
            causes.report("none_included")
        else:
            print(t("projects.list.empty"))
            causes.report("none_registered")
        # Still a success: nothing failed, there was only nothing chosen to check.
        return _common.OK
    blocks = []
    # Project roots by block name, for the progress history.
    roots = {}
    failed = False
    for entry in chosen:
        target = _common.Target(entry.name, entry.path, True)
        try:
            # The hub root goes along: a read-only project's accepted findings are kept there.
            blocks.append(audit_cmd.project_block(target, locales=args.locale or None, hub=root))
            roots[blocks[-1]["name"]] = target.root
        except project_config.ConfigError as exc:
            _common.err(t("audit.error.config", project=entry.name, detail="; ".join(exc.problems)))
            failed = True
        except (_audit.AuditError, FileNotFoundError) as exc:
            _common.err(t("audit.error.unreadable", project=entry.name, detail=str(exc)))
            failed = True
    # Any unreadable project fails the scan: a partial file would read as complete.
    if failed:
        return _common.FAILED
    doc = _audit.build(blocks)
    written = audit_cmd.emit(doc, args, root)
    if written is not None:
        audit_cmd.summarize(doc)
        print(t("audit.written", file=str(written)))
        # One history point per scanned project (a --locale scan records those languages only).
        for block in blocks:
            audit_cmd.record_progress(root, roots[block["name"]], block, doc)
    return _common.OK
