"""``levels``: view, filter and act on quality levels per string (WS07 task 8, contract C12).

Commands::

    levels list   <project> [filters] [--format md|csv|json]
    levels queue|clear|approve|reject|block|unblock <project> [filters] [--reason TEXT] [--apply]
    levels detect <project> [--apply]

Filters and scopes (C12): ``--resource`` (path or config name), ``--key``
(exact or glob), ``--locale``, ``--level``, ``--check``, ``--has-finding``,
``--source-changed``, ``--select FILE`` (a JSON list of
``{"resource", "key", "locale"}``). Together they give every C12 scope:
string, selection, key, language, project and level.

Every action prints the affected count first. Without ``--apply`` it is a
dry run and writes nothing. ``--apply`` writes through WS09 (level history
in ``<project>/.saropa-translate/levels.jsonl``; ``clear`` removes values
through ``commit_value``), so it needs a registered project whose
migration the owner approved (D30): writing into any other project is
refused (contributor rule 3.1). ``reject`` is refused by WS09 while C12
open point 3 is undecided. ``queue`` records the request in the level
history; the job queue itself is WS11's.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

from hub import project_config
from hub.audit import AuditError
from hub.audit import levels as lvl
from hub.l10n import t
from hub.memory import LevelStore, StoreReadError
from hub.settings import registry
from hub.validate.levels import LEVELS

from . import _common

NAME = "levels"
HELP = "cli.levels.help"
FORMATS = ("md", "csv", "json")
COLUMNS = ("resource", "key", "locale", "level", "recorded", "findings")
BACKUPS_FOLDER = "backups"


def _filters(parser) -> None:
    """The C12 filter options shared by every action."""
    parser.add_argument("project", help=t("audit.opt.project"))
    parser.add_argument("--resource", action="append", default=[], metavar="PATH", help=t("cli.levels.opt.resource"))
    parser.add_argument("--key", action="append", default=[], metavar="KEY", help=t("cli.levels.opt.key"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("cli.scan.opt.locale"))
    parser.add_argument("--level", action="append", default=[], choices=LEVELS, help=t("cli.levels.opt.level"))
    parser.add_argument("--check", action="append", default=[], metavar="ID", help=t("cli.findings.opt.check"))
    parser.add_argument("--has-finding", action="store_true", help=t("cli.levels.opt.has_finding"))
    parser.add_argument("--source-changed", action="store_true", help=t("cli.levels.opt.source_changed"))
    parser.add_argument("--select", metavar="FILE", help=t("cli.levels.opt.select"))


def configure(parser) -> None:
    """``list``, ``detect`` and one subparser per C12 action."""
    actions = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    listing = actions.add_parser("list", help=t("cli.levels.list.help"))
    _filters(listing)
    listing.add_argument("--format", choices=FORMATS, default="md", help=t("cli.findings.opt.format"))
    detect = actions.add_parser("detect", help=t("cli.levels.detect.help"))
    detect.add_argument("project", help=t("audit.opt.project"))
    detect.add_argument("--apply", action="store_true", help=t("cli.levels.opt.apply"))
    for name in lvl.ACTION_MAP:
        child = actions.add_parser(name, help=t(f"cli.levels.{name}.help"))
        _filters(child)
        child.add_argument("--reason", default=None, help=t("cli.settings.opt.reason"))
        child.add_argument("--apply", action="store_true", help=t("cli.levels.opt.apply"))
        child.add_argument("--backup-root", metavar="DIR", type=Path, default=None,
                           help=t("cli.levels.opt.backup_root"))
        # The R32 upgrade option, default off: only queue takes it.
        if name == "queue":
            child.add_argument("--include-translated", action="store_true",
                               help=t("cli.levels.opt.include_translated"))


def _selection(path: str | None) -> frozenset | None:
    """Identities from a ``--select`` file; ValueError with the reason when it is not a list of them."""
    if path is None:
        return None
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(t("cli.levels.error.select", detail=str(exc))) from exc
    if not isinstance(data, list) or not all(
            isinstance(i, dict) and all(isinstance(i.get(f), str) for f in ("resource", "key", "locale"))
            for i in data):
        raise ValueError(t("cli.levels.error.select", detail="expected a list of {resource, key, locale}"))
    return frozenset((i["resource"], i["key"], i["locale"]) for i in data)


def _filter(args) -> lvl.Filter:
    """The Filter of the parsed options."""
    return lvl.Filter(resources=frozenset(args.resource), keys=tuple(args.key), locales=frozenset(args.locale),
                      levels=frozenset(args.level), checks=frozenset(args.check), has_finding=args.has_finding,
                      source_changed=args.source_changed, selection=_selection(args.select))


def _md_cell(text: object) -> str:
    """Text safe in one Markdown table cell."""
    return str(text).replace("|", "\\|").replace("\n", "\\n")


def _cells(row: lvl.Row) -> dict:
    """One output row: the list columns as text."""
    return {"resource": row.resource, "key": row.key, "locale": row.locale, "level": row.level,
            "recorded": "yes" if row.recorded else "no", "findings": " ".join(row.findings)}


def _print_list(rows: list[lvl.Row], fmt: str) -> None:
    """Rows as Markdown (with per-level counts), CSV or JSON."""
    if fmt == "json":
        _common.print_json({"counts": lvl.counts(rows), "strings": [r.as_dict() for r in rows]})
        return
    if fmt == "csv":
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(_cells(r) for r in rows)
        sys.stdout.write(out.getvalue())
        return
    # An empty table would look like a rendering bug; say it in words.
    if not rows:
        print(t("cli.levels.none"))
        return
    head = [t(f"cli.levels.col.{c}") for c in COLUMNS]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(_md_cell(v) for v in _cells(r).values()) + " |" for r in rows]
    sys.stdout.write("\n".join(lines) + "\n")
    summary = ", ".join(f"{level} {n}" for level, n in lvl.counts(rows).items())
    print(t("cli.levels.counts", count=len(rows), summary=summary))


def _load(args):
    """``(target, config, rows)`` for the project argument; raises for the caller to report."""
    target = _common.resolve_project(args.project, _common.hub_root(args))
    config = project_config.load(target.root, target.name, fallback=target.hub_config)
    return target, config, lvl.collect(target.root, config)


def _may_write(target: _common.Target, root: Path) -> str | None:
    """Why --apply may not write into this project, or None when it may (D30, contributor rule 3.1)."""
    # A folder given by path has no recorded approval, so it is never written.
    if not target.registered:
        return t("cli.levels.error.not_registered", project=target.name)
    entry = registry.find(registry.load(root), target.name)
    if entry is None or not entry.migration_approved:
        return t("cli.levels.error.not_approved", project=target.name)
    return None


def run(args) -> int:
    """Run one ``levels`` command; 0 done, 1 refused or unreadable, 2 usage."""
    root = _common.hub_root(args)
    try:
        target, config, rows = _load(args)
        flt = _filter(args) if args.action != "detect" else lvl.Filter()
    except (LookupError, registry.RegistryError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    except ValueError as exc:
        # ConfigError is a ValueError too; both name what to fix.
        if isinstance(exc, project_config.ConfigError):
            _common.err(t("audit.error.config", project=args.project, detail="; ".join(exc.problems)))
            return _common.FAILED
        _common.err(str(exc))
        return _common.USAGE
    except (AuditError, StoreReadError) as exc:
        _common.err(t("audit.error.unreadable", project=args.project, detail=str(exc)))
        return _common.FAILED
    if args.action == "list":
        _print_list(lvl.select(rows, flt), args.format)
        return _common.OK
    if args.action == "detect":
        return _detect(args, target, root, rows)
    chosen = lvl.select(rows, flt)
    the_plan = lvl.plan(args.action, chosen, reason=args.reason,
                        include_translated=getattr(args, "include_translated", False))
    # The count comes first, always (C12: every bulk action shows it before applying).
    print(t("cli.levels.plan", action=args.action, change=len(the_plan.changes), skip=len(the_plan.skipped)))
    for row, why in the_plan.skipped:
        print(t("cli.levels.skipped", name=row.key, locale=row.locale, reason=why))
    if not args.apply:
        print(t("cli.levels.dry_run"))
        return _common.OK
    blocked = _may_write(target, root)
    if blocked:
        _common.err(blocked)
        return _common.FAILED
    if not the_plan.changes:
        return _common.OK
    from hub.write.commit import (
        ProjectRef,  # noqa: PLC0415 - the write path loads only for --apply
    )

    backup_root = args.backup_root or root / BACKUPS_FOLDER
    project = ProjectRef(config.name, target.root, config, backup_root)
    outcome = lvl.apply(the_plan, project, reason=args.reason)
    print(t("cli.levels.applied", done=len(outcome.done), refused=len(outcome.refused), action_id=outcome.action_id))
    for row, why in outcome.refused:
        _common.err(t("cli.levels.skipped", name=row.key, locale=row.locale, reason=why))
    return _common.FAILED if outcome.refused else _common.OK


def _detect(args, target, root: Path, rows: list[lvl.Row]) -> int:
    """Source-change detection: count, then mark outdated with --apply."""
    changed, unknown = lvl.detect_outdated(rows)
    print(t("cli.levels.detect.found", changed=len(changed), unknown=unknown))
    for row in changed:
        print(t("cli.levels.detect.line", name=row.key, locale=row.locale, level=row.level))
    if not args.apply:
        print(t("cli.levels.dry_run"))
        return _common.OK
    # Nothing changed: nothing to write, so no approval is needed either.
    if not changed:
        return _common.OK
    blocked = _may_write(target, root)
    if blocked:
        _common.err(blocked)
        return _common.FAILED
    outcome = lvl.mark_outdated(changed, LevelStore.for_project(target.root))
    print(t("cli.levels.applied", done=len(outcome.done), refused=len(outcome.refused), action_id=outcome.action_id))
    return _common.FAILED if outcome.refused else _common.OK
