"""Remove duplicate keys from one JSON language file (``duplicate_keys`` command; owner bug report, contacts).

A language file that lists one key twice cannot be read (``_jsontext`` refuses
it: ``json.loads`` would silently keep the last value), so the run used to
stop for every language. ``hub.translate.runner`` now skips only that
language; this module is its fix:

* every occurrence of a key has the same value: one copy is kept (the first),
  the later copies are removed;
* the values differ: nothing tells which one is right, so every occurrence is
  removed, together with its ``@key`` metadata, and the text reads as missing,
  so the next run translates it again.

Only the members of the file's top-level object are looked at: an ARB or JSON
catalog keeps its texts there. The edit removes the exact character range of
each removed member (``JsonDoc._object_edits``, as every other write), so
order, indentation, line endings and every other byte stay as they were.

Never the English file: there a removed text would be gone from the app, not
translated again, so a person corrects it. The write keeps a whole-file backup
(``file_undo``), so Undo (``restore --run``) puts the file back while nobody
changed it since. No model runs.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath

from hub import adapters
from hub.adapters import base as adapter_base
from hub.adapters._jsontext import BOM, JsonDoc, Node, _apply, _Parser

from . import file_undo
from .approval import is_read_only
from .atomic import atomic_write_bytes
from .backup import BackupError, default_root
from .commit import ProjectRef, RefusedWrite, one_writer
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# Prefix of the backup run's id, so a person can tell this run apart in the backup folder.
RUN_PREFIX = "duplicate-keys"
# ARB metadata of a text sits under its key with this prefix ("@greeting" describes "greeting").
META_PREFIX = "@"
# Only JSON catalogs are parsed by _jsontext; any other format cannot have this error from it.
JSON_SUFFIXES = (".arb", ".json")


class DuplicateFixError(RuntimeError):
    """The fix cannot run on this file; the message says why, and nothing was written."""


@dataclass(frozen=True)
class Plan:
    """What the fix does to one file's text.

    *collapsed*: keys listed more than once with the same value (one copy kept).
    *removed*: keys listed with different values (every copy removed).
    *meta_removed*: ``@key`` entries removed with a removed key.
    *updated*: the new bytes, or None when the file has no duplicate key.
    """

    collapsed: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    meta_removed: tuple[str, ...] = ()
    updated: bytes | None = None


@dataclass(frozen=True)
class Result:
    """One fix: the file, its language, the plan, and the backup run Undo restores (None: nothing written)."""

    file: str
    locale: str
    plan: Plan
    written: bool = False
    backup: str | None = None
    backup_run: str | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)


def plan_bytes(data: bytes, label: str) -> Plan:
    """The fix for one file's *data*; DuplicateFixError when the file cannot be fixed this way.

    *label* names the file in the messages.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        # Not text at all: removing duplicates cannot help, a person must look at the file.
        raise DuplicateFixError(f"{label}: not valid UTF-8: {exc}") from exc
    bom = ""
    # A BOM is set aside and written back unchanged, as every other write does.
    if text.startswith(BOM):
        bom, text = BOM, text[1:]
    try:
        # Plain json.loads keeps duplicates (the last wins): this only checks the grammar, so a missing comma
        # is reported as what it is rather than as "no duplicates".
        json.loads(text)
    except ValueError as exc:
        raise DuplicateFixError(f"{label}: invalid JSON: {exc}") from exc
    root = _Parser(text).value()
    # A catalog is one object of texts; anything else is not a file this fix understands.
    if root.kind != "object":
        raise DuplicateFixError(f"{label}: the file is not a JSON object")
    positions: dict[str, list[int]] = {}
    for index, member in enumerate(root.members):
        positions.setdefault(member.key, []).append(index)
    drop: set[int] = set()
    collapsed: list[str] = []
    removed: list[str] = []
    for key, indexes in positions.items():
        # A key listed once is not this fix's business.
        if len(indexes) < 2:
            continue
        values = [_value(text, root.members[i].node) for i in indexes]
        # Same value everywhere: nothing is lost by keeping the first copy. Compared as canonical JSON, so the
        # types count: Fix (review): == treated true and 1, or 1 and 1.0, as agreeing and kept one of them.
        if all(v == values[0] for v in values[1:]):
            drop.update(indexes[1:])
            collapsed.append(key)
        else:
            # Different values: no rule can tell which is right, so the text is translated again.
            drop.update(indexes)
            removed.append(key)
    meta_removed: list[str] = []
    for key in removed:
        meta = META_PREFIX + key
        # A removed text's metadata describes a text that is gone; "@@locale" and other "@" keys are never texts.
        if not key.startswith(META_PREFIX) and meta in positions:
            drop.update(positions[meta])
            meta_removed.append(meta)
    # A duplicated "@key" whose text is removed goes with it: it is listed as removed metadata, not as kept once.
    # Fix (review): it was listed in both, so the counts said one more text was kept than really was.
    collapsed = [key for key in collapsed if key not in meta_removed]
    # No duplicate: the file is left exactly as it is.
    if not drop:
        return Plan()
    doc = JsonDoc(bom, text, root)
    updated = (bom + _apply(text, doc._object_edits(root, drop, []))).encode("utf-8")  # noqa: SLF001 - same edits as render
    try:
        # The result must read as every reader reads it. A duplicate nested inside a value ("@key" metadata
        # with two "description" entries) is still there: that is said, and nothing is written.
        JsonDoc.parse(updated, label)
    except adapter_base.AdapterReadError as exc:
        raise DuplicateFixError(f"{label}: still unreadable after the fix, so nothing was changed: {exc}") from exc
    return Plan(tuple(collapsed), tuple(removed), tuple(meta_removed), updated)


def _value(text: str, node: Node) -> str:
    """The value of *node* as canonical JSON: compared by meaning ("a" and "\u0061" are the same text, key order in
    an object does not count) and by type (true, 1 and 1.0 differ, which a Python == would not see)."""
    return json.dumps(safe_read.loads(text[node.start:node.end], "duplicate_keys._value"), sort_keys=True, ensure_ascii=False)


def _norm(path: str) -> str:
    """A project-relative path in the settings' form (forward slashes, no "./")."""
    return PurePosixPath(path.replace("\\", "/")).as_posix().lstrip("/")


def language_ref(project: ProjectRef, file: str) -> adapter_base.ResourceRef:
    """The language file *file* of the project settings; DuplicateFixError for the English file or an unknown one.

    Only a file the settings list is written: the fix never touches an
    arbitrary path, and the English file is refused (see the module doc).
    """
    wanted = _norm(file)
    for resource in project.config.resources:
        try:
            refs = adapters.get(resource.adapter).discover(project.root, resource.cfg)
        except adapter_base.AdapterError:
            # A resource that cannot be listed cannot hold this file; the others are still looked at.
            continue
        for ref in refs:
            if _norm(ref.path) != wanted:
                continue
            # The English file is the source of every text: a person corrects it by hand.
            if ref.is_source:
                raise DuplicateFixError(f"{file} is the English file; correct its duplicates by hand")
            return ref
    raise DuplicateFixError(f"{file} is not a language file of {project.name}")


def preview(project: ProjectRef, file: str) -> Result:
    """What ``apply`` would do to *file*; writes nothing."""
    ref = language_ref(project, file)
    data = _read(project, ref)
    return Result(ref.path, ref.locale, plan_bytes(data, ref.path))


def apply(project: ProjectRef, file: str, backup_root: Path) -> Result:
    """``_apply`` under the project's write lock: the whole file is rewritten, so no other writer may be in it.

    A lock that stays busy is this fix's own refusal (DuplicateFixError), which every caller already shows.
    """
    try:
        with one_writer(project.root):
            return _apply_locked(project, file, backup_root)
    except RefusedWrite as exc:
        raise DuplicateFixError(str(exc)) from exc


def _apply_locked(project: ProjectRef, file: str, backup_root: Path) -> Result:
    """Remove the duplicates of *file*: backup first, one atomic write, then the record Undo needs.

    DuplicateFixError (nothing written) for a file this fix does not take;
    BackupError when no backup can be made (invariant 4: no backup, no write).
    """
    # Never into a read-only project, whatever the caller checked.
    if is_read_only(project.root):
        raise PermissionError(f"{project.name} is read only (protected)")
    ref = language_ref(project, file)
    original = _read(project, ref)
    plan = plan_bytes(original, ref.path)
    # Nothing duplicated: nothing to write and nothing to undo.
    if plan.updated is None:
        return Result(ref.path, ref.locale, plan)
    path = Path(project.root) / ref.path
    # Someone saved the file since it was read: writing would throw their change away. Checked before the backup is
    # made too (Fix, review: a mismatch found only after it left an orphan backup run that Undo could never use).
    if safe_read.read_bytes(path, "duplicate_keys.apply") != original:
        raise DuplicateFixError(f"{ref.path} changed while the fix ran; nothing was changed")
    run = file_undo.start(Path(backup_root), project.name, Path(project.root), [ref.path], RUN_PREFIX)
    # Checked again after the backup (the save can land in between); the backup run is then removed, not left behind.
    if safe_read.read_bytes(path, "duplicate_keys.apply") != original:
        shutil.rmtree(run.backup.folder, ignore_errors=True)
        raise DuplicateFixError(f"{ref.path} changed while the fix ran; nothing was changed")
    atomic_write_bytes(path, plan.updated)
    backup_run: str | None = run.run_id
    notes: tuple[str, ...] = ()
    try:
        file_undo.finish(run)
    except BackupError as exc:
        # The file is written and backed up, but without the record Undo could overwrite a later save.
        backup_run = None
        notes = (str(exc),)
    return Result(ref.path, ref.locale, plan, True, str(run.backup.folder.resolve()), backup_run, notes)


def _read(project: ProjectRef, ref: adapter_base.ResourceRef) -> bytes:
    """The file's bytes; DuplicateFixError when it is not a JSON catalog or is missing."""
    # Only JSON catalogs can carry this error (other formats have their own readers).
    if not ref.path.lower().endswith(JSON_SUFFIXES):
        raise DuplicateFixError(f"{ref.path} is not a JSON translation file")
    try:
        return (Path(project.root) / ref.path).read_bytes()
    except OSError as exc:
        raise DuplicateFixError(f"{ref.path} cannot be read: {exc}") from exc


@dataclass(frozen=True)
class Policy:
    """What a run may do about a language file with duplicate texts (owner decision: fix it, never skip it).

    *allowed*: the project's changes are allowed (``hub.write.approval``).
    *write*: this caller writes now (a real run, Repair apply, a helper job);
    False for a count or a preview, which only names the file.
    *backup_root*: where the backup goes (None: the default backup folder).
    """

    allowed: bool
    write: bool
    backup_root: Path | None = None


def settle(project: ProjectRef, unreadable: list, policy: Policy) -> list[Result]:
    """Fix the duplicate-text files among *unreadable* before a run reads them again; returns the fixes made.

    Owner decision: a language whose file lists a text twice is not skipped.
    With changes allowed and *policy.write*, each such file is fixed as
    Remove Duplicate Texts does (copies that agree kept once, differing copies
    removed with their "@" entry, whole-file backup for Undo) and leaves
    *unreadable*, so the caller reads the project again and translates that
    language with the rest, the removed texts included. With changes not
    allowed the entry's error becomes ``DuplicateKeysLockedError``, so the
    language is skipped with Allow Changes as its fix. A count or preview
    (*write* False) changes nothing. Any other unreadable file stays as it is.
    A fix that fails (no backup, the file changed meanwhile, a held file)
    leaves its language skipped with the original error, never the run failed.
    """
    fixed: list[Result] = []
    for item in list(unreadable):
        error = item.error
        # Only a duplicate is fixed here, and one already marked locked stays locked.
        if not isinstance(error, adapter_base.DuplicateKeysError) or isinstance(error, adapter_base.DuplicateKeysLockedError):
            continue
        if not policy.allowed:
            # The run may not write this project: skipped, with the cause that offers Allow Changes.
            locked = adapter_base.DuplicateKeysLockedError(str(error), getattr(error, "key", ""))
            unreadable[unreadable.index(item)] = replace(item, error=locked)
            continue
        # A count or a preview: the real run fixes it; nothing is written now.
        if not policy.write:
            continue
        try:
            result = apply(project, item.path,
                           Path(policy.backup_root) if policy.backup_root is not None else default_root())
        except (DuplicateFixError, BackupError, PermissionError, OSError):
            # Nothing was written (or only the backup): the language stays skipped with its own error and fix.
            continue
        # Fixed: the file reads again, so the language is translated in this run.
        unreadable.remove(item)
        fixed.append(result)
    return fixed


def fixed_rows(results) -> list[dict]:
    """The fixes a run made, one JSON row each (file, locale, collapsed, removed, meta_removed, backup_run)."""
    return [{"file": r.file, "locale": r.locale, "collapsed": list(r.plan.collapsed), "removed": list(r.plan.removed),
             "meta_removed": list(r.plan.meta_removed), "backup_run": r.backup_run} for r in results]
