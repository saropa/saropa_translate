"""``issues fix-all``: every fix the tool can make for a project's open issues, as one change.

Not a subcommand of its own (the leading underscore keeps the dispatcher from loading it);
``hub.cli.issues`` adds it as the ``fix-all`` action.

It covers the open settings issues that have a tool fix: the file fixes of
``hub.issues.setting_fixes`` and the left-out manifest files that go into the tool's own settings.
Nothing here translates or starts a model. An issue whose fix could only refuse is not part of the
batch: its card says what to edit.

``--preview`` writes nothing and prints each issue with the lines it would change and one digest
over the whole batch. ``--apply`` requires that digest, passes the write approval gate once for the
whole batch (a refusal changes nothing at all), backs up every file before the first write, writes
each file atomically and reports each issue on its own. Prints ``issues-fix-all.v1``.
"""
from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from hub import audit as _audit
from hub import project_config
from hub.configcheck import notefix
from hub.health.store import folder_id
from hub.issues import setting_fixes as _fixes
from hub.issues import store as _store
from hub.issues import sync as _sync
from hub.l10n import t
from hub.settings import paths, registry
from hub.write import file_undo
from hub.write.backup import BackupError, default_root

from . import _common, projconf

SCHEMA = "issues-fix-all.v1"
# The backup run prefix of a Fix All (the backup list names the kind of write).
RUN_PREFIX = "issue-fix-all"
# The settings rule whose fix changes the tool's own settings, not a project file.
MANIFEST_RULE = "settings.manifest_not_listed"
# The two kinds of item: project files, or the tool's copy of the settings.
KIND_FILES, KIND_SETTINGS = "files", "settings"
# Item statuses (contract docs/contracts/issues.v1.md).
PLANNED, FIXED, UNSAVED, PARTIAL, FAILED, SKIPPED = "planned", "fixed", "unsaved", "partial", "failed", "skipped"


@dataclass
class _Batch:
    """The items of a batch, and the combined file contents they plan."""

    items: list[dict] = field(default_factory=list)
    writes: dict[str, bytes] = field(default_factory=dict)
    # Per issue number: the files its plan writes, and the catalog line of a step left by hand.
    files: dict[int, list[str]] = field(default_factory=dict)
    left: dict[int, str] = field(default_factory=dict)

    def digest(self) -> str:
        """A fingerprint of everything the preview showed: new contents, items, choices and settings files."""
        total = hashlib.sha256(_fixes.Plan(writes=self.writes).digest().encode("ascii"))
        # An item that appeared, vanished or changed its choice makes another batch.
        shown = [(i["number"], i["status"], i["choice"], i["settings_files"]) for i in self.items]
        total.update(json.dumps(shown).encode("utf-8"))
        return total.hexdigest()


def parse_choices(values: list[str]) -> dict[int, str] | None:
    """``NUMBER=ID`` values as a mapping, or None when one is not of that form."""
    out: dict[int, str] = {}
    for value in values:
        number, sep, choice = value.partition("=")
        if not sep or not number.strip().isdigit() or not choice.strip():
            return None
        out[int(number)] = choice.strip()
    return out


def _item(row: dict, kind: str) -> dict:
    """An item of the document, before it is planned."""
    return {"number": row["number"], "rule": row["rule"], "title": notefix.title_for(row["rule"], {}),
            "kind": kind, "choice": None, "status": PLANNED, "reason": None, "changes": [],
            "settings_files": []}


def _skip(item: dict, reason: str) -> None:
    """Leave an item out of the write, saying why."""
    item.update(status=SKIPPED, reason=reason, changes=[], settings_files=[])


def _plan_files(batch: _Batch, folder: Path, row: dict, choices: dict[int, str]) -> None:
    """Plan one file fix on top of the contents the batch already plans."""
    item = _item(row, KIND_FILES)
    # The picked variant, else the rule's default (its first choice).
    item["choice"] = choices.get(row["number"], _fixes.choices(row["rule"])[0])
    try:
        made = _fixes.plan(folder, row["rule"], item["choice"], over=batch.writes)
    except _fixes.FixError as exc:
        # A fix that could only refuse is no tool fix: the issue's own card says what to edit.
        if exc.key == "issues.fix_error.files_list":
            return
        _skip(item, t(exc.key))
    else:
        item["changes"] = made.changes
        batch.writes.update(made.writes)
        batch.files[row["number"]] = list(made.writes)
        # Said in the preview too, so the person confirms knowing a step stays theirs.
        if made.left:
            batch.left[row["number"]] = t(made.left, files=", ".join(made.left_files))
            item["reason"] = batch.left[row["number"]]
    batch.items.append(item)


def _plan_settings(batch: _Batch, hub: Path, folder: Path, row: dict) -> None:
    """Plan adding the left-out manifest files to the tool's settings, on a copy that is never saved."""
    item = _item(row, KIND_SETTINGS)
    files = [str(s.get("evidence") or "") for s in row.get("samples") or [] if s.get("evidence")]
    batch.items.append(item)
    if not files:
        _skip(item, t("issues.fix_error.nothing"))
        return
    state = projconf._load(hub, folder)  # noqa: SLF001 - the one loader of a project's settings
    if state.unreadable:
        _skip(item, t(projconf.UNREADABLE))
        return
    found = projconf._detected(folder)  # noqa: SLF001
    before = projconf._working(state, found)  # noqa: SLF001
    data = copy.deepcopy(before)
    wanted: list[str] = []
    for file in files:
        # Already in the copy in force: nothing to add, only perhaps to save.
        if file in projconf._sources(data):  # noqa: SLF001
            continue
        try:
            projconf._apply_op(data, "add-resource", file, folder, found)  # noqa: SLF001
            project_config.parse(data, state.name, label=projconf.NAME)
        except (projconf._Invalid, project_config.ConfigError):  # noqa: SLF001
            _skip(item, t(projconf.INVALID))
            return
        wanted.append(file)
    if wanted:
        item["settings_files"] = wanted
        return
    # Added before and not saved yet: the one step left is Save to Project.
    unsaved = any(projconf._needs_save(state, "add-resource", f) for f in files)  # noqa: SLF001
    _skip(item, t("issues.fix_all.unsaved" if unsaved else "issues.fix_error.nothing"))


def _plan(hub: Path, folder: Path, rows: list[dict], choices: dict[int, str]) -> _Batch:
    """The batch of every open issue that has a tool fix, in issue number order."""
    batch = _Batch()
    for row in sorted(rows, key=lambda r: r["number"]):
        # Ignored and closed issues are left alone: only what still needs work is fixed.
        if row["source"] != "settings" or row["status"] not in _store.ACTIVE:
            continue
        if row["rule"] == MANIFEST_RULE:
            _plan_settings(batch, hub, folder, row)
        elif _fixes.choices(row["rule"]):
            _plan_files(batch, folder, row, choices)
    return batch


def _apply_settings(hub: Path, folder: Path, item: dict) -> None:
    """Add one settings item's files to the tool's copy, and say whether a save is still needed."""
    needs_save = False
    try:
        for file in item["settings_files"]:
            # Loaded again for each file: the change before it rewrote the copy.
            state = projconf._load(hub, folder)  # noqa: SLF001
            # The batch's own run already holds the copy as it was (_apply), so this change keeps no run of its own.
            doc, code = projconf._change(state, "add-resource", file, own_undo=False)  # noqa: SLF001
            if code != _common.OK:
                item.update(status=FAILED, reason=doc["refused"][0]["reason"])
                return
            needs_save = needs_save or doc["needs_save"]
    except (OSError, registry.RegistryError) as exc:
        item.update(status=FAILED, reason=t("projconf.error.write", detail=type(exc).__name__))
        return
    item.update(status=UNSAVED if needs_save else FIXED, reason=t("issues.fix_all.unsaved") if needs_save else None)


def _apply(batch: _Batch, hub: Path, folder: Path, project: str,
           backup_root: Path | None) -> tuple[str | None, bool, str | None]:
    """Write the planned items and set each one's result.

    Returns ``(backup folder or None when nothing was written, True when a file could not be written, the
    backup run that ``restore --run ID --apply`` undoes, or None)``.

    Fix (plan 6b and 9.8): the batch kept a backup of the project files only, and the settings items changed the
    tool's copy with no backup at all, so the screen had to ask first. The whole batch is now one whole-file run
    (``hub.write.file_undo``): every project file it writes and the tool's copy of the settings (a file outside
    the project) are copied before the first write, and one Undo puts all of it back, refusing when any of them
    changed since.

    Raises BackupError before anything at all is changed.
    """
    backup, failed, run = None, set(), None
    settings = any(i["kind"] == KIND_SETTINGS and i["status"] == PLANNED for i in batch.items)
    if batch.writes or settings:
        # The tool's copy only when a settings item changes it; a batch of file fixes alone leaves it alone.
        outside = {projconf.HUB_COPY_LABEL: paths.hub_config_file(hub, project)} if settings else None
        run = file_undo.start(backup_root if backup_root is not None else default_root(), project, folder,
                              list(batch.writes), RUN_PREFIX, outside)
        backup = str(run.backup.folder)
    # Every copy is made (start above) before the first write.
    failed = _fixes.write_each(folder, batch.writes)
    total = sum(1 for i in batch.items if i["status"] == PLANNED)
    done = 0
    for item in batch.items:
        if item["status"] != PLANNED:
            continue
        _common.progress(t("issues.fix_all.progress"), done=done, total=total, step="fix-all")
        done += 1
        if item["kind"] == KIND_SETTINGS:
            _apply_settings(hub, folder, item)
        elif failed.intersection(batch.files[item["number"]]):
            mine = batch.files[item["number"]]
            written = [f for f in mine if f not in failed]
            # Fix: an item with one of two files written read "Not changed"; both lists are named instead.
            if written:
                item.update(status=PARTIAL, reason=t("issues.fix_all.part_written", written=", ".join(written),
                                                     unwritten=", ".join(f for f in mine if f in failed),
                                                     folder=backup))
            else:
                item.update(status=FAILED, reason=t("issues.fix_error.write", folder=backup))
        elif item["number"] in batch.left:
            item.update(status=PARTIAL, reason=batch.left[item["number"]])
        else:
            item.update(status=FIXED, reason=None)
    if total:
        _common.progress(t("issues.fix_all.progress"), done=total, total=total, step="fix-all")
    backup_run = None
    if run is not None:
        try:
            # Recorded after every write, failed ones included: Undo then checks each file as the batch left it.
            file_undo.finish(run)
            backup_run = run.run_id
        except (BackupError, OSError):
            # The fixes are done, but without the record an Undo could not tell a later change from this one.
            backup_run = None
    return backup, bool(failed), backup_run


def _print(doc: dict, args, emit: Callable[[dict], None], unwritten: bool = False) -> int:
    """Print the document (JSON or lines) and return the exit code."""
    if args.json:
        emit(doc)
    elif doc["reason"] is None:
        if not doc["items"]:
            print(t("issues.fix_all.none"))
        for item in doc["items"]:
            print(t("issues.fix_all.line", number=item["number"], title=item["title"],
                    status=t(f"issues.fix_all.status.{item['status']}")))
            for change in item["changes"]:
                # A whole-file change (line None) prints the file without a line number.
                key = "issues.summary.fix_line" if change["line"] is not None else "issues.summary.fix_file"
                print(t(key, file=change["file"], line=change["line"], after=change["after"]))
            for file in item["settings_files"]:
                print(t("issues.fix_all.settings_file", file=file))
            if item["reason"]:
                print(item["reason"])
        # A preview ends with what the apply needs; an apply with where the earlier copies are.
        if doc["digest"]:
            print(t("issues.fix_all.digest", digest=doc["digest"]))
        if doc["backup"]:
            print(t("issues.fix_all.backup", backup=doc["backup"]))
    if doc["reason"] is not None:
        _common.err(doc["reason"])
        return _common.FAILED
    # A partly written item is a failed write too, whatever its status says.
    return _common.FAILED if unwritten or any(i["status"] == FAILED for i in doc["items"]) else _common.OK


def run(args, hub: Path, folder: Path, emit: Callable[[dict], None]) -> int:
    """``fix-all``: preview, or write, every tool fix of the open issues."""
    choices = parse_choices(args.choice)
    # A mistyped choice must never fall back to the default variant.
    if choices is None:
        _common.err(t("issues.error.choice"))
        return _common.USAGE

    def answer(reason: str | None = None, batch: _Batch | None = None, *, backup: str | None = None,
               digest: str | None = None, unwritten: bool = False, backup_run: str | None = None) -> int:
        """One document; a refusal lists no items, so nothing reads as done.

        ``backup_run`` (additive, plan 9.8): the run that ``restore <project> --run ID --apply`` undoes, named only
        when something was applied, so the screen offers Undo of exactly this batch.
        """
        items = batch.items if batch and reason is None else []
        applied = bool(args.apply) and any(i["status"] in (FIXED, UNSAVED, PARTIAL) for i in items)
        return _print({"schema": SCHEMA, "generated_at": _audit.utc_stamp(), "project": dict(id=folder_id(folder)),
                       "ok": reason is None, "reason": reason, "applied": applied, "digest": digest,
                       "backup": backup, "items": items, "backup_run": backup_run if applied else None},
                      args, emit, unwritten)

    try:
        entry = registry.find(registry.load(hub), args.folder)
        # A registered name always means that project, never a same-named folder under the working directory.
        if entry is not None:
            folder = Path(entry.path).resolve()
        rows = _sync.list_issues(hub, folder)
        batch = _plan(hub, folder, rows, choices)
    except registry.RegistryError as exc:
        return answer(str(exc))
    except _store.IssuesStoreError:
        return answer(t("issues.error.store"))
    if args.preview:
        return answer(batch=batch, digest=batch.digest())
    # Unlike a single fix, a batch is never written without the digest of what was shown.
    if not args.expect:
        return answer(t("issues.fix_error.no_digest"))
    if args.expect != batch.digest():
        return answer(t("issues.fix_error.changed"))
    # One gate for the whole batch: a project that may not be written gets no change of any kind.
    try:
        target = _common.resolve_project(args.folder, hub)
    except (LookupError, registry.RegistryError) as exc:
        return answer(str(exc))
    refusal = _common.write_refusal(target, hub)
    if refusal is not None:
        return answer(refusal)
    try:
        backup, unwritten, backup_run = _apply(batch, hub, folder, target.name, args.backup_root)
    except BackupError:
        return answer(t("issues.fix_error.backup"))
    return answer(batch=batch, backup=backup, unwritten=unwritten, backup_run=backup_run)
