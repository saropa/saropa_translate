"""Issue lifecycle: one project check in, opened/updated/closed/reopened issues out.

Sources read from a ``project-check.v1`` document (``docs/contracts/issues.v1.md``):

``texts``
    ``problems[]`` rows, one issue per (check kind, language); rows on the
    project's known-problems list (``known``) are accepted and raise nothing.
``settings``
    ``settings_notes[]``, one issue per settings rule id. A rule that
    crashed (``settings.check_failed``) did not run, so its issue is kept.
``unused``
    ``unused[]`` texts no code uses (``dynamic`` ones are uncertain and left
    out), one issue per English file.
``extra``
    ``extra_keys.items[]``, one issue per language.
``saved``
    ``saved_translations.found``, one issue per project.

Rules, applied by the tool alone:

* A finding seen for the first time opens an issue with the project's next
  number. Seen again while open, it only updates count, samples and
  last-seen time: never a duplicate, never a new number.
* An automatic issue closes (``check_passed``) only when its source ran in
  this check, the source's list was complete (not cut), and its signature is
  absent. A source that did not run leaves its issues exactly as they were
  ("not rechecked since": ``last_checked_at`` stays old).
* A closed issue whose signature appears again is reopened under the same
  number, with an event row.
* A manual issue names one text. The tool closes it (``value_changed``) when
  that text's value differs from the value recorded when it was added and no
  check fires on the text; it reopens a closed one when a check fires on the
  text again. Otherwise only an explicit "mark fixed" (:func:`close_manual`)
  closes it, recording who.
* An ignored issue (:func:`ignore_issue`) is a known, accepted problem. Seen
  again, it only updates count, samples and last-seen time, exactly like an
  open one, and keeps its ``ignored`` status: the signature keeps it ignored,
  so it is never raised again as new and never counts as open. Absent from a
  complete run of its source, it closes by the normal rule; the ignore reason
  goes into the ``closed`` event's detail and the ignore fields are cleared.
  :func:`unignore_issue` restores it to open (or reopened).

All changes of one sync are one transaction.
"""
from __future__ import annotations

import datetime as _dt
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath

from hub.configcheck import runner as _rules
from hub.health.store import folder_id

from . import signatures as S
from . import store as _store

# Close and reopen reasons (``close_reason`` and the events' ``reason``); stable ids.
REASON_CHECK_PASSED = "check_passed"
REASON_CHECK_FIRED = "check_fired"
REASON_VALUE_CHANGED = "value_changed"
REASON_MARKED_FIXED = "marked_fixed"
REASON_ADDED_AGAIN = "added_again"
# The reason of the event an Undo writes (``undo_action``): a person took back their own Mark Fixed or Ignore.
REASON_UNDONE = "undone"
# Who the tool records as the actor of its own changes.
ACTOR_TOOL = "tool"
# Samples kept per issue: enough to show where, small enough for every row.
SAMPLE_LIMIT = 20
# The one settings rule whose samples are the work list of its fix (hub.health.check.MANIFEST_NOT_LISTED).
_MANIFEST_RULE = "settings.manifest_not_listed"

# Title catalog keys (hub/l10n/locales/en/issues.json); titles are keys plus params, never text.
TITLE_TEXTS = "issues.title.texts"
TITLE_SETTINGS = "issues.title.settings"
TITLE_UNUSED = "issues.title.unused"
TITLE_EXTRA = "issues.title.extra"
TITLE_SAVED = "issues.title.saved"
TITLE_MANUAL = "issues.title.manual"

# project-check.v1 values read here (one place).
_STATE_OK, _STATE_ONLY_ENGLISH = "ok", "only_english"
_CHECK_FAILED = "settings.check_failed"
_BROKEN_NOTE = ("critical", "high")

# value reader for manual issues: wanted texts in, readable values out (hub.issues.values).
ValuesFn = Callable[[set[tuple[str, str, str]]], dict]


@dataclass
class Candidate:
    """One issue a check reports now (not yet matched with the database)."""

    source: str
    rule: str
    locale: str
    resource: str
    key: str
    title_key: str
    title_params: dict
    severity: str
    count: int
    samples: list

    @property
    def signature(self) -> str:
        """The issue's identity (``signatures.signature``)."""
        return S.signature(self.source, self.rule, self.locale, self.resource, self.key)


@dataclass
class Scan:
    """What one check says, by source.

    ``ran``: sources that ran. ``partial``: sources that ran but whose list
    was cut or partly failed, so absence there proves nothing.
    ``keep``: signatures that must not close even though absent (a settings
    rule that crashed). ``found``: candidates by signature. ``texts_rows``:
    the problem rows, for the manual-issue rule.
    """

    ran: set[str] = field(default_factory=set)
    partial: set[str] = field(default_factory=set)
    keep: set[str] = field(default_factory=set)
    found: dict[str, Candidate] = field(default_factory=dict)
    texts_rows: list[dict] = field(default_factory=list)
    # The check says it never checks settings in this folder (``hub_repo``).
    skipped_settings: bool = False


@dataclass
class Result:
    """Issue numbers changed by one sync, and the sources that ran (issues-change.v1)."""

    opened: list[int] = field(default_factory=list)
    reopened: list[int] = field(default_factory=list)
    closed: list[int] = field(default_factory=list)
    updated: list[int] = field(default_factory=list)
    sources_ran: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        """The ``changes`` object of issues-change.v1."""
        return {"opened": self.opened, "reopened": self.reopened, "closed": self.closed,
                "updated": self.updated}


def project_relative(text: str, folder: str | None) -> str:
    """*text* as a project-relative forward-slash path when it is a path inside *folder*.

    An absolute path outside the project becomes ``""``: the database keeps
    project-relative paths only, so no user folder ever lands in it. Text
    that is not an absolute path (a relative path, a rule id) is kept, with
    forward slashes.
    """
    value = (text or "").strip()
    windows = PureWindowsPath(value)
    # Not absolute on either platform: already relative (or not a path at all).
    if not (windows.is_absolute() or PurePosixPath(value).is_absolute()):
        return value.replace("\\", "/")
    # An absolute path is kept only when it is inside the project.
    if folder:
        base = os.path.normcase(os.path.normpath(folder))
        target = os.path.normcase(os.path.normpath(value))
        try:
            inside = os.path.commonpath([base, target]) == base
        except ValueError:
            # Different drives: certainly outside.
            inside = False
        if inside:
            return Path(os.path.relpath(os.path.normpath(value), os.path.normpath(folder))).as_posix()
    return ""


def _text_candidates(rows: list[dict]) -> dict[str, Candidate]:
    """One candidate per (kind, language) of the problem rows that are not accepted (``known``)."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        # On the project's known-problems list: accepted, not an issue.
        if row.get("known"):
            continue
        groups.setdefault((row["kind"], row["locale"]), []).append(row)
    out: dict[str, Candidate] = {}
    for (kind, locale), items in sorted(groups.items()):
        items.sort(key=lambda r: (r["resource"], r["key"]))
        # Broken when any row is broken; missing and warnings are warnings (they never damage output).
        severity = _store.SEVERITY_BROKEN if any(r["severity"] == "broken" for r in items) else _store.SEVERITY_WARNING
        samples = [{"resource": r["resource"], "key": r["key"], "line": r.get("line")}
                   for r in items[:SAMPLE_LIMIT]]
        cand = Candidate(S.TEXTS, kind, locale, "", "", TITLE_TEXTS, {"kind": kind, "locale": locale},
                         severity, len(items), samples)
        out[cand.signature] = cand
    return out


def _settings(scan: Scan, notes: list[dict], folder: str | None, doctor: bool | None) -> None:
    """Settings candidates, and whether the settings check ran (see the module text)."""
    failed = [n for n in notes if n.get("rule_id") == _CHECK_FAILED]
    # The whole settings check could not run (a failure note naming no rule): nothing is known.
    if any(not n.get("evidence") for n in failed):
        return
    # Without --doctor the list is empty by design; an empty list read from a file proves nothing either.
    ran = doctor if doctor is not None else bool(notes)
    if not ran:
        return
    scan.ran.add(S.SETTINGS)
    # A rule that crashed did not run: its issue must not close on silence.
    scan.keep |= {S.signature(S.SETTINGS, n["evidence"]) for n in failed}
    groups: dict[str, list[dict]] = {}
    for note in notes:
        # Crash notes are tool failures, not findings of a rule.
        if note.get("rule_id") == _CHECK_FAILED:
            continue
        groups.setdefault(note["rule_id"], []).append(note)
    for rule_id, items in sorted(groups.items()):
        severity = (_store.SEVERITY_BROKEN if any(n.get("severity") in _BROKEN_NOTE for n in items)
                    else _store.SEVERITY_WARNING)
        # Only the evidence (a place), never the detail line: details can carry absolute paths.
        # Fix: the left-out manifest files are what Add to Settings adds, so a cut list added only
        # the first ones and still read as done. That rule keeps every file.
        kept = items if rule_id == _MANIFEST_RULE else items[:SAMPLE_LIMIT]
        samples = [{"evidence": project_relative(n.get("evidence", ""), folder)} for n in kept]
        cand = Candidate(S.SETTINGS, rule_id, "", "", "", TITLE_SETTINGS, {"rule": rule_id}, severity,
                         len(items), samples)
        scan.found[cand.signature] = cand


def _recheck_listed(scan: Scan, folder: Path, existing: dict[str, dict]) -> None:
    """Run the rules of the listed settings issues when the check skipped the settings (``hub_repo``).

    Fix: an issue raised before the check began to skip the tool's own folder stayed open for good,
    because nothing ran its rule again: no fix could ever close it. Only rules that already have an
    issue are run, so the skipped check still raises nothing new.
    """
    listed = {row["rule"]: sig for sig, row in existing.items() if row["source"] == S.SETTINGS}
    # No settings issue on record: nothing to recheck, and the skip stands as it is.
    if not listed:
        return
    rules = [rule for rule in _rules.all_rules() if rule.rule_id in listed]
    failures: list[tuple[str, str]] = []
    found = _rules.run(folder, folder.name, rules=rules, failures=failures)
    notes = [{"rule_id": f.rule_id, "severity": f.severity, "evidence": f.evidence} for f in found]
    # A crashed rule is said the way the full check says it, so its issue is kept.
    notes += [{"rule_id": _CHECK_FAILED, "severity": "high", "evidence": rule_id} for rule_id, _error in failures]
    _settings(scan, notes, str(folder), True)
    # An issue whose rule this build does not register was not rechecked: it must not close on silence.
    scan.keep |= {sig for rule_id, sig in listed.items() if rule_id not in {r.rule_id for r in rules}}


def _unused(scan: Scan, doc: dict) -> None:
    """Unused-text candidates, one per English file, when the unused scan finished."""
    totals = doc.get("totals") or {}
    # Not counted (scan failed) or not finished: the source did not run.
    if totals.get("unused") is None or totals.get("unused_pending"):
        return
    scan.ran.add(S.UNUSED)
    groups: dict[str, list[dict]] = {}
    for item in doc.get("unused") or []:
        # Code may still build this key: uncertain, never an issue (ruling R31).
        if item.get("dynamic"):
            continue
        groups.setdefault(item["resource"], []).append(item)
    for resource, items in sorted(groups.items()):
        items.sort(key=lambda i: i["key"])
        samples = [{"resource": i.get("file") or resource, "key": i["key"], "line": i.get("line")}
                   for i in items[:SAMPLE_LIMIT]]
        cand = Candidate(S.UNUSED, S.RULE_UNUSED, "", resource, "", TITLE_UNUSED, {"resource": resource},
                         _store.SEVERITY_WARNING, len(items), samples)
        scan.found[cand.signature] = cand


def _extra(scan: Scan, doc: dict) -> None:
    """Extra-key candidates, one per language."""
    extra = doc.get("extra_keys")
    # Older documents or states without the field: the source did not run.
    if not isinstance(extra, dict):
        return
    scan.ran.add(S.EXTRA)
    items = extra.get("items") or []
    # Keys were cut from the list: a language absent from it may still have some.
    if extra.get("count", len(items)) > len(items):
        scan.partial.add(S.EXTRA)
    groups: dict[str, list[dict]] = {}
    for item in items:
        groups.setdefault(item["locale"], []).append(item)
    for locale, rows in sorted(groups.items()):
        rows.sort(key=lambda i: (i["resource"], i["key"]))
        samples = [{"resource": i["resource"], "key": i["key"], "line": i.get("line")} for i in rows[:SAMPLE_LIMIT]]
        cand = Candidate(S.EXTRA, S.RULE_EXTRA, locale, "", "", TITLE_EXTRA, {"locale": locale},
                         _store.SEVERITY_WARNING, len(rows), samples)
        scan.found[cand.signature] = cand


def _saved(scan: Scan, doc: dict) -> None:
    """The bad-saved-translations candidate, when they could be read."""
    saved = doc.get("saved_translations")
    # null: could not be read (or the state is not ok): the source did not run.
    if not isinstance(saved, dict):
        return
    scan.ran.add(S.SAVED)
    found = int(saved.get("found") or 0)
    # None bad: nothing to raise, and an open issue closes.
    if found <= 0:
        return
    cand = Candidate(S.SAVED, S.RULE_SAVED, "", "", "", TITLE_SAVED, {"count": found},
                     _store.SEVERITY_WARNING, found, [])
    scan.found[cand.signature] = cand


def scan_document(doc: dict, *, rows: list[dict] | None = None, doctor: bool | None = None) -> Scan:
    """Read one ``project-check.v1`` document into a :class:`Scan`.

    *rows* are the check's uncut problem rows when the caller has them (the
    check itself); otherwise ``problems[]`` is used and a cut list
    (``problems_truncated``) makes the texts source partial. *doctor* says
    whether the settings check ran; None (a document read from a file)
    infers it from a non-empty ``settings_notes``.
    """
    scan = Scan()
    scan.skipped_settings = doc.get("hub_repo") is True
    state = doc.get("state")
    folder = (doc.get("project") or {}).get("folder")
    # Settings notes are filled in every state with --doctor.
    _settings(scan, doc.get("settings_notes") or [], folder, doctor)
    # Translation sources only exist when the files loaded.
    if state == _STATE_OK:
        scan.ran.add(S.TEXTS)
        scan.texts_rows = list(rows if rows is not None else doc.get("problems") or [])
        # A cut list cannot prove a (kind, language) clean.
        if rows is None and doc.get("problems_truncated"):
            scan.partial.add(S.TEXTS)
        scan.found.update(_text_candidates(scan.texts_rows))
        _extra(scan, doc)
        _saved(scan, doc)
    # The unused scan also runs for a project with only English.
    if state in (_STATE_OK, _STATE_ONLY_ENGLISH):
        _unused(scan, doc)
    return scan


def _candidate_fields(cand: Candidate, at: str) -> dict:
    """The columns a sighting sets on an issue."""
    return {"title_key": cand.title_key, "title_params": cand.title_params, "severity": cand.severity,
            "count": cand.count, "samples": cand.samples, "last_seen_at": at, "last_checked_at": at}


def _reopen_fields() -> dict:
    """The columns that clear a closure."""
    return {"status": _store.STATUS_REOPENED, "closed_at": None, "close_reason": None, "closed_by": None}


def _clear_ignore() -> dict:
    """The columns that end an ignore (set on unignore and on any closing)."""
    return {"ignored_at": None, "ignored_by": None, "ignore_reason": None}


def _ignore_detail(row: dict) -> dict | None:
    """The ``detail`` of a closing event: the ignore reason when the issue was ignored, so history keeps it."""
    # Only an ignored issue has a reason to carry over; any other closing has no detail.
    if row["status"] != _store.STATUS_IGNORED:
        return None
    return {"ignore_reason": row.get("ignore_reason"), "ignored_by": row.get("ignored_by")}


def _apply_auto(db: _store.Store, project: str, scan: Scan, existing: dict[str, dict], at: str,
                result: Result) -> None:
    """Open, update, reopen and close the automatic issues of one scan."""
    for sig, cand in scan.found.items():
        row = existing.get(sig)
        # First sighting: a new issue with the next number.
        if row is None:
            created = db.insert(project, {"signature": sig, "source": cand.source, "rule": cand.rule,
                                          "locale": cand.locale, "resource": cand.resource, "key": cand.key,
                                          "status": _store.STATUS_OPEN, "origin": _store.ORIGIN_AUTO,
                                          **_candidate_fields(cand, at)}, at=at, actor=ACTOR_TOOL)
            result.opened.append(created["number"])
            continue
        # Fixed before and back now: the same number, reopened, with a history row.
        if row["status"] == _store.STATUS_CLOSED:
            db.update(row["id"], {**_candidate_fields(cand, at), **_reopen_fields()})
            db.add_event(row["id"], at=at, action=_store.EVENT_REOPENED, reason=REASON_CHECK_FIRED,
                         actor=ACTOR_TOOL)
            result.reopened.append(row["number"])
            continue
        # Still there: refresh what it covers, nothing new. An ignored issue goes through here too and keeps
        # its status (the candidate fields never touch it), so a re-detection never re-surfaces it.
        db.update(row["id"], _candidate_fields(cand, at))
        result.updated.append(row["number"])
    for sig, row in existing.items():
        # Manual issues have their own rule; found ones were handled above.
        if row["origin"] != _store.ORIGIN_AUTO or sig in scan.found:
            continue
        # Its source did not run in this check: unchanged, "not rechecked since".
        if row["source"] not in scan.ran:
            continue
        # A cut list or a crashed rule proves nothing about this issue.
        if row["source"] in scan.partial or sig in scan.keep:
            continue
        # Absent from a complete run of its source: the check passed. An ignored issue closes the same way
        # (the problem is gone, so there is nothing left to ignore); its reason moves into the history.
        if row["status"] in _store.ACTIVE or row["status"] == _store.STATUS_IGNORED:
            db.update(row["id"], {"status": _store.STATUS_CLOSED, "closed_at": at,
                                  "close_reason": REASON_CHECK_PASSED, "closed_by": ACTOR_TOOL,
                                  "last_checked_at": at, **_clear_ignore()})
            db.add_event(row["id"], at=at, action=_store.EVENT_CLOSED, reason=REASON_CHECK_PASSED,
                         actor=ACTOR_TOOL, detail=_ignore_detail(row))
            result.closed.append(row["number"])
        else:
            # Already closed and still passing: only the time it was last confirmed.
            db.update(row["id"], {"last_checked_at": at})


def _apply_manual(db: _store.Store, scan: Scan, existing: dict[str, dict], at: str, values_fn: ValuesFn | None,
                  result: Result) -> None:
    """The manual-issue rules (see the module text); needs the texts source to have run."""
    # Without the translation check nothing is known about any named text.
    if S.TEXTS not in scan.ran:
        return
    manual = [row for row in existing.values() if row["origin"] == _store.ORIGIN_MANUAL]
    # No manual issue: read no file.
    if not manual:
        return
    firing = {(r["resource"], r["key"], r["locale"]) for r in scan.texts_rows}
    active = [row for row in manual if row["status"] in _store.ACTIVE]
    wanted = {(row["resource"], row["key"], row["locale"]) for row in active}
    values = values_fn(wanted) if values_fn is not None and wanted else {}
    complete = S.TEXTS not in scan.partial
    for row in manual:
        text = (row["resource"], row["key"], row["locale"])
        fires = text in firing
        # A closed manual issue whose text a check fires on again: reopened by the tool.
        if row["status"] == _store.STATUS_CLOSED:
            if fires:
                db.update(row["id"], {**_reopen_fields(), "last_seen_at": at, "last_checked_at": at})
                db.add_event(row["id"], at=at, action=_store.EVENT_REOPENED, reason=REASON_CHECK_FIRED,
                             actor=ACTOR_TOOL)
                result.reopened.append(row["number"])
            continue
        # A check confirms the problem: seen, stays open.
        if fires:
            db.update(row["id"], {"last_seen_at": at, "last_checked_at": at})
            continue
        # The value could not be read (or the row list was cut): unknown, unchanged.
        if text not in values or not complete:
            continue
        current = values[text]
        # Added before the value could be read: record it now as the starting value.
        if row["watch_value"] is None:
            db.update(row["id"], {"watch_value": current, "last_checked_at": at})
            continue
        # Changed and no check fires: the text was edited, so the tool closes it.
        if current != row["watch_value"]:
            db.update(row["id"], {"status": _store.STATUS_CLOSED, "closed_at": at,
                                  "close_reason": REASON_VALUE_CHANGED, "closed_by": ACTOR_TOOL,
                                  "last_checked_at": at})
            db.add_event(row["id"], at=at, action=_store.EVENT_CLOSED, reason=REASON_VALUE_CHANGED,
                         actor=ACTOR_TOOL)
            result.closed.append(row["number"])
        else:
            db.update(row["id"], {"last_checked_at": at})


def sync(hub: Path, folder: Path, doc: dict, *, at: str, rows: list[dict] | None = None,
         doctor: bool | None = None, values_fn: ValuesFn | None = None) -> Result:
    """Apply one check document to the project's issues (one transaction); IssuesStoreError on failure."""
    scan = scan_document(doc, rows=rows, doctor=doctor)
    result = Result(sources_ran=sorted(scan.ran))
    project = folder_id(folder)
    with _store.open_store(hub) as db, db.transaction():
        existing = {row["signature"]: row for row in db.issues(project)}
        # The check skips settings in the tool's own folder; the issues already listed are still rechecked.
        if scan.skipped_settings:
            _recheck_listed(scan, Path(folder), existing)
            result.sources_ran = sorted(scan.ran)
        _apply_auto(db, project, scan, existing, at, result)
        _apply_manual(db, scan, existing, at, values_fn, result)
    for numbers in (result.opened, result.reopened, result.closed, result.updated):
        numbers.sort()
    return result


@dataclass
class Outcome:
    """The result of a manual action: the issue (or None), what happened, and a refusal reason key."""

    issue: dict | None
    changes: Result
    reason_key: str | None = None
    # The history record the action wrote (Mark Fixed, Ignore), so the screen's Undo can name exactly it.
    event_id: int | None = None


# Refusal reason keys of the manual actions (catalog hub/l10n/locales/en/issues.json).
REFUSE_NOT_FOUND = "issues.refuse.not_found"
REFUSE_AUTO = "issues.refuse.auto_close"
REFUSE_CLOSED = "issues.refuse.already_closed"
REFUSE_IGNORED = "issues.refuse.already_ignored"
REFUSE_NOT_IGNORED = "issues.refuse.not_ignored"
# Undo: the issue changed after the action it would take back (a check, another person, an earlier Undo).
REFUSE_CHANGED = "issues.refuse.changed_since"


def add_manual(hub: Path, folder: Path, *, resource: str, key: str, locale: str, title: str, at: str,
               actor: str, note: str | None = None, value: str | None = None) -> Outcome:
    """Add a manual issue naming one text; an existing one is returned (or reopened), never doubled.

    *value* is the text's current value (``values.read_values``); None when
    it could not be read, in which case the next check records it.
    """
    project = folder_id(folder)
    sig = S.signature(S.MANUAL, S.RULE_MANUAL, locale, resource, key)
    result = Result()
    with _store.open_store(hub) as db, db.transaction():
        row = db.by_signature(project, sig)
        # The same text was reported before and is still open (or ignored): the same issue, no duplicate.
        # An ignored one must not fall through to the reopen branch below: that would end the ignore
        # silently and leave its fields set. A person ends an ignore only with "Stop Ignoring".
        if row is not None and row["status"] != _store.STATUS_CLOSED:
            return Outcome(row, result)
        # Reported before and closed: reopened under its number, with the new title and value.
        if row is not None:
            db.update(row["id"], {**_reopen_fields(), "title_params": {"text": title}, "watch_value": value,
                                  "note": note if note is not None else row["note"]})
            db.add_event(row["id"], at=at, action=_store.EVENT_REOPENED, reason=REASON_ADDED_AGAIN, actor=actor)
            result.reopened.append(row["number"])
            return Outcome(db.by_number(project, row["number"]), result)
        created = db.insert(project, {"signature": sig, "source": S.MANUAL, "rule": S.RULE_MANUAL,
                                      "locale": locale, "resource": resource, "key": key,
                                      "title_key": TITLE_MANUAL, "title_params": {"text": title},
                                      "severity": _store.SEVERITY_WARNING, "status": _store.STATUS_OPEN,
                                      "origin": _store.ORIGIN_MANUAL, "count": 1,
                                      "samples": [{"resource": resource, "key": key, "line": None}],
                                      "note": note, "watch_value": value}, at=at, actor=actor)
        result.opened.append(created["number"])
        return Outcome(created, result)


def set_note(hub: Path, folder: Path, number: int, *, text: str, at: str, actor: str) -> Outcome:
    """Replace an issue's note and record it in its history (any origin, any status)."""
    project = folder_id(folder)
    result = Result()
    with _store.open_store(hub) as db, db.transaction():
        row = db.by_number(project, number)
        # No such issue in this project.
        if row is None:
            return Outcome(None, result, REFUSE_NOT_FOUND)
        db.update(row["id"], {"note": text})
        db.add_event(row["id"], at=at, action=_store.EVENT_NOTE, actor=actor, detail={"note": text})
        result.updated.append(number)
        return Outcome(db.by_number(project, number), result)


def close_manual(hub: Path, folder: Path, number: int, *, at: str, actor: str) -> Outcome:
    """Mark a manual issue fixed, recording who; automatic issues are refused (the tool closes them)."""
    project = folder_id(folder)
    result = Result()
    with _store.open_store(hub) as db, db.transaction():
        row = db.by_number(project, number)
        # No such issue in this project.
        if row is None:
            return Outcome(None, result, REFUSE_NOT_FOUND)
        # An automatic issue closes only when its check passes; a hand close would hide a live problem.
        if row["origin"] != _store.ORIGIN_MANUAL:
            return Outcome(row, result, REFUSE_AUTO)
        # Closing twice would add a misleading second history row.
        if row["status"] == _store.STATUS_CLOSED:
            return Outcome(row, result, REFUSE_CLOSED)
        # An ignored hand-made issue may still be marked fixed; the ignore ends with it and its reason is kept.
        db.update(row["id"], {"status": _store.STATUS_CLOSED, "closed_at": at,
                              "close_reason": REASON_MARKED_FIXED, "closed_by": actor, **_clear_ignore()})
        event = db.add_event(row["id"], at=at, action=_store.EVENT_CLOSED, reason=REASON_MARKED_FIXED, actor=actor,
                             detail=_ignore_detail(row))
        result.closed.append(number)
        return Outcome(db.by_number(project, number), result, event_id=event)


def ignore_issue(hub: Path, folder: Path, number: int, *, reason: str, at: str, actor: str) -> Outcome:
    """Mark an open (or reopened) issue ignored with a reason, recording who and when (any origin).

    The issue keeps its number and signature; later checks still update it
    but never count it as open (see the module text).
    """
    project = folder_id(folder)
    result = Result()
    with _store.open_store(hub) as db, db.transaction():
        row = db.by_number(project, number)
        # No such issue in this project.
        if row is None:
            return Outcome(None, result, REFUSE_NOT_FOUND)
        # A closed issue has nothing left to ignore; it reopens by itself if the problem comes back.
        if row["status"] == _store.STATUS_CLOSED:
            return Outcome(row, result, REFUSE_CLOSED)
        # Ignoring twice would overwrite who and why without a reason to; the first ignore stands.
        if row["status"] == _store.STATUS_IGNORED:
            return Outcome(row, result, REFUSE_IGNORED)
        db.update(row["id"], {"status": _store.STATUS_IGNORED, "ignored_at": at, "ignored_by": actor,
                              "ignore_reason": reason})
        event = db.add_event(row["id"], at=at, action=_store.EVENT_IGNORED, actor=actor,
                             detail={"ignore_reason": reason})
        result.updated.append(number)
        return Outcome(db.by_number(project, number), result, event_id=event)


def unignore_issue(hub: Path, folder: Path, number: int, *, at: str, actor: str) -> Outcome:
    """Stop ignoring an issue: back to ``reopened`` when its last lifecycle event was a reopen, else ``open``."""
    project = folder_id(folder)
    result = Result()
    with _store.open_store(hub) as db, db.transaction():
        row = db.by_number(project, number)
        # No such issue in this project.
        if row is None:
            return Outcome(None, result, REFUSE_NOT_FOUND)
        # Only an ignored issue can stop being ignored; anything else would change a status by accident.
        if row["status"] != _store.STATUS_IGNORED:
            return Outcome(row, result, REFUSE_NOT_IGNORED)
        # Restore the status it had: a "back again" issue stays marked as back again.
        status = _active_status(db, row)
        db.update(row["id"], {"status": status, **_clear_ignore()})
        db.add_event(row["id"], at=at, action=_store.EVENT_UNIGNORED, actor=actor,
                     detail={"ignore_reason": row.get("ignore_reason")})
        result.updated.append(number)
        return Outcome(db.by_number(project, number), result)


def _active_status(db: _store.Store, row: dict) -> str:
    """``reopened`` when the issue's last opening was a reopen by a check or a person, else ``open``.

    The reopen an Undo writes is left out: taking back a Mark Fixed returns the issue to the status it had,
    and must not make a first-time issue read "back again" later.
    """
    last = db.last_action(row["id"], (_store.EVENT_OPENED, _store.EVENT_REOPENED), skip_reason=REASON_UNDONE)
    return _store.STATUS_REOPENED if last == _store.EVENT_REOPENED else _store.STATUS_OPEN


def undo_action(hub: Path, folder: Path, number: int, event_id: int, *, at: str, actor: str) -> Outcome:
    """Take back a person's Mark Fixed or Ignore (the event *event_id*), or refuse when the issue changed since.

    The plan 6b and 9.8 Undo for the Issues screen. The issue database is shared by every project, so a file
    backup of it could not be put back without undoing other projects' changes; the history (append-only)
    is the backup instead. An Undo goes ahead only while that event is still the issue's newest change of
    status (notes do not count), so it never overwrites what a check or a person did after it, and a second
    Undo refuses (its own event is then the newest). Like every action here, it appends to the history.
    """
    project = folder_id(folder)
    result = Result()
    with _store.open_store(hub) as db, db.transaction():
        row = db.by_number(project, number)
        # No such issue in this project.
        if row is None:
            return Outcome(None, result, REFUSE_NOT_FOUND)
        last = db.last_event(row["id"], skip=(_store.EVENT_NOTE,))
        # A later change of status (or an Undo done before) owns the issue now: nothing is written.
        if last is None or last["id"] != event_id:
            return Outcome(row, result, REFUSE_CHANGED)
        closed_by_hand = (last["action"] == _store.EVENT_CLOSED and last["reason"] == REASON_MARKED_FIXED
                          and row["status"] == _store.STATUS_CLOSED)
        ignored = last["action"] == _store.EVENT_IGNORED and row["status"] == _store.STATUS_IGNORED
        # Only these two person actions are undone here; any other event (a check's) is not a person's to undo.
        if not (closed_by_hand or ignored):
            return Outcome(row, result, REFUSE_CHANGED)
        reopen = {"closed_at": None, "close_reason": None, "closed_by": None}
        detail = last["detail"] if isinstance(last["detail"], dict) else None
        if closed_by_hand and detail is not None:
            # It was ignored when marked fixed (the closing event kept the reason): it goes back to ignored, with
            # the time of the ignore it had. Recorded as an ignore, so the trend replays it as not open.
            since = db.last_event(row["id"], only=(_store.EVENT_IGNORED,))
            db.update(row["id"], {**reopen, "status": _store.STATUS_IGNORED, "ignored_at": since["at"] if since else at,
                                  "ignored_by": detail.get("ignored_by"), "ignore_reason": detail.get("ignore_reason")})
            db.add_event(row["id"], at=at, action=_store.EVENT_IGNORED, reason=REASON_UNDONE, actor=actor,
                         detail={"ignore_reason": detail.get("ignore_reason")})
        elif closed_by_hand:
            # Open (or back again) before the Mark Fixed: that status returns, as a reopen the trend skips.
            db.update(row["id"], {**reopen, "status": _active_status(db, row)})
            db.add_event(row["id"], at=at, action=_store.EVENT_REOPENED, reason=REASON_UNDONE, actor=actor)
        else:
            # Undo of an Ignore: the same change as Stop Ignoring, recorded as an Undo.
            db.update(row["id"], {"status": _active_status(db, row), **_clear_ignore()})
            db.add_event(row["id"], at=at, action=_store.EVENT_UNIGNORED, reason=REASON_UNDONE, actor=actor,
                         detail={"ignore_reason": row.get("ignore_reason")})
        result.updated.append(number)
        return Outcome(db.by_number(project, number), result)


def list_issues(hub: Path, folder: Path) -> list[dict]:
    """Every issue of the project (empty when nothing was ever recorded); IssuesStoreError on damage."""
    db = _store.open_store(hub, create=False)
    # No database yet: nothing was ever recorded for any project.
    if db is None:
        return []
    with db:
        return db.issues(folder_id(folder))


# Trend window (issues.v1 ``trend``): the newest checks, at most this many, and none older than this many days.
TREND_CHECKS = 14
TREND_DAYS = 30
# Close reasons the tool writes during a check (a person's "mark fixed" is not a check).
_CHECK_CLOSE_REASONS = (REASON_CHECK_PASSED, REASON_VALUE_CHANGED)


def _check_effect(event: dict) -> str | None:
    """``"opened"``, ``"fixed"`` or None: what one event says about the check that wrote it.

    Only events a sync writes count, told apart by what only a sync writes
    (never by the actor, which ``--by`` lets a person set to anything): the
    ``opened`` event of an automatic issue, a reopen with ``check_fired``, and
    a close with ``check_passed`` or ``value_changed``. A hand-made issue's
    ``opened``, a reopen by ``add`` and a "mark fixed" are a person's actions,
    not checks, so they make no trend point.
    """
    action, reason = event["action"], event["reason"]
    # New (an automatic issue is only ever opened by a check) or back again (fired by a check).
    if (action == _store.EVENT_OPENED and event["origin"] == _store.ORIGIN_AUTO) or (
            action == _store.EVENT_REOPENED and reason == REASON_CHECK_FIRED):
        return "opened"
    # Closed by the tool during a check: the problem went away (or the named text was edited).
    if action == _store.EVENT_CLOSED and reason in _CHECK_CLOSE_REASONS:
        return "fixed"
    return None


def _after(event: dict, current: str | None) -> str | None:
    """The issue's state after *event*: ``"active"``, ``"ignored"``, ``"closed"``, or *current* when unchanged."""
    action = event["action"]
    # Opened, back again, or no longer ignored: needs work (counted in open_total).
    if action in (_store.EVENT_OPENED, _store.EVENT_REOPENED, _store.EVENT_UNIGNORED):
        return "active"
    # Ignored: known and accepted, so it leaves open_total exactly as summary.broken/warning leave it out.
    if action == _store.EVENT_IGNORED:
        return "ignored"
    # Closed by a check or by hand: no longer open either way.
    if action == _store.EVENT_CLOSED:
        return "closed"
    # A note (or an action this build does not know) changes no state.
    return current


def trend_points(events: list[dict], *, now: _dt.datetime, checks: int = TREND_CHECKS,
                 days: int = TREND_DAYS) -> list[dict]:
    """The trend of one project from its events (oldest first): one point per check that changed something.

    A check is the group of sync events with one time stamp (one sync is one
    transaction with one ``at``). A check that changed nothing writes no
    event, so it is not a point; the events table cannot tell it apart from
    no check at all, and a table of its own was not worth adding for a 0/0
    bar. ``open_total`` is the number of open and reopened issues right after
    the check, found by replaying every event of the project (person actions
    included: an ignore between two checks lowers it). Window: the last
    *checks* points that are at most *days* old, whichever gives fewer.
    """
    state: dict[int, str | None] = {}
    points: list[dict] = []
    by_at: dict[str, dict] = {}
    active = 0
    for event in events:
        before = state.get(event["issue_id"])
        after = _after(event, before)
        state[event["issue_id"]] = after
        # A running count instead of a recount per event: a long history stays linear.
        active += (after == "active") - (before == "active")
        effect = _check_effect(event)
        # A person's action only moves the replayed state (seen in the next check's total), never a point.
        if effect is None:
            continue
        point = by_at.get(event["at"])
        # First event of this check: a new point.
        if point is None:
            point = {"checked_at": event["at"], "opened": 0, "fixed": 0, "open_total": 0}
            by_at[event["at"]] = point
            points.append(point)
        point[effect] += 1
        # The total after the check's latest event so far; its last event leaves the final one.
        point["open_total"] = active
    cutoff = now - _dt.timedelta(days=days)
    # Older than the day window (or an unreadable time): left out before the newest *checks* are taken.
    recent = [p for p in points if (_when(p["checked_at"]) or cutoff - _dt.timedelta(seconds=1)) >= cutoff]
    return recent[-checks:]


def _when(stamp: str) -> _dt.datetime | None:
    """A stored ``YYYY-MM-DDTHH:MM:SSZ`` time as an aware datetime; None when it cannot be read.

    ``Z`` is replaced by ``+00:00`` because ``fromisoformat`` accepts ``Z`` only
    from Python 3.11 on; the cloud interpreter may be older.
    """
    try:
        when = _dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        # A time the tool did not write: left out of the window rather than guessed.
        return None
    # A time without a zone is read as UTC, as the tool writes every time in UTC.
    return when if when.tzinfo is not None else when.replace(tzinfo=_dt.timezone.utc)


def trend(hub: Path, folder: Path, *, now: _dt.datetime | None = None) -> list[dict]:
    """The project's trend points (:func:`trend_points`); empty when nothing was ever recorded."""
    db = _store.open_store(hub, create=False)
    # No database yet: no check ever changed anything.
    if db is None:
        return []
    with db:
        events = db.project_events(folder_id(folder))
    return trend_points(events, now=now or _dt.datetime.now(_dt.timezone.utc))


def issue_events(hub: Path, folder: Path, number: int) -> tuple[dict | None, list[dict]]:
    """One issue and its history, or ``(None, [])`` when there is no such issue."""
    db = _store.open_store(hub, create=False)
    # No database yet: no issue has any history.
    if db is None:
        return None, []
    with db:
        row = db.by_number(folder_id(folder), number)
        # Unknown number: nothing to show.
        if row is None:
            return None, []
        return row, db.events(row["id"])
