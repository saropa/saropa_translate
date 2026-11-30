"""``health <folder>``: the unified project check, printed as ``project-check.v1``.

Command (``scripts/translate.py health ...``)::

    health <folder> --json [--incremental] [--doctor]

One pass over the project in *folder*: counts, broken and missing texts,
unused texts, release readiness and the change since the last check
(``hub.health``; contract ``docs/contracts/project-check.v1.md``). Writes
only into the tool's data folder, never into the project. Runs no model.

Exit codes: 0 for ``ok``, ``only_english`` and ``no_files`` (broken text
found is still 0: the check itself worked); 1 for ``failed`` (the document is
still printed); 2 when *folder* is not a folder (nothing on stdout).
"""
from __future__ import annotations

import sys
from pathlib import Path

from hub import health
from hub.l10n import t

from . import _common

NAME = "health"
HELP = "health.help"
# Progress label key per step (catalog hub/l10n/locales/en/health.json).
_LABELS = {"detect": "health.progress.detect", "read_source": "health.progress.read_source",
           "read_locale": "health.progress.read_locale", "settings": "health.progress.settings",
           "unused": "health.progress.unused", "save": "health.progress.save"}


def configure(parser) -> None:
    """The folder to check and the output options."""
    parser.add_argument("folder", help=t("health.opt.folder"))
    parser.add_argument("--json", action="store_true", help=t("health.opt.json"))
    parser.add_argument("--incremental", action="store_true", help=t("health.opt.incremental"))
    parser.add_argument("--doctor", action="store_true", help=t("health.opt.doctor"))


def _progress(step: str, done: int | None = None, total: int | None = None, item: str | None = None,
              name: str | None = None) -> None:
    """One localized progress line per check step (contract C-A); the language step names the language."""
    _common.progress(t(_LABELS[step], language=name or item or ""), done=done, total=total, item=item, step=step)


def _summary(doc: dict) -> None:
    """A few plain lines for a person at a console (the screens read the JSON)."""
    name, totals = doc["project"]["name"], doc["totals"]
    # Each state has its own sentence; zero counts of a failed check are never shown as clean.
    if doc["state"] == health.NO_FILES:
        print(t("health.summary.no_files", name=name))
        return
    if doc["state"] == health.ONLY_ENGLISH:
        print(t("health.summary.only_english", name=name, texts=totals["texts"]))
        return
    unused = totals["unused"] if totals["unused"] is not None else t("health.summary.not_counted")
    print(t("health.summary.counts", name=name, languages=totals["languages"], texts=totals["texts"],
            broken=totals["broken"], warnings=totals["warnings"], missing=totals["missing"], unused=unused))
    for lang in doc["languages"]:
        print(t("health.summary.language", name=lang["name"], locale=lang["locale"], clean=lang["clean"],
                total=lang["total"], broken=lang["broken"], warnings=lang["warnings"], missing=lang["missing"]))
    print(t("health.summary.ready") if doc["release"]["ready"] else t("health.summary.not_ready"))
    # Only a written (or reused) audit file has a path worth naming.
    if doc["audit_file"]:
        print(t("health.summary.audit_file", file=doc["audit_file"]))


def run(args) -> int:
    """Check one folder; see the module text for the exit codes."""
    folder = Path(args.folder)
    # A wrong path is a usage error: nothing is checked and nothing is printed on stdout.
    if not folder.is_dir():
        _common.err(t("health.error.not_folder"))
        return _common.USAGE
    outcome = health.run(folder, _common.hub_root(args), incremental=args.incremental, doctor=args.doctor,
                         progress=_progress)
    doc = outcome.doc
    if doc["error"] is not None:
        # The catalog line beside its key, so a screen may show it (contracts README).
        doc["error"]["line"] = t(doc["error"]["reason_key"])
    for note in outcome.notes:
        _common.err(t("health.note.not_saved", detail=note))
    if args.json:
        # Fix: run from a console without PYTHONIOENCODING, stdout used the
        # Windows code page and the first non-Latin translation crashed the
        # print after the whole check had run. The contract says stdout is UTF-8.
        reconfigure = getattr(sys.stdout, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")
        _common.print_json(doc)
    else:
        _summary(doc)
    if doc["state"] == health.FAILED:
        # The why goes to stderr for the log; the screen shows the catalog line only.
        _common.err(t("health.error.detail", line=doc["error"]["line"], detail=outcome.detail))
        return _common.FAILED
    return _common.OK
