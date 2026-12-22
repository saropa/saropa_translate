"""``issues``: the issues the tool keeps for each project (contract ``docs/contracts/issues.v1.md``).

Commands (``scripts/translate.py issues ...``)::

    issues list  <folder> [--status S]... [--number N] [--json]
    issues sync  <folder> [--check FILE] [--json]
    issues add   <folder> --resource FILE --key ID --locale TAG --title TEXT [--note TEXT] [--by WHO] [--json]
    issues note  <folder> NUMBER --text TEXT [--by WHO] [--json]
    issues close <folder> NUMBER [--by WHO] [--json]
    issues ignore <folder> NUMBER --reason TEXT [--by WHO] [--json]
    issues unignore <folder> NUMBER [--by WHO] [--json]
    issues undo <folder> NUMBER --event ID [--by WHO] [--json]
    issues fix <folder> NUMBER (--preview | --apply) [--choice ID] [--expect DIGEST] [--json]
    issues fix-all <folder> (--preview | --apply --expect DIGEST) [--choice NUMBER=ID]... [--json]

The database is the tool's own (``hub.issues.store``), in its data folder;
nothing is written into the project. ``list`` prints ``issues.v1`` (with
the project's trend per check, read from the event history); the
other actions print ``issues-change.v1``. ``sync`` without ``--check`` runs
the project check, which updates the issues itself; with ``--check`` it
reads a saved ``project-check.v1`` result instead. ``close`` closes only
hand-added issues: an automatic one closes when its check passes. ``ignore``
marks a known, accepted issue ignored (any origin): it stays on the list,
is still updated by checks, but no longer counts as open; ``unignore``
restores it. ``undo`` takes back a Mark Fixed or an Ignore, named by the
``event_id`` its change document gave, while that is still the issue's newest
change of status (plan 6b and 9.8: one click, then Undo). ``fix`` makes the change that clears a settings issue, for the
few rules where that is mechanical (``hub.issues.setting_fixes``); it is the
one action that writes into the project, so it passes the write approval gate
and keeps a backup; it prints ``issues-fix.v1``. ``fix-all`` does the same for
every open issue the tool can fix, as one previewed change
(``_issue_fix_all``); it prints ``issues-fix-all.v1``.

Exit codes: 0 done; 1 refused or the database cannot be used (the JSON
document is still printed); 2 used wrongly (nothing on stdout).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

from hub import audit as _audit
from hub.configcheck import notefix
from hub.health import project as _project
from hub.health import setupchecks as _setup
from hub.health.store import folder_id
from hub.project_config import detect as _detect
from hub.issues import setting_fixes as _fixes
from hub.issues import store as _store
from hub.issues import sync as _sync
from hub.l10n import t
from hub.settings import registry
from hub.write import file_undo
from hub.write.backup import BackupError

from . import _common, _issue_fix_all

NAME = "issues"
HELP = "issues.help"
LIST_SCHEMA = "issues.v1"
CHANGE_SCHEMA = "issues-change.v1"
FIX_SCHEMA = "issues-fix.v1"
# The one settings kind whose fix changes the tool's own settings; its health texts name Overview's card.
MANIFEST_RULE = "settings.manifest_not_listed"
# The setup rules whose issue card has its own about and fix sentences (they name the card's button).
_SETUP_WORDED = (_setup.RULE_VENDORED, _setup.RULE_UNLISTED)
# Default actor of a hand change when --by is not given (no personal name is guessed).
DEFAULT_ACTOR = "user"
# Reason keys of this command's own errors (catalog hub/l10n/locales/en/issues.json).
ERROR_STORE = "issues.error.store"
ERROR_CHECK_FILE = "issues.error.check_file"
ERROR_NOT_RELATIVE = "issues.error.not_relative"
ERROR_NO_PROJECT = "issues.error.no_project"
ERROR_CHECK_FAILED = "issues.error.check_failed"
ERROR_NO_REASON = "issues.error.no_reason"
# Longest ignore reason kept (a short line or two; the screen asks for one line).
MAX_REASON = 500
# Issue fields printed as they are stored, in contract order.
_FIELDS = ("number", "signature", "source", "rule", "locale", "resource", "key", "title_key", "title_params",
           "severity", "status", "origin", "count", "samples", "opened_at", "last_seen_at", "last_checked_at",
           "closed_at", "close_reason", "closed_by", "note", "ignored_at", "ignored_by", "ignore_reason")
# Fields stored as "" when they do not apply; printed as null (contracts README: no "" for unknown).
_OPTIONAL_TEXT = ("locale", "resource", "key")


def configure(parser) -> None:
    """The ten actions and their options."""
    actions = parser.add_subparsers(dest="action", metavar="ACTION", required=True)
    listing = actions.add_parser("list", help=t("issues.list.help"))
    listing.add_argument("folder", help=t("issues.opt.folder"))
    listing.add_argument("--status", action="append", default=[], choices=_store.STATUSES,
                         help=t("issues.opt.status"))
    listing.add_argument("--number", type=int, help=t("issues.opt.number"))
    syncing = actions.add_parser("sync", help=t("issues.sync.help"))
    syncing.add_argument("folder", help=t("issues.opt.folder"))
    syncing.add_argument("--check", metavar="FILE", help=t("issues.opt.check"))
    adding = actions.add_parser("add", help=t("issues.add.help"))
    adding.add_argument("folder", help=t("issues.opt.folder"))
    adding.add_argument("--resource", required=True, help=t("issues.opt.resource"))
    adding.add_argument("--key", required=True, help=t("issues.opt.key"))
    adding.add_argument("--locale", required=True, help=t("issues.opt.locale"))
    adding.add_argument("--title", required=True, help=t("issues.opt.title"))
    adding.add_argument("--note", help=t("issues.opt.note"))
    noting = actions.add_parser("note", help=t("issues.note.help"))
    noting.add_argument("folder", help=t("issues.opt.folder"))
    noting.add_argument("number", type=int, help=t("issues.opt.number"))
    noting.add_argument("--text", required=True, help=t("issues.opt.text"))
    closing = actions.add_parser("close", help=t("issues.close.help"))
    closing.add_argument("folder", help=t("issues.opt.folder"))
    closing.add_argument("number", type=int, help=t("issues.opt.number"))
    ignoring = actions.add_parser("ignore", help=t("issues.ignore.help"))
    ignoring.add_argument("folder", help=t("issues.opt.folder"))
    ignoring.add_argument("number", type=int, help=t("issues.opt.number"))
    ignoring.add_argument("--reason", required=True, help=t("issues.opt.reason"))
    unignoring = actions.add_parser("unignore", help=t("issues.unignore.help"))
    unignoring.add_argument("folder", help=t("issues.opt.folder"))
    unignoring.add_argument("number", type=int, help=t("issues.opt.number"))
    # Plan 6b and 9.8: the Undo of Mark Fixed and Ignore, so those run on one click without a question.
    undoing = actions.add_parser("undo", help=t("issues.undo.help"))
    undoing.add_argument("folder", help=t("issues.opt.folder"))
    undoing.add_argument("number", type=int, help=t("issues.opt.number"))
    undoing.add_argument("--event", type=int, required=True, help=t("issues.opt.event"))
    fixing = actions.add_parser("fix", help=t("issues.fix.help"))
    fixing.add_argument("folder", help=t("issues.opt.folder"))
    fixing.add_argument("number", type=int, help=t("issues.opt.number"))
    # Exactly one of the two: nothing is ever written by leaving a flag out.
    mode = fixing.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true", help=t("issues.opt.preview"))
    mode.add_argument("--apply", action="store_true", help=t("issues.opt.apply"))
    fixing.add_argument("--choice", default="apply", help=t("issues.opt.choice"))
    fixing.add_argument("--expect", metavar="DIGEST", help=t("issues.opt.expect"))
    fixing.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                        help=t("repair.opt.backup_root"))
    every = actions.add_parser("fix-all", help=t("issues.fix_all.help"))
    every.add_argument("folder", help=t("issues.opt.folder"))
    # As for one fix: nothing is ever written by leaving a flag out.
    batch = every.add_mutually_exclusive_group(required=True)
    batch.add_argument("--preview", action="store_true", help=t("issues.opt.preview"))
    batch.add_argument("--apply", action="store_true", help=t("issues.opt.apply"))
    every.add_argument("--choice", action="append", default=[], metavar="NUMBER=ID", help=t("issues.opt.choice_all"))
    every.add_argument("--expect", metavar="DIGEST", help=t("issues.opt.expect_all"))
    every.add_argument("--backup-root", dest="backup_root", metavar="DIR", type=Path, default=None,
                       help=t("repair.opt.backup_root"))
    # Every action prints JSON on request; the hand-change actions name who made them.
    for child in (listing, syncing, adding, noting, closing, ignoring, unignoring, undoing, fixing, every):
        child.add_argument("--json", action="store_true", help=t("issues.opt.json"))
    for child in (adding, noting, closing, ignoring, unignoring, undoing):
        child.add_argument("--by", default=DEFAULT_ACTOR, help=t("issues.opt.by"))


def _folder(arg: str, hub: Path) -> Path | None:
    """The project folder: a folder as given, else a registered project's folder; None when neither."""
    folder = Path(arg)
    # A folder path is the common case (the screens pass the open folder).
    if folder.is_dir():
        return folder.resolve()
    try:
        return Path(_common.resolve_project(arg, hub).root).resolve()
    except (LookupError, registry.RegistryError):
        # Neither a folder nor a registered name: a usage error.
        return None


def _relative(path: str) -> str | None:
    """*path* as a project-relative forward-slash path, or None when it is absolute or leaves the project."""
    text = path.strip().replace("\\", "/")
    # The database keeps project-relative paths only: an absolute path is refused, not stored.
    if not text or PureWindowsPath(path).is_absolute() or PurePosixPath(text).is_absolute():
        return None
    parts = PurePosixPath(text).parts
    # ".." would name a file outside the project folder.
    if ".." in parts:
        return None
    return PurePosixPath(*parts).as_posix()


def issue_view(row: dict, events: list[dict] | None = None, folder: Path | None = None) -> dict:
    """One issue as the contract prints it: stored fields, the title in the UI language, events or null."""
    out = {name: row.get(name) for name in _FIELDS}
    for name in _OPTIONAL_TEXT:
        # "" means "does not apply" in the database; the contract says null.
        out[name] = out[name] or None
    out["title"] = t(row["title_key"], **(row.get("title_params") or {}))
    out.update(about=None, fix=None, fix_choices=[], fix_file=None, translatable=None, setup_fix=None)
    # A settings issue is worded from its rule here, at read time, so issues stored before get it too.
    if row["title_key"] == _sync.TITLE_SETTINGS:
        out.update(_setting_words(row["rule"], out["title"]))
        # A button that could only refuse is replaced by what to edit and the file to open.
        if folder is not None and out["fix_choices"] and row["status"] in _store.ACTIVE:
            out.update(_blocked_words(folder, row["rule"]))
    out["events"] = events
    return out


def _setting_words(rule: str, fallback: str) -> dict:
    """Title, explanation, what to change and the tool's own fix buttons of one settings rule."""
    name = notefix.title_for(rule, {})
    manifest = rule == MANIFEST_RULE
    return {
        # A rule this build no longer knows keeps the catalog line that names it, never a bare id.
        "title": fallback if name == rule else name,
        # The setup rules (Problems' own buttons) word their card here; the notes card keeps the health sentence.
        "about": t("issues.about.manifest_not_listed") if manifest else (
            t(f"issues.about.{rule}") if rule in _SETUP_WORDED else notefix.about_for(rule)),
        # What to change and where, shown in the issue's own card (no warning without its fix).
        "fix": t("issues.fix.manifest_not_listed") if manifest else (
            t(f"issues.fix.{rule}") if rule in _SETUP_WORDED else notefix.fix_for(rule)),
        "fix_choices": _fixes.choices(rule),
    }


def _blocked_words(folder: Path, rule: str) -> dict:
    """The fields of a settings issue whose fix button could only refuse; empty while the button works."""
    refusal = _fixes.blocked(folder, rule)
    if refusal is None:
        return {}
    return {"fix_choices": [], "fix": t("issues.fix.files_list", files=", ".join(refusal.files)),
            "fix_file": refusal.files[0] if refusal.files else None}


def _add_translatable(views: list[dict], hub: Path, arg: str) -> None:
    """Set ``translatable`` on each open "missing texts" issue: how many texts a run of its language takes.

    The issue counts every text without a value; ``run --level missing`` leaves out texts recorded as
    failed or blocked, kept in English by setting, or made by spelling rules. The Translate button
    must name the run's number, so it is counted with the run's own rule.
    """
    wanted = [v for v in views if v["source"] == "texts" and v["rule"] == "missing"
              and v["status"] in _store.ACTIVE]
    # Reading every language file is only worth it when a Translate button will be drawn.
    if not wanted:
        return
    from . import run as _run  # noqa: PLC0415 - the run's planner, loaded only for this count

    try:
        counts = _run.missing_counts(arg, hub)
    except Exception:  # noqa: BLE001 - the list must still be read; a run that cannot plan says why on its click
        return
    for view in wanted:
        view["translatable"] = counts.get(view["locale"], 0)


def _add_setup_fix(views: list[dict], hub: Path, folder: Path) -> None:
    """Set ``setup_fix`` on each open setup issue: the one change its button makes (additive to issues.v1).

    The fix is worked out from the project's settings and files as they are now, so the button names exactly
    what its click changes; it is read here and not stored with the issue, which would go stale.
    """
    wanted = [v for v in views if v["source"] == "settings" and v["rule"] in _setup.RULE_IDS
              and v["status"] in _store.ACTIVE]
    # Nothing to compute (and no folder walk) unless a setup issue is open.
    if not wanted:
        return
    try:
        config = _project.find(hub, folder, register=False).config
        sets = _detect.detect(folder)
    except Exception:  # noqa: BLE001 - the list must still be read; a card without its button says what to do
        return
    for view in wanted:
        view["setup_fix"] = _setup.fix_for_rule(view["rule"], folder, config, sets)


def _summary(rows: list[dict]) -> dict:
    """Counts by status, and active issues by severity (the screen's summary chips)."""
    counts = {status: sum(1 for r in rows if r["status"] == status) for status in _store.STATUSES}
    for severity in _store.SEVERITIES:
        counts[severity] = sum(1 for r in rows if r["status"] in _store.ACTIVE and r["severity"] == severity)
    return counts


def _reason(key: str | None) -> str | None:
    """The catalog line of a reason key, or None."""
    return t(key) if key else None


def _project_ref(folder: Path) -> dict:
    """The ``project`` block of an issues document.

    Built with ``dict(id=...)`` on purpose: a one-key dict literal ``{"id": ...}`` reads as the
    Indonesian language tag "id" to the no-literal-language-list guard (test_l10n_picker), a
    false positive that failed the build after the merge. The call form says the same thing
    without tripping the guard.
    """
    return dict(id=folder_id(folder))


def _change_doc(action: str, folder: Path, *, changes: _sync.Result | None = None, issue: dict | None = None,
                reason_key: str | None = None, sources_ran: list[str] | None = None,
                event_id: int | None = None) -> dict:
    """An ``issues-change.v1`` document.

    ``event_id`` (additive) names the history record a Mark Fixed or Ignore wrote, which ``undo --event``
    takes back; null for every other action and for a refusal.
    """
    changes = changes or _sync.Result()
    return {"schema": CHANGE_SCHEMA, "generated_at": _audit.utc_stamp(), "action": action,
            "project": _project_ref(folder), "ok": reason_key is None, "reason_key": reason_key,
            "reason": _reason(reason_key), "changes": changes.as_dict(), "sources_ran": sources_ran or [],
            "issue": issue, "event_id": event_id if reason_key is None else None}


def _print_json(doc: dict) -> None:
    """The document on stdout, UTF-8 whatever the console's code page (contracts README)."""
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    # A console without PYTHONIOENCODING would otherwise crash on the first non-Latin title.
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
    _common.print_json(doc)


def _print_change(doc: dict, args, detail: str = "") -> int:
    """Print a change document (JSON or a few lines) and return its exit code."""
    if args.json:
        _print_json(doc)
    elif doc["ok"]:
        changes = doc["changes"]
        print(t("issues.summary.changes", opened=len(changes["opened"]), reopened=len(changes["reopened"]),
                closed=len(changes["closed"]), updated=len(changes["updated"])))
        # A single-issue action also says where that issue now stands.
        if doc["issue"] is not None:
            print(t("issues.summary.done", number=doc["issue"]["number"], status=doc["issue"]["status"]))
    # The reason (and technical detail, for the log) goes to stderr in both forms.
    if not doc["ok"]:
        _common.err(t("issues.summary.error", line=doc["reason"], detail=detail) if detail else doc["reason"])
        return _common.FAILED
    return _common.OK


def run(args) -> int:
    """Dispatch the ``issues`` action; see the module text for the exit codes."""
    hub = _common.hub_root(args)
    folder = _folder(args.folder, hub)
    # Nothing to work on: a usage error, nothing on stdout.
    if folder is None:
        _common.err(t(ERROR_NO_PROJECT))
        return _common.USAGE
    # Each action has its own inputs and output; one function each.
    if args.action == "list":
        return run_list(args, hub, folder)
    if args.action == "sync":
        return run_sync(args, hub, folder)
    if args.action == "add":
        return run_add(args, hub, folder)
    if args.action == "note":
        return run_note(args, hub, folder)
    if args.action == "ignore":
        return run_ignore(args, hub, folder)
    if args.action == "unignore":
        return run_unignore(args, hub, folder)
    if args.action == "undo":
        return run_undo(args, hub, folder)
    if args.action == "fix":
        return run_fix(args, hub, folder)
    if args.action == "fix-all":
        return _issue_fix_all.run(args, hub, folder, _print_json)
    return run_close(args, hub, folder)


def _fix_doc(folder: Path, args, *, reason: str | None = None, changes: list[dict] | None = None,
             backup: str | None = None, digest: str | None = None, left: str | None = None,
             backup_run: str | None = None, done: str | None = None, done_files: tuple[str, ...] = ()) -> int:
    """Print an ``issues-fix.v1`` document (or its lines) and return the exit code.

    ``backup_run`` (plan 6b and 9.8): the run ``restore <project> --run ID --apply`` undoes, so the screen can
    offer Undo of exactly this fix; None when nothing was written or the Undo record could not be kept.
    ``done`` (additive): the sentence a fix with a richer result says in its card (count and next step), and
    ``files`` the project-relative files it changed, so the card links each one; null / empty otherwise.
    """
    doc = {"schema": FIX_SCHEMA, "generated_at": _audit.utc_stamp(), "project": _project_ref(folder),
           "number": args.number, "choice": args.choice, "ok": reason is None, "reason": reason,
           "applied": bool(args.apply and reason is None), "changes": changes or [], "backup": backup,
           "digest": digest, "left": left, "backup_run": backup_run, "done": done,
           "files": list(done_files)}
    if args.json:
        _print_json(doc)
    elif reason is None:
        for change in doc["changes"]:
            # A whole-file change (line None) prints the file without a line number.
            key = "issues.summary.fix_line" if change["line"] is not None else "issues.summary.fix_file"
            print(t(key, file=change["file"], line=change["line"], after=change["after"]))
        if doc["applied"]:
            print(t("issues.summary.fixed", count=len(doc["changes"]), backup=backup))
        # A step the write leaves to the person is said with the result, not only by the next check.
        if left:
            print(left)
    # The reason goes to stderr in both forms, as the other actions do.
    if reason is not None:
        _common.err(reason)
        return _common.FAILED
    return _common.OK


def run_fix(args, hub: Path, folder: Path) -> int:
    """``fix``: preview, or write, the change that clears one settings issue."""
    try:
        entry = registry.find(registry.load(hub), args.folder)
    except registry.RegistryError as exc:
        return _fix_doc(folder, args, reason=str(exc))
    # A registered name always means that project: a folder of the same name under the working
    # directory would otherwise be planned and written under the other project's approval.
    if entry is not None:
        folder = Path(entry.path).resolve()
    try:
        row, _events = _sync.issue_events(hub, folder, args.number)
    except _store.IssuesStoreError:
        return _fix_doc(folder, args, reason=t(ERROR_STORE))
    if row is None:
        return _fix_doc(folder, args, reason=t(_sync.REFUSE_NOT_FOUND))
    # Only an open settings issue has something the tool can change.
    if row["source"] != "settings" or row["status"] == _store.STATUS_CLOSED:
        return _fix_doc(folder, args, reason=t("issues.fix_error.no_fix"))
    try:
        made = _fixes.plan(folder, row["rule"], args.choice)
    except _fixes.FixError as exc:
        return _fix_doc(folder, args, reason=t(exc.key))
    left = t(made.left, files=", ".join(made.left_files)) if made.left else None
    if args.preview:
        return _fix_doc(folder, args, changes=made.changes, digest=made.digest(), left=left)
    # The files changed since the preview: lines nobody was shown are never written.
    if args.expect and args.expect != made.digest():
        return _fix_doc(folder, args, reason=t("issues.fix_error.changed"))
    # The write gate: only a registered project named by the caller, approved by the owner, never a protected one.
    try:
        target = _common.resolve_project(args.folder, hub)
    except (LookupError, registry.RegistryError) as exc:
        return _fix_doc(folder, args, reason=str(exc))
    refusal = _common.write_refusal(target, hub)
    if refusal is not None:
        return _fix_doc(folder, args, reason=refusal)
    # The id was the time to the second, so two fixes in one second shared one backup folder, and an Undo of
    # one (plan 9.8) would have taken back both. The random part keeps each run's backup its own.
    run_id = file_undo.new_run_id("issue-fix")
    try:
        backup = _fixes.apply(folder, made, target.name, run_id, args.backup_root)
    except BackupError:
        # No backup, so nothing was written (setting_fixes.apply backs up everything first).
        return _fix_doc(folder, args, reason=t("issues.fix_error.backup"))
    except _fixes.WriteFailed as exc:
        return _fix_doc(folder, args, reason=t("issues.fix_error.write", folder=str(exc.folder)),
                        backup=str(exc.folder))
    # Only a run whose Undo record was kept is named for Undo; without it restore could not undo it safely.
    return _fix_doc(folder, args, changes=made.changes, backup=str(backup), left=left,
                    backup_run=run_id if _fixes.undo_recorded(backup) else None,
                    done=made.done, done_files=made.done_files)


def run_list(args, hub: Path, folder: Path) -> int:
    """``list``: every issue (or one with its history), filtered by status."""
    doc = {"schema": LIST_SCHEMA, "generated_at": _audit.utc_stamp(), "project": _project_ref(folder),
           "error": None, "summary": _summary([]), "issues": [], "trend": []}
    try:
        # The project's trend per check (whole project, also with --number), read before the filter applies.
        doc["trend"] = _sync.trend(hub, folder)
        # One issue asked for: it alone, with its history.
        if args.number is not None:
            row, events = _sync.issue_events(hub, folder, args.number)
            rows, views = ([row], [issue_view(row, events, folder)]) if row is not None else ([], [])
        else:
            rows = _sync.list_issues(hub, folder)
            views = [issue_view(r, folder=folder) for r in rows]
    except _store.IssuesStoreError as exc:
        # A damaged database is said, never shown as "no issues" (nor as a trend with no checks).
        doc["error"] = {"reason_key": ERROR_STORE, "reason": t(ERROR_STORE)}
        doc["trend"] = []
        _print_list(doc, args)
        _common.err(t("issues.summary.error", line=t(ERROR_STORE), detail=str(exc)))
        return _common.FAILED
    _add_translatable(views, hub, args.folder)
    _add_setup_fix(views, hub, folder)
    # The summary counts every issue of the project, before the status filter.
    doc["summary"] = _summary(rows)
    doc["issues"] = [v for v in views if not args.status or v["status"] in args.status]
    _print_list(doc, args)
    return _common.OK


def _print_list(doc: dict, args) -> None:
    """``issues.v1`` as JSON, or one line per issue."""
    if args.json:
        _print_json(doc)
        return
    # A failed read has its own stderr line; no "none recorded" that would read as clean.
    if doc["error"] is not None:
        return
    if not doc["issues"]:
        print(t("issues.summary.none"))
    for item in doc["issues"]:
        print(t("issues.summary.line", number=item["number"], status=item["status"], severity=item["severity"],
                title=item["title"], count=item["count"]))
    summary = doc["summary"]
    print(t("issues.summary.counts", open=summary["open"], reopened=summary["reopened"], ignored=summary["ignored"],
            closed=summary["closed"]))
    trend = doc.get("trend") or []
    # Two points are the least a trend says anything with (the screen hides it below that too).
    if len(trend) >= 2:
        print(t("issues.summary.trend", checks=len(trend), opened=sum(p["opened"] for p in trend),
                fixed=sum(p["fixed"] for p in trend)))


def run_sync(args, hub: Path, folder: Path) -> int:
    """``sync``: from a saved check result, or by running the check (which syncs on its own)."""
    if args.check:
        try:
            check = json.loads(Path(args.check).read_text(encoding="utf-8"))
            # Only a project check result can be read; anything else is the wrong file.
            if not isinstance(check, dict) or check.get("schema") != "project-check.v1":
                raise ValueError("not a project-check.v1 document")
        except (OSError, ValueError) as exc:
            return _print_change(_change_doc("sync", folder, reason_key=ERROR_CHECK_FILE), args, str(exc))
        try:
            result = _sync.sync(hub, folder, check, at=_audit.utc_stamp())
        except _store.IssuesStoreError as exc:
            return _print_change(_change_doc("sync", folder, reason_key=ERROR_STORE), args, str(exc))
        return _print_change(_change_doc("sync", folder, changes=result, sources_ran=result.sources_ran), args)
    from hub import health  # noqa: PLC0415 - the full check is only needed without --check

    outcome = health.run(folder, hub)
    # The check stopped: say so, never a clean "nothing changed".
    if outcome.doc["state"] == health.FAILED:
        return _print_change(_change_doc("sync", folder, reason_key=ERROR_CHECK_FAILED), args, outcome.detail)
    # The check finished but its issue update failed (the check reports it as issues_error).
    if outcome.doc.get("issues_error"):
        return _print_change(_change_doc("sync", folder, reason_key=ERROR_STORE), args, "; ".join(outcome.notes))
    # No translation files (or only English): the check writes nothing, so no source ran.
    if outcome.issues is None:
        return _print_change(_change_doc("sync", folder), args)
    return _print_change(_change_doc("sync", folder, changes=outcome.issues,
                                     sources_ran=outcome.issues.sources_ran), args)


def _current_value(hub: Path, folder: Path, text: tuple[str, str, str]) -> str | None:
    """The named text's value now, or None when it cannot be read (the next check records it)."""
    from hub.health import project  # noqa: PLC0415 - only add reads project files
    from hub.issues import values  # noqa: PLC0415

    try:
        found = project.find(hub, folder)
        return values.read_values(folder, found.config, {text}).get(text)
    except Exception as exc:  # noqa: BLE001 - an unreadable project must not stop a hand-added issue
        # Logged with context (was silent): the value is unknown, the issue is still added, the cause is on record.
        from hub import crash  # noqa: PLC0415 - loaded on use; recording never raises

        crash.note(f"issues._current_value for {folder}", exc)
        return None


def run_add(args, hub: Path, folder: Path) -> int:
    """``add``: a hand-made issue naming one text; never a duplicate of an open one."""
    resource = _relative(args.resource)
    # Absolute or escaping paths are refused before anything is written.
    if resource is None:
        _common.err(t(ERROR_NOT_RELATIVE))
        return _common.USAGE
    text = (resource, args.key, args.locale)
    try:
        outcome = _sync.add_manual(hub, folder, resource=resource, key=args.key, locale=args.locale,
                                   title=args.title, note=args.note, actor=args.by, at=_audit.utc_stamp(),
                                   value=_current_value(hub, folder, text))
    except _store.IssuesStoreError as exc:
        return _print_change(_change_doc("add", folder, reason_key=ERROR_STORE), args, str(exc))
    return _print_change(_change_doc("add", folder, changes=outcome.changes, issue=issue_view(outcome.issue)), args)


def run_note(args, hub: Path, folder: Path) -> int:
    """``note``: replace an issue's note (kept in its history)."""
    try:
        outcome = _sync.set_note(hub, folder, args.number, text=args.text, at=_audit.utc_stamp(), actor=args.by)
    except _store.IssuesStoreError as exc:
        return _print_change(_change_doc("note", folder, reason_key=ERROR_STORE), args, str(exc))
    issue = issue_view(outcome.issue) if outcome.issue is not None else None
    return _print_change(_change_doc("note", folder, changes=outcome.changes, issue=issue,
                                     reason_key=outcome.reason_key), args)


def run_close(args, hub: Path, folder: Path) -> int:
    """``close``: mark a hand-added issue fixed; an automatic one is refused with the reason."""
    try:
        outcome = _sync.close_manual(hub, folder, args.number, at=_audit.utc_stamp(), actor=args.by)
    except _store.IssuesStoreError as exc:
        return _print_change(_change_doc("close", folder, reason_key=ERROR_STORE), args, str(exc))
    issue = issue_view(outcome.issue) if outcome.issue is not None else None
    return _print_change(_change_doc("close", folder, changes=outcome.changes, issue=issue,
                                     reason_key=outcome.reason_key, event_id=outcome.event_id), args)


def _reason_text(value: str) -> str | None:
    """The ignore reason trimmed, or None when empty or too long (a usage error: nothing is written)."""
    text = (value or "").strip()
    # An ignore without a reason is exactly what the reason is there to prevent; a page of text is not a reason.
    if not text or len(text) > MAX_REASON:
        return None
    return text


def run_ignore(args, hub: Path, folder: Path) -> int:
    """``ignore``: mark a known, accepted issue ignored with a reason (it stops counting as open)."""
    reason = _reason_text(args.reason)
    # Refused before the database is opened, like an absolute path for add.
    if reason is None:
        _common.err(t(ERROR_NO_REASON, max=MAX_REASON))
        return _common.USAGE
    try:
        outcome = _sync.ignore_issue(hub, folder, args.number, reason=reason, at=_audit.utc_stamp(), actor=args.by)
    except _store.IssuesStoreError as exc:
        return _print_change(_change_doc("ignore", folder, reason_key=ERROR_STORE), args, str(exc))
    issue = issue_view(outcome.issue) if outcome.issue is not None else None
    return _print_change(_change_doc("ignore", folder, changes=outcome.changes, issue=issue,
                                     reason_key=outcome.reason_key, event_id=outcome.event_id), args)


def run_unignore(args, hub: Path, folder: Path) -> int:
    """``unignore``: stop ignoring an issue; it counts as open (or back again) once more."""
    try:
        outcome = _sync.unignore_issue(hub, folder, args.number, at=_audit.utc_stamp(), actor=args.by)
    except _store.IssuesStoreError as exc:
        return _print_change(_change_doc("unignore", folder, reason_key=ERROR_STORE), args, str(exc))
    issue = issue_view(outcome.issue) if outcome.issue is not None else None
    return _print_change(_change_doc("unignore", folder, changes=outcome.changes, issue=issue,
                                     reason_key=outcome.reason_key), args)


def run_undo(args, hub: Path, folder: Path) -> int:
    """``undo``: take back a Mark Fixed or an Ignore (``--event``), refused when the issue changed since."""
    try:
        outcome = _sync.undo_action(hub, folder, args.number, args.event, at=_audit.utc_stamp(), actor=args.by)
    except _store.IssuesStoreError as exc:
        return _print_change(_change_doc("undo", folder, reason_key=ERROR_STORE), args, str(exc))
    issue = issue_view(outcome.issue) if outcome.issue is not None else None
    return _print_change(_change_doc("undo", folder, changes=outcome.changes, issue=issue,
                                     reason_key=outcome.reason_key), args)
