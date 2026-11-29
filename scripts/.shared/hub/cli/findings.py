"""``findings list``: findings of a C5 file as Markdown, CSV or JSON (WS07 task 5, plan 8.4).

``findings list [--audit FILE] [--project p] [--severity hard|soft]
[--check id] [--locale l] [--format md|csv|json]``. Default input: the
newest audit file in the hub's ``audits`` folder. Output order is fixed
(project, locale, resource, key, check) so snapshots and diffs are stable.
"""
from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

from hub import audit as _audit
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
