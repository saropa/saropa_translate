"""Markdown and CSV renderers (WS08 task 2, hub plan 10.2).

Markdown: one ``report.md`` with the Overview, one section per project
(locale table, findings by check, configuration findings, quality levels
when given) and the findings list. Headings and column names come from the
``report`` catalog (WS21), so the file follows the UI language.

CSV (machine formats, English column ids, never translated):
``report_locales.csv`` has one row per project and locale,
``report_findings.csv`` one row per finding (plan 10.2),
``report_other_problems.csv`` one row per problem the Problems screen
counts beyond the findings (R-P12).

Markdown ends with the same other problems, so no format has fewer
problems than the Problems screen without naming what it lacks.

Every number comes from ``c5_views`` and ``numbers``, the same values the
HTML pages show.
"""
from __future__ import annotations

import csv
import io
from collections.abc import Mapping

from hub.audit import c5
from hub import linkmark
from hub.l10n import t

from . import c5_views, levels

# Columns of the locale CSV, in order (stable ids for scripts).
LOCALE_COLUMNS = ("project", "locale", "total", "present", "missing", "identical_allowed", "hard", "soft",
                  "flagged", "clean", "clean_pct", "is_clean")
FINDING_COLUMNS = ("project", *c5.FINDING_FIELDS)
# Columns of the other-problems CSV (R-P12): the shared row fields, then whether the audit recorded the list.
OTHER_CSV_COLUMNS = (*c5_views.OTHER_FIELDS, "listed")
# Columns each other-problems list shows in Markdown (catalog keys report.col.<id>); a list shows only
# the fields it has, so no table is half empty.
OTHER_COLUMNS = {
    c5_views.MORE_WARNINGS: ("project", "locale", "resource", "key", "kind", "found_by", "english", "value", "detail"),
    c5_views.MISSING_TEXTS: ("project", "locale", "resource", "key", "english"),
    c5_views.UNUSED_TEXTS: ("project", "resource", "key"),
    c5_views.NOT_IN_CATALOG: ("project", "resource", "key", "detail"),
}
# Columns of the Markdown locale tables (catalog keys report.col.<id>).
_TABLE_COLUMNS = ("total", "present", "missing", "clean", "clean_pct", "hard", "soft", "identical_allowed")


def _columns(columns: tuple, doc: Mapping) -> tuple:
    """*columns*, plus ``english_fallback`` after ``missing`` when the audit counted any."""
    # Reports of projects without recorded fallbacks keep their layout.
    if not any(r.get("english_fallback") for p in doc["projects"] for r in p["locales"]):
        return columns
    at = columns.index("missing") + 1
    return (*columns[:at], "english_fallback", *columns[at:])


def pct_text(share: str | None) -> str:
    """A floored share as display text, or the "no keys" text when there is no share."""
    # No total means no share; never print 0% or 100% for an empty set.
    if share is None:
        return t("report.fmt.no_keys")
    return t("report.fmt.pct", value=share)


def md_cell(value: object) -> str:
    """Text safe inside one Markdown table cell (pipes escaped, line breaks shown as \\n)."""
    text = str(value)
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\r", "\\r").replace("\n", "\\n")


def _table(head: list[str], rows: list[list[object]]) -> list[str]:
    """Markdown table lines."""
    lines = ["| " + " | ".join(md_cell(h) for h in head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(md_cell(c) for c in row) + " |" for row in rows]
    return lines


def _numbers(row: Mapping, columns: tuple) -> list[object]:
    """The numeric cells of one locale or totals row, in *columns* order."""
    return [pct_text(row["clean_pct"]) if col == "clean_pct" else row[col] for col in columns]


def _head(first: list[str], columns: tuple) -> list[str]:
    """Column titles: *first* catalog ids, then the numeric *columns*."""
    return [t(f"report.col.{c}") for c in (*first, *columns)]


def _overview(view: Mapping, columns: tuple) -> list[str]:
    """The Overview section."""
    rows = [[p["name"], p["locales"], *_numbers(p, columns), p["config_findings"]] for p in view["projects"]]
    rows.append([t("report.md.all_projects"), len(view["locales"]), *_numbers(view["totals"], columns), ""])
    head = _head(["project", "locales"], columns) + [t("report.col.config_findings")]
    return [f"## {t('report.page.overview')}", "", *_table(head, rows), ""]


def _levels_section(doc: Mapping, project: str) -> list[str]:
    """Quality level counts of one project (C12), or nothing when the project has none."""
    rows = [r for r in levels.counts(doc) if r["project"] == project]
    # A project without level records gets no empty table.
    if not rows:
        return []
    head = [t("report.col.locale"), *[t(f"report.level.{lv}") for lv in levels.LEVELS]]
    body = [[r["locale"], *[r["counts"][lv] for lv in levels.LEVELS]] for r in rows]
    return [f"### {t('report.section.levels')}", "", *_table(head, body), ""]


def _project(view: Mapping, levels_doc: Mapping | None, columns: tuple) -> list[str]:
    """One project's section."""
    out = [f"## {t('report.page.project', name=view['name'])}", ""]
    rows = [[r["locale"], *_numbers(r, columns)] for r in view["locales"]]
    out += [*_table(_head(["locale"], columns), rows), ""]
    out += [f"### {t('report.section.by_check')}", ""]
    # A project with no findings says so in words, not with an empty table.
    if view["by_check"]:
        body = [[c["check_id"], t(f"report.severity.{c['severity']}"), c["count"]] for c in view["by_check"]]
        out += [*_table([t("report.col.check_id"), t("report.col.severity"), t("report.col.count")], body)]
    else:
        out.append(t("report.none.findings"))
    out += ["", f"### {t('report.section.config')}", ""]
    if view["config_findings"]:
        body = [[c["rule_id"], c["severity"], c["evidence"], c["detail"]] for c in view["config_findings"]]
        head = [t(f"report.col.{c}") for c in ("rule_id", "severity", "evidence", "detail")]
        out += _table(head, body)
    else:
        out.append(t("report.none.config"))
    out.append("")
    # Level counts only when a levels document was given (WS09 stores them).
    if levels_doc is not None:
        out += _levels_section(levels_doc, view["name"])
    return out


def _findings(rows: list[dict]) -> list[str]:
    """The findings list (plan 8.4)."""
    out = [f"## {t('report.page.findings')}", ""]
    if not rows:
        return [*out, t("report.none.findings"), ""]
    head = [t(f"report.col.{c}") for c in FINDING_COLUMNS]
    body = [[r["project"], *[t(f"report.severity.{r[c]}") if c == "severity" else r[c]
                             for c in c5.FINDING_FIELDS]] for r in rows]
    return [*out, *_table(head, body), "", t("report.md.finding_count", count=len(rows)), ""]


def _other(view: Mapping) -> list[str]:
    """The lists the Problems screen counts beyond the findings, each named when the audit lacks it (R-P12).

    Fix: the Markdown report showed only the validator findings, so it held
    fewer warnings than the Problems screen and never said so. Each list is
    now a table, "None." when empty, and a sentence per project whose audit
    does not record it, so nothing is left out without being named.
    """
    # The Markdown report is a file: each place a sentence points at (the Problems screen) becomes a Markdown link.
    def md(text: str) -> str:
        """*text* with its place links drawn as Markdown links."""
        return linkmark.render(text, linkmark.MARKDOWN)

    out = [f"## {md(t('report.page.other'))}", "", md(t("report.md.other_intro")), ""]
    for name in view["lists"]:
        out += [f"### {t('report.other.' + name)}", ""]
        rows = [r for r in view["rows"] if r["list"] == name]
        gaps = [g for g in view["not_listed"] if g["list"] == name]
        columns = OTHER_COLUMNS[name]
        if rows:
            body = [[r[c] for c in columns] for r in rows]
            out += [*_table([t(f"report.col.{c}") for c in columns], body), "",
                    t("report.md.other_count", count=len(rows)), ""]
        elif len(gaps) < len(view["projects"]):
            # "None." only when some project recorded the list; when none did, the sentences below say so.
            out += [t("report.none.other"), ""]
        # One sentence per project that did not record this list: "not recorded" is never "none".
        out += [line for gap in gaps for line in (md(t("report.other.not_listed", project=gap["project"])), "")]
    return out


def markdown(doc: Mapping | None, *, levels_doc: Mapping | None = None, error: str | None = None) -> str:
    """The whole Markdown report for a checked C5 document, or its error state when *doc* is None."""
    out = [f"# {t('report.title')}", ""]
    # Unreadable or invalid audit: one error paragraph, never an empty table that looks clean.
    if doc is None:
        return "\n".join([*out, t("report.state.error", detail=error or ""), ""])
    out += [t("report.md.generated", at=doc["generated_at"], hub=doc["hub_version"],
              validator=doc["validator_version"]), "", t("report.md.rule"), ""]
    # No projects: the empty state.
    if not doc["projects"]:
        return "\n".join([*out, t("report.state.empty"), ""])
    # One column set for the whole file, so every table lines up.
    columns = _columns(_TABLE_COLUMNS, doc)
    out += _overview(c5_views.overview(doc), columns)
    for name in sorted(p["name"] for p in doc["projects"]):
        out += _project(c5_views.project_view(doc, name), levels_doc, columns)
    out += _findings(c5_views.all_findings(doc))
    out += _other(c5_views.other_problems(doc))
    return "\n".join(out).rstrip("\n") + "\n"


def _csv(columns: tuple, rows: list[Mapping]) -> str:
    """CSV text with *columns*; booleans written as ``true``/``false``, None as empty."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        cells = []
        for col in columns:
            value = row[col]
            # Lowercase booleans and empty for "no value" are what spreadsheet imports expect.
            if isinstance(value, bool):
                cells.append("true" if value else "false")
            else:
                cells.append("" if value is None else value)
        writer.writerow(cells)
    return buffer.getvalue()


def locales_csv(doc: Mapping) -> str:
    """One row per project and locale."""
    return _csv(_columns(LOCALE_COLUMNS, doc), c5_views.locale_rows(doc))


def findings_csv(doc: Mapping) -> str:
    """One row per finding."""
    return _csv(FINDING_COLUMNS, c5_views.all_findings(doc))


def other_csv(doc: Mapping) -> str:
    """One row per problem the Problems screen counts beyond the findings (R-P12).

    A list the audit does not record for a project is one row with
    ``listed`` false and only ``project`` and ``list`` filled, so a script
    reading the file can tell "not recorded" from "none" (a CSV has no room
    for a sentence).
    """
    view = c5_views.other_problems(doc)
    rows = [{**r, "listed": True} for r in view["rows"]]
    blank = {name: "" for name in OTHER_CSV_COLUMNS}
    rows += [{**blank, "project": gap["project"], "list": gap["list"], "listed": False} for gap in view["not_listed"]]
    return _csv(OTHER_CSV_COLUMNS, rows)
