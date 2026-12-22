"""``findings list`` and ``findings qa``: audit findings and the QA queue (WS07 task 5, plan 8.4, R16).

``findings list [--audit FILE] [--project p] [--severity hard|soft]
[--check id] [--locale l] [--format md|csv|json]``. Default input: the
newest audit file in the hub's ``audits`` folder. Output order is fixed
(project, locale, resource, key, check) so snapshots and diffs are stable.

``findings qa [--queue DIR] [--audit FILE] [--ledger FILE] [--project p]
[--status s] [--qa-status s] [--category c] [--format md|csv|json]`` lists
the reports of ``bugs/qa_queue/`` as QA items (``hub.audit.qa_queue``) with
counts, each linked to the configuration checks that detect it, given a
tool status from its project's newest audit and its lifecycle status
(open, closed, reopened) from the ledger. Read only.

``findings qa-close [--queue DIR] [--audit FILE] [--ledger FILE] [--project
p] [--dry-run] [--format md|json]`` applies the lifecycle
(``hub.audit.qa_ledger``): closes each report whose linked checks all ran
and passed, reopens a closed one whose check fires again, and writes the
ledger. It never edits, moves or deletes a report and opens no project.

``findings accept <folder> (--all | --select FILE) --reason R [--format md|json]``
dismisses the project check's "suspicious short label" warnings, one or all
of them (``hub.health.labels``); with ``--check text.outdated`` its outdated
warnings instead (``hub.health.outdated``); ``findings unaccept`` with the same options
undoes it. A dismissal holds for the exact translated text only. ``--select``
takes a JSON list of ``{"resource", "key", "locale"}``.

``--kind english_left|garbage|short_label`` is the bulk "keep as is" for a whole rule code
(Problems tab: Keep All): it records "It's Fine" (the same ``protected.jsonl`` records
``set --accept-finding`` writes) for every validator finding of that kind, each text with its own
check ids, optionally narrowed by ``--locale``. Parking (``hub.translate.parking``) is not used: a
park is written by a run for a text it did NOT write, and has no record that reverses it, while
these texts are already in the files and need the reversible keep. ``unaccept --check ID --select
FILE`` is the Undo (each result item names its ``check``); no translation file changes either way. ``<folder>`` is a
registered project name or a folder. The records of a read-only project go
to the tool's data folder, which needs no approval; any other project's
records are its own file, so they are written only when it is named by its
registered name and the owner approved changes to it (``hub.write.approval``).
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

from hub import audit as _audit
from hub.audit import qa_ledger, qa_queue
from hub.health import catalogs, labels, outdated
from hub.health import kinds as health_kinds
from hub.health import project as health_project
from hub.memory import StoreReadError
from hub.memory._common import StringId
from hub.l10n import t
from hub.project_config._io import JsonFileError
from hub.settings import paths, registry
from hub.write import file_undo
from hub.write.backup import BackupError, default_root

from . import _common
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

NAME = "findings"
HELP = "cli.findings.help"
FORMATS = ("md", "csv", "json")
SEVERITIES = ("hard", "soft")
# Output columns: the C5 finding fields with the project first.
COLUMNS = ("project", *_audit.c5.FINDING_FIELDS)
# ``findings qa`` columns as machine ids (CSV header); the Markdown table
# shows a shorter set with translated headings (QA_MD_COLUMNS).
QA_COLUMNS = ("id", "project", "category", "kind", "severity", "report_status", "qa_status", "tool_status",
              "checks", "unchecked_refs", "unrun", "refs", "evidence", "audit", "title", "file", "parsed",
              "problems")
QA_MD_COLUMNS = ("id", "project", "category", "severity", "qa_status", "tool_status", "checks")
CLOSE_FORMATS = ("md", "json")


def configure(parser) -> None:
    """``findings list`` and its filters."""
    actions = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    listing = actions.add_parser("list", help=t("cli.findings.list.help"))
    listing.add_argument("--audit", metavar="FILE", help=t("cli.findings.opt.audit"))
    listing.add_argument("--project", action="append", default=[], metavar="NAME", help=t("cli.scan.opt.project"))
    listing.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("cli.scan.opt.locale"))
    listing.add_argument("--severity", choices=SEVERITIES, help=t("cli.findings.opt.severity"))
    listing.add_argument("--check", action="append", default=[], metavar="ID", help=t("cli.findings.opt.check"))
    listing.add_argument("--format", choices=FORMATS, default="md", help=t("cli.findings.opt.format"))
    # QA queue intake (R16): the bugs/qa_queue reports as tracked QA items.
    qa = actions.add_parser("qa", help=t("cli.findings.qa.help"))
    qa.add_argument("--queue", metavar="DIR", help=t("cli.findings.qa.opt.queue"))
    qa.add_argument("--audit", metavar="FILE", help=t("cli.findings.opt.audit"))
    qa.add_argument("--project", action="append", default=[], metavar="NAME", help=t("cli.scan.opt.project"))
    qa.add_argument("--status", action="append", default=[], choices=qa_queue.TOOL_STATUSES,
                    help=t("cli.findings.qa.opt.status"))
    qa.add_argument("--category", action="append", default=[], metavar="AREA",
                    help=t("cli.findings.qa.opt.category"))
    qa.add_argument("--ledger", metavar="FILE", help=t("cli.findings.qa.opt.ledger"))
    qa.add_argument("--qa-status", action="append", default=[], choices=qa_queue.QA_STATUSES,
                    help=t("cli.findings.qa.opt.qa_status"))
    qa.add_argument("--format", choices=FORMATS, default="md", help=t("cli.findings.opt.format"))
    # The QA engine's close step (R16): the only writer of the ledger.
    close = actions.add_parser("qa-close", help=t("cli.findings.qa_close.help"))
    close.add_argument("--queue", metavar="DIR", help=t("cli.findings.qa.opt.queue"))
    close.add_argument("--audit", metavar="FILE", help=t("cli.findings.opt.audit"))
    close.add_argument("--ledger", metavar="FILE", help=t("cli.findings.qa.opt.ledger"))
    close.add_argument("--project", action="append", default=[], metavar="NAME", help=t("cli.scan.opt.project"))
    close.add_argument("--dry-run", action="store_true", help=t("cli.findings.qa_close.opt.dry_run"))
    close.add_argument("--format", choices=CLOSE_FORMATS, default="md", help=t("cli.findings.opt.format"))
    # Dismissing the short-label warnings of the project check, and the undo.
    for name in ("accept", "unaccept"):
        child = actions.add_parser(name, help=t(f"cli.findings.{name}.help"))
        child.add_argument("folder", help=t("cli.findings.accept.opt.folder"))
        which = child.add_mutually_exclusive_group(required=True)
        which.add_argument("--all", dest="every", action="store_true", help=t("cli.findings.accept.opt.all"))
        which.add_argument("--select", metavar="FILE", help=t("cli.findings.accept.opt.select"))
        # The old-check warnings with a check id of their own: short labels and outdated texts.
        # Any check id is allowed: the two own ids pick the old-check warnings, any other id is the validator finding an
        # Undo takes back (the bulk keep records each text's own ids). None means the short-label default (run_dismiss).
        child.add_argument("--check", default=None, metavar="ID", help=t("cli.findings.accept.opt.check"))
        # Bulk "keep as is" for a whole rule code: every validator finding of that kind (english_left, garbage); short_label
        # is the old default under its kind name. One language or several narrow it (the Problems tab's per-language card).
        child.add_argument("--kind", choices=(health_kinds.ENGLISH, health_kinds.GARBAGE, health_kinds.SHORT_LABEL),
                           default=None, help=t("cli.findings.accept.opt.kind"))
        child.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("cli.findings.accept.opt.locale"))
        child.add_argument("--reason", default=None, help=t("cli.settings.opt.reason"))
        child.add_argument("--format", choices=CLOSE_FORMATS, default="md", help=t("cli.findings.opt.format"))


def select(doc: dict, *, projects=(), locales=(), severity=None, checks=()) -> list[dict]:
    """Findings of *doc* that pass every filter, each with its project name, in a fixed order."""
    rows = []
    for project in doc["projects"]:
        # An empty filter means every value passes.
        if projects and project["name"] not in projects:
            continue
        for item in project["findings"]:
            if locales and item["locale"] not in locales:
                continue
            if severity and item["severity"] != severity:
                continue
            if checks and item["check_id"] not in checks:
                continue
            rows.append({"project": project["name"], **item})
    rows.sort(key=lambda r: (r["project"], r["locale"], r["resource"], r["key"], r["check_id"], r["detail"]))
    return rows


def _md_cell(text: str) -> str:
    """Text safe inside one Markdown table cell (pipes escaped, line breaks shown as \\n)."""
    return str(text).replace("\\", "\\\\").replace("|", "\\|").replace("\r", "\\r").replace("\n", "\\n")


def as_markdown(rows: list[dict]) -> str:
    """A Markdown table, or one line saying there are no findings."""
    # An empty table would look like a rendering bug; say it in words.
    if not rows:
        return t("cli.findings.none") + "\n"
    head = [t(f"cli.findings.col.{c}") for c in COLUMNS]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(_md_cell(r[c]) for c in COLUMNS) + " |" for r in rows]
    return "\n".join(lines) + "\n" + t("cli.findings.count", count=len(rows)) + "\n"


def as_csv(rows: list[dict]) -> str:
    """CSV with stable English column ids (machine format, not translated)."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows({c: r[c] for c in COLUMNS} for r in rows)
    return out.getvalue()


def run(args) -> int:
    """Dispatch the ``findings`` action."""
    # Each action has its own exit-code rules, so each has its own function.
    if args.action == "qa":
        return run_qa(args)
    if args.action == "qa-close":
        return run_qa_close(args)
    if args.action in ("accept", "unaccept"):
        return run_dismiss(args)
    return run_list(args)


def _selected(path: str) -> set[tuple[str, str, str]]:
    """The identities of a ``--select`` file; ValueError when it is not a list of them."""
    data = safe_read.read_json(Path(path), "findings._selected", encoding="utf-8")
    if not isinstance(data, list) or not all(
            isinstance(i, dict) and all(isinstance(i.get(f), str) for f in ("resource", "key", "locale"))
            for i in data):
        raise ValueError("expected a list of {resource, key, locale}")
    return {(i["resource"], i["key"], i["locale"]) for i in data}


def run_dismiss(args) -> int:
    """``accept`` / ``unaccept``: 0 done, 1 unreadable project or store, 2 usage."""
    accepting = args.action == "accept"
    # Plan 3.11: an override without a reason is refused before anything runs.
    if accepting and not (args.reason and args.reason.strip()):
        _common.err(t("write.set.reason_needed"))
        return _common.USAGE
    hub = _common.hub_root(args)
    folder = Path(args.folder)
    # A read-only folder keeps its records in the tool's data folder: no approval, no registration needed.
    if not (folder.is_dir() and labels.is_protected_project(folder)):
        try:
            target = _common.resolve_project(args.folder, hub)
        except (LookupError, registry.RegistryError) as exc:
            _common.err(str(exc))
            return _common.USAGE
        folder = Path(target.root)
        # Fix: the records went into the project's own protected.jsonl whatever its approval. A
        # project that is not read only is now written only when named by its registered name and
        # approved (hub.write.approval); a read-only one reached by name still uses the tool's store.
        if not labels.is_protected_project(folder):
            refusal = _common.write_refusal(target, hub)
            if refusal:
                _common.err(refusal)
                return _common.USAGE
    try:
        wanted = None if args.every else _selected(args.select)
    except (OSError, ValueError) as exc:
        _common.err(t("cli.levels.error.select", detail=str(exc)))
        return _common.USAGE
    # The check to record: a kind names the whole rule code (validator findings); short_label is its old-check id.
    check = args.check
    kind = args.kind
    if kind in health_kinds.OWN_CHECKS:
        check, kind = health_kinds.OWN_CHECKS[kind], None
    if kind is None and check is None:
        check = health_kinds.LABEL_CHECK
    locales = frozenset(args.locale)
    try:
        # The same detection and judging as the project check, so the same texts are meant.
        found = health_project.find(hub, folder)
        if found.config is None:
            _common.err(t("cli.findings.accept.no_config"))
            return _common.USAGE
        own = next((k for k, c in health_kinds.OWN_CHECKS.items() if c == check), None) if kind is None else None
        # Outdated warnings need the check's record of each translation (health.outdated).
        history = outdated.load(hub, found.folder) if own == health_kinds.OUTDATED else None
        judged = catalogs.read(found.folder, found.config, previous={}, incremental=False, history=history)
        store = labels.dismissal_store(found.folder, hub)
        if own:
            warned = labels.of(judged, own)
            chosen = [(x, check) for x in warned if (wanted is None or (x.resource, x.key, x.locale) in wanted)
                      and (not locales or x.locale in locales)]
        else:
            # Validator findings: each text keeps its own check ids (kind), or the one id an Undo names (check).
            chosen = [(k.label, k.check) for k in labels.findings_of(judged, kind=kind, check=check, locales=locales)
                      if wanted is None or (k.label.resource, k.label.key, k.label.locale) in wanted]
        done: list[tuple[StringId, str, str]] = []
        backup_run = None
        # Keep All (a whole kind) first copies protected.jsonl into a run backup, the same whole-file backup and Undo
        # the manifest write and handover use (``restore <project> --run ID --apply``). No copy, no write (invariant 4).
        # The per-text Undo (unaccept by check id) keeps working; this one also covers a damaged or edited file.
        if accepting and kind is not None and chosen:
            try:
                backup_root = Path(args.backup_root) if getattr(args, "backup_root", None) else default_root()
                try:
                    # The store lives inside the project, or in the tool's own folder for a read-only project.
                    relative = [store.path.resolve().relative_to(Path(found.folder).resolve()).as_posix()]
                    outside = None
                except ValueError:
                    relative, outside = [], {"protected": store.path}
                run = file_undo.start(backup_root, found.name, Path(found.folder), relative, "keep-all", outside)
            except (BackupError, OSError) as exc:
                _common.err(t("cli.findings.accept.error.backup", error=str(exc)))
                return _common.FAILED
            backup_run = run.run_id
        # One append per check id: accept_many/unaccept_many take one id, and re-reading the file per text would be slow.
        for each in sorted({c for _x, c in chosen}):
            pairs = [(x.sid, x.value) for x, c in chosen if c == each]
            if accepting:
                moved = store.accept_many(pairs, each, args.reason, "owner")
            else:
                moved = store.unaccept_many(pairs, each, "owner")
            done += [(sid, value, each) for sid, value in moved]
        if backup_run is not None:
            try:
                # Records what the run left, so the restore refuses when a later change owns the file.
                file_undo.finish(run)
            except BackupError as exc:
                # The keep itself is written and its per-text Undo works; only the whole-file Undo is unavailable.
                _common.err(t("cli.findings.accept.error.no_undo", error=str(exc)))
                backup_run = None
    except (catalogs.ReadError, StoreReadError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.config.error", error=str(exc)))
        return _common.FAILED
    summary = t(f"cli.findings.{args.action}.done" if kind is None else f"cli.findings.{args.action}.done_kind",
                count=len(done))
    if args.format == "json":
        # ``check`` stays the one id of an old-check or Undo run (null for a whole kind); each item names its own id
        # (additive to dismiss.v1) so a mixed Undo takes each record back with the id it was made with.
        _common.print_json({"schema": "dismiss.v1", "action": args.action, "check": check, "kind": kind,
                            "count": len(done), "backup_run": backup_run,
                            "stored": "tool" if labels.is_protected_project(found.folder) else "project",
                            "items": [{"resource": sid.resource, "key": sid.key, "locale": sid.locale, "check": each}
                                      for sid, _value, each in done],
                            "summary": summary})
    else:
        sys.stdout.write(summary + "\n")
    return _common.OK


def run_list(args) -> int:
    """List findings; 0 on success, 1 when the audit file is damaged, 2 when there is none."""
    root = _common.hub_root(args)
    path = Path(args.audit) if args.audit else _audit.latest_audit(paths.audits_folder(root))
    # Nothing to list yet: point at the command that makes the file.
    if path is None:
        _common.err(t("cli.findings.no_audit"))
        return _common.USAGE
    try:
        doc = _audit.c5.read(path)
    except (_audit.C5Error, JsonFileError) as exc:
        _common.err(t("cli.findings.bad_audit", detail=str(exc)))
        return _common.FAILED
    rows = select(doc, projects=set(args.project), locales=set(args.locale), severity=args.severity,
                  checks=set(args.check))
    if args.format == "json":
        _common.print_json(rows)
    elif args.format == "csv":
        sys.stdout.write(as_csv(rows))
    else:
        sys.stdout.write(as_markdown(rows))
    return _common.OK


def _qa_cell(row: dict, column: str) -> str:
    """One QA value as text: lists joined with ", ", the tool status as its translated label."""
    value = row[column]
    # The status id is for machines; people read the catalog label.
    if column == "tool_status":
        return t(f"cli.findings.qa.status.{value}")
    if column == "qa_status":
        return t(f"cli.findings.qa.state.{value}")
    if isinstance(value, list):
        return ", ".join(value)
    return str(value)


def qa_summary(totals: dict) -> str:
    """The count lines under the QA table: total, parsed, linked, then one line per tool status."""
    lines = [t("cli.findings.qa.count", total=totals["total"], parsed=totals["parsed"],
               linked=totals["linked"], no_check=totals["by_status"][qa_queue.NO_CHECK])]
    for status in qa_queue.TOOL_STATUSES:
        lines.append(t("cli.findings.qa.count_status", label=t(f"cli.findings.qa.status.{status}"),
                       count=totals["by_status"][status]))
    # Lifecycle totals last: how much of the queue the tool has closed.
    lines.append(t("cli.findings.qa.count_state", **{s: totals["by_qa_status"][s] for s in qa_queue.QA_STATUSES}))
    return "\n".join(lines) + "\n"


def qa_markdown(rows: list[dict], totals: dict) -> str:
    """A Markdown table of QA items, then the counts; one line instead of the table when nothing matches."""
    # An empty table would look like a rendering bug; say it in words.
    if not rows:
        return t("cli.findings.qa.none") + "\n" + qa_summary(totals)
    head = [t(f"cli.findings.qa.col.{c}") for c in QA_MD_COLUMNS]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(_md_cell(_qa_cell(r, c)) for c in QA_MD_COLUMNS) + " |" for r in rows]
    return "\n".join(lines) + "\n" + qa_summary(totals)


def qa_csv(rows: list[dict]) -> str:
    """CSV with stable English column ids; list values joined with "; ", the status as its id."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=QA_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        # CSV has no list type; "; " keeps "rule: path:line" evidence readable.
        writer.writerow({c: "; ".join(row[c]) if isinstance(row[c], list) else row[c] for c in QA_COLUMNS})
    return out.getvalue()


def load_evidence(args, root: Path) -> tuple[dict, str | None]:
    """Each project's newest audit block, and the newest audit file's name (None: no audit).

    ``--audit FILE`` reads that one file. Otherwise every ``audit-*.json`` in
    the hub's audits folder is read, because ``audit <project>`` writes one
    file per project and the newest file alone would leave every other
    project "not audited". A damaged file raises, as for ``findings list``:
    it must fail, not read as "no evidence".
    """
    if args.audit:
        files = [Path(args.audit)]
    else:
        folder = paths.audits_folder(root)
        # No folder yet means no audit was ever written.
        files = sorted(folder.glob("audit-*.json")) if folder.is_dir() else []
    docs = [(path.name, _audit.c5.read(path)) for path in files]
    newest = max(docs, key=lambda d: (d[1]["generated_at"], d[0]))[0] if docs else None
    return qa_queue.latest_evidence(docs), newest


def _qa_inputs(args):
    """Queue items, evidence, newest audit name, ledger path and ledger; or an exit code on failure."""
    root = _common.hub_root(args)
    queue = Path(args.queue) if args.queue else qa_queue.DEFAULT_QUEUE
    try:
        items = qa_queue.load(queue)
    except FileNotFoundError:
        _common.err(t("cli.findings.qa.no_queue", path=str(queue)))
        return _common.USAGE
    try:
        evidence, newest = load_evidence(args, root)
    except (_audit.C5Error, JsonFileError) as exc:
        _common.err(t("cli.findings.bad_audit", detail=str(exc)))
        return _common.FAILED
    # The ledger sits beside the reports unless a test or the owner names another.
    ledger_file = Path(args.ledger) if args.ledger else qa_ledger.ledger_path(queue)
    try:
        ledger = qa_ledger.load(ledger_file)
    except qa_ledger.LedgerError as exc:
        _common.err(t("cli.findings.qa.bad_ledger", detail=str(exc)))
        return _common.FAILED
    return items, evidence, newest, ledger_file, ledger


def run_qa(args) -> int:
    """List the QA queue; 0 on success, 1 when an audit or the ledger is damaged, 2 when the queue folder is missing.

    No audit file yet is not an error: linked items then show "not audited",
    because the intake must list the queue before the first audit runs.
    """
    loaded = _qa_inputs(args)
    # An int is the exit code of a failure already reported.
    if isinstance(loaded, int):
        return loaded
    items, evidence, newest, _ledger_file, ledger = loaded
    assessed = qa_ledger.apply_status(qa_queue.assess(items, evidence=evidence), ledger)
    rows = qa_queue.select(assessed, projects=args.project, statuses=set(args.status),
                           categories={c.lower() for c in args.category}, qa_statuses=set(args.qa_status))
    # Counts describe the rows shown, so a filtered list and its totals agree.
    totals = qa_queue.counts(rows)
    flat = [r.as_row() for r in rows]
    if args.format == "json":
        # The audit file is named, never given as a path (no absolute paths in output, as in C5).
        _common.print_json({"schema": qa_queue.SCHEMA, "audit": newest, "counts": totals, "items": flat})
    elif args.format == "csv":
        sys.stdout.write(qa_csv(flat))
    else:
        sys.stdout.write(qa_markdown(flat, totals))
    return _common.OK


def close_markdown(changes: list, totals: dict, orphan_ids: list[str], dry_run: bool) -> str:
    """One line per lifecycle change, the orphans, then the totals after the run."""
    lines = []
    for change in changes:
        lines.append(t(f"cli.findings.qa_close.line.{change.after}", id=change.id,
                       reason=t(f"cli.findings.qa_close.reason.{change.reason}"),
                       audit=change.audit or "-", checks=", ".join(change.checks)))
        # A reopen shows what fired, so the owner sees why without opening the audit.
        for line in change.evidence:
            lines.append("  " + line)
    if not changes:
        lines.append(t("cli.findings.qa_close.none"))
    for orphan in orphan_ids:
        lines.append(t("cli.findings.qa_close.orphan", id=orphan))
    lines.append(t("cli.findings.qa.count_state", **{s: totals[s] for s in qa_queue.QA_STATUSES}))
    # A dry run says so last, where the eye lands, so nobody thinks it saved;
    # "updated" only when a change was written (no change writes nothing).
    if dry_run:
        lines.append(t("cli.findings.qa_close.dry_run"))
    elif changes:
        lines.append(t("cli.findings.qa_close.saved"))
    return "\n".join(lines) + "\n"


def run_qa_close(args) -> int:
    """Close resolved reports and reopen fired ones; 0 on success, 1 on a damaged input, 2 on a missing queue.

    Writes only the ledger (never a report, never a project). ``--dry-run``
    prints the same changes and writes nothing.
    """
    loaded = _qa_inputs(args)
    # An int is the exit code of a failure already reported.
    if isinstance(loaded, int):
        return loaded
    items, evidence, newest, ledger_file, ledger = loaded
    rows = qa_queue.select(qa_queue.assess(items, evidence=evidence), projects=args.project)
    updated, changes = qa_ledger.reconcile(rows, ledger, at=_audit.utc_stamp())
    # Nothing changed: leave the file (and its timestamp) alone.
    if changes and not args.dry_run:
        qa_ledger.save(ledger_file, updated)
    after = qa_ledger.apply_status(qa_queue.assess(items, evidence=evidence), updated)
    totals = qa_queue.counts(after)["by_qa_status"]
    orphan_ids = qa_ledger.orphans(updated, items)
    if args.format == "json":
        _common.print_json({"schema": qa_ledger.CLOSE_SCHEMA, "audit": newest, "dry_run": bool(args.dry_run),
                            "changes": [c.as_dict() for c in changes], "counts": totals, "orphans": orphan_ids})
    else:
        sys.stdout.write(close_markdown(changes, totals, orphan_ids, bool(args.dry_run)))
    return _common.OK
