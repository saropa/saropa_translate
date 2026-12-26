"""The unified project check: one pass over a folder, one ``project-check.v1`` document.

Folds together what used to take five commands: the audit (counts and
validator findings), the strict catalog gate (missing texts, the known
problems list), the key scan (unused texts and where code uses each text),
the settings check (``doctor``, with ``--doctor``) and coverage (per
language shares). It also carries what the old scripts add to these:
``verify_locales`` and the garbage scan (``oldchecks``), the old tool's bad
saved translations (``saved``), and which rows ``repair`` can fix
(``fixes``). It runs no model and needs no daemon.

Writes go only to the tool's data folder: the silent registration, the
per-file cache, the change-note record, the audit file and one progress
history point. The project itself is only read.

Steps, each with a progress line (contract C-A): ``detect``,
``read_source``, ``read_locale``, ``settings`` (with ``--doctor``),
``unused`` (the slowest, so last before saving) and ``save``. With
``--doctor`` the settings step runs in every state, also when the check
stops early (no translation files, only English, a load failure); those
states write nothing at all.
"""
from __future__ import annotations

import contextlib
import gc
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from hub import audit as _audit
from hub import causes
from hub import configcheck
from hub.audit import c5
from hub.configcheck import files, notefix, runner as _rules
from hub.keyscan import KeyScanError
from hub.l10n import t
from hub.memory import StoreReadError
from hub.project_config import detect
from hub.prompts import languages as _languages
from hub.settings import paths, registry
from hub.validate import VALIDATOR_VERSION
from hub.variants import coverage
from hub.variants import generate as variant_rules
from hub.variants import varieties
from hub.write import baseline as _baseline

from . import catalogs, document, fixes, labels, oldchecks, outdated, project, saved, setupchecks, sourcelint, store
from . import unused as _unused

# Progress step ids (docs/contracts/saropa-progress.md, health row).
STEP_DETECT, STEP_SOURCE, STEP_LOCALE = "detect", "read_source", "read_locale"
STEP_SETTINGS, STEP_UNUSED, STEP_SAVE = "settings", "unused", "save"
# rule_id of a settings note that says a settings check could not run (not a C8 rule id).
SETTINGS_CHECK_FAILED = "settings.check_failed"
# rule_id of a settings note that says the settings leave out the extension's manifest strings.
MANIFEST_NOT_LISTED = "settings.manifest_not_listed"
# rule_id of a settings note that says a text kept in English has a translation anyway (error type A18).
ENGLISH_ONLY_TRANSLATED = "settings.english_only_translated"
# Keys named in one such note; the count beside them stays exact.
_SHOWN_KEYS = 10
# reason_key of ``issues_error``: the check finished but the issue database was not updated.
ISSUES_SYNC_FAILED = "issues.error.sync_failed"

# progress(step, done, total, item, name): the caller turns it into a localized line;
# *name* is the item as a person reads it (a language name for a language tag).
Progress = Callable[[str, "int | None", "int | None", "str | None", "str | None"], None]


@dataclass
class Outcome:
    """The document and what the caller should say besides it."""

    doc: dict
    # Technical detail of a failure, for stderr and the log; never on a screen.
    detail: str = ""
    # Problems while saving (cache, audit file, history): said, never a failed check.
    notes: list[str] = field(default_factory=list)
    # What the issue sync changed (hub.issues.sync.Result); None when it did not run or failed.
    issues: object | None = None


def _silent(step: str, done: int | None = None, total: int | None = None, item: str | None = None,
            name: str | None = None) -> None:
    """Default progress sink: nothing."""


def _language_names(config) -> dict[str, str]:
    """English language names for the screens: the project's own name first, then the tool's table."""
    out: dict[str, str] = {}
    for locale in config.locales:
        try:
            out[locale] = _languages.name(locale, override=config.language_name(locale))
        except _languages.UnknownLanguage:
            # The prompt table has no rows for the rule-made English tags (no model is asked for them), which
            # showed raw codes; then the tag itself is still an honest label.
            out[locale] = varieties.display_name(locale) or locale
    return out


def _rules_blocked(found: project.Found, hub: Path) -> str | None:
    """``read_only``, ``not_allowed`` or None: whether the rules may write this project's variant files."""
    from hub.write import approval  # noqa: PLC0415 - the write layer, loaded on use

    if approval.is_read_only(found.folder):
        return "read_only"
    entry = registry.find(registry.load(hub), found.name)
    # The one write gate's own answer: an unregistered or unapproved project is not written.
    return None if entry is not None and entry.migration_approved else "not_allowed"


def _project_block(found: project.Found) -> dict:
    """``project`` of the document."""
    return {"name": found.name, "folder": str(found.folder), "kind": found.kind, "registered": found.registered}


# Marker of the hub's own repository: a file that exists in the hub checkout and in no user project.
# This module is itself that file, so the marker cannot drift out of sync with the code it guards, and
# it is found by content under the folder, not by where this checkout lives: a renamed folder, a
# symlinked checkout or a second clone of the hub all carry it, while a user project never does.
# Overridable so a test can name another marker.
HUB_MARKER = Path("scripts") / ".shared" / "hub" / "health" / "check.py"


def _is_hub_repo(folder: Path) -> bool:
    """True when *folder* is a checkout of the hub's own repository (the settings check skips it).

    The hub's code is not a user project: the settings rules read it as one and produce notes about
    the tool's internals (engine files, build scripts) that the user cannot act on.
    """
    try:
        # resolve() first so a symlinked folder is judged by the real tree it points at.
        return (Path(folder).resolve() / HUB_MARKER).is_file()
    except OSError:
        # An unresolvable path is not the hub; the check runs as for any project.
        return False


def is_hub_repo(folder: Path) -> bool:
    """Public name of :func:`_is_hub_repo`: the commit and publish check skip the settings rules there too."""
    return _is_hub_repo(folder)


def _skip_hub_settings(doc: dict, folder: Path, doctor: bool) -> bool:
    """True when the settings check is skipped because *folder* is the hub repo; sets the notes to null.

    The one place that decides the skip (single source of truth for the early states and the full
    check). null (not an empty list) says "not checked", so the screen hides the notes card instead
    of showing a green "no notes" it never earned. Without ``doctor`` nothing is decided here: the
    notes keep their normal not-requested value.

    ``hub_repo`` is set here too, so a screen can say why the notes are absent (an explicit field, not
    a guess from the null notes: null also means "hidden" for other reasons).
    """
    if not doctor or not _is_hub_repo(folder):
        return False
    doc["settings_notes"] = None
    doc["hub_repo"] = True
    return True


def _failed_note(detail: str, evidence: str = "") -> dict:
    """A red settings note that says part of the settings check could not run (never a pass)."""
    return {"rule_id": SETTINGS_CHECK_FAILED, "severity": "high", "detail": detail, "evidence": evidence}


def _manifest_notes(found: project.Found) -> list[dict]:
    """A red note per VS Code manifest the settings leave out, saying what to do next.

    Settings saved before the manifest was detected leave it out, and then its
    missing ``package.nls.<tag>.json`` files (a failing extension build) are
    reported nowhere. The note names the step that adds it; the settings are
    never changed here.
    """
    # No settings: detection itself lists the manifest, so there is nothing left out.
    if found.config is None:
        return []
    sources = [r.cfg.get("source") for r in found.config.resources]
    return [{"rule_id": MANIFEST_NOT_LISTED, "severity": "high", "evidence": d.source,
             "detail": t("health.settings.manifest_not_listed", folder=str(found.folder), file=d.source)}
            for d in detect.unlisted(files.detected(found.folder), sources)]


def _english_only_notes(judged: catalogs.Catalogs) -> list[dict]:
    """A note per language file holding values for texts the settings keep in English (error type A18).

    The run never sends such a text (``translate.runner._skip_reason``), so the value is either a stray
    translation to remove or a sign that the setting is out of date; the note says which file and keys.
    """
    notes = []
    seen: set[str] = set()
    for pair in judged.pairs:
        keys = pair.result.get("english_only_translated") or []
        # One note per file, also when several English files share it.
        if not keys or pair.path in seen:
            continue
        seen.add(pair.path)
        shown = ", ".join(keys[:_SHOWN_KEYS]) + (f" and {len(keys) - _SHOWN_KEYS} more" if len(keys) > _SHOWN_KEYS else "")
        notes.append({"rule_id": ENGLISH_ONLY_TRANSLATED, "severity": "low", "evidence": pair.path,
                      "detail": t("health.settings.english_only_translated", count=len(keys), keys=shown)})
    return notes


def _quality_notes(found: project.Found, hub: Path, config, judged: catalogs.Catalogs) -> list[dict]:
    """The notes of ``sourcelint`` (English whitespace, brands, length hints, required keys, untracked sample).

    A failure here becomes one red "check failed" note: these checks read the project's files again, and
    a file that fails now must not end the check or hide the notes already made.
    """
    try:
        return sourcelint.all_notes(found.folder, hub, config, judged)
    except (OSError, ValueError, KeyError) as exc:
        return [_failed_note(t("health.settings.check_failed", rule="source.lint", error=f"{type(exc).__name__}: {exc}"),
                             "source.lint")]


def _with_fixes(notes: list[dict]) -> list[dict]:
    """Give every settings note its ``fix`` sentence and its group ``title``.

    A note without a fix is a warning with no way out (owner rule), and the screen groups the many
    near-identical notes of one rule into one card, which needs one title and one fix per rule.
    The titles come from the rule registry, read here so a rule's summary stays in one place.
    """
    summaries = {rule.rule_id: rule.summary for rule in _rules.all_rules()}
    for note in notes:
        _locate(note)
    return notefix.decorate(notes, summaries)


def _locate(note: dict) -> None:
    """Add ``file`` and ``line`` to one settings note (in place); ``evidence`` stays as it is.

    The Overview link, the Problems panel and the commit check open a note at its file and line;
    the split is done once here, by the configcheck parser, so no reader parses ``evidence``.
    A "check failed" note's evidence is a rule id, not a path, so it gets nulls: it opens nothing.
    """
    # The evidence of a failed-check note names a rule, never a file.
    if note.get("rule_id") == SETTINGS_CHECK_FAILED:
        note["file"], note["line"] = None, None
        return
    note["file"], note["line"] = _rules.split_evidence(note.get("evidence"))


def _settings_notes(found: project.Found) -> tuple[list[dict], list[dict], list[str] | None]:
    """``(settings_notes, C5 config findings, rules that ran)`` of the settings check (``doctor``).

    Runs in every state, so it needs no settings: without them the folder's
    own name is the project name. A rule that raises becomes one red note
    and is left out of the rules that ran; the other rules still report.
    Rules that ran is None when the tree itself could not be walked.
    """
    # The settings' name when there are settings, so audit references match; else the folder's name.
    name = found.config.name if found.config is not None else found.name
    # One session for the findings, the list of rules that ran and the manifest
    # note: they share the tree walk, the file texts and the catalog detection.
    with files.session():
        return _settings_session(found, name)


def _settings_session(found: project.Found, name: str) -> tuple[list[dict], list[dict], list[str] | None]:
    """The body of :func:`_settings_notes`, run inside its shared session."""
    failures: list[tuple[str, str]] = []
    try:
        items = configcheck.run(found.folder, name, failures=failures)
        checked = configcheck.checked_rules(found.folder, failures=failures)
    except Exception as exc:  # noqa: BLE001 - a broken walk must not hide the rest of the check
        # Fix: one crash here used to end the whole check; now it is one note and the rest goes on.
        return _with_fixes([_failed_note(t("health.settings.all_failed", error=f"{type(exc).__name__}: {exc}"))]), [], None
    # A rule that fails in both the predicate and the run is said once.
    crashed: dict[str, str] = {}
    for rule_id, error in failures:
        crashed.setdefault(rule_id, error)
    notes = [{"rule_id": f.rule_id, "severity": f.severity, "detail": f.detail, "evidence": f.evidence}
             for f in items]
    notes += [_failed_note(t("health.settings.check_failed", rule=rule_id, error=error), rule_id)
              for rule_id, error in crashed.items()]
    try:
        notes += _manifest_notes(found)
    except OSError as exc:
        # A folder that cannot be walked must not hide the other notes; it is said instead.
        notes.append(_failed_note(t("health.settings.check_failed", rule=MANIFEST_NOT_LISTED, error=str(exc)),
                                  MANIFEST_NOT_LISTED))
    try:
        # The three setup checks (resource in a vendored folder, languages on disk the list lacks, language with
        # no file) compare the settings with the disk; they share this session's one detection walk.
        notes += setupchecks.notes(found.folder, found.config, files.detected(found.folder))
    except (OSError, ValueError, KeyError) as exc:
        # A folder that cannot be walked must not hide the other notes; it is said instead.
        notes.append(_failed_note(t("health.settings.check_failed", rule="setup.checks", error=f"{type(exc).__name__}: {exc}"),
                                  "setup.checks"))
    try:
        # The old per-project folder is moved here when a project is opened by the check alone; what the move
        # did (or could not do) is a note, so it is visible in the card of the project.
        notes += setupchecks.folder_notes(found.folder)
    except (OSError, ValueError) as exc:
        notes.append(_failed_note(t("health.settings.check_failed", rule="setup.project_folder",
                                    error=f"{type(exc).__name__}: {exc}"), "setup.project_folder"))
    # Only real findings go into the audit file; a crash is not a finding of that rule.
    c5_items = [{"rule_id": f.rule_id, "severity": f.severity, "evidence": f.evidence, "detail": f.detail,
                 "audit_ref": f.audit_ref} for f in items]
    # A rule that crashed did not run, so its silence must never close a report as clean.
    return _with_fixes(notes), c5_items, [rule_id for rule_id in checked if rule_id not in crashed]


def _add_settings(doc: dict, found: project.Found, doctor: bool, progress: Progress) -> None:
    """Fill ``settings_notes`` for a check that stops early (no settings, only English, failed).

    The settings check reads only the project tree, so it does not need the
    translation files to load: a project with none, with an unsupported
    format, or with a file that fails to load still gets its notes. Nothing
    is written: these states save no cache, audit file or history.
    """
    # The settings check reads the whole project tree; only on request.
    if not doctor:
        return
    # The hub's own repo is not a user project: notes become null ("not checked").
    if _skip_hub_settings(doc, found.folder, doctor):
        return
    progress(STEP_SETTINGS, None, None, None, None)
    doc["settings_notes"] = _settings_notes(found)[0]


def _unused_progress(progress: Progress) -> Callable[[int, int, str], None]:
    """Adapt the check's progress sink to the unused scan's per-resource call.

    Each resource becomes one ``unused`` progress line with a count, so a scan that stalls shows which
    resource it is in instead of one silent step until the time limit.
    """
    def report(done: int, total: int, name: str) -> None:
        """One line: *done* of *total* resources, naming the one about to be read."""
        progress(STEP_UNUSED, done, total, name or None, None)
    return report


def _add_english_unused(doc: dict, found: project.Found, progress: Progress) -> None:
    """Fill ``unused`` and ``totals.unused`` of a project that has only English.

    Fix: the unused-text scan ran only for projects with a second language, so
    an English-only project never heard about texts no code uses. The scan is
    the same one (uncertain texts stay apart, flagged ``dynamic``, and out of
    the count). Like the rest of this state it writes nothing: no
    registration, cache, audit file or history.
    """
    progress(STEP_UNUSED, None, None, None, None)
    try:
        scanned = _unused.scan_resources(found.folder, found.english_resources, _unused_progress(progress))
    except KeyScanError:
        # Could not look: the count is null ("not counted"), never "none unused".
        doc["totals"]["unused"] = None
        return
    count = sum(1 for u in scanned.unused if not u["dynamic"])
    doc["unused"] = scanned.unused
    doc["totals"]["unused"] = count
    # The same unused group an ok document has, so every reader counts them alike.
    doc["groups"] = document.unused_groups(count)


@contextlib.contextmanager
def _collector_paused():
    """Pause the cyclic garbage collector for one check, then put it back as it was.

    A check builds hundreds of thousands of small objects that live until the
    document is done, so the collector only re-walks them (measured: 8% of a
    first check, 30% of a repeat one). Reference counting still frees the rest.
    """
    was_on = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        # A caller that had it off keeps it off.
        if was_on:
            gc.enable()


@_collector_paused()
def run(folder: Path, hub: Path, *, incremental: bool = False, doctor: bool = False,
        progress: Progress = _silent, generated_at: str | None = None, rows_locale: str | None = None) -> Outcome:
    """Check the project at *folder* (an existing folder) and return the document."""
    stamp_time = generated_at or _audit.utc_stamp()
    progress(STEP_DETECT, None, None, None, None)
    found = project.find(hub, folder)
    doc = document.base_document(generated_at=stamp_time, project=_project_block(found), state=document.FAILED)
    if found.error:
        doc["error"] = {"reason_key": found.error}
        # The load error stays the state; the settings notes are reported beside it.
        _add_settings(doc, found, doctor, progress)
        return Outcome(doc, found.detail)
    if found.config is None:
        # No second language: only English files, or no translation files at all.
        if found.english_only:
            doc["state"] = document.ONLY_ENGLISH
            doc["source"]["files"] = found.english_only
            doc["totals"]["texts"] = sum(f["texts"] for f in found.english_only)
        else:
            doc["state"] = document.NO_FILES
        # Fix: these states returned before the settings check, so most projects got no settings notes.
        _add_settings(doc, found, doctor, progress)
        # Unused texts matter before a second language exists too; still nothing is written.
        if found.english_only:
            _add_english_unused(doc, found, progress)
        return Outcome(doc)
    config = found.config
    # "rules-made" re-reads results kept from before rule-made files stopped counting as missing; the spelling
    # rule file's hash does the same when the rules change.
    cache_stamp = (f"{VALIDATOR_VERSION}:{found.config_stamp}:{oldchecks.rules_stamp()}"
                   f":rules-made-1:{variant_rules.rules_version()}")
    previous = store.load_files(hub, found.folder, cache_stamp) if incremental else {}
    names = _language_names(config)
    # The outdated record of the last check; None on the first one (no warnings can be told yet).
    history = outdated.load(hub, found.folder)
    try:
        judged = catalogs.read(found.folder, config, previous=previous, incremental=incremental,
                               on_source=lambda done, total: progress(STEP_SOURCE, done, total,
                                                                      document.SOURCE_LOCALE, None),
                               on_locale=lambda tag, done, total: progress(STEP_LOCALE, done, total, tag,
                                                                           names.get(tag, tag)),
                               history=history)
        # Each conflicted language file carries its Resolve Conflict preview, so the card shows the choices (and every
        # text a person must decide, with both versions) before the click. Read only: nothing is written here.
        _add_resolve_previews(found, config, judged.broken)
        known = _baseline.load(_baseline.baseline_path(found.folder))
        # Dismissed warnings leave before anything is counted, so every screen agrees.
        labels.drop_dismissed(judged, found.folder, hub)
    except (catalogs.ReadError, _baseline.BaselineError, StoreReadError) as exc:
        doc["error"] = {"reason_key": project.ERROR_UNREADABLE}
        # Fix (owner bug report, contacts): the screens got only the error line, so a duplicate key read as "correct
        # that file" with no button. The cause (duplicate_keys with its file, or file_unreadable) lets the failure
        # card offer the fix. Sent only with SAROPA_PROGRESS=json; the document is unchanged.
        causes.report_handled(exc)
        # A file that does not load (a duplicate key) is its own error; the settings notes still come.
        _add_settings(doc, found, doctor, progress)
        return Outcome(doc, str(exc))
    doc["state"] = document.OK
    # Said on the document, so a screen can tell "no outdated texts" from "not known yet".
    doc["outdated_tracking"] = outdated.TRACKING if history is not None else outdated.FIRST_CHECK
    c5_extra: list[dict] = []
    checked: list[str] | None = None
    # The settings check reads the whole project tree; only on request.
    # Fix: the hub's own repo was checked as a user project, so a user who opened the hub folder got
    # 18 notes about the tool's internals. It is skipped and the notes read "not checked" (null).
    # doctor is then False for the issue sync below too, so existing settings issues are left as they are.
    if _skip_hub_settings(doc, found.folder, doctor):
        doctor = False
    if doctor:
        progress(STEP_SETTINGS, None, None, None, None)
        doc["settings_notes"], c5_extra, checked = _settings_notes(found)
        # Needs the judged files, so it is added here rather than in the tree-only settings check.
        doc["settings_notes"] += _with_fixes(_english_only_notes(judged))
        # English-source, required-key and untracked-text notes read the same files through the adapters.
        doc["settings_notes"] += _with_fixes(_quality_notes(found, hub, config, judged))
        # What the tool will do with the project's own language lists (additive field): add new languages by
        # itself, or why not. The "why not" case is also a settings note with its fix; this field carries the
        # plain "added automatically" sentence a screen can show when there is nothing to fix.
        try:
            doc["language_lists"] = setupchecks.language_lists(found.folder, config)
        except OSError:
            # A folder that cannot be walked has already been said by the notes above; the field stays absent.
            pass
    progress(STEP_UNUSED, None, None, None, None)
    try:
        scanned = _unused.scan(found.folder, config, _unused_progress(progress))
    except KeyScanError:
        # Could not look: the count stays null and release stays blocked, never "none unused".
        scanned = None
    rows, unused_count = document.fill(doc, judged, order=list(config.locales), names=names,
                                       baseline=known, where=scanned.where if scanned else {},
                                       unused=scanned.unused if scanned else None, incremental=incremental,
                                       rows_locale=rows_locale,
                                       made_by={tag: coverage.made_by(config, tag) for tag in config.locales})
    # Why the rules cannot write here (None when they can): the screens never start a run that would be refused.
    doc["rules_blocked"] = _rules_blocked(found, hub)
    progress(STEP_SAVE, 0, 1, None, None)
    outcome = Outcome(doc)
    _add_removals(doc, hub, found, outcome.notes)
    doc["saved_translations"], saved_note = saved.count(hub, found.folder, config)
    outcome.notes += [n for n in (saved_note, fixes.fill(doc["problems"], judged, found.folder, config, hub)) if n]
    counts = document.counts_by_kind(rows, unused_count)
    last = store.load_last(hub, found.folder)
    doc["since_last"] = document.since_last(last, counts, list(config.locales))
    # Which checker judged this result and which judged the check before it (the extension's re-check note).
    doc["checker"] = document.checker_block(last, VALIDATOR_VERSION)
    mark = document.fingerprint(rows, doc["unused"], doc["languages"])
    block = document.c5_block(config.name, judged, list(config.locales))
    block["config_findings"] += c5_extra
    if checked is not None:
        block["config_checks"] = checked
    if scanned is not None:
        block["key_scan"] = scanned.result.as_dict()
    doc["audit_file"] = _save_audit(hub, found, block, stamp_time, last, mark, outcome.notes)
    # After the audit file and its history point: the issues follow every finished check, also an
    # unchanged one (it refreshes when each issue was last checked).
    outcome.issues = _sync_issues(hub, found, doc, rows, doctor, stamp_time, outcome.notes)
    try:
        # Rewriting an unchanged cache was a good part of a repeat check's time.
        if not incremental or judged.cache != previous:
            store.save_files(hub, found.folder, cache_stamp, judged.cache)
    except OSError as exc:
        # The result is right; only the next check is slower.
        outcome.notes.append(f"cache: {exc}")
    # The last-check record is written even when the cache write failed: it carries the checker version, and a
    # skipped write left the old version in place, so the "checker was updated" note came back after every
    # check and never cleared.
    try:
        store.save_last(hub, found.folder, at=stamp_time, counts=counts, fingerprint=mark,
                        audit_file=doc["audit_file"], validator_version=VALIDATOR_VERSION,
                        coverage=doc["coverage"])
        # The record the next check compares with: this check's translations and their anchors.
        outdated.save(hub, found.folder, outdated.collect(judged.pairs))
    except OSError as exc:
        # The result is right; the next check has no change note.
        outcome.notes.append(f"cache: {exc}")
    progress(STEP_SAVE, 1, 1, None, None)
    return outcome


def _add_resolve_previews(found: project.Found, config, broken: list[dict]) -> None:
    """Set ``resolve`` on each broken file (in place): the conflict preview, or None for other invalid JSON.

    Only a file with git conflict markers has a fix; any other invalid JSON has none, and its card says so.
    """
    from hub.write import conflict_markers  # noqa: PLC0415 - only a check that found a broken file needs it
    from hub.write.commit import ProjectRef  # noqa: PLC0415

    ref = ProjectRef(config.name, Path(found.folder), config, None)
    names = _language_names(config)
    for item in broken:
        # The language's name, since a language whose only file is broken has no row in ``languages`` to take it from.
        item["name"] = names.get(item["locale"], item["locale"])
        item["resolve"] = conflict_markers.preview_row(ref, item["path"]) if item["kind"] == "conflict" else None


def _add_removals(doc: dict, hub: Path, found: project.Found, notes: list[str]) -> None:
    """Every removed translation, per text and language with its count (C12 points 1-2); reads only.

    The project's level history is the record (``hub.memory.removals``). Each problem row of a removed
    text gets ``removed`` (``{count, by_setting, repeat}``), so a text that broke again shows how often it
    did. A damaged history is said in ``removals.error``, never read as "nothing removed"; the check
    itself stays ``ok``.

    ``auto_ready`` is true when the setting is on and the project, by its registered name, may be written
    (``hub.write.approval``): the screens then run ``levels remove-broken --apply`` after a check that found
    broken text. The check itself never writes the project.
    """
    from hub.memory import removals  # noqa: PLC0415

    block = document.empty_removals()
    block["always_remove"] = removals.enabled(hub)
    block["auto_ready"] = block["always_remove"] and found.registered and _may_write(found, hub)
    try:
        removed = removals.of_project(found.folder)
        block.update(removals.summary(removed, document.REMOVAL_ROWS))
    except (StoreReadError, OSError) as exc:
        removed = []
        block["error"] = "unreadable"
        notes.append(f"removals: {exc}")
    doc["removals"] = block
    by_text = {(r.resource, r.key, r.locale): r for r in removed}
    for row in doc["problems"]:
        hit = by_text.get((row["resource"], row["key"], row["locale"]))
        row["removed"] = ({"count": hit.count, "by_setting": hit.by_setting, "repeat": hit.repeat}
                          if hit else None)


def _may_write(found: project.Found, hub: Path) -> bool:
    """True when the project may be written by its registered name (the gate every writing command shares)."""
    from hub.cli._common import Target  # noqa: PLC0415
    from hub.write import approval  # noqa: PLC0415

    try:
        return approval.write_refusal(Target(found.name, found.folder, True), hub) is None
    except Exception:  # noqa: BLE001 - an unreadable project list must not fail a finished check; it reads "no"
        return False


def _sync_issues(hub: Path, found: project.Found, doc: dict, rows: list[dict], doctor: bool, stamp_time: str,
                 notes: list[str]):
    """Update the project's issues (``hub.issues``) from this check; never fails the check.

    The uncut problem rows are passed, so a (kind, language) left out of the
    document's 500-row list still counts as found and is not closed. A
    failure sets ``issues_error`` (contract project-check.v1) and a note for
    the log, and returns None: the check result itself is right and stays
    ``ok``.
    """
    from hub.issues import sync as _issues  # noqa: PLC0415 - SQLite only when a check finished
    from hub.issues import values as _values  # noqa: PLC0415

    try:
        return _issues.sync(hub, found.folder, doc, at=stamp_time, rows=rows, doctor=doctor,
                            values_fn=lambda wanted: _values.read_values(found.folder, found.config, wanted))
    except Exception as exc:  # noqa: BLE001 - the issue list must never fail a finished check
        doc["issues_error"] = {"reason_key": ISSUES_SYNC_FAILED}
        notes.append(f"issues: {type(exc).__name__}: {exc}")
        return None


def _save_audit(hub: Path, found: project.Found, block: dict, stamp_time: str, last: dict | None, mark: str,
                notes: list[str]) -> str | None:
    """Write the audit file and one history point, unless nothing changed since the last check.

    A check runs on every save the screens notice, so an unchanged result
    points at the previous audit file instead of writing a copy, and adds no
    flat history point. A failure is noted, never raised: the check is done.
    """
    previous = last.get("audit_file") if last else None
    # Same result as last time and its file still there: reuse it.
    if last and last.get("fingerprint") == mark and isinstance(previous, str) and Path(previous).is_file():
        return previous
    try:
        doc = _audit.build([block], generated_at=stamp_time)
        target = paths.audits_folder(hub) / _audit.audit_file_name(stamp_time)
        c5.write(target, doc)
    except (c5.C5Error, OSError) as exc:
        notes.append(f"audit file: {exc}")
        return None
    from hub.progress import history  # noqa: PLC0415 - history pulls in the level stores; only when saving

    try:
        history.record(hub, found.folder, block, time=stamp_time, source=history.AUDIT,
                       validator_version=doc["validator_version"], config=found.config, live=False)
    except Exception as exc:  # noqa: BLE001 - history must never fail a finished check
        notes.append(f"history: {type(exc).__name__}: {exc}")
    return str(target)
