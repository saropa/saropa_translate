"""``findings list`` and ``findings qa``: audit findings and the QA queue (WS07 task 5, plan 8.4, R16).

``findings list [--audit FILE] [--project p] [--severity hard|soft]
[--check id] [--locale l] [--format md|csv|json]``. Default input: the
newest audit file in the hub's ``audits`` folder. Output order is fixed
(project, locale, resource, key, check) so snapshots and diffs are stable.

``findings qa [--queue DIR] [--audit FILE] [--project p] [--status s]
[--category c] [--format md|csv|json]`` lists the reports of
``bugs/qa_queue/`` as QA items (``hub.audit.qa_queue``) with counts, each
linked to the configuration checks that detect it and given a tool status
from the newest audit's evidence. Read only: no report is edited, moved or
closed, and no project is opened.
"""
from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

from hub import audit as _audit
from hub.audit import qa_queue
from hub.l10n import t
from hub.project_config._io import JsonFileError
from hub.settings import paths

from . import _common

NAME = "findings"
HELP = "cli.findings.help"
FORMATS = ("md", "csv", "json")
SEVERITIES = ("hard", "soft")
# Output columns: the C5 finding fields with the project first.
COLUMNS = ("project", *_audit.c5.FINDING_FIELDS)
# ``findings qa`` columns as machine ids (CSV header); the Markdown table
# shows a shorter set with translated headings (QA_MD_COLUMNS).
QA_COLUMNS = ("id", "project", "category", "kind", "severity", "report_status", "tool_status", "checks",
              "unchecked_refs", "refs", "evidence", "title", "file", "parsed", "problems")
QA_MD_COLUMNS = ("id", "project", "category", "severity", "tool_status", "checks")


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
    qa.add_argument("--format", choices=FORMATS, default="md", help=t("cli.findings.opt.format"))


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
    return run_list(args)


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


def run_qa(args) -> int:
    """List the QA queue; 0 on success, 1 when the audit file is damaged, 2 when the queue folder is missing.

    No audit file yet is not an error: linked items then show "not audited",
    because the intake must list the queue before the first audit runs.
    """
    root = _common.hub_root(args)
    queue = Path(args.queue) if args.queue else qa_queue.DEFAULT_QUEUE
    try:
        items = qa_queue.load(queue)
    except FileNotFoundError:
        _common.err(t("cli.findings.qa.no_queue", path=str(queue)))
        return _common.USAGE
    path = Path(args.audit) if args.audit else _audit.latest_audit(paths.audits_folder(root))
    doc = None
    # Only read an audit when one exists; a damaged one must fail, not read as "no evidence".
    if path is not None:
        try:
            doc = _audit.c5.read(path)
        except (_audit.C5Error, JsonFileError) as exc:
            _common.err(t("cli.findings.bad_audit", detail=str(exc)))
            return _common.FAILED
    rows = qa_queue.select(qa_queue.assess(items, doc), projects=args.project, statuses=set(args.status),
                           categories={c.lower() for c in args.category})
    # Counts describe the rows shown, so a filtered list and its totals agree.
    totals = qa_queue.counts(rows)
    flat = [r.as_row() for r in rows]
    if args.format == "json":
        # The audit file is named, never given as a path (no absolute paths in output, as in C5).
        _common.print_json({"schema": qa_queue.SCHEMA, "audit": path.name if path else None,
                            "counts": totals, "items": flat})
    elif args.format == "csv":
        sys.stdout.write(qa_csv(flat))
    else:
        sys.stdout.write(qa_markdown(flat, totals))
    return _common.OK
