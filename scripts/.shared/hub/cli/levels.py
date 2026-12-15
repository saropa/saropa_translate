"""``levels``: view, filter and act on quality levels per string (WS07 task 8, contract C12).

Commands::

    levels list   <project> [filters] [--review-rows] [--format md|csv|json] [--made-by]
    levels queue|clear|approve|reject|block|unblock <project> [filters] [--reason TEXT] [--apply]
    levels detect <project> [--apply]
    levels preview <project> [--since VERSION] [--check ID ...] [--locale TAG ...]
                             [--resource NAME ...] [--format md|csv|json]
    levels undo <project> --action-id ID [--reason TEXT] [--json]
    levels remove-broken <project> [--apply] [--json] [--backup-root DIR]
    levels removals <project> [--repeats] [--format md|csv|json]

Every command takes ``--all-projects`` in place of ``<project>``: all
active registered projects (C12 point 10; the default stays one project).
Every project is read before anything is printed or written, so one
unreadable project stops the whole command. ``--apply`` then writes into
the approved projects only, under one action id, and reports the others.
``--select`` is refused with it, because a selection names no project.

``preview`` only reads: it lists the stored values a stricter hard check
fails (plans/history/2026.12/2026.12.13/stricter_check_preview.md). It exits 0 when nothing would fail,
1 when at least one string would, 2 for usage, config or unreadable input.

Filters and scopes (C12): ``--resource`` (path or config name), ``--key``
(exact or glob), ``--locale``, ``--level``, ``--check``, ``--has-finding``,
``--source-changed``, ``--select FILE`` (a JSON list of
``{"resource", "key", "locale"}``). Together they give every C12 scope:
string, selection, key, language, project and level.

``approve`` with ``--select``: an item may carry ``"accept_findings": [ID, ...]``
(Review's "Fails a newer check" group: the check ids its row showed).
Approving it also accepts those hard findings ``preview`` reports on its
current text, so it leaves that list; a text with any other hard finding is
still skipped, and without the list approve refuses a text with a hard
finding as before. ``--json`` reports what was written, skipped and refused.
``--action-id`` lets the caller name the action, and ``levels undo
--action-id`` takes back its level changes and accepted findings together
(Review's Undo after Approve).

``remove-broken`` is the shared setting ``always_remove_broken`` carried out (C12 points 1-2, owner
ruling 2026-12-13; ``hub.audit.remove_broken``). With the setting off it reads nothing, writes nothing
and says so (``"enabled": false``): only the owner's click removes then. With it on, it counts the stored
values failing a hard check (never approved, outdated, blocked or protected ones) and, with ``--apply``,
removes them through ``commit_value`` so the app shows US English there. The screens run it after each
project check that found broken text.

``removals`` only reads: every text removed from the project (by a click or by the setting), per text
and language, with how many times, most first (``hub.memory.removals``). ``--repeats`` keeps the texts
removed at least twice, the ones that keep breaking.

``list --made-by`` (UI plan 9.9, JSON only) adds ``engine`` and ``model`` to
each string: who made its current text, read from the language's history
file (``provenance/<locale>.jsonl``) the way ``redo attention`` reads it
(the newest record that wrote exactly this text). A text no record wrote
gets ``unknown`` and ``""``. Off by default: it reads every history file.

Every action prints the affected count first. Without ``--apply`` it is a
dry run and writes nothing. ``--apply`` writes through WS09 (level history
in ``<project>/.saropa/translate/levels.jsonl``; ``clear`` removes values
through ``commit_value``), so it needs a registered project whose
migration the owner approved (D30): writing into any other project is
refused (contributor rule 3.1). ``reject`` (C12 point 3, owner ruling
2026-12-13) removes the value like ``clear`` and records a rejection with
its reason, so the app shows US English and the next run translates the
text again. ``queue`` records the request in the level
history; the job queue itself is WS11's.
"""
from __future__ import annotations

import csv
import io
import json
import sys
import uuid
from pathlib import Path

from hub import causes, project_config
from hub.audit import AuditError
from hub.audit import levels as lvl
from hub.l10n import t
from hub.memory import LevelStore, StoreReadError
from hub.memory import removals as rm
from hub.settings import registry
from hub.validate import VALIDATOR_VERSION
from hub.validate.levels import LEVELS

from . import _common
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

NAME = "levels"
HELP = "cli.levels.help"
FORMATS = ("md", "csv", "json")
COLUMNS = ("resource", "key", "locale", "level", "recorded", "findings")
BACKUPS_FOLDER = "backups"
PREVIEW_COLUMNS = ("project", "resource", "key", "locale", "level", "recorded", "tier", "findings",
                   "detail", "effects")
TOTAL_COLUMNS = ("total", "name", "strings")
REMOVAL_COLUMNS = ("resource", "key", "locale", "count", "by_setting", "last_at", "checks")


def _project(parser) -> None:
    """The project argument, or every registered project (C12 point 10)."""
    # Optional so --all-projects can stand in; run() requires exactly one of the two.
    parser.add_argument("project", nargs="?", help=t("audit.opt.project"))
    parser.add_argument("--all-projects", action="store_true", help=t("cli.levels.opt.all_projects"))


def _filters(parser) -> None:
    """The C12 filter options shared by every action."""
    _project(parser)
    parser.add_argument("--resource", action="append", default=[], metavar="PATH", help=t("cli.levels.opt.resource"))
    parser.add_argument("--key", action="append", default=[], metavar="KEY", help=t("cli.levels.opt.key"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("cli.scan.opt.locale"))
    parser.add_argument("--level", action="append", default=[], choices=LEVELS, help=t("cli.levels.opt.level"))
    parser.add_argument("--check", action="append", default=[], metavar="ID", help=t("cli.findings.opt.check"))
    parser.add_argument("--has-finding", action="store_true", help=t("cli.levels.opt.has_finding"))
    parser.add_argument("--source-changed", action="store_true", help=t("cli.levels.opt.source_changed"))
    parser.add_argument("--select", metavar="FILE", help=t("cli.levels.opt.select"))


def configure(parser) -> None:
    """``list``, ``detect``, ``preview`` and one subparser per C12 action."""
    actions = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    listing = actions.add_parser("list", help=t("cli.levels.list.help"))
    _filters(listing)
    listing.add_argument("--review-rows", action="store_true", help=t("cli.levels.opt.review_rows"))
    listing.add_argument("--format", choices=FORMATS, default="md", help=t("cli.findings.opt.format"))
    # UI plan 9.9: Review's approved and locked rows need their maker too; opt-in, it reads the history files.
    listing.add_argument("--made-by", dest="made_by", action="store_true", help=t("cli.levels.opt.made_by"))
    detect = actions.add_parser("detect", help=t("cli.levels.detect.help"))
    _project(detect)
    detect.add_argument("--apply", action="store_true", help=t("cli.levels.opt.apply"))
    preview = actions.add_parser("preview", help=t("cli.levels.preview.help"))
    _project(preview)
    preview.add_argument("--since", metavar="VERSION", help=t("cli.levels.opt.since"))
    # "extend" takes several values after one flag and also a repeated flag.
    for flag, metavar, key in (("--check", "ID", "cli.findings.opt.check"), ("--locale", "TAG", "cli.scan.opt.locale"),
                               ("--resource", "NAME", "cli.levels.opt.resource")):
        preview.add_argument(flag, action="extend", nargs="+", default=[], metavar=metavar, help=t(key))
    preview.add_argument("--format", choices=FORMATS, default="md", help=t("cli.findings.opt.format"))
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
        # Review's Approve names its action, so the Undo it offers can take back exactly that action. The editor's
        # quick fix names its Queue action the same way, so its Undo takes back exactly that one marking.
        if name in ("approve", "queue"):
            child.add_argument("--action-id", dest="action_id", metavar="ID", default=None,
                               help=t("cli.levels.opt.action_id"))
        # Fix (code review): Review said "Approved N texts." from the count it sent, although approve skips
        # some (an outdated level) and exits 0. With --json the command reports what it really wrote and skipped.
        child.add_argument("--json", action="store_true", help=t("cli.levels.opt.json_act"))
    broken = actions.add_parser("remove-broken", help=t("cli.levels.remove_broken.help"))
    _project(broken)
    broken.add_argument("--apply", action="store_true", help=t("cli.levels.opt.apply"))
    broken.add_argument("--json", action="store_true", help=t("cli.levels.opt.json_act"))
    broken.add_argument("--backup-root", metavar="DIR", type=Path, default=None, help=t("cli.levels.opt.backup_root"))
    removed = actions.add_parser("removals", help=t("cli.levels.removals.help"))
    _project(removed)
    removed.add_argument("--repeats", action="store_true", help=t("cli.levels.opt.repeats"))
    removed.add_argument("--format", choices=FORMATS, default="md", help=t("cli.findings.opt.format"))
    undo = actions.add_parser("undo", help=t("cli.levels.undo.help"))
    _project(undo)
    undo.add_argument("--action-id", dest="action_id", metavar="ID", required=True, help=t("cli.levels.opt.action_id"))
    undo.add_argument("--reason", default=None, help=t("cli.settings.opt.reason"))
    undo.add_argument("--json", action="store_true", help=t("cli.levels.opt.json"))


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


def _accepting(path: str | None) -> dict[tuple[str, str, str], frozenset[str]]:
    """The check ids each ``--select`` item names in ``"accept_findings": [ID, ...]`` (``_selection`` checked the file).

    Fix (code review): the item carried ``true`` and approve accepted every hard finding of the text, also old
    ones Review never showed on the row. The item now lists the check ids its row showed, and only those are
    accepted. A ``true`` from an older screen names no check, so it accepts nothing (the approval of a text
    with a hard finding is then skipped, as without the flag), never everything.
    """
    # No selection: nothing is accepted (a terminal approve keeps refusing a text with a hard finding).
    if path is None:
        return {}
    data = safe_read.read_json(Path(path), "levels._accepting", encoding="utf-8")
    out: dict[tuple[str, str, str], frozenset[str]] = {}
    for i in data:
        ids = i.get("accept_findings")
        # Only a list of check id strings counts: a stray true, string or number never accepts a finding.
        if isinstance(ids, list) and ids and all(isinstance(c, str) and c for c in ids):
            out[i["resource"], i["key"], i["locale"]] = frozenset(ids)
    return out


def _action_id(value: str | None) -> str:
    """The caller's action id (32 hex characters, as the tool makes them) or a new one; ValueError if malformed."""
    # None: the tool names the action itself, as before.
    if value is None:
        return uuid.uuid4().hex
    # A malformed id could collide with or hide another action's records.
    if len(value) != 32 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError(t("cli.levels.error.action_id", action_id=value))
    return value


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


def _print_csv(columns: tuple[str, ...], cells: list[dict]) -> None:
    """A header line and one CSV line per dict."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(cells)
    sys.stdout.write(out.getvalue())


def _print_table(columns: tuple[str, ...], cells: list[dict]) -> None:
    """A Markdown table with localized column heads."""
    head = [t(f"cli.levels.col.{c}") for c in columns]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(_md_cell(row[c]) for c in columns) + " |" for row in cells]
    sys.stdout.write("\n".join(lines) + "\n")


def _makers(loaded: list, found: list[tuple[str, lvl.Row]]) -> dict[tuple[str, str, str, str], dict]:
    """``{(project, resource, key, locale): {"engine", "model"}}`` for the listed rows (``--made-by``).

    The same reading as ``redo attention`` (``hub.redo.find.classify`` with
    no old caches): the newest history record that wrote exactly the current
    text names its maker. Each project's history files are read once.
    """
    # Imported on use: only --made-by needs the redo module.
    from hub.redo import find as redo_find  # noqa: PLC0415

    out: dict[tuple[str, str, str, str], dict] = {}
    for target, _config, _rows in loaded:
        mine = [row for name, row in found if name == target.name]
        for item in redo_find.classify(mine, target.root, ()):
            r = item.row
            out[(target.name, r.resource, r.key, r.locale)] = {"engine": item.engine, "model": item.model}
    return out


def _print_list(found: list[tuple[str, lvl.Row]], fmt: str, *, with_project: bool,
                review_only: bool = False, makers: dict | None = None) -> None:
    """``(project, row)`` pairs as Markdown (with per-level counts), CSV or JSON.

    The project column appears only for several projects, so the output of
    one project (read by the extension) keeps its shape. With *review_only*
    only the rows a review screen needs are printed; the JSON counts still
    cover every string passing the filters. *makers* (``--made-by``)
    adds ``engine`` and ``model`` to each JSON string; a row with no text gets
    ``unknown``, as in ``redo find``.
    """
    totals = lvl.counts(row for _, row in found)
    if review_only:
        # Fix: the whole list of a large project is tens of millions of characters, more than the
        # extension can take in, so its approved and locked texts never showed.
        kept = {id(row) for row in lvl.review_rows(row for _, row in found)}
        found = [pair for pair in found if id(pair[1]) in kept]
    rows = [row for _, row in found]
    extra = [{"project": name} if with_project else {} for name, _ in found]
    if makers is not None:
        for more, (name, row) in zip(extra, found):
            more.update(makers.get((name, row.resource, row.key, row.locale), {"engine": "unknown", "model": ""}))
    if fmt == "json":
        # Streamed: a whole large project's list built as one document went past the memory limit.
        _common.print_json_list({"counts": totals}, "strings",
                                ({**more, **row.as_dict()} for more, row in zip(extra, rows)))
        return
    columns = ("project", *COLUMNS) if with_project else COLUMNS
    cells = [{**more, **_cells(row)} for more, row in zip(extra, rows)]
    if fmt == "csv":
        _print_csv(columns, cells)
        return
    # An empty table would look like a rendering bug; say it in words.
    if not rows:
        print(t("cli.levels.none"))
        return
    _print_table(columns, cells)
    summary = ", ".join(f"{level} {n}" for level, n in lvl.counts(rows).items())
    print(t("cli.levels.counts", count=len(rows), summary=summary))


def _names(args, root: Path) -> list[str]:
    """The project arguments to work on: the one given, or every active registered project."""
    if not args.all_projects:
        return [args.project]
    # "active" is the registry's switch for taking part in scans and runs.
    names = [p.name for p in registry.load(root) if p.active]
    # An empty list would report success over nothing.
    if not names:
        raise LookupError(t("cli.levels.error.no_projects"))
    return names


def _load(name: str, root: Path):
    """``(target, config)`` of one project; raises for the caller to report."""
    target = _common.resolve_project(name, root)
    # A registered folder that is gone would otherwise read as a project with no strings.
    if not target.root.is_dir():
        raise AuditError(t("cli.levels.error.no_folder", project=target.name))
    return target, project_config.load(target.root, target.name, fallback=target.hub_config)


def _may_write(target: _common.Target, root: Path) -> str | None:
    """Why --apply may not write into this project, or None when it may (D30, contributor rule 3.1)."""
    from hub.write import approval  # noqa: PLC0415 - the shared write gate, loaded on use

    # The one gate every writing command shares (hub.write.approval): read only first (a read-only
    # project with an approval on record, saropa_lints, once had detect --apply write its levels.jsonl),
    # then a folder named by path (no recorded approval), then the approval itself. levels keeps its wording.
    reason = approval.write_refusal(target, root)
    keys = {approval.NOT_REGISTERED: "cli.levels.error.not_registered",
            approval.PROTECTED_FOLDER: "cli.levels.error.protected", approval.NOT_APPROVED: "cli.levels.error.not_approved"}
    return None if reason is None else t(keys[reason], project=target.name)


def _usage(args) -> str | None:
    """Why the project options are wrong, or None."""
    # Exactly one of the two: neither names nothing, both are ambiguous.
    if bool(args.project) == bool(args.all_projects):
        return t("cli.levels.error.project_or_all")
    # A selection lists strings without a project, so it cannot span projects.
    if args.all_projects and getattr(args, "select", None):
        return t("cli.levels.error.select_all")
    return None


def run(args) -> int:
    """Run one ``levels`` command; 0 done, 1 refused or unreadable, 2 usage (``preview``: see the module)."""
    root = _common.hub_root(args)
    problem = _usage(args)
    if problem:
        _common.err(problem)
        return _common.USAGE
    if args.action == "preview":
        return _preview(args, root)
    if args.action == "undo":
        return _undo(args, root)
    if args.action == "removals":
        return _removals(args, root)
    # The setting off: nothing is read or written (the screens ask after every check, so this stays cheap).
    if args.action == "remove-broken" and not rm.enabled(root):
        return _broken_off(args)
    name = args.project
    try:
        flt = _filter(args) if args.action not in ("detect", "remove-broken") else lvl.Filter()
        loaded = []
        # Owner report (contacts): one unreadable language file stopped Review for every language. Such a file is
        # left out (its language has no rows) and named in the languages_skipped cause below, never hidden.
        unreadable: list = []
        # Everything is read before anything is printed or written.
        for name in _names(args, root):
            target, config = _load(name, root)
            # This run's hub folder: a read-only project's accepted findings are kept there.
            # One progress line per language file: Review's second step reads every one of them (owner report 2026-12-10).
            loaded.append((target, config, lvl.collect(target.root, config, hub=root, unreadable=unreadable,
                                                       on_file=_common.language_progress(config))))
    except (LookupError, registry.RegistryError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    except ValueError as exc:
        # ConfigError is a ValueError too; both name what to fix.
        if isinstance(exc, project_config.ConfigError):
            _common.err(t("audit.error.config", project=name, detail="; ".join(exc.problems)))
            return _common.FAILED
        _common.err(str(exc))
        return _common.USAGE
    except (AuditError, StoreReadError) as exc:
        _common.err(t("audit.error.unreadable", project=name, detail=str(exc)))
        return _common.FAILED
    # The screens word it with the fix (Remove Duplicate Texts or Open File); a console reader gets the same on stderr.
    skipped = causes.skipped_rows(unreadable)
    causes.report_skipped(skipped)
    for row in skipped:
        print(t("cli.levels.unreadable", locale=row["locale"], file=row["file"], detail=row["detail"]), file=sys.stderr)
    if args.action == "list":
        found = [(target.name, row) for target, _, rows in loaded for row in lvl.select(rows, flt)]
        # The makers are only worth reading for the JSON the Review screen parses. With --review-rows only
        # the printed rows are looked up, so a large project does not read every text's history for nothing.
        makers = None
        if getattr(args, "made_by", False) and args.format == "json":
            shown = found
            if args.review_rows:
                kept = {id(row) for row in lvl.review_rows(row for _, row in found)}
                shown = [pair for pair in found if id(pair[1]) in kept]
            makers = _makers(loaded, shown)
        _print_list(found, args.format, with_project=args.all_projects, review_only=args.review_rows,
                    makers=makers)
        return _common.OK
    if args.action == "detect":
        return _detect(args, root, loaded)
    if args.action == "remove-broken":
        return _remove_broken(args, root, loaded)
    return _act(args, root, flt, loaded)


def _skip_item(project: str, row: lvl.Row, why: str, code: str) -> dict:
    """One skipped or refused text of ``--json``: its identity, the screen's code, the console sentence, its problems."""
    return {"project": project, "resource": row.resource, "key": row.key, "locale": row.locale, "code": code,
            "reason": why, "checks": list(row.findings)}


def _act(args, root: Path, flt: lvl.Filter, loaded: list) -> int:
    """One C12 action over the loaded projects: counts first, then writes with --apply.

    With ``--json`` the console lines go to stderr and stdout carries one document of what was really done::

        {"ok", "applied", "action", "action_id", "written", "levels", "accepted",
         "skipped": [{project, resource, key, locale, code, reason, checks}], "refused": [...], "problems": [...]}

    ``written`` counts texts that changed (a level record or, for an approved text, a new acceptance);
    ``skipped`` are texts the plan left alone and ``refused`` those refused at write time, each with a code of
    ``lvl.SKIP_CODES``. Fix (code review): Review said "Approved N texts." and offered Undo from the count it
    sent, although approve skips (an outdated level) and still exits 0, and offered no Undo after a partly
    refused approve that had written other texts. It now words both from this document.
    """
    as_json = getattr(args, "json", False)
    # The console lines stay available beside the document: on stderr, so stdout is one JSON value.
    say = (lambda line: print(line, file=sys.stderr)) if as_json else print
    try:
        # One id over every project: one action of the owner (C12 bulk row). Review's Approve names it.
        action_id = _action_id(getattr(args, "action_id", None))
        # Approve of Review's newer-check texts accepts the findings their rows showed (select accept_findings).
        accept = _accepting(args.select) if args.action == "approve" else {}
    except (OSError, ValueError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    plans = []
    for target, config, rows in loaded:
        chosen = lvl.select(rows, flt)
        # Rows named for acceptance are planned without the named findings; approved ones only get the acceptance.
        chosen, accept_only = lvl.lift_accepted(chosen, accept) if accept else (chosen, [])
        plans.append((target, config, lvl.plan(args.action, chosen, reason=args.reason,
                                               include_translated=getattr(args, "include_translated", False)),
                      accept_only))
    # The count comes first, always (C12: every bulk action shows it before applying). A text whose findings
    # alone are accepted changes too, so it is counted.
    say(t("cli.levels.plan", action=args.action, change=sum(len(p.changes) + len(o) for _, _, p, o in plans),
          skip=sum(len(p.skipped) for _, _, p, _ in plans)))
    skipped: list[dict] = []
    for target, _, the_plan, accept_only in plans:
        if args.all_projects:
            say(t("cli.levels.project", project=target.name, change=len(the_plan.changes) + len(accept_only),
                  skip=len(the_plan.skipped)))
        for row, why in the_plan.skipped:
            say(t("cli.levels.skipped", name=row.key, locale=row.locale, reason=why))
            skipped.append(_skip_item(target.name, row, why, lvl.skip_code(row)))
    report = {"ok": True, "applied": False, "action": args.action, "action_id": action_id, "written": 0,
              "levels": 0, "accepted": 0, "skipped": skipped, "refused": [], "problems": []}
    if not args.apply:
        say(t("cli.levels.dry_run"))
        # A preview writes nothing; the document still lists what would be skipped.
        if as_json:
            _common.print_json(report)
        return _common.OK
    from hub.write.commit import (
        ProjectRef,  # noqa: PLC0415 - the write path loads only for --apply
    )

    backup_root = args.backup_root or root / BACKUPS_FOLDER
    code, done, refused, attempted = _common.OK, 0, [], False
    for target, config, the_plan, accept_only in plans:
        # Across projects, one with nothing to change needs no approval and no warning.
        if args.all_projects and not the_plan.changes:
            continue
        blocked = _may_write(target, root)
        if blocked:
            _common.err(blocked)
            report["problems"].append(blocked)
            # Every text of a refused project is refused, so the screen never counts it as written.
            report["refused"] += [_skip_item(target.name, row, blocked, "refused")
                                  for row in [*the_plan.changes, *accept_only]]
            code = _common.FAILED
            continue
        # Nothing to approve and nothing to accept: nothing is written.
        if not the_plan.changes and not accept_only:
            continue
        project = ProjectRef(config.name, target.root, config, backup_root)
        outcome = lvl.apply(the_plan, project, reason=args.reason, action_id=action_id)
        attempted = True
        done += len(outcome.done)
        report["levels"] += len(outcome.done)
        refused += outcome.refused
        report["refused"] += [_skip_item(target.name, row, why, "refused") for row, why in outcome.refused]
        if accept:
            # Only texts whose approval went through (or that were approved already) get their findings accepted,
            # so a refused approval leaves the text in the newer-check list as it was.
            approved = [row for row in outcome.done if (row.resource, row.key, row.locale) in accept] + accept_only
            try:
                changed = lvl.accept_findings(target.root, config, approved, accept, reason=args.reason,
                                              action_id=action_id)
                # An approved text counts only when something of it was accepted now; else nothing changed.
                fresh = [row for row in accept_only if (row.resource, row.key, row.locale) in changed]
                done += len(fresh)
                report["accepted"] += len(fresh)
                report["skipped"] += [_skip_item(target.name, row, t("cli.levels.already_accepted"), "already")
                                      for row in accept_only if (row.resource, row.key, row.locale) not in changed]
            except (AuditError, StoreReadError, OSError, ValueError) as exc:
                # The approvals stand; the acceptance is reported, never half-claimed as done.
                problem = t("audit.error.unreadable", project=target.name, detail=str(exc))
                _common.err(problem)
                report["problems"].append(problem)
                code = _common.FAILED
    # No line when nothing was attempted (no change, or every project refused).
    if attempted:
        say(t("cli.levels.applied", done=done, refused=len(refused), action_id=action_id))
        for row, why in refused:
            _common.err(t("cli.levels.skipped", name=row.key, locale=row.locale, reason=why))
    result = _common.FAILED if refused else code
    if as_json:
        report.update(ok=result == _common.OK, applied=True, written=done)
        _common.print_json(report)
    return result


def _undo(args, root: Path) -> int:
    """``levels undo``: take back one approve action (levels and accepted findings); JSON for Review's Undo.

    With ``--json`` the answer is ``{"ok": true, "levels": N, "findings": M}``, or ``{"ok": false,
    "refused_reason": CODE, "reason": SENTENCE}`` for a refusal for good (the shared Undo's command contract,
    extension/src/screens/undo.ts): ``unknown``, ``already`` or ``changed``.
    """
    # One project only: an action id is per owner click, and the screen names its project.
    if args.all_projects:
        _common.err(t("cli.levels.error.undo_one"))
        return _common.USAGE
    try:
        action_id = _action_id(args.action_id)
        target, config = _load(args.project, root)
    except (LookupError, registry.RegistryError, ValueError, AuditError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    # The undo writes the project's history files, so the same write gate as the action applies.
    blocked = _may_write(target, root)
    if blocked:
        _common.err(blocked)
        return _common.FAILED
    try:
        # The settings name each file's format, so an undone approval also clears saropa.com's "reviewed".
        levels_done, findings = lvl.undo_action(target.root, action_id, reason=args.reason or "undo", config=config)
    except lvl.UndoRefused as exc:
        # Refused for good: the sentence says why; the code lets the screen word it and drop the button.
        if args.json:
            _common.print_json({"ok": False, "refused_reason": exc.code, "reason": str(exc)})
        else:
            print(str(exc))
        return _common.FAILED
    except (StoreReadError, OSError, ValueError) as exc:
        # An unreadable history is reported; nothing is guessed.
        _common.err(t("audit.error.unreadable", project=target.name, detail=str(exc)))
        return _common.FAILED
    if args.json:
        _common.print_json({"ok": True, "levels": levels_done, "findings": findings})
    else:
        print(t("cli.levels.undo.done", levels=levels_done, findings=findings))
    return _common.OK


def _detect(args, root: Path, loaded: list) -> int:
    """Source-change detection: count, then mark outdated with --apply."""
    results = [(target, *lvl.detect_outdated(rows)) for target, _, rows in loaded]
    print(t("cli.levels.detect.found", changed=sum(len(changed) for _, changed, _ in results),
            unknown=sum(unknown for _, _, unknown in results)))
    for target, changed, _ in results:
        if args.all_projects and changed:
            print(t("cli.levels.detect.project", project=target.name, changed=len(changed)))
        for row in changed:
            print(t("cli.levels.detect.line", name=row.key, locale=row.locale, level=row.level))
    if not args.apply:
        print(t("cli.levels.dry_run"))
        return _common.OK
    action_id = uuid.uuid4().hex
    code, done, refused, attempted = _common.OK, 0, 0, False
    for target, changed, _ in results:
        # Nothing changed: nothing to write, so no approval is needed either.
        if not changed:
            continue
        blocked = _may_write(target, root)
        if blocked:
            _common.err(blocked)
            code = _common.FAILED
            continue
        outcome = lvl.mark_outdated(changed, LevelStore.for_project(target.root), action_id=action_id)
        attempted = True
        done += len(outcome.done)
        refused += len(outcome.refused)
    if attempted:
        print(t("cli.levels.applied", done=done, refused=refused, action_id=action_id))
    return _common.FAILED if refused else code


def _preview(args, root: Path) -> int:
    """``levels preview``: read every project, then print totals and rows; writes nothing."""
    try:
        checks = lvl.preview_checks(args.since, args.check)
    except ValueError as exc:
        _common.err(str(exc))
        return _common.USAGE
    name = args.project
    found: list[tuple[str, lvl.PreviewRow]] = []
    read = 0
    try:
        for name in _names(args, root):
            target, config = _load(name, root)
            # As levels list: one progress line per language file, so Review's preview step shows how far it is.
            rows, files = lvl.preview(target.root, config, checks, locales=args.locale, resources=args.resource,
                                      on_file=_common.language_progress(config))
            # No locale file at all is a broken setup, not a pass (as in the gate).
            if not files and not (args.locale or args.resource):
                raise AuditError(t("cli.levels.error.no_files"))
            read += files
            found += [(target.name, row) for row in rows]
    except project_config.ConfigError as exc:
        _common.err(t("audit.error.config", project=name, detail="; ".join(exc.problems)))
        return _common.USAGE
    except (LookupError, registry.RegistryError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    except (AuditError, StoreReadError, OSError, ValueError) as exc:
        # BaselineError is a ValueError; nothing unreadable may read as "no findings".
        _common.err(t("audit.error.unreadable", project=name, detail=str(exc)))
        return _common.USAGE
    # A mistyped --locale or --resource must not look like a clean result.
    if not read:
        _common.err(t("cli.levels.error.no_match"))
        return _common.USAGE
    _print_preview(found, checks, args)
    return _common.FAILED if found else _common.OK


def _preview_cells(name: str, row: lvl.PreviewRow) -> dict:
    """One preview row as text."""
    return {"project": name, "resource": row.resource, "key": row.key, "locale": row.locale, "level": row.level,
            "recorded": "yes" if row.recorded else "no", "tier": row.tier, "findings": " ".join(row.checks),
            "detail": "; ".join(row.details), "effects": " ".join(row.effects)}


def _print_preview(found: list, checks: tuple[str, ...], args) -> None:
    """Totals per check, locale and effect first, then the rows."""
    totals = lvl.preview_totals([row for _, row in found], checks)
    # Said out loud (stderr, so csv and json stay clean): an empty check list
    # would otherwise look like a clean project.
    if not checks:
        since = args.since or str(int(VALIDATOR_VERSION) - 1)
        _common.err(t("cli.levels.preview.no_checks", version=since))
    if args.format == "json":
        _common.print_json({
            "validator_version": VALIDATOR_VERSION, "checks": list(checks), "totals": totals,
            "rows": [{"project": name, "resource": r.resource, "key": r.key, "locale": r.locale,
                      "level": r.level, "recorded": r.recorded, "tier": r.tier or None,
                      "checks": list(r.checks), "details": list(r.details), "effects": list(r.effects),
                      "english": r.english, "value": r.value}
                     for name, r in found]})
        return
    total_cells = [{"total": group, "name": item, "strings": count}
                   for group, counted in totals.items() for item, count in counted.items()]
    cells = [_preview_cells(name, row) for name, row in found]
    if args.format == "csv":
        # Two blocks, each with its own header, separated by one empty line.
        _print_csv(TOTAL_COLUMNS, total_cells)
        sys.stdout.write("\n")
        _print_csv(PREVIEW_COLUMNS, cells)
        return
    # An empty table would look like a rendering bug; say it in words.
    if not found:
        print(t("cli.levels.preview.none"))
        return
    _print_table(TOTAL_COLUMNS, total_cells)
    sys.stdout.write("\n")
    _print_table(PREVIEW_COLUMNS, cells)
    print(t("cli.levels.preview.count", count=len(found)))


def _broken_off(args) -> int:
    """``remove-broken`` with the setting off: say so, touch nothing."""
    if args.json:
        _common.print_json({"ok": True, "enabled": False, "applied": False, "action_id": None, "found": 0,
                            "removed": 0, "left": [], "refused": [], "problems": []})
    else:
        print(t("cli.levels.remove_broken.off"))
    return _common.OK


def _remove_broken(args, root: Path, loaded: list) -> int:
    """``remove-broken`` with the setting on: count, then remove with ``--apply`` (approved projects only).

    ``--json`` prints one document on stdout (console lines go to stderr)::

        {"ok", "enabled": true, "applied", "action_id", "found", "removed",
         "left": [{project, resource, key, locale, code, reason, checks}], "refused": [...], "problems": [...]}

    ``left`` are broken texts the setting never removes (approved, outdated, blocked or protected), so a
    screen can say why they are still there; ``refused`` were refused at write time.
    """
    from hub.audit import remove_broken  # noqa: PLC0415 - loaded only with the setting on
    from hub.memory.protected import ProtectedStore  # noqa: PLC0415

    say = (lambda line: print(line, file=sys.stderr)) if args.json else print
    plans = []
    for target, config, rows in loaded:
        take, left = remove_broken.candidates(rows, ProtectedStore.for_project(target.root))
        plans.append((target, config, take, left))
    found = sum(len(take) for _, _, take, _ in plans)
    say(t("cli.levels.remove_broken.found", count=found))
    report = {"ok": True, "enabled": True, "applied": False, "action_id": None, "found": found, "removed": 0,
              "left": [_skip_item(target.name, row, why, "left") for target, _, _, left in plans for row, why in left],
              "refused": [], "problems": []}
    if not args.apply:
        say(t("cli.levels.dry_run"))
        if args.json:
            _common.print_json(report)
        return _common.OK
    from hub.write.commit import ProjectRef  # noqa: PLC0415 - the write path loads only for --apply

    backup_root = args.backup_root or root / BACKUPS_FOLDER
    action_id = remove_broken.new_action_id()
    code = _common.OK
    for target, config, take, _ in plans:
        # Nothing broken: nothing to write, so no approval is needed either.
        if not take:
            continue
        blocked = _may_write(target, root)
        if blocked:
            _common.err(blocked)
            report["problems"].append(blocked)
            report["refused"] += [_skip_item(target.name, row, blocked, "refused") for row in take]
            code = _common.FAILED
            continue
        outcome = remove_broken.remove(take, ProjectRef(config.name, target.root, config, backup_root),
                                       action_id=action_id)
        report["removed"] += len(outcome.done)
        report["refused"] += [_skip_item(target.name, row, why, "refused") for row, why in outcome.refused]
        for row, why in outcome.refused:
            _common.err(t("cli.levels.skipped", name=row.key, locale=row.locale, reason=why))
    say(t("cli.levels.remove_broken.done", removed=report["removed"], refused=len(report["refused"]),
          action_id=action_id))
    result = _common.FAILED if report["refused"] else code
    if args.json:
        report.update(ok=result == _common.OK, applied=True, action_id=action_id)
        _common.print_json(report)
    return result


def _removals(args, root: Path) -> int:
    """``removals``: every removed text per language with its count; reads only."""
    found: list[tuple[str, rm.Removal]] = []
    name = args.project
    try:
        for name in _names(args, root):
            target, _config = _load(name, root)
            found += [(target.name, r) for r in rm.of_project(target.root) if r.repeat or not args.repeats]
    except (LookupError, registry.RegistryError, ValueError) as exc:
        _common.err(str(exc))
        return _common.USAGE
    except (AuditError, StoreReadError, OSError) as exc:
        # A damaged history is never read as "nothing removed".
        _common.err(t("audit.error.unreadable", project=name, detail=str(exc)))
        return _common.FAILED
    with_project = args.all_projects
    if args.format == "json":
        _common.print_json({"repeat_at": rm.REPEAT_AT, "removals": [
            {**({"project": p} if with_project else {}), **r.as_dict()} for p, r in found]})
        return _common.OK
    columns = ("project", *REMOVAL_COLUMNS) if with_project else REMOVAL_COLUMNS
    cells = [{"project": p, "resource": r.resource, "key": r.key, "locale": r.locale, "count": r.count,
              "by_setting": r.by_setting, "last_at": r.last_at, "checks": " ".join(r.checks)} for p, r in found]
    if args.format == "csv":
        _print_csv(columns, cells)
        return _common.OK
    if not found:
        print(t("cli.levels.removals.none"))
        return _common.OK
    _print_table(columns, cells)
    print(t("cli.levels.removals.count", count=len(found), repeats=sum(1 for _, r in found if r.repeat)))
    return _common.OK
