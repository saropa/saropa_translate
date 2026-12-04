"""``problems_export <project>``: every translation problem of a project in one file for an AI.

Command (``scripts/translate.py problems_export ...``)::

    problems_export <project> [--out FILE] [--severity S] [--kind K] [--locale TAG]
                    [--search TEXT] [--include-known] [--select FILE] [--json]

One read of the project, as ``health`` reads it, joined with the repair
engine's suggestions and skip reasons (``hub.problems_export``; contract
``docs/contracts/problems-export.v1.md``). The Problems screen's "Export for
AI" runs this command, so the button and the console give the same file.

Read only: it saves no check, registers nothing, writes no translation file
and runs no model. The one file written is the export: ``--out``, or a new
file in ``<project>/reports/``. A path inside a protected project goes to the
tool's own reports folder instead (as the Reports tab does).

Exit codes: 0 written; 1 the project could not be read or the file could
not be written; 2 usage (unknown project, bad selection file).
"""
from __future__ import annotations

import json
from pathlib import Path

from hub import problems_export as pe
from hub.audit import utc_stamp
from hub.health import kinds
from hub.l10n import t
from hub.settings import registry
from hub.write.atomic import atomic_write_bytes

from . import _common

NAME = "problems_export"
HELP = "problems_export.help"
# The file name of a default export; the stamp keeps every export and sorts them by time.
FILE_PREFIX = "problems-for-ai-"
# The project's own reports folder (the Reports tab writes there too).
REPORTS_FOLDER = "reports"
# Result document printed with --json (what the screen reads after the click).
RESULT_SCHEMA = "problems-export-result.v1"


def configure(parser) -> None:
    """The project, where to write, and the filters (the Problems screen's chips, language, kind and search)."""
    parser.add_argument("project", help=t("problems_export.opt.project"))
    parser.add_argument("--out", metavar="FILE", help=t("problems_export.opt.out"))
    # Repeatable: the screen can have more than one chip, language or kind on.
    # Fixed lists: a typo is a usage error, never an export that silently matches nothing.
    parser.add_argument("--severity", action="append", default=[], choices=kinds.SEVERITY_ORDER, metavar="S",
                        help=t("problems_export.opt.severity"))
    parser.add_argument("--kind", action="append", default=[], choices=kinds.KIND_ORDER, metavar="K",
                        help=t("problems_export.opt.kind"))
    parser.add_argument("--locale", action="append", default=[], metavar="TAG", help=t("problems_export.opt.locale"))
    parser.add_argument("--search", metavar="TEXT", help=t("problems_export.opt.search"))
    parser.add_argument("--include-known", dest="include_known", action="store_true",
                        help=t("problems_export.opt.include_known"))
    parser.add_argument("--select", metavar="FILE", help=t("problems_export.opt.select"))
    parser.add_argument("--json", action="store_true", help=t("problems_export.opt.json"))


def _folder(arg: str, hub: Path) -> Path | None:
    """The project folder: a registered name's folder, else *arg* itself when it is a folder; None otherwise."""
    entry = registry.find(registry.load(hub), arg)
    # A registered name wins, as in every other command, so a folder sharing the name is not picked.
    if entry is not None:
        return Path(entry.path)
    return Path(arg) if Path(arg).is_dir() else None


def _target(out: str | None, folder: Path, stamp: str) -> Path:
    """Where the file goes: *out*, or a new stamped file in the project's reports folder.

    Either way a path inside a protected project is moved to the tool's own
    reports folder (``target_paths.redirect_output``), which says so on stderr.
    """
    # Imported here: the gate module sits in the i18n folder and is imported flat.
    from hub.engines.gate import _target_paths  # noqa: PLC0415

    tp = _target_paths()
    if out:
        return Path(tp.redirect_output(Path(out)))
    reports = Path(tp.redirect_output(folder / REPORTS_FOLDER))
    # Same stamp form as audit file names: sorts by time, no character Windows refuses.
    base = FILE_PREFIX + stamp.replace("-", "").replace(":", "")
    target = reports / (base + ".json")
    # Fix: the stamp has whole seconds, so two exports in one second (two clicks, two filters) wrote the same
    # file and the first was lost although "every export is kept". A taken name gets a counter instead.
    number = 2
    while target.exists():
        target = reports / f"{base}-{number}.json"
        number += 1
    return target


def _filters(args) -> pe.Filters:
    """The filters from the options; raises OSError or ValueError on a bad selection file."""
    select = None
    if args.select:
        # Imported here: the selection file has the repair command's format (a JSON list of ids).
        from .repair import read_select  # noqa: PLC0415

        select = frozenset(read_select(args.select))
    return pe.Filters(severities=tuple(args.severity), kinds=tuple(args.kind), locales=tuple(args.locale),
                      search=args.search or None, include_known=args.include_known, select=select)


def encode(doc: dict) -> bytes:
    """The file's bytes: UTF-8 JSON, two-space indent, non-ASCII kept (an AI reads it as text)."""
    return (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def run(args) -> int:
    """Export; see the module text for the exit codes."""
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
    try:
        filters = _filters(args)
    except (OSError, ValueError) as exc:
        _common.err(t("problems_export.error.select", file=args.select, error=str(exc)))
        return _common.USAGE
    _common.progress(t("problems_export.progress.read"), step="read")
    try:
        snap = pe.snapshot(hub, folder)
        stamp = utc_stamp()
        doc = pe.build(snap, filters, generated_at=stamp, hub=hub)
    except pe.ExportError as exc:
        # The catalog line for the person, the technical cause after it for the log.
        _common.err(t("problems_export.error.read", error=" ".join(p for p in (t(exc.reason_key), exc.detail) if p)))
        return _common.FAILED
    target = _target(args.out, folder, stamp)
    _common.progress(t("problems_export.progress.write"), step="write")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(target, encode(doc))
    except OSError as exc:
        _common.err(t("problems_export.error.write", file=str(target), error=str(exc)))
        return _common.FAILED
    count, unused = len(doc["problems"]), len(doc["unused"])
    if args.json:
        # The file's path is for the screen's Open File; the file itself holds no absolute path.
        _common.print_json({"schema": RESULT_SCHEMA, "file": str(target.resolve()), "scope": doc["scope"],
                            "problems": count, "unused": unused, "counts": doc["counts"]})
    else:
        print(t("problems_export.done", count=count, scope=doc["scope"], file=str(target)))
        # Unused texts are said only when there are some.
        if unused:
            print(t("problems_export.done_unused", count=unused))
    return _common.OK
