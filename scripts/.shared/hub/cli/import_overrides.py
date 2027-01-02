"""``import`` subcommand: take a file of manual overrides in as ``manual`` provenance (hub plan 7.6).

Commands (``scripts/translate.py import ...``)::

    import <project> <file> [--origin person|ai] [--accept-english all|ROW[,ROW...]] [--dry-run] [--json]
           [--backup-root DIR] [--run-id ID]

The module is not called ``import.py`` because that is a Python keyword, so
``import`` is the entry table's alias of ``import_overrides``.
``--dry-run`` writes nothing at all. The rules per string are in
``hub.write.import_overrides``. A real import writes only into a project
named by its registered name whose changes the owner approved
(``hub.write.approval``). ``--origin`` says who wrote the answers (UI plan
4.7a R-P10): ``person`` (default, the owner's own text) or ``ai`` (machine
text, never recorded as the owner's). ``--json`` lists every row that needs
a person by text ID with a plain reason, and what a write changes, so a
screen can show the check before the write; a real run carries its
``run_id`` for ``restore --run``. ``--accept-english`` accepts rows refused
only because the answer is the English text ("Accept as Translated"): ``all``
of them, or the rows named by their index in ``overrides``. Every other check
still applies; an accepted row is written as the owner's decision with the
English-copy finding accepted for that value. In ``--json`` each such row
that is still refused says ``same_as_english`` and carries ``override``, the
exact answer to import again with ``--accept-english all``. ``--run-id``
names the backup run before the write (a new, safe folder name; an id
already used is refused), so a caller that stops the run part-way can
still preview and undo what it wrote with ``restore --run ID``.

Exit codes: 0 every row is imported (or would be); 1 some rows need the
owner (orphan keys, drift, conflicts, refused values, unknown languages);
2 usage, config or file error, or a project that may not be written. An
error part-way through writing also exits 2, after reporting what was
already done and restored.
"""
from __future__ import annotations

import sys
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from hub.adapters.base import AdapterError
from hub.l10n import get_localizer, t
from hub.project_config import ConfigError
from hub.settings import registry
from hub.write import import_overrides as overrides
from hub.write.backup import BackupError, RunBackup, default_root, safe_name
from hub.write import commit
from hub.write.commit import ProjectRef

from . import _common

# Same as the module name (the entry table requires it); translate.py offers "import" as an alias.
NAME = "import_overrides"
HELP = "write.import.help"
EXIT_OK, EXIT_ATTENTION, EXIT_USAGE = _common.OK, _common.FAILED, _common.USAGE


def configure(parser) -> None:
    """Arguments of ``import``."""
    parser.add_argument("project", help=t("write.set.opt.project"))
    parser.add_argument("file", type=Path, help=t("write.import.opt.file"))
    # Default person: existing callers (Review's Import Corrections) keep their meaning; the screen
    # that imports AI answers passes --origin ai.
    parser.add_argument("--origin", choices=overrides.ORIGINS, default=overrides.ORIGIN_PERSON,
                        help=t("write.import.opt.origin"))
    # Repeatable: "all", or row numbers (comma-separated or one per flag), as import.v1 problems name them.
    parser.add_argument("--accept-english", dest="accept_english", action="append", metavar="ROWS", default=None,
                        help=t("write.import.opt.accept_english"))
    parser.add_argument("--dry-run", dest="dry_run", action="store_true", help=t("write.import.opt.dry_run"))
    parser.add_argument("--json", action="store_true", help=t("write.import.opt.json"))
    parser.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("write.set.opt.backup_root"))
    # The caller names the run before the write starts, so a run stopped part-way (its process ended, no report
    # printed) can still be found and undone by that id (the Problems tab's Stop during an import).
    parser.add_argument("--run-id", dest="run_id", metavar="ID", default=None, help=t("write.import.opt.run_id"))


def given_run_id(project: ProjectRef, value: str) -> str:
    """The caller's run id when it is a new, safe one; BackupError otherwise (exit 2, nothing written).

    Two runs must never share one backup folder: an Undo of the later run would put back the earlier run's
    files too. So an id whose backup folder already exists is refused, as a name that is not a safe folder
    name is (``safe_name``).
    """
    safe_name(value, "run id")
    root = project.backup_root if project.backup_root is not None else default_root()
    if RunBackup(Path(root), project.name, value).folder.exists():
        raise BackupError(t("write.import.run_id_taken", run=value))
    return value


def new_run_id() -> str:
    """A run id: time plus a short random part (a safe folder name for backups)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"import-{stamp}-{uuid.uuid4().hex[:8]}"


def accept_rows(values: list[str] | None):
    """``--accept-english`` as ``plan`` takes it: None, ``ACCEPT_ALL`` or a set of row numbers; ValueError if bad."""
    # Not given: nothing is accepted, the English-copy rule refuses as before.
    if not values:
        return None
    rows: set[int] = set()
    for value in values:
        for part in (p.strip() for p in value.split(",")):
            # "all" anywhere wins: every same-as-English row is accepted.
            if part.lower() == overrides.ACCEPT_ALL:
                return overrides.ACCEPT_ALL
            # A row is a non-negative index into the file's overrides list; anything else is a usage error,
            # never silently dropped (a typo would otherwise accept nothing and look like a refusal).
            if not part.isdigit():
                raise ValueError(t("write.import.bad_accept", value=part))
            rows.add(int(part))
    return rows


def _say(text: str) -> None:
    """One output line."""
    sys.stdout.write(text + "\n")


def _check_sentence(check: str) -> str | None:
    """The plain sentence for one check id, or None when there is none to show."""
    # The English copy is a write-path rule with its own sentence here.
    if check == commit.ENGLISH_COPY:
        return t("write.import.why.english_copy")
    # One source of truth: the same plain "what" sentence the explain_check tool gives for a check id.
    key = f"mcp.check.{check}.what"
    # Fix: the probe called t(), which returns the key itself when there is no sentence but also records the key
    # as missing in English, so every refused row of such a check added a false entry to the missing-key report.
    # has() only asks; a check id with no sentence must never reach the screen.
    localizer = get_localizer()
    if not localizer.has(key):
        return None
    # Fix (review): t(key) with no parameters recorded a false "missing parameter" for a sentence that names a
    # placeholder as an example (parity.count: "A placeholder such as {name} ..."); the sentence is shown as written.
    return localizer.literal(key)


def _reason(item) -> str:
    """The plain reason a row was left out: the exact failed checks for a refused row, else the status's sentence.

    Fix: every refused row said only "The answer failed a check, such as a
    missing placeholder.", so the owner could not tell a dropped placeholder
    from an answer equal to the English. Each failed check now has its own
    sentence, with the plural or select form it failed in.
    """
    # The translation did not change here, so the drift sentence would name the wrong cause.
    if item.detail == overrides.ENGLISH_CHANGED:
        return t("write.import.reason.english_changed")
    parts: list[str] = []
    # Only a refusal by checks has check sentences; drift, conflict and the rest keep their status sentence.
    for check, form in getattr(item, "checks", ()):
        sentence = _check_sentence(check)
        # A check with no sentence is left to the detail field (the log), never shown as an id.
        if sentence is None:
            continue
        parts.append(t("write.import.why.in_form", what=sentence, form=form) if form else sentence)
    return " ".join(parts) if parts else t(f"write.import.reason.{item.status}")


def _problem(item) -> dict:
    """One row that needs the owner, as plain data; a same-as-English row also carries the answer to accept."""
    # reason is the plain sentence (the exact failed checks for a refused row); detail keeps the exact
    # cause (the value found, the failed check), so a refused row is never only counted.
    row = {"status": item.status, "locale": item.decision.locale, "key": item.decision.key,
           "path": item.ref.path if item.ref else None, "resource": item.decision.resource,
           "row": item.decision.row, "reason": _reason(item), "detail": item.detail,
           "same_as_english": overrides.same_as_english(item)}
    # Accept as Translated needs the answer again, even after the screen's temp copy of the file is gone: the row
    # is given back as one override, pinned to its file and to the text the file holds now, ready to import again
    # with --accept-english all.
    if row["same_as_english"]:
        row["override"] = {"locale": item.decision.locale, "key": item.decision.key, "resource": item.ref.path,
                           "from_value": item.current, "new_value": item.decision.value,
                           "reason": item.decision.reason}
    return row


def _problems(items) -> list[dict]:
    """The rows that need the owner, as plain data: text ID, file, row and a plain reason (R-P10)."""
    return [_problem(i) for i in items if i.status in overrides.ATTENTION]


def _summary(counts: dict, problems: list, restored: list, dry_run: bool,
             interrupted: overrides.ImportInterrupted | None, accepted: int = 0) -> str:
    """One plain sentence for the whole run: what was written, what was left out, and what to do.

    Fix: the report had no sentence of its own. Exit 1 only says "some rows
    need a person", yet the screen read it as a failed run with no reason
    ("The run did not finish, and gave no reason."), although the answers had
    been written. The screen shows this sentence instead.
    """
    written = counts.get(overrides.APPLY, 0)
    parts = [t("write.import.summary.would_write" if dry_run else "write.import.summary.written", count=written)]
    # Answers kept although they match the English are named, so the owner sees the acceptance took effect.
    if accepted:
        parts.append(t("write.import.summary.accepted", count=accepted))
    same = sum(1 for p in problems if p.get("same_as_english"))
    # Fix: when every left-out row only matched the English, the summary still said "Change those rows in the file",
    # which is wrong for answers that are right as they are; such a run names only Accept as Translated.
    if problems and same == len(problems):
        parts.append(t("write.import.summary.left_out_english", count=same))
    else:
        # Left-out rows are counted with what to do, so the line is never a warning without its fix.
        if problems:
            parts.append(t("write.import.summary.left_out", count=len(problems)))
        # Rows refused only for matching the English have a second fix: accept them as translated.
        if same:
            parts.append(t("write.import.summary.same_as_english", count=same))
    # Texts put back by the end-of-run check are a separate fact with their own fix.
    if restored:
        parts.append(t("write.import.summary.restored", count=len(restored)))
    # An interrupted run says what stopped it and that the written part is kept.
    if interrupted is not None:
        parts.append(t("write.import.summary.interrupted", error=str(interrupted),
                       count=interrupted.not_attempted))
    return " ".join(parts)


def _changes(items, current: dict) -> list[dict]:
    """What the import writes or records, per file: text ID, the text now and the answer (R-P10 preview)."""
    # accepted: the answer is the English text, kept as translated on the owner's Accept as Translated.
    return [{"status": i.status, "locale": i.decision.locale, "key": i.decision.key, "path": i.ref.path,
             "row": i.decision.row, "from": current.get((i.ref.path, i.decision.key)), "to": i.decision.value,
             "accepted": i.accepted}
            for i in items if i.status in (overrides.APPLY, overrides.RECORD)]


def _current_values(project, items) -> dict:
    """The text each planned file holds now, read before a write so the preview shows the old text."""
    wanted = {(i.ref.path, i.decision.key) for i in items if i.status in (overrides.APPLY, overrides.RECORD)}
    out: dict = {}
    # Nothing to write: skip reading the catalogs a second time.
    if not wanted:
        return out
    found, _english = overrides._files(project)
    for _res, ref, _keys, entries in found:
        for key, entry in (entries or {}).items():
            if (ref.path, key) in wanted:
                out[(ref.path, key)] = entry.value
    return out


def run(args) -> int:
    """Run ``import``; returns the exit code."""
    restored: list[str] = []
    current: dict = {}
    run_id: str | None = None
    interrupted: overrides.ImportInterrupted | None = None
    unanswered = 0
    try:
        root = _common.hub_root(args)
        target = _common.resolve_project(args.project, root)
        # Fix: an import wrote values into any registered project, approved or not. A real import
        # now needs the owner's approval of the project (hub.write.approval); a dry run only reads.
        refusal = None if args.dry_run else _common.write_refusal(target, root)
        if refusal:
            _common.err(refusal)
            return EXIT_USAGE
        # Read before the project: a mistyped row list is a usage error, whatever the project.
        accept = accept_rows(args.accept_english)
        project = ProjectRef.load(target.root, target.name, args.backup_root, fallback=target.hub_config)
        decisions = overrides.load(args.file)
        # An AI fills in a file that lists every open text, often a part at a time. A row it has not answered yet is
        # no answer, so it is counted and left open; it was refused as an empty translation, one line per row.
        if args.origin == overrides.ORIGIN_AI:
            answered = [d for d in decisions if d.value.strip()]
            unanswered, decisions = len(decisions) - len(answered), answered
        items = overrides.plan(project, decisions, args.origin, accept)
        # The old texts are read before any write, so the report shows what each write replaced.
        current = _current_values(project, items)
        if not args.dry_run:
            # A run id the caller chose (--run-id) is checked before any write; without one the tool makes it.
            run_id = given_run_id(project, args.run_id) if args.run_id else new_run_id()
            items, restored = overrides.apply(project, items, run_id, args.origin)
    except overrides.ImportInterrupted as exc:
        # Part of the work is on disk: report it below instead of returning only the error.
        interrupted, items, restored = exc, exc.done, exc.restored
        _common.err(t("write.import.error", error=str(exc)))
    except (LookupError, registry.RegistryError, ConfigError, overrides.OverrideFileError, AdapterError,
            BackupError, OSError, ValueError, RuntimeError) as exc:
        _common.err(t("write.import.error", error=str(exc)))
        return EXIT_USAGE
    counts = dict(Counter(i.status for i in items))
    problems = _problems(items)
    # Rows kept as translated although they match the English (only those the write or record carried through).
    accepted = sum(1 for i in items if i.accepted and i.status in (overrides.APPLY, overrides.RECORD))
    if args.json:
        # summary: the one sentence the screen shows for the run (the run bar reads a report's summary).
        report = {"schema": "import.v1", "project": project.name, "dry_run": args.dry_run,
                  "origin": args.origin, "counts": counts, "problems": problems,
                  "changes": _changes(items, current), "restored": restored, "accepted": accepted,
                  "unanswered": unanswered,
                  "summary": _summary(counts, problems, restored, args.dry_run, interrupted, accepted)}
        # Only a real run that wrote a text has a backup to restore from (restore --run, the screen's Undo).
        # Fix: a run that only recorded or wrote nothing named its run id too, and Undo on it failed with
        # "no backup of run"; with no file changed there is nothing to put back, so no run id is offered.
        if run_id is not None and any(i.status == overrides.APPLY for i in items):
            report["run_id"] = run_id
        # Only an interrupted run has these two.
        if interrupted is not None:
            report.update(error=str(interrupted), not_attempted=interrupted.not_attempted)
        _common.print_json(report)
    else:
        _say(t("write.import.origin", origin=args.origin))
        for row in problems:
            # The plain reason first, then the exact cause when there is one.
            detail = " ".join(x for x in (row["reason"], row["detail"]) if x)
            _say(t("write.import.problem", status=row["status"], string=row["key"], locale=row["locale"],
                   detail=detail))
        for status, count in sorted(counts.items()):
            _say(t("write.import.count", status=status, count=count))
        # The plain-text run names its acceptances too, so the CLI says as much as the screen.
        if accepted:
            _say(t("write.import.summary.accepted", count=accepted))
        for line in restored:
            _say(t("write.set.verify_failed", line=line))
        if args.dry_run:
            _say(t("write.import.dry_run_done"))
        if interrupted is not None:
            _say(t("write.import.interrupted", count=interrupted.not_attempted))
    # An interrupted run is an error, whatever the completed rows look like.
    if interrupted is not None:
        return EXIT_USAGE
    return EXIT_ATTENTION if problems or restored else EXIT_OK
