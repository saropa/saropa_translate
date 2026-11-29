"""Remove-unused-keys action with a preview (WS23 task 4, owner ruling R31).

Removing a key is never automatic. The flow is:

1. :func:`preview_removal` takes keys the user picked from a scan and
   returns, per catalog file, the bytes before and after (from the C4
   adapter's ``render``, nothing written) and a unified diff. Only keys the
   scan reported as **unused** are accepted; a possibly used key, an
   undetermined family or a key in use is refused with the reason.
2. :func:`apply_removal` acts on a preview only with an explicit
   confirmation (``click`` from a screen, ``cli`` from a typed "yes"), then
   routes by where the project is:

   * this repository, or another project whose migration the owner has
     approved: through the write path (contract C6, ``commit_value`` with
     ``value=None``), passed in as *writer*. This module writes no file
     itself, so the single-writer rule of WS09 holds (plan 3.9);
   * any other project: a :class:`ChangeSet` is returned for a D35 bug
     report, and nothing is written, whatever writer is passed.

English sources that are code (TS registries) cannot be rendered by their
adapter; the preview lists them under ``manual_edits`` so the change set
says the English line must be removed by hand.
"""
from __future__ import annotations

import difflib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub.adapters import base
from hub.keyscan.model import KeyScanError, KeyScanResult
from hub.keyscan.scan import load_catalog

# Where the project is, which decides how a removal is carried out.
TARGET_THIS_REPO = "this_repository"
TARGET_APPROVED = "migration_approved"
TARGET_OTHER = "other_project"
TARGETS = (TARGET_THIS_REPO, TARGET_APPROVED, TARGET_OTHER)
# Confirmations that count as the user's explicit action (same words as WS22 setup fixes).
CONFIRM_CLICK = "click"
CONFIRM_CLI = "cli"
CONFIRMATIONS = (CONFIRM_CLICK, CONFIRM_CLI)
# Refusal reasons, in one place (also catalog key suffixes for the CLI).
REASON_NOT_UNUSED = "not_unused"
REASON_NOT_IN_CATALOG = "not_in_catalog"
REASON_NO_KEYS = "no_keys"
REASON_NOT_CONFIRMED = "not_confirmed"
REASON_NO_WRITER = "no_writer"
REASON_STALE = "stale_preview"

# C6 adapter: (resource ref, key, locale, None) -> anything; raises on refusal.
Writer = Callable[[base.ResourceRef, str, str, None], object]


class RemovalRefused(KeyScanError):
    """A removal that is not allowed; ``reason`` is one of the REASON_* values."""

    def __init__(self, reason: str, detail: str, keys: Iterable[str] = ()) -> None:
        """Keep the reason code for callers and the keys it concerns."""
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.keys = tuple(keys)


@dataclass(frozen=True)
class FileChange:
    """One catalog file as it is and as it would be after the removal."""

    ref: base.ResourceRef
    before: bytes
    after: bytes
    file_keys: tuple[str, ...]   # keys as written in this file (bundle keys for ts_registry)

    def diff(self) -> str:
        """Unified diff of the file, relative path in the header."""
        old = self.before.decode("utf-8", errors="replace").splitlines(keepends=True)
        new = self.after.decode("utf-8", errors="replace").splitlines(keepends=True)
        return "".join(difflib.unified_diff(old, new, f"a/{self.ref.path}", f"b/{self.ref.path}"))


@dataclass
class RemovalPreview:
    """What a removal would change; produced without writing anything."""

    root: Path
    resource: str
    keys: tuple[str, ...]
    changes: list[FileChange] = field(default_factory=list)
    missing_files: list[str] = field(default_factory=list)   # configured locale files that do not exist
    manual_edits: list[str] = field(default_factory=list)    # English sources the adapter cannot render

    def as_dict(self) -> dict:
        """Preview for a screen or JSON output: relative paths and diffs only."""
        return {"resource": self.resource, "keys": list(self.keys),
                "files": [{"path": c.ref.path, "locale": c.ref.locale, "diff": c.diff()} for c in self.changes],
                "missing_files": list(self.missing_files), "manual_edits": list(self.manual_edits)}


@dataclass(frozen=True)
class ChangeSet:
    """A removal for a project this repository may not edit: content for a D35 bug report."""

    project: str
    preview: RemovalPreview

    def as_dict(self) -> dict:
        """Change set as data (C5 rule: no absolute paths)."""
        return {"project": self.project, **self.preview.as_dict()}

    def as_markdown(self, t: Callable[..., str]) -> str:
        """Bug report body: keys, the diff per file and the manual edits, strings through *t*."""
        lines = [f"# {t('keyscan.changeset.title', project=self.project, resource=self.preview.resource)}",
                 "", t("keyscan.changeset.intro"), ""]
        lines += [f"- `{key}`" for key in self.preview.keys]
        for change in self.preview.changes:
            lines += ["", f"## {change.ref.path}", "", "```diff", change.diff().rstrip("\n"), "```"]
        # Code sources need a person: say so in the report.
        if self.preview.manual_edits:
            lines += ["", t("keyscan.changeset.manual")]
            lines += [f"- {path}" for path in self.preview.manual_edits]
        return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class AppliedRemoval:
    """Result of a removal carried out through the write path."""

    preview: RemovalPreview
    writes: int


def _check_keys(keys: tuple[str, ...], resource: str, catalog_keys: set[str], scan: KeyScanResult) -> None:
    """Refuse any key that is not reported unused for *resource* (R31)."""
    # An empty selection is a caller mistake, not a no-op to confirm.
    if not keys:
        raise RemovalRefused(REASON_NO_KEYS, "no keys selected")
    absent = [k for k in keys if k not in catalog_keys]
    if absent:
        raise RemovalRefused(REASON_NOT_IN_CATALOG, ", ".join(absent), absent)
    unused = scan.unused_keys(resource)
    # Possibly used, family members and used keys are never removable from here.
    refused = [k for k in keys if k not in unused]
    if refused:
        raise RemovalRefused(REASON_NOT_UNUSED, ", ".join(refused), refused)


def preview_removal(root: Path, cfg: Mapping, keys: Iterable[str], scan: KeyScanResult) -> RemovalPreview:
    """Before and after bytes of every catalog file of the resource *cfg* without *keys*.

    *scan* must be a scan of this project; a key it does not list as unused
    is refused. Reads files only.
    """
    root = Path(root)
    keys = tuple(dict.fromkeys(keys))
    catalog = load_catalog(root, cfg)
    _check_keys(keys, catalog.resource, set(catalog.keys), scan)
    adapter = adapters.get(catalog.adapter)
    refs = adapter.discover(root, cfg)
    sources = [r for r in refs if r.is_source]
    # Locale files may key a value differently (ts_registry: by English text).
    file_keys: dict[str, str] = {}
    for source in sources:
        for entry in adapter.read(root, source, source):
            file_keys.setdefault(entry.key, base.file_key(entry))
    preview = RemovalPreview(root, catalog.resource, keys)
    for ref in refs:
        names = tuple(dict.fromkeys(k if ref.is_source else file_keys.get(k, k) for k in keys))
        try:
            before = base.read_bytes(root, ref)
        except base.MissingResourceError:
            # A configured locale without a file has nothing to remove; listed, not hidden.
            preview.missing_files.append(ref.path)
            continue
        except base.AdapterReadError as exc:  # unreadable: stop, as every read path does
            raise KeyScanError(str(exc)) from exc
        try:
            after = adapter.render(before, {name: None for name in names})
        except base.AdapterError:
            # Only English sources can be code the adapter does not render (TS registries).
            if not ref.is_source:
                raise
            preview.manual_edits.append(ref.path)
            continue
        # Files that do not hold any of the keys are unchanged and not listed.
        if after != before:
            # Only keys this file holds go to the writer: C6 removes one key at a time.
            present = tuple(n for n in names if adapter.render(before, {n: None}) != before)
            preview.changes.append(FileChange(ref, before, after, present))
    return preview


def apply_removal(preview: RemovalPreview, *, project: str, target: str, confirmed_by: str | None,
                  writer: Writer | None = None) -> AppliedRemoval | ChangeSet:
    """Carry out a confirmed *preview*: through C6 where allowed, else as a change set.

    Refuses without a ``click`` or ``cli`` confirmation, and refuses a
    preview whose files changed since it was made (the user confirmed
    what they saw, not what is on disk now).
    """
    # Unknown target names would fall through to a write.
    if target not in TARGETS:
        raise ValueError(f"unknown target {target!r}")
    # The user's explicit action is the only go-ahead (R31).
    if confirmed_by not in CONFIRMATIONS:
        raise RemovalRefused(REASON_NOT_CONFIRMED, "removal needs a click or a typed confirmation", preview.keys)
    # Another project without an approved migration: hand over, never write (D35).
    if target == TARGET_OTHER:
        return ChangeSet(project, preview)
    # The write path is C6's; without it nothing is written.
    if writer is None:
        raise RemovalRefused(REASON_NO_WRITER, "the catalog write path (C6) is not available", preview.keys)
    for change in preview.changes:
        try:
            current = base.read_bytes(preview.root, change.ref)
        except base.AdapterReadError as exc:  # the file vanished or became unreadable
            raise RemovalRefused(REASON_STALE, change.ref.path, preview.keys) from exc
        # The file changed after the preview: confirm again on the new state.
        if current != change.before:
            raise RemovalRefused(REASON_STALE, change.ref.path, preview.keys)
    writes = 0
    for change in preview.changes:
        for name in change.file_keys:
            writer(change.ref, name, change.ref.locale, None)
            writes += 1
    return AppliedRemoval(preview, writes)
