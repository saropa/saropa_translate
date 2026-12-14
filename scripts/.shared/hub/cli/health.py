"""``health <folder>``: the unified project check, printed as ``project-check.v1``.

Command (``scripts/translate.py health ...``)::

    health <folder> --json [--incremental] [--doctor] [--rows-locale TAG]

One pass over the project in *folder*: counts, broken and missing texts,
unused texts, release readiness and the change since the last check
(``hub.health``; contract ``docs/contracts/project-check.v1.md``). Writes
only into the tool's data folder, never into the project. Runs no model.

Exit codes: 0 for ``ok``, ``only_english`` and ``no_files`` (broken text
found is still 0: the check itself worked); 1 for ``failed`` (the document is
still printed); 2 when *folder* is not a folder (nothing on stdout).
"""
from __future__ import annotations

from pathlib import Path

from hub import causes, health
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
    parser.add_argument("--rows-locale", metavar="TAG", help=t("health.opt.rows_locale"))


def _progress(step: str, done: int | None = None, total: int | None = None, item: str | None = None,
              name: str | None = None) -> None:
    """One localized progress line per check step (contract C-A); the language step names the language."""
    _common.progress(t(_LABELS[step], language=name or item or ""), done=done, total=total, item=item, step=step)


def _settings_summary(doc: dict) -> None:
    """The settings notes as plain lines, worst first, then what to do next.

    Printed in every state, because the settings check now runs in every
    state; a project with no translation files can still have notes.
    """
    notes = doc["settings_notes"]
    # None means the check was skipped (the hub's own repo); saying "no notes" would claim a pass.
    if notes is None:
        return
    # What the tool does with the project's own language lists; the "cannot tell" case is also a note below,
    # with its fix, so only the good and the neutral sentences are printed here.
    lists = doc.get("language_lists")
    if lists and lists.get("state") != "unclear":
        print(lists["text"])
    # A clean result says so, so "no lines" is never mistaken for "not checked".
    if not notes:
        print(t("health.summary.settings_none"))
        return
    print(t("health.summary.settings_count", count=len(notes)))
    for note in notes:
        # A note without a place (a missing file, a check that stopped) has no evidence to name.
        key = "health.summary.settings_line" if note["evidence"] else "health.summary.settings_line_bare"
        print(t(key, severity=note["severity"], detail=note["detail"], evidence=note["evidence"]))
    print(t("health.summary.settings_next"))


def _summary(doc: dict, doctor: bool = False) -> None:
    """A few plain lines for a person at a console (the screens read the JSON)."""
    _state_summary(doc)
    # Settings notes exist only when asked for; without --doctor an empty list means "not checked".
    if doctor:
        _settings_summary(doc)


def _english_unused_summary(doc: dict) -> None:
    """Unused texts of an English-only project: the count, each text with its place, then what to do.

    Each certain text is listed with its line, because with no other language
    the fix is a hand edit of the English file. Uncertain texts get the same
    "maybe still used" line as a full check and are never listed for removal.
    """
    totals = doc["totals"]
    unused = totals["unused"] if totals["unused"] is not None else t("health.summary.not_counted")
    print(t("health.summary.only_english_unused", unused=unused))
    certain = [u for u in doc.get("unused") or [] if not u.get("dynamic")]
    for item in certain:
        # A key whose line could not be found still names its file.
        # "id", not "key": t() takes the catalog key as its own first argument.
        print(t("health.summary.only_english_unused_line", id=item["key"], file=item.get("file") or item["resource"],
                line=item.get("line") or "?"))
    uncertain = sum(1 for u in doc.get("unused") or [] if u.get("dynamic"))
    # Texts code may still read are not in the unused count; say how many and what to do with them.
    if uncertain:
        print(t("health.summary.uncertain", count=uncertain))
    # Only a found unused text needs a next step.
    if certain:
        print(t("health.summary.only_english_unused_next"))


def _state_summary(doc: dict) -> None:
    """The lines of the check's state: counts, or why there are none."""
    name, totals = doc["project"]["name"], doc["totals"]
    # Each state has its own sentence; zero counts of a failed check are never shown as clean.
    if doc["state"] == health.NO_FILES:
        print(t("health.summary.no_files", name=name))
        return
    if doc["state"] == health.ONLY_ENGLISH:
        print(t("health.summary.only_english", name=name, texts=totals["texts"]))
        _english_unused_summary(doc)
        return
    # Fix: a failed check printed zero counts here, which read as a clean project; it now names the stop.
    if doc["state"] == health.FAILED:
        print(t("health.summary.failed", name=name, line=(doc["error"] or {}).get("line", "")))
        return
    unused = totals["unused"] if totals["unused"] is not None else t("health.summary.not_counted")
    print(t("health.summary.counts", name=name, languages=totals["languages"], texts=totals["texts"],
            broken=totals["broken"], warnings=totals["warnings"], missing=totals["missing"], unused=unused))
    uncertain = sum(1 for u in doc.get("unused") or [] if u.get("dynamic"))
    # Texts code may still read are not in the unused count; say how many and what to do with them.
    if uncertain:
        print(t("health.summary.uncertain", count=uncertain))
    for lang in doc["languages"]:
        print(t("health.summary.language", name=lang["name"], locale=lang["locale"], clean=lang["clean"],
                total=lang["total"], broken=lang["broken"], warnings=lang["warnings"], missing=lang["missing"]))
    # A language file that cannot be read is named with its place and what to do: it is in no count above.
    for item in doc.get("broken_files") or []:
        where = f"{item['path']}:{item['line']}" if item.get("line") else item["path"]
        key = "health.summary.broken_file_conflict" if item["kind"] == "conflict" else "health.summary.broken_file_json"
        print(t(key, file=where, locale=item["locale"]))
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
                         progress=_progress, rows_locale=args.rows_locale)
    doc = outcome.doc
    if doc["error"] is not None:
        # The catalog line beside its key, so a screen may show it (contracts README).
        doc["error"]["line"] = t(doc["error"]["reason_key"])
    # Same rule for a failed issue update: the catalog line beside its key; the check stays ok.
    if doc.get("issues_error"):
        doc["issues_error"]["line"] = t(doc["issues_error"]["reason_key"])
    for note in outcome.notes:
        _common.err(t("health.note.not_saved", detail=note))
    if args.json:
        # stdout is UTF-8 by contract; print_json switches it (it used to be done only here).
        _common.print_json(doc)
    else:
        _summary(doc, doctor=args.doctor)
    if doc["state"] == health.FAILED:
        # The why goes to stderr for the log; the screen shows the catalog line only.
        # The screens get the cause and the file it names, so they can offer to open it.
        code = "project_settings_invalid" if doc["error"]["reason_key"] == "health.error.config" else "file_unreadable"
        detail = causes.one_line(str(outcome.detail or ""))
        causes.report(code, detail=detail, **causes.file_facts(detail))
        _common.err(t("health.error.detail", line=doc["error"]["line"], detail=outcome.detail))
        return _common.FAILED
    return _common.OK
