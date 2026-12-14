"""Compare the project's files with a brief's manifest: what did the AI tool fix, leave, or break.

Each listed text ends in exactly one state:

``fixed``
    the text changed and no check reports it any more;
``still_open``
    the text changed (or not) and the same kind of problem is still reported;
``other_problem``
    the text changed and a different kind of problem is reported now (or its file cannot be read);
``untouched``
    the text is as it was when the brief was made;
``key_removed``
    the key (or its whole file) is gone.

When a listed file changed, the check records the files' new hashes through ``file_undo.finish`` on the
backup run that ``make`` started, which is what turns that run into an Undo the ``restore`` command accepts
(Undo refuses while a file differs from the recorded hash, so a later change is never lost). The check
writes nothing else into the project.

A follow-up brief (``make --from-brief``) joins a chain: the chain has ONE Undo, the first brief's run, so the
card's Undo restores the state before any AI edit. The recorded hashes of that run advance only for an edit the
check can attribute to a brief of the chain (see ``_undo_chain``); a hand edit still withholds Undo.
"""
from __future__ import annotations

import json
from pathlib import Path

from hub import problems_export as pe
from hub.audit import utc_stamp
from hub.health import kinds as K
from hub.l10n import t
from hub.write import file_undo
from hub.write.backup import MANIFEST, BackupError, RunBackup, case_collision, safe_name

from . import build

SCHEMA = "handover-result.v1"
FIXED, STILL_OPEN, OTHER_PROBLEM, UNTOUCHED, KEY_REMOVED = "fixed", "still_open", "other_problem", "untouched", "key_removed"
STATES = (FIXED, STILL_OPEN, OTHER_PROBLEM, UNTOUCHED, KEY_REMOVED)
ALL_FIXED, SOME_OPEN, NOTHING_CHANGED, UNDONE = "all_fixed", "some_open", "nothing_changed", "undone"
# Kind shown for a text whose language file cannot be read any more (not a check kind of the validators).
FILE_UNREADABLE = "file_unreadable"
# The marker the manifest uses for the hash of a key that has no value (see build.manifest_doc).
_MISSING_HASH = build.sha("\x00missing")

_REASON = {FIXED: "handover.check.reason.fixed", STILL_OPEN: "handover.check.reason.still_open",
           OTHER_PROBLEM: "handover.check.reason.other_problem", UNTOUCHED: "handover.check.reason.untouched",
           KEY_REMOVED: "handover.check.reason.key_removed"}
_NEXT = {FIXED: "handover.check.next.fixed", STILL_OPEN: "handover.check.next.still_open",
         OTHER_PROBLEM: "handover.check.next.other_problem", UNTOUCHED: "handover.check.next.untouched",
         KEY_REMOVED: "handover.check.next.key_removed"}


def run_dir(manifest: dict, run_id: str | None = None) -> Path:
    """The backup run's folder of a brief (where ``written.json`` and ``undone.json`` live); *run_id* names another run."""
    root = Path(manifest["backup_root"])
    project = safe_name(manifest["project"], "project name")
    # Fix: "Foo" and "foo" opened one backup folder on a case-insensitive disk; a project whose spelling does not
    # own the folder gets a path that does not exist, so it never reads (or restores from) another project's run.
    if case_collision(root, project):
        project = "-other-project-owns-this-folder"
    return root / project / safe_name(run_id or manifest["backup_run"], "run id")


def chain_run(manifest: dict) -> str:
    """The run Undo restores: the FIRST brief's run for a follow-up brief, the brief's own run otherwise."""
    return manifest.get("root_run") or manifest["backup_run"]


def is_undone(manifest: dict) -> bool:
    """True when the Undo of this brief's chain (or, for an older record, of its own run) already ran.

    Why one helper: the check verdict and ``make --from-brief`` must agree, so a brief whose edit was put back
    is never followed up (the follow-up would be made against files the brief no longer describes).
    """
    return (run_dir(manifest, chain_run(manifest)) / file_undo.UNDONE).is_file() \
        or (run_dir(manifest) / file_undo.UNDONE).is_file()


def run_can_chain(backup_root: Path, project: str, run_id: str, files: tuple[str, ...] = ()) -> bool:
    """True when *run_id* is a backup run of *project* under *backup_root* that a new brief may join as its first run.

    Why: ``make --root-run`` writes the id into a manifest, and every later Undo names that run. A run that
    does not exist, or was already undone, would give a card with an Undo that can never work.

    *files* are the project files the new brief lists. Fix: a run that never backed one of them up cannot put it
    back, yet the chain's Undo was offered for the whole brief and left that file's AI edit in place. Such a run
    is refused, so the caller makes a fresh brief with its own backup instead.
    """
    try:
        folder = Path(backup_root) / safe_name(project, "project name") / safe_name(run_id, "run id")
    except BackupError:
        return False
    if not folder.is_dir() or (folder / file_undo.UNDONE).is_file():
        return False
    # A run in a folder another project's spelling owns is not this project's run (see run_dir).
    if case_collision(Path(backup_root), safe_name(project, "project name")):
        return False
    if not files:
        return True
    try:
        saved = set(json.loads((folder / MANIFEST).read_text(encoding="utf-8"))["saved"])
    except (OSError, ValueError, KeyError, TypeError):
        # A run whose own list of copies is missing or damaged proves nothing about its files.
        return False
    return all(Path(f).as_posix() in saved for f in files)


def _withhold(block: dict, code: str) -> None:
    """Set the Undo block's plain reason and its machine-readable ``reason_code`` (the l10n key's last part).

    Why the code: a screen must tell the reasons that a new Check Result clears (``chain_unchecked``, ``nothing``)
    from those it cannot, and cannot do that by matching the sentence. One helper keeps text and code in step.
    """
    block["reason"] = t(f"handover.check.undo.{code}")
    block["reason_code"] = code


def _backup_warning(warning_id: str, folder: Path, text: str) -> dict:
    """A warning whose fix is opening the backup folder: the one place the original files can be copied back from.

    Why: the withheld-Undo reasons used to tell the person to restore "from the backup folder" with nothing to
    click (rule 7.11). ``file`` is empty because the warning is about the folder, not a project file.
    """
    # A folder that is gone cannot be opened; the nearest existing parent can (as for a deleted file).
    target = folder if folder.is_dir() else folder_of(folder / "_")
    return _warning(warning_id, "", target, "open_folder", text)


def folder_of(path: Path) -> Path:
    """The nearest existing folder that holds *path* (its parent, or the first parent that still exists)."""
    parent = path.parent
    # A deleted file's folder may be gone too (a whole language folder); walk up to one a person can open.
    while not parent.is_dir() and parent != parent.parent:
        parent = parent.parent
    return parent


def _item_state(item: dict, snap: pe.Snapshot, values: build.Values, rows_by_id: dict, rows_by_text: dict) -> dict:
    """One item of the result: its state, the value now and the plain sentence for the reason."""
    file, locale, key = item["file"], item["locale"], item["key"]
    out = {"id": item["id"], "key": key, "locale": locale, "file": file, "was_kind": item["kind"],
           "now_kind": None, "from_value": item["from_value"], "now_value": None, "why_now": "", "detail": "",
           "state": ""}
    if file in values.unreadable:
        # An edit that broke the file (invalid JSON, conflict markers) is a new problem, never "fixed".
        # Plain sentence in the card; the parser's raw message is kept in ``detail`` for a log, never as prose.
        out.update(state=OTHER_PROBLEM, now_kind=FILE_UNREADABLE, why_now=t("handover.check.why.file_unreadable"),
                   detail=values.unreadable[file])
        return out
    entry = values.texts.get((file, locale, key))
    if entry is None or entry[0] is None:
        # The key (or its file) is gone: say which, because the fix differs (restore the key vs undo).
        gone = not (snap.found.folder / file).is_file()
        out.update(state=KEY_REMOVED,
                   why_now=t("handover.check.why.file_missing" if gone else "handover.check.why.key_removed"))
        return out
    now = entry[0]
    out["now_value"] = now
    same = rows_by_id.get(item["id"])
    if same is not None:
        # The same kind of problem is still reported; the value may be new or unchanged.
        out.update(state=STILL_OPEN if now != item["from_value"] else UNTOUCHED, now_kind=same["kind"],
                   why_now=same["detail"])
        if out["state"] == UNTOUCHED:
            out["why_now"] = t("handover.check.why.untouched")
        return out
    if now == item["from_value"]:
        # No problem reported and no edit: the problem went away for another reason (a brand list change).
        out.update(state=UNTOUCHED, why_now=t("handover.check.why.untouched_clear"))
        return out
    others = [r for r in rows_by_text.get((file, locale, key), []) if r["severity"] in (K.BROKEN, K.WARNING)]
    if others:
        out.update(state=OTHER_PROBLEM, now_kind=others[0]["kind"], why_now=others[0]["detail"])
    else:
        out.update(state=FIXED, why_now=t("handover.check.why.fixed"))
    return out


def _warning(warning_id: str, file: str, path: Path, fix: str, text: str, detail: str = "") -> dict:
    """One ``warnings[]`` item; *fix* is the id of the next action that clears it (never a warning without one).

    *detail* is the tool's raw message (a parser error), kept apart from *text* because the card shows only plain
    words; a log or a developer reads the detail.
    """
    return {"id": warning_id, "file": file, "path": str(path), "fix": fix, "text": text, "detail": detail}


def _files(manifest: dict, snap: pe.Snapshot, values: build.Values, listed: set[tuple[str, str]]) -> tuple:
    """``(files, warnings, changed files)``: one entry per listed file, and what is wrong with it."""
    root = snap.found.folder
    locale = manifest["locale"]
    files, warnings, changed = [], [], []
    for file, before in manifest["files"].items():
        path = root / file
        exists = path.is_file()
        digest = build.sha(path.read_bytes()) if exists else None
        did_change = digest != before["sha256"]
        if did_change:
            changed.append(file)
        removed = added = other = 0
        # Fix: an unreadable file (an edit left invalid JSON) has no entries, so every listed key counted as removed and
        # every other key as changed, and the card showed two false warnings beside the real one. Nothing can be said
        # about single keys of a file that cannot be read: its own warning (file_unreadable) is the whole truth.
        readable = file not in values.unreadable
        for key, old in (before["keys"].items() if readable else ()):
            entry = values.texts.get((file, locale, key))
            new = _MISSING_HASH if entry is None or entry[0] is None else build.sha(entry[0])
            if new == old:
                continue
            if new == _MISSING_HASH:
                removed += 1
            elif old == _MISSING_HASH:
                added += 1
            # A text outside the brief that changed or went away: the brief said "touch only these".
            if (file, key) not in listed:
                other += 1
        # A key the file now has that the manifest never saw also counts as added.
        added += sum(1 for (f, loc, key), (value, _e, _p) in values.texts.items()
                     if f == file and value is not None and key not in before["keys"])
        files.append({"file": file, "path": str(path), "exists": exists, "changed": did_change,
                      "keys_removed": removed, "keys_added": added})
        # Every warning below is cleared by Undo (the edit is the cause), so each names it as its fix.
        if not exists:
            warnings.append(_warning("file_missing", file, path, "undo", t("handover.check.warn.file_missing", file=file)))
        elif file in values.unreadable:
            # Plain words in the card (what failed, why, what to do); the parser's own message goes to ``detail`` only.
            warnings.append(_warning("file_unreadable", file, path, "undo",
                                     t("handover.check.warn.file_unreadable", file=file), values.unreadable[file]))
        if removed and exists:
            warnings.append(_warning("key_removed", file, path, "undo",
                                     t("handover.check.warn.key_removed", count=removed, file=file)))
        if other:
            warnings.append(_warning("other_keys_changed", file, path, "undo",
                                     t("handover.check.warn.other_keys", count=other, file=file)))
    return files, warnings, changed


def _stale(manifest: dict, values: build.Values, snap: pe.Snapshot) -> list[dict]:
    """A ``stale`` warning when the English of a listed text changed after the brief was made."""
    for item in manifest["items"]:
        entry = values.texts.get((item["file"], item["locale"], item["key"]))
        if entry is not None and entry[1] != item["english"]:
            path = snap.found.folder / item["file"]
            return [_warning("stale", item["file"], path, "followup_brief", t("handover.check.warn.stale"))]
    return []


def run(snap: pe.Snapshot, manifest: dict, *, hub: Path) -> dict:
    """The ``handover-result.v1`` document for *manifest* against the project as *snap* read it."""
    files_set = set(manifest["files"])
    values = build.file_values(snap, files_set)
    rows_by_id = {r["id"]: r for r in snap.rows}
    rows_by_text: dict[tuple[str, str, str], list[dict]] = {}
    for r in snap.rows:
        rows_by_text.setdefault((r["file"], r["locale"], r["key"]), []).append(r)
    items = [_item_state(i, snap, values, rows_by_id, rows_by_text) for i in manifest["items"]]
    for item in items:
        item["next"] = t(_NEXT[item["state"]])
    counts = {"total": len(items), **{s: sum(1 for i in items if i["state"] == s) for s in STATES}}
    listed = {(i["file"], i["key"]) for i in manifest["items"]}
    files, warnings, changed = _files(manifest, snap, values, listed)
    warnings += _stale(manifest, values, snap)
    # Was this brief's edit undone? The marker is the one file_undo writes after a finished Undo, on the chain's
    # first run (restore of a follow-up brief names that run) or, for an older record, on the brief's own run.
    undone = is_undone(manifest)
    undo, undo_warnings = _undo(manifest, changed, undone, snap, files_set, snap.found.folder)
    warnings += undo_warnings
    opened = counts["total"] - counts[FIXED]
    # Rule 7.11: a warning's fix must be a button the screen really draws. Undo is withheld when the record
    # is missing or a later edit drifted, and the follow-up brief only exists while texts are still open
    # (and the edit was not undone); in those cases the warning falls back to opening the file, or, when the
    # file is deleted (nothing to open), its folder.
    for w in warnings:
        if w["fix"] == "undo" and not undo["available"]:
            w["fix"] = "open_file"
        elif w["fix"] == "followup_brief" and not (opened and not undone):
            w["fix"] = "open_file"
        # Fix: a warning about a deleted file named open_file, and opening a file that is not there cannot work.
        # The fix that can work is opening the folder it was in, and the warning then names that folder.
        if w["fix"] == "open_file" and not Path(w["path"]).is_file():
            w["fix"] = "open_folder"
            w["path"] = str(folder_of(Path(w["path"])))
    if undone:
        verdict = UNDONE
    elif counts[UNTOUCHED] == counts["total"]:
        verdict = NOTHING_CHANGED
    elif counts[FIXED] == counts["total"]:
        verdict = ALL_FIXED
    else:
        verdict = SOME_OPEN
    summary = t(f"handover.check.summary.{verdict}", total=counts["total"], fixed=counts[FIXED], open=opened)
    reasons = [{"state": s, "count": counts[s], "text": t(_REASON[s])} for s in STATES if counts[s]]
    name = manifest["project"]
    actions = _actions(name, manifest["id"], counts, undo, files, verdict, warnings)
    return {"schema": SCHEMA, "brief": manifest["id"], "project": name, "generated_at": utc_stamp(),
            "verdict": verdict, "counts": counts, "summary": summary, "reasons": reasons, "items": items,
            "files": files, "warnings": warnings, "undo": undo, "next_actions": actions,
            "meaning_note": t("handover.check.meaning")}


def _undo(manifest: dict, changed: list[str], undone: bool, snap: pe.Snapshot, files: set[str],
          root: Path) -> tuple[dict, list[dict]]:
    """``(undo block, warnings)``; the files' hashes are recorded at the FIRST check that finds a change.

    Fix: ``file_undo.finish`` used to run on every check, so a hand edit made after the first check was
    recorded as "what the run left" and ``restore --apply`` then put the pre-brief backup over it. The record
    is now written once; a later check keeps it and, when a file differs from it, withholds the Undo button
    (restore would refuse anyway) and warns, so the hand edit is never overwritten and never hidden.
    """
    name = manifest["project"]
    # A follow-up brief's Undo is the chain's first run, never its own (which holds only the state after round one).
    run_id = chain_run(manifest)
    command = f"restore {name} --run {run_id} --apply"
    block = {"available": False, "run_id": run_id, "undone": undone, "reason": None, "reason_code": None, "command": None}
    if undone:
        _withhold(block, "done")
        return block, []
    if run_id != manifest["backup_run"]:
        return _undo_chain(manifest, changed, block, command, files, root)
    if not changed:
        _withhold(block, "nothing")
        return block, []
    folder = run_dir(manifest)
    try:
        if (folder / file_undo.WRITTEN).is_file():
            # Keep the first record: compare the files with it instead of re-recording them.
            recorded, _outside = file_undo._written(folder)  # noqa: SLF001 - same package; one reader of the format
            drifted = [f for f in sorted(files) if file_undo._digest(root / f) != recorded.get(f)]  # noqa: SLF001
            if drifted:
                return _edited_since(block, drifted, root, folder)
        else:
            run = file_undo.FileRun(RunBackup(Path(manifest["backup_root"]), name, run_id), root,
                                    tuple(sorted(files)))
            file_undo.finish(run)
    except (BackupError, OSError):
        # No raw exception text in the card (it names paths and library messages): the cause is that the record
        # of what the edit left could not be saved, and the fix is the backup folder the person can open.
        _withhold(block, "record")
        return block, [_backup_warning("undo_record", folder, t("handover.check.warn.backup_folder"))]
    block.update(available=True, command=command)
    return block, []


def _edited_since(block: dict, drifted: list[str], root: Path, backup: Path) -> tuple[dict, list[dict]]:
    """The withheld-Undo result when files differ from the record: each file to review, plus the backup folder.

    Why: Undo would overwrite the later edit, so it stays off. The fix for each file is opening it; the way back
    to before the brief is copying from the backup folder, which is therefore offered as a clickable action.
    """
    _withhold(block, "edited_since")
    warnings = [_warning("edited_after_check", f, root / f, "open_file",
                         t("handover.check.warn.edited_after_check", file=f)) for f in drifted]
    warnings.append(_backup_warning("undo_backup", backup, t("handover.check.warn.backup_folder")))
    return block, warnings


def _undo_chain(manifest: dict, changed: list[str], block: dict, command: str, files: set[str],
                root: Path) -> tuple[dict, list[dict]]:
    """The Undo block of a follow-up brief: the chain's one record (the first run) with attributed edits.

    Why: the first run's record holds the hashes the files had after round one. A round-two edit by the AI tool
    changes them, and ``restore`` of the first run would refuse as "changed", so Undo is offered only when the
    check can say whose edit each difference is:

    * a file equal to the recorded hash is untouched since the last attributed state;
    * a file equal to the hash THIS brief's own check recorded (its ``written.json``, made at its first check that
      found a change) is the chain's own round-two edit: the first run's record advances to that state, so
      ``restore`` accepts it and puts back the state before any AI edit;
    * any other hash is a hand edit (or an AI edit after this brief's check): Undo stays off and the file is
      named, as for a first brief, so it is never overwritten.

    A first run with no record (never checked) is recorded by this brief's first check that finds a change (see
    the comment in the body); without a change the reason says to check again after the AI tool edits.

    A first record that is missing or damaged cannot be advanced: Undo is withheld with a plain reason.
    """
    own, first = run_dir(manifest), run_dir(manifest, block["run_id"])
    if changed and not own.is_dir():
        # Fix: this brief's OWN backup folder is gone while the first run is fine. The record of what round two left
        # cannot be made, and the old code failed inside it and blamed the first brief's record. Name the real cause
        # and offer its own folder (or the nearest one that still exists) as the fix.
        _withhold(block, "chain_own_gone")
        return block, [_backup_warning("undo_own_backup", own, t("handover.check.warn.backup_folder"))]
    try:
        if changed and not (own / file_undo.WRITTEN).is_file():
            # This brief's own record, made once at the first check that finds a change (as for a first brief).
            file_undo.finish(file_undo.FileRun(RunBackup(Path(manifest["backup_root"]), manifest["project"],
                                                         manifest["backup_run"]), root, tuple(sorted(files))))
        if not first.is_dir():
            # The first brief's backup folder is gone: nothing can be attributed or restored from it.
            _withhold(block, "chain_gone")
            return block, [_backup_warning("undo_record", first, t("handover.check.warn.backup_folder"))]
        if not (first / file_undo.WRITTEN).is_file():
            # The first brief was never checked (typical for a re-made brief: Try Again before any Check Result), so
            # no record of what its edit left exists. Fix: this used to withhold Undo for good, because every later
            # check found the same missing record. Now the first check of this brief that finds a change records the
            # current state of its files into the first run, exactly as a first brief's first check does, so Undo
            # restores the state before the first brief's edit and later checks have a record to compare with.
            # The files the first run holds no copy of cannot be restored from it, so they are left out of the record.
            keep = tuple(sorted(f for f in files if RunBackup(Path(manifest["backup_root"]), manifest["project"],
                                                              block["run_id"]).path_for(f).is_file()))
            if not changed or not keep:
                # Nothing of this brief changed yet: there is nothing to record, so the reason says what to do.
                _withhold(block, "chain_unchecked")
                return block, [_backup_warning("undo_record", first, t("handover.check.warn.backup_folder"))]
            file_undo.finish(file_undo.FileRun(RunBackup(Path(manifest["backup_root"]), manifest["project"],
                                                         block["run_id"]), root, keep))
        recorded, _outside = file_undo._written(first)  # noqa: SLF001 - same package; one reader of the format
        mine = file_undo._written(own)[0] if (own / file_undo.WRITTEN).is_file() else {}  # noqa: SLF001
    except (BackupError, OSError):
        # The record exists but cannot be read or written; no raw exception text in the card.
        _withhold(block, "chain_record")
        return block, [_backup_warning("undo_record", first, t("handover.check.warn.backup_folder"))]
    drifted, moved = [], {}
    for f in sorted(recorded):
        now = file_undo._digest(root / f)  # noqa: SLF001
        if now == recorded[f]:
            continue
        # Fix: a file is the chain's own round-two edit only when (a) it changed since this brief was made,
        # (b) it was at the recorded (attributed) state when this brief was made, and (c) it now equals what
        # this brief's own check recorded. Before, any file equal to this brief's record counted as "moved", so
        # a hand edit made BEFORE the follow-up was made (manifest sha != recorded) was attributed to the chain
        # and Undo would have overwritten it. Anything else is drifted and never overwritten.
        made_at = (manifest["files"].get(f) or {}).get("sha256")
        if f in changed and f in mine and now == mine[f] and made_at == recorded[f]:
            moved[f] = now
        else:
            drifted.append(f)
    if drifted:
        return _edited_since(block, drifted, root, first)
    try:
        if moved:
            file_undo.advance(first, moved)
    except (BackupError, OSError):
        _withhold(block, "chain_record")
        return block, [_backup_warning("undo_record", first, t("handover.check.warn.backup_folder"))]
    block.update(available=True, command=command)
    return block, []


def _actions(project: str, brief_id: str, counts: dict, undo: dict, files: list[dict], verdict: str,
             warnings: list[dict]) -> list[dict]:
    """The buttons the screen may offer, each with its command (or a note when no button can run it)."""
    actions: list[dict] = []
    opened = counts["total"] - counts[FIXED]
    if opened and verdict != UNDONE:
        actions.append({"id": "followup_brief", "label": t("handover.action.followup_brief"),
                        "command": f"handover {project} make --from-brief {brief_id}"})
        # Queueing marks the texts only; the run itself needs the owner's go-ahead, so no command is offered.
        actions.append({"id": "queue_for_next_run", "label": t("handover.action.queue_for_next_run"),
                        "command": None, "note": t("handover.action.queue_note")})
    if undo["available"]:
        actions.append({"id": "undo", "label": t("handover.action.undo"), "command": undo["command"]})
    for f in files:
        if f["changed"] and f["exists"]:
            actions.append({"id": "open_file", "label": t("handover.action.open_file"), "command": None,
                            "path": f["path"]})
    # A warning that names open_file as its fix needs that button even when its file is unchanged or
    # missing (a stale English text leaves the translation file untouched); one button per path.
    shown = {a["path"] for a in actions if a["id"] == "open_file"}
    for w in warnings:
        # An unreadable file always gets Open File beside its warning, even while Undo is offered as the main fix:
        # the person may prefer to repair the file by hand, and a file that cannot be read needs eyes on it.
        if (w["fix"] == "open_file" or w["id"] == "file_unreadable") and w["path"] not in shown \
                and Path(w["path"]).is_file():
            shown.add(w["path"])
            actions.append({"id": "open_file", "label": t("handover.action.open_file"), "command": None,
                            "path": w["path"]})
        elif w["fix"] == "open_folder" and w["path"] not in shown:
            # A deleted file cannot be opened; its folder can (the warning's path is that folder already).
            shown.add(w["path"])
            actions.append({"id": "open_folder", "label": t("handover.action.open_folder"), "command": None,
                            "path": w["path"]})
    if counts[FIXED] and verdict != UNDONE:
        actions.append({"id": "check_meaning", "label": t("handover.action.check_meaning"), "command": None,
                        "note": t("handover.action.meaning_note")})
    return actions
