"""``failed_report <project>``: the failed translations of a project, saved as a report for an AI or a person.

Command (``scripts/translate.py failed_report ...``)::

    failed_report <project> [--no-save] [--json]
    failed_report <project> --left [--json]
    failed_report <project> --export [--locale TAG]... [--json]

``--export`` writes every text left into one file an AI fills in and ``import_overrides`` reads back
(``hub.failed_report.open_texts``; contract ``docs/contracts/open-texts.v1.md``).

``--left`` (Finish) lists every text left, plain missing ones included, and saves ``ai.md`` and
``left-for-person.md`` under ``<hub>/finish/<project>/`` (``hub.failed_report.left``).

Builds ``failed-translations.v1`` (``hub.failed_report``; contract
``docs/contracts/failed-translations.v1.md``): every text whose translation
fails a hard check now, whose run answer was held back, or whose failed value
was removed, each with its US English, failed value, reasons, placeholders and
glossary terms. The report is saved, with a Markdown page beside it, in the
tool's own data folder (``<hub>/failed_reports/<project>/``) when it lists a
failure the newest saved report does not say; ``--no-save`` only prints.

The extension runs this after every project check, so a report is ready on the
Problems screen after each run and check without a click.

Read only for the project: it writes no translation file, registers nothing and
runs no model. The only files written are the report, its page and the index.

Exit codes: 0 done (also with nothing failed); 1 the project could not be read
or the report could not be saved; 2 usage (unknown project).
"""
from __future__ import annotations

from pathlib import Path

from hub import failed_report as fr
from hub.failed_report import left, open_texts
from hub.audit import utc_stamp
from hub.l10n import t
from hub.settings import registry

from . import _common

NAME = "failed_report"
HELP = "problems_export.failed.help"
# Result document printed with --json (what the screen reads).
RESULT_SCHEMA = "failed-report-result.v1"


def configure(parser) -> None:
    """The project, whether to save, and the JSON switch."""
    parser.add_argument("project", help=t("problems_export.opt.project"))
    parser.add_argument("--no-save", dest="no_save", action="store_true", help=t("problems_export.failed.opt.no_save"))
    parser.add_argument("--left", action="store_true", help=t("problems_export.failed.opt.left"))
    parser.add_argument("--export", action="store_true", help=t("problems_export.open.opt.export"))
    # Finish for one language: its two pages list that language only.
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("problems_export.failed.opt.locale"))
    parser.add_argument("--json", action="store_true", help=t("problems_export.opt.json"))


def _folder(arg: str, hub: Path) -> Path | None:
    """The project folder: a registered name's folder, else *arg* itself when it is a folder; None otherwise."""
    entry = registry.find(registry.load(hub), arg)
    # A registered name wins, as in every other command, so a folder sharing the name is not picked.
    if entry is not None:
        return Path(entry.path)
    return Path(arg) if Path(arg).is_dir() else None


def result(doc: dict, new: fr.Saved | None, saved: list[fr.Saved]) -> dict:
    """The ``failed-report-result.v1`` document: the counts, the first items, and the saved reports newest first."""
    # The screen lists a few texts as a preview; the whole list is in the report file.
    preview = [{"id": i["id"], "language": i["language"], "locale": i["locale"], "key": i["key"],
                "english": i["english"], "failed_value": i["failed_value"],
                "why": i["reasons"][0]["why"] if i["reasons"] else "", "repeat": i["repeat"]}
               for i in doc["items"][:PREVIEW]]
    return {"schema": RESULT_SCHEMA, "project": doc["project"], "generated_at": doc["generated_at"],
            "fingerprint": doc["fingerprint"], "counts": doc["counts"], "unread": doc["unread"],
            "preview": preview, "saved": new is not None, "reports": [r.as_dict() for r in saved]}


# How many texts the result lists for the screen's preview.
PREVIEW = 5


def _left(hub: Path, project: str, doc: dict, as_json: bool) -> int:
    """``--left``: save Finish's two pages and say where they are."""
    try:
        saved = left.save(hub, project, doc)
    except fr.StoreError as exc:
        _common.err(t("problems_export.failed.error.save", error=str(exc)))
        return _common.FAILED
    if as_json:
        _common.print_json(saved)
        return _common.OK
    print(t("problems_export.failed.done", items=saved["items"], languages=saved["languages"]))
    # With nothing left there is no page to name.
    if saved["ai"]:
        print(t("problems_export.failed.file", file=saved["ai"]))
        print(t("problems_export.failed.file", file=saved["report"]))
    return _common.OK


def _export(hub: Path, snap: fr.Snapshot, doc: dict, args) -> int:
    """``--export``: save the file with every text left and say where it is."""
    try:
        pairs = snap.judged.pairs if snap.judged is not None else []
        saved = open_texts.save(hub, snap.found.name, open_texts.document(doc, pairs, args.locale), args.locale)
    except fr.StoreError as exc:
        _common.err(t("problems_export.open.error.save", error=str(exc)))
        return _common.FAILED
    if args.json:
        _common.print_json(saved)
        return _common.OK
    print(t("problems_export.open.done", left=saved["left"], listed=saved["listed"], rules=saved["by_rules"]))
    # With nothing to translate there is no file to name.
    if saved["file"]:
        print(t("problems_export.open.file", file=saved["file"]))
    return _common.OK


def run(args) -> int:
    """Build, save when new, and say the result; see the module text for the exit codes."""
    hub = _common.hub_root(args)
    try:
        folder = _folder(args.project, hub)
    except registry.RegistryError as exc:
        _common.err(t("problems_export.error.read", error=str(exc)))
        return _common.USAGE
    # Neither a registered name nor a folder: nothing to read.
    if folder is None:
        _common.err(t("problems_export.error.not_project", project=args.project))
        return _common.USAGE
    _common.progress(t("problems_export.progress.read"), step="read")
    try:
        snap = fr.snapshot(hub, folder)
        doc = fr.build(snap, generated_at=utc_stamp(), hub=hub, everything=args.left or args.export)
        # Finish for one language hands over that language's texts only.
        if args.left and args.locale:
            doc = {**doc, "items": [i for i in doc["items"] if i["locale"] in args.locale]}
            doc["counts"] = {**doc["counts"], "items": len(doc["items"]), "languages": len({i["locale"] for i in doc["items"]})}
    except fr.ReportError as exc:
        # The catalog line for the person, the technical cause after it for the log.
        _common.err(t("problems_export.error.read", error=" ".join(p for p in (t(exc.reason_key), exc.detail) if p)))
        return _common.FAILED
    if args.export:
        return _export(hub, snap, doc, args)
    if args.left:
        return _left(hub, snap.found.name, doc, args.json)
    try:
        if args.no_save:
            new, saved = None, fr.listed(hub, snap.found.name)
        else:
            _common.progress(t("problems_export.progress.write"), step="write")
            new, saved = fr.save(hub, snap.found.name, doc)
    except fr.StoreError as exc:
        _common.err(t("problems_export.failed.error.save", error=str(exc)))
        return _common.FAILED
    if args.json:
        _common.print_json(result(doc, new, saved))
        return _common.OK
    counts = doc["counts"]
    print(t("problems_export.failed.done", items=counts["items"], languages=counts["languages"]))
    # The newest report is the one to hand over, new or not.
    if saved and counts["items"]:
        print(t("problems_export.failed.file", file=saved[0].md))
    return _common.OK
