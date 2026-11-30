"""``report``: write a report from an audit file (WS08 task 4, hub plan 10.2).

``report [--audit FILE] [--projects all|p1,p2] [--locales de,fr]
[--format html|md|csv|json] --out FOLDER [--levels FILE] [--profile FILE]
[--setup FILE] [--jobs FILE] [--page-locale TAG]``

Read only: it reads the audit (default: the newest file in the hub's
``audits`` folder), the hub settings (C15) and the model table, and writes
report files into ``--out`` only. An unreadable audit still gives an HTML,
Markdown or JSON report in its error state, and exits 1 so a script notices.
"""
from __future__ import annotations

import json
from pathlib import Path

from hub import audit as _audit
from hub import l10n, report, settings
from hub.engines.gate import _target_paths
from hub.l10n import t
from hub.project_config._io import JsonFileError
from hub.settings import paths

from . import _common

NAME = "report"
HELP = "report.cli.help"
ALL = "all"


def configure(parser) -> None:
    """Options of ``report`` (plan 10.2 plus the optional page inputs)."""
    parser.add_argument("--audit", metavar="FILE", help=t("report.cli.opt.audit"))
    parser.add_argument("--projects", default=ALL, metavar="LIST", help=t("report.cli.opt.projects"))
    parser.add_argument("--locales", default="", metavar="LIST", help=t("report.cli.opt.locales"))
    parser.add_argument("--format", choices=report.FORMATS, default="html", help=t("report.cli.opt.format"))
    parser.add_argument("--out", required=True, metavar="FOLDER", help=t("report.cli.opt.out"))
    parser.add_argument("--levels", metavar="FILE", help=t("report.cli.opt.levels"))
    parser.add_argument("--profile", metavar="FILE", help=t("report.cli.opt.profile"))
    parser.add_argument("--setup", metavar="FILE", help=t("report.cli.opt.setup"))
    parser.add_argument("--jobs", metavar="FILE", help=t("report.cli.opt.jobs"))
    parser.add_argument("--page-locale", metavar="TAG", help=t("report.cli.opt.page_locale"))


def _split(text: str) -> list[str]:
    """A comma-separated option as a list, blanks dropped."""
    return [part.strip() for part in text.split(",") if part.strip()]


def _json_file(path: str | None, label: str) -> object:
    """The JSON value of an optional input file; None when not given. Raises ValueError with *label*."""
    # Not given: that page shows its empty state.
    if not path:
        return None
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label}: {exc.__class__.__name__}") from exc


def _config(root: Path, doc: dict | None) -> dict:
    """The configuration page model, or its error state when the hub settings are damaged."""
    findings = {p["name"]: p["config_findings"] for p in (doc or {}).get("projects", [])}
    try:
        view = settings.view(root)
    except settings.SettingsError as exc:
        return report.config_views.config_error(str(exc))
    return report.config_views.config_view(view, ui_locales=l10n.available_locales(),
                                           audit_config_findings=findings)


def _models(config: dict) -> dict:
    """The model choice page model: the WS17 table with the C11 quality source when present."""
    # Imported here: the WS17 table is read only for the HTML and JSON pages.
    from hub.models import model_registry

    return report.quality.models_view(model_registry.load_registry(), report.quality.default_source(),
                                      config.get("model_selection"))


def _extras(args, root: Path, doc: dict | None) -> report.Extras:
    """Optional page inputs; raises ValueError naming the file that cannot be used."""
    levels_doc = _json_file(args.levels, "levels")
    # A levels file that breaks levels.v1 would show counts nobody recorded.
    if levels_doc is not None and report.levels.check(levels_doc):
        raise ValueError("levels: " + "; ".join(report.levels.check(levels_doc)[:3]))
    jobs_doc = _json_file(args.jobs, "jobs")
    if jobs_doc is not None and report.ops_views.check_jobs(jobs_doc):
        raise ValueError("jobs: " + "; ".join(report.ops_views.check_jobs(jobs_doc)[:3]))
    setup_items = _json_file(args.setup, "setup")
    # setup check --json writes a list of items.
    if setup_items is not None and not isinstance(setup_items, list):
        raise ValueError("setup: must be the list written by setup check --json")
    more = report.Extras(levels=levels_doc, jobs=jobs_doc, profile=_json_file(args.profile, "profile"),
                         setup_items=setup_items)
    # Markdown and CSV show only audit data; the other pages are for HTML and JSON.
    if args.format in ("html", "json"):
        more.config = _config(root, doc)
        more.models = _models(more.config)
    return more


def run(args) -> int:
    """Write the report; 0 done, 1 the audit is damaged (error-state report written), 2 usage problem."""
    root = _common.hub_root(args)
    path = Path(args.audit) if args.audit else _audit.latest_audit(paths.audits_folder(root))
    # Nothing to report on yet: point at the command that makes the file.
    if path is None:
        _common.err(t("report.cli.no_audit"))
        return _common.USAGE
    doc, error = None, None
    try:
        doc = _audit.c5.read(path)
    except (_audit.C5Error, JsonFileError) as exc:
        error = str(exc)
        _common.err(t("report.cli.bad_audit", detail=error))
    if doc is not None:
        wanted = [] if args.projects == ALL else _split(args.projects)
        known = {p["name"] for p in doc["projects"]}
        for name in wanted:
            # A typo must not give an empty report that looks clean.
            if name not in known:
                _common.err(t("report.cli.unknown_project", name=name))
                return _common.USAGE
        doc = report.c5_views.select(doc, wanted, _split(args.locales))
    # CSV cannot carry the error state; stop before writing anything.
    if doc is None and args.format == "csv":
        _common.err(t("report.cli.no_csv_for_error"))
        return _common.FAILED
    try:
        more = _extras(args, root, doc)
    except ValueError as exc:
        _common.err(t("report.cli.bad_input", detail=str(exc)))
        return _common.USAGE
    # Indeterminate: the report is built and written in one step.
    _common.progress(t("report.cli.progress.build"), step="build")
    # --out inside a protected project goes to the tool's reports folder instead.
    written = report.render(doc, args.format, _target_paths().redirect_output(args.out), extras=more, audit_error=error,
                            locale=args.page_locale or l10n.get_localizer().locale)
    for item in written:
        print(t("report.cli.written", file=str(item)))
    return _common.OK if doc is not None else _common.FAILED
