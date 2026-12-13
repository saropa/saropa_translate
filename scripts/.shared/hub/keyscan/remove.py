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
     approved: each locale value through the write path (contract C6,
     ``commit_value`` with ``value=None``; :func:`c6_writer` builds the
     writer). This module writes no file itself, so the single-writer rule
     of WS09 holds (plan 3.9). C6 never writes the English source, so the
     English keys are listed in ``source_edits`` for a manual edit;
   * any other project: a :class:`ChangeSet` is returned for a D35 bug
     report, and nothing is written, whatever writer is passed.

English sources that are code (TS registries) cannot be rendered by their
adapter; the preview lists them under ``manual_edits`` so the change set
says the English line must be removed by hand.

A language-file entry is deleted only when every text that reads it is part
of the removal (:func:`_keep_needed`). ts_registry bundles are keyed by the
English text, so two text IDs with the same English share one entry; and
resources may list one language file. An entry another remaining text still
reads stays, and the preview lists it under ``kept``.

Every removal path makes one plan (:func:`plan_removal`) for all the texts
picked, across English files and resources, because an entry two picked
texts share can only go when both are in the same plan.
"""
from __future__ import annotations

import difflib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from hub import adapters
from hub.adapters import base
from hub.keyscan.model import KeyScanError, KeyScanResult, ResourceClash
from hub.keyscan.scan import defining_files, is_scanned, listed_refs, load_catalog, resource_name
from hub.l10n import t
from hub.memory.provenance import Provenance
from hub.validate import VALIDATOR_VERSION
from hub.write import ProjectRef, RefusedWrite, commit_value
from hub.write.commit import check_clear

# Where the project is, which decides how a removal is carried out.
TARGET_THIS_REPO = "this_repository"
TARGET_APPROVED = "migration_approved"
TARGET_OTHER = "other_project"
TARGETS = (TARGET_THIS_REPO, TARGET_APPROVED, TARGET_OTHER)
# Confirmations that count as the user's explicit action (same words as WS22 setup fixes).
CONFIRM_CLICK = "click"
CONFIRM_CLI = "cli"
# WS25 (ruling D36): an agent the user directed through the MCP server; the
# agent client's own approval prompt before the tool call is the confirmation.
CONFIRM_AGENT = "agent"
CONFIRMATIONS = (CONFIRM_CLICK, CONFIRM_CLI, CONFIRM_AGENT)
# Refusal reasons, in one place (also catalog key suffixes for the CLI).
REASON_NOT_UNUSED = "not_unused"
REASON_NOT_IN_CATALOG = "not_in_catalog"
REASON_NO_KEYS = "no_keys"
REASON_NOT_CONFIRMED = "not_confirmed"
REASON_NO_WRITER = "no_writer"
REASON_STALE = "stale_preview"
# The English file is listed only by resources no key scan reads, so none of its texts is ever called unused.
REASON_NOT_SCANNED = "not_scanned"
# The list of texts given as data (``keyscan remove --items``) is not a JSON list of {resource, key} objects.
REASON_BAD_ITEMS = "bad_items"

# C6 adapter: (locale file ref, catalog key, locale, resource=owning resource name, source=English file of the
# entry) -> anything; raises hub.write.RefusedWrite when the write path refuses that value. A writer may also have
# ``check(ref, key, locale, resource=..., source=...)``, which raises the same refusal without writing.
Writer = Callable[..., object]


class RemovalRefused(KeyScanError):
    """A removal that is not allowed; ``reason`` is one of the REASON_* values."""

    def __init__(self, reason: str, detail: str, keys: Iterable[str] = (), resources: Iterable[str] = ()) -> None:
        """Keep the reason code for callers, the keys it concerns and, where it matters, the resources."""
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.keys = tuple(keys)
        # Named in the screen's cause (not_scanned: the resources whose scan is off); empty otherwise.
        self.resources = tuple(resources)
        # Filled by the caller that knows it (the CLI), so a screen can offer to open the settings file.
        self.settings_file = ""


@dataclass(frozen=True)
class FileChange:
    """One catalog file as it is and as it would be after the removal."""

    ref: base.ResourceRef
    before: bytes
    after: bytes
    keys: tuple[str, ...]        # catalog keys this file holds (what C6 takes)
    file_keys: tuple[str, ...]   # the same keys as written in this file (bundle keys for ts_registry)
    # The resource each key belongs to, in the same order. Fix (review): resources sharing a language file
    # have their own English files, and the write path looks a key up in its owner's English file only.
    owners: tuple[str, ...] = ()
    # The English file each file key was read from, in the same order ("" for the English file itself). Fix
    # (review item 5): one ts_registry ID written in two English files with different English has two bundle
    # entries; the write path must be told which English file names the entry, or it only ever finds the first.
    sources: tuple[str, ...] = ()

    def pairs(self) -> list[tuple[str, str, str, str]]:
        """``(key, file key, owning resource, English file)`` per entry; owner and file are "" when not recorded."""
        owners = self.owners or ("",) * len(self.keys)
        sources = self.sources or ("",) * len(self.keys)
        return list(zip(self.keys, self.file_keys, owners, sources))

    def diff(self) -> str:
        """Unified diff of the file, relative path in the header."""
        old = self.before.decode("utf-8", errors="replace").splitlines(keepends=True)
        new = self.after.decode("utf-8", errors="replace").splitlines(keepends=True)
        return "".join(difflib.unified_diff(old, new, f"a/{self.ref.path}", f"b/{self.ref.path}"))


@dataclass(frozen=True)
class KeptEntry:
    """A language-file entry the removal leaves in place because a remaining text still reads it.

    Fix (data loss): ts_registry bundles are keyed by the English text, so
    removing one unused text ID deleted the entry a used ID with the same
    English needed; a language file listed by several resources had the same
    problem. The preview now names each such entry instead of deleting it.
    """

    path: str                                  # the language file
    locale: str
    entry: str                                 # the entry as the file writes it (English text for ts_registry)
    keys: tuple[str, ...]                      # texts of this removal that read it
    needed_by: tuple[tuple[str, str], ...]     # (resource, text ID) of remaining texts that read it
    # The resource of each of ``keys``, in the same order. Review item 2: a bare ID cannot say which of two
    # picked texts with that ID (one per resource) kept its translation; the caller matches (resource, ID).
    owners: tuple[str, ...] = ()

    def items(self) -> list[tuple[str, str]]:
        """``(owning resource, text ID)`` per picked text that reads this entry; the owner is "" when not recorded."""
        owners = self.owners or ("",) * len(self.keys)
        return list(dict.fromkeys(zip(owners, self.keys)))

    def as_dict(self) -> dict:
        """The kept entry as data for a screen or JSON output."""
        return {"path": self.path, "locale": self.locale, "entry": self.entry, "keys": list(dict.fromkeys(self.keys)),
                "needed_by": [{"resource": r, "key": k} for r, k in self.needed_by]}


@dataclass
class RemovalPreview:
    """What a removal would change; produced without writing anything."""

    root: Path
    resource: str
    keys: tuple[str, ...]
    changes: list[FileChange] = field(default_factory=list)
    missing_files: list[str] = field(default_factory=list)   # configured locale files that do not exist
    manual_edits: list[str] = field(default_factory=list)    # English sources the adapter cannot render
    resources: tuple[str, ...] = ()    # every resource removed from; ``resource`` is their names joined, for display
    unchecked: tuple[str, ...] = ()    # resources that also list these texts and whose code no key scan reads
    kept: list[KeptEntry] = field(default_factory=list)      # language entries left because other texts read them

    def removed_keys(self) -> list[str]:
        """The picked keys whose value leaves at least one language file (English is never written)."""
        held = {k for c in self.changes if not c.ref.is_source for k in c.keys}
        return [k for k in self.keys if k in held]

    def removed_items(self) -> set[tuple[str, str]]:
        """``(owning resource, text ID)`` of every picked text with an entry the plan takes from a language file.

        Review item 2: the same ID in two resources is two texts; the bare-ID list above cannot tell them apart.
        """
        return {(owner, key) for c in self.changes if not c.ref.is_source for key, _f, owner, _s in c.pairs()}

    def kept_items(self) -> set[tuple[str, str]]:
        """``(owning resource, text ID)`` of every picked text with an entry left for other texts (``kept``)."""
        return {item for k in self.kept for item in k.items()}

    def as_dict(self) -> dict:
        """Preview for a screen or JSON output: relative paths and diffs only.

        ``removed_keys`` and each file's ``keys`` let a screen tell, per text, whether its translations go, are
        kept for other texts (``kept``) or were already gone, instead of counting every picked text as removed.
        """
        return {"resource": self.resource, "resources": list(self.resources or (self.resource,)),
                "unchecked": list(self.unchecked), "keys": list(self.keys), "removed_keys": self.removed_keys(),
                "files": [{"path": c.ref.path, "locale": c.ref.locale, "keys": list(c.keys), "diff": c.diff()}
                          for c in self.changes],
                "missing_files": list(self.missing_files), "manual_edits": list(self.manual_edits),
                "kept": [k.as_dict() for k in self.kept]}

    def kept_lines(self, t: Callable[..., str]) -> list[str]:
        """One sentence per kept entry, strings through *t*, for every screen that shows the preview."""
        return [t("keyscan.remove.kept", path=k.path, text=k.entry,
                  others=", ".join(key for _resource, key in k.needed_by)) for k in self.kept]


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
        # Entries left on purpose: without the line the reader could "finish" the removal by hand and lose them.
        if self.preview.kept:
            lines += [""] + [f"- {line}" for line in self.preview.kept_lines(t)]
        # A resource nobody scanned may still use the text: the report's reader has to look.
        if self.preview.unchecked:
            lines += ["", t("keyscan.remove.unchecked", names=", ".join(self.preview.unchecked))]
        # Code sources need a person: say so in the report.
        if self.preview.manual_edits:
            lines += ["", t("keyscan.changeset.manual")]
            lines += [f"- {path}" for path in self.preview.manual_edits]
        return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class RefusedValue:
    """One locale value the write path refused to remove, with its reason."""

    path: str
    key: str
    locale: str
    reason: str
    # Review items 1 and 2: the owning resource, the entry as the file writes it and the write path's reason codes
    # (``blocked``, ...), so a caller marks only the refused text red and words the fix by the cause.
    owner: str = ""
    entry: str = ""
    codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class AppliedRemoval:
    """Result of a removal carried out through the write path.

    ``source_edits``: English source files that still hold the keys. C6
    writes translations only ("the English file is the source of truth"),
    so the English keys are removed by hand or by a later source-edit path.
    """

    preview: RemovalPreview
    writes: int
    refused: tuple[RefusedValue, ...] = ()
    source_edits: tuple[str, ...] = ()
    # Picked keys whose value left at least one language file; a screen counts and undoes only these.
    removed_keys: tuple[str, ...] = ()
    # The same as ``(owning resource, text ID)`` (review item 2): one ID in two resources is two texts.
    removed_items: tuple[tuple[str, str], ...] = ()


def owner_provenance() -> Provenance:
    """Provenance of an owner action (the removal was the owner's confirmed choice)."""
    return Provenance(tier="manual", engine=None, model=None, model_digest=None, prompt_version=None,
                      validator_version=VALIDATOR_VERSION, actor="owner")


class _C6Writer:
    """Removes one locale value through ``commit_value`` (C6); ``check`` asks the same guards without writing."""

    def __init__(self, project: ProjectRef, run_id: str, reason: str, provenance: Provenance) -> None:
        """The project, run, history reason and provenance every value of the removal shares."""
        self.project, self.run_id, self.reason, self.provenance = project, run_id, reason, provenance

    def __call__(self, ref: base.ResourceRef, key: str, locale: str, resource: str = "", source: str = "") -> object:
        """Remove *key* of the resource *resource* from the *locale* file *ref*; RefusedWrite propagates.

        *source* is the English file whose entry for *key* is meant: an ID written in two English files with
        different English has one language entry per file (ts_registry), and without it only the first is found.
        """
        return commit_value(self.project, ref, key, locale, None, self.provenance, run_id=self.run_id,
                            reason=self.reason, resource_name=resource or None, source_path=source or None)

    def check(self, ref: base.ResourceRef, key: str, locale: str, resource: str = "", source: str = "") -> None:
        """Raise the refusal the removal of *key* would meet now; nothing is written."""
        check_clear(self.project, ref, key, locale, self.provenance, resource_name=resource or None,
                    source_path=source or None)


def c6_writer(project: ProjectRef, run_id: str, reason: str, provenance=None) -> Writer:
    """A writer that removes one locale value through ``commit_value`` (C6).

    The caller opens and ends the run (``hub.write.end_run(run_id)``), so
    the run-end re-verify covers every value of the removal. *provenance*
    defaults to the owner's; an agent removal (WS25) passes the agent's, so
    ``commit_value`` treats it as a machine write.
    """
    return _C6Writer(project, run_id, reason, provenance or owner_provenance())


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
    is refused. A language entry another text of *cfg* still reads is kept
    (ts_registry: same English). Only *cfg* is looked at; :func:`plan_removal`
    also guards the project's other resources. Reads files only.
    """
    preview = _preview(root, cfg, keys, scan)
    return _keep_needed(Path(root), [cfg], preview, {preview.resource: set(preview.keys)})


def _preview(root: Path, cfg: Mapping, keys: Iterable[str], scan: KeyScanResult) -> RemovalPreview:
    """:func:`preview_removal` before the kept-entry guard, which the caller applies once over every reader."""
    root = Path(root)
    keys = tuple(dict.fromkeys(keys))
    catalog = load_catalog(root, cfg)
    _check_keys(keys, catalog.resource, set(catalog.keys), scan)
    adapter = adapters.get(catalog.adapter)
    refs = adapter.discover(root, cfg)
    sources = [r for r in refs if r.is_source]
    # Locale files may key a value differently (ts_registry: by English text). Fix (review item 5): this kept the
    # first English file's entry per ID only (setdefault), so an ID written in a second English file with other
    # English left that file's language entry behind, neither removed nor reported. Every distinct entry is kept,
    # with the English file it came from, so the write path is pointed at that file's entry.
    entries_of: dict[str, list[tuple[str, str]]] = {}
    for source in sources:
        for entry in adapter.read(root, source, source):
            found = entries_of.setdefault(entry.key, [])
            name = base.file_key(entry)
            # One entry read from two English files is still one entry; the first file names it.
            if name not in [f for f, _s in found]:
                found.append((name, source.path))
    preview = RemovalPreview(root, catalog.resource, keys)
    for ref in refs:
        # Locale files may hold a key under other names; the English file uses the key itself.
        named = [(k, k, "") if ref.is_source else (k, f, s)
                 for k in keys for f, s in (entries_of.get(k) or [(k, "")])]
        if ref.is_source:
            named = list(dict.fromkeys(named))
        names = tuple(dict.fromkeys(f for _k, f, _s in named))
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
            # Only entries this file holds go to the writer: C6 removes one entry at a time.
            present = [(k, f, s) for k, f, s in named if adapter.render(before, {f: None}) != before]
            preview.changes.append(FileChange(ref, before, after, tuple(k for k, _f, _s in present),
                                              tuple(f for _k, f, _s in present), (catalog.resource,) * len(present),
                                              tuple(s for _k, _f, s in present)))
    return preview


def file_selections(root: Path, cfgs: Iterable[Mapping], path: str,
                    keys: Iterable[str]) -> list[tuple[Mapping, tuple[str, ...]]]:
    """``(resource config, keys)`` for the texts *keys* the English file *path* defines, for :func:`plan_removal`.

    *cfgs* are the resources that list *path*. Every scanned one that defines
    a key there takes part; the shared-file rule (``scan.apply_shared_rule``)
    has left a key on their unused lists only when none of them holds it. A
    resource that is not scanned is left alone (the plan names it in
    ``unchecked``). A key only unscanned resources define is refused with
    :data:`REASON_NOT_SCANNED`: no new check can ever call it unused, so the
    screen must say what to change instead of offering Check Again. Reads files only.
    """
    root = Path(root)
    keys = tuple(dict.fromkeys(keys))
    # An empty selection is a caller mistake, as for a single resource.
    if not keys:
        raise RemovalRefused(REASON_NO_KEYS, "no keys selected")
    wanted = path.replace("\\", "/")
    cfgs = list(cfgs)
    selections: list[tuple[Mapping, tuple[str, ...]]] = []
    for cfg in [c for c in cfgs if is_scanned(c)]:
        defined = defining_files(root, cfg)
        mine = tuple(k for k in keys if wanted in defined.get(k, ()))
        # A resource with none of the keys has nothing to remove.
        if mine:
            selections.append((cfg, mine))
    known = {k for _cfg, mine in selections for k in mine}
    absent = [k for k in keys if k not in known]
    # Every key has a scanned owner: the plan checks each against the scan.
    if not absent:
        return selections
    # Fix (review): a file only unscanned resources list was refused as "not unused", whose fix (check again)
    # can never clear it. A key an unscanned resource defines there gets its own reason naming that resource.
    unscanned = [(str(c.get("name")), defining_files(root, c)) for c in cfgs if not is_scanned(c)]
    owners = [name for name, defined in unscanned if any(wanted in defined.get(k, ()) for k in absent)]
    if owners:
        raise RemovalRefused(REASON_NOT_SCANNED, ", ".join(owners), absent, owners)
    raise RemovalRefused(REASON_NOT_IN_CATALOG, ", ".join(absent), absent)


def plan_removal(root: Path, all_cfgs: Iterable[Mapping], selections: Iterable[tuple[Mapping, Iterable[str]]],
                 scan: KeyScanResult) -> RemovalPreview:
    """The preview every removal path acts on: ``(resource config, keys)`` selections as one change.

    By resource name, by English file and from the dashboard helper alike:
    each selection is checked against *scan* (which carries the shared-file
    rule), the files are merged so each is written once, a language file that
    resources read in different formats stops it, and resources that list the
    texts without being scanned are named. *all_cfgs* is every resource of
    the project. Reads files only.
    """
    root = Path(root)
    all_cfgs = list(all_cfgs)
    # One selection per resource: texts of one resource picked from two English files are one removal, so an
    # entry both read (ts_registry: same English) is not kept for the other (review finding 2).
    merged: dict[str, tuple[Mapping, list[str]]] = {}
    for cfg, keys in selections:
        _cfg, picked = merged.setdefault(str(cfg.get("name")), (cfg, []))
        picked.extend(k for k in keys if k not in picked)
    if not merged:
        raise RemovalRefused(REASON_NO_KEYS, "no keys selected")
    selections = _with_sharers(root, all_cfgs, [(cfg, tuple(keys)) for cfg, keys in merged.values()], scan)
    previews = [_preview(root, cfg, keys, scan) for cfg, keys in selections]
    # Before merging: two formats of one file could not even be merged.
    _guard_formats(root, all_cfgs, previews)
    preview = _merged(root, previews)
    # Every resource of the project reads its language files, the selected ones included even when a caller's
    # list lacks them: a text any of them keeps holds its language entry.
    names = {cfg.get("name") for cfg in all_cfgs}
    readers = all_cfgs + [cfg for cfg, _keys in selections if cfg.get("name") not in names]
    removing: dict[str, set[str]] = {}
    for part in previews:
        removing.setdefault(part.resource, set()).update(part.keys)
    preview = _keep_needed(root, readers, preview, removing)
    preview.unchecked = _unchecked(root, all_cfgs, [cfg for cfg, _keys in selections], preview)
    return preview


def _with_sharers(root: Path, all_cfgs: list[Mapping], selections: list[tuple[Mapping, tuple[str, ...]]],
                  scan: KeyScanResult) -> list[tuple[Mapping, tuple[str, ...]]]:
    """*selections* plus the same IDs of every scanned resource that shares them and reports them unused too.

    Two resources share an ID as the scan's shared-file rule says: both define
    it and either one English file defines it for both or they list a common
    file. Fix (review finding 6): when the sharer had its own English file, or
    a removal named only one resource, the sharer's copy of the ID (unused as
    well) kept the language entry from every side, so the text could never be
    removed. An ID a sharer reads is not on anyone's unused list (the rule),
    so it is never added here; an unscanned sharer is never added either and
    keeps the entry through :func:`_keep_needed`. Repeats until nothing is
    added, as the rule does, so a chain of sharers is followed.
    """
    chosen: dict[str, tuple[Mapping, list[str]]] = {str(cfg.get("name")): (cfg, list(keys)) for cfg, keys in selections}
    scanned = [cfg for cfg in all_cfgs if is_scanned(cfg)]
    # Nothing else is scanned: no sharer can be added, and the ordinary project reads nothing more.
    if not [cfg for cfg in scanned if str(cfg.get("name")) not in chosen]:
        return selections
    files: dict[str, tuple[set[str], set[str]]] = {}
    english: dict[str, dict[str, tuple[str, ...]]] = {}

    def listing(cfg: Mapping) -> tuple[set[str], set[str]]:
        """(every file, language files) of *cfg*, read once."""
        name = str(cfg.get("name"))
        if name not in files:
            refs = listed_refs(root, cfg)
            files[name] = ({r.path for r in refs}, {r.path for r in refs if not r.is_source})
        return files[name]

    def defined(cfg: Mapping) -> dict[str, tuple[str, ...]]:
        """key -> English files of *cfg*, read once."""
        name = str(cfg.get("name"))
        if name not in english:
            english[name] = defining_files(root, cfg)
        return english[name]

    changed = True
    while changed:
        changed = False
        for name, (cfg, keys) in list(chosen.items()):
            for other in scanned:
                other_name = str(other.get("name"))
                # Itself, or a resource with no file in common: nothing is shared.
                if other_name == name or not listing(cfg)[0] & listing(other)[0]:
                    continue
                taken = chosen.get(other_name, (other, []))[1]
                unused = scan.unused_keys(other_name)
                for key in keys:
                    if key in taken or key not in unused:
                        continue
                    same_english = set(defined(cfg).get(key, ())) & set(defined(other).get(key, ()))
                    # The scan rule's "sharing": one English file defines it for both, or one language file.
                    if same_english or listing(cfg)[1] & listing(other)[1]:
                        chosen.setdefault(other_name, (other, taken))
                        taken.append(key)
                        changed = True
    return [(cfg, tuple(keys)) for cfg, keys in chosen.values()]


def _file_readers(root: Path, cfg: Mapping) -> tuple[str, set[str], dict[str, list[str]]]:
    """``(resource name, its language files, file key -> its text IDs)`` of *cfg*.

    The file key is what a language file writes for a text (``base.file_key``):
    the ID itself in every format but ts_registry, where it is the English.
    An unreadable resource stops the removal: its texts could be the ones a
    deleted entry serves, so "reads nothing" would be a guess.
    """
    refs = listed_refs(root, cfg)
    try:
        adapter = adapters.get(cfg.get("adapter"))
        by_entry: dict[str, list[str]] = {}
        for source in [r for r in refs if r.is_source]:
            for entry in adapter.read(root, source, source):
                ids = by_entry.setdefault(base.file_key(entry), [])
                # One ID written in two English files reads the entry once.
                if entry.key not in ids:
                    ids.append(entry.key)
    except (KeyError, base.AdapterError) as exc:
        raise KeyScanError(f"cannot read catalog of {cfg.get('adapter')!r}: {exc}") from exc
    return resource_name(cfg, refs), {r.path for r in refs if not r.is_source}, by_entry


def _keep_needed(root: Path, readers: list[Mapping], preview: RemovalPreview,
                 removing: Mapping[str, set[str]]) -> RemovalPreview:
    """*preview* without the language entries a remaining text still reads; those go to ``kept``.

    *removing*: resource name -> the text IDs this removal takes from it. An
    entry of a language file is deleted only when every text that reads it,
    in every resource of *readers* listing that file, is being removed: used,
    possibly used, unscanned and unused-but-not-picked texts all keep it.
    Fix (data loss): the preview removed a ts_registry bundle entry by its
    English text although another text ID with the same English, in this
    resource or one sharing the bundle, still read it.
    """
    targets = {c.ref.path for c in preview.changes if not c.ref.is_source}
    # Nothing is removed from a language file (English sources only): nothing to guard, nothing read.
    if not targets:
        return preview
    # Read each reader once, and only those that list a language file of this removal.
    listing: list[tuple[str, set[str], dict[str, list[str]]]] = []
    for cfg in readers:
        # Fix (review finding 7): a resource whose files cannot be listed was skipped, so an entry its texts
        # may read was deleted. Nothing shows it does not read one of these files, so its fault stops the removal
        # (listed_refs raises with the adapter error chained, which picks the screen's cause).
        refs = listed_refs(root, cfg)
        if targets & {r.path for r in refs if not r.is_source}:
            listing.append(_file_readers(root, cfg))
    changes: list[FileChange] = []
    for change in preview.changes:
        # The English file is never written by the removal: the person edits it, so it is listed as before.
        if change.ref.is_source:
            changes.append(change)
            continue
        needed: dict[str, list[tuple[str, str]]] = {}
        for name, paths, by_entry in listing:
            if change.ref.path not in paths:
                continue
            for entry, ids in by_entry.items():
                for key in ids:
                    # A text this removal does not take keeps the entry it reads.
                    if key not in removing.get(name, ()):
                        needed.setdefault(entry, []).append((name, key))
        pairs = change.pairs()
        gone = [p for p in pairs if p[1] not in needed]
        held: dict[str, list[tuple[str, str]]] = {}
        for k, f, o, _s in pairs:
            # One (resource, ID) per kept entry: the same text may reach it from two resources or files.
            if f in needed and (k, o) not in held.get(f, []):
                held.setdefault(f, []).append((k, o))
        for entry, readers_of in held.items():
            preview.kept.append(KeptEntry(change.ref.path, change.ref.locale, entry,
                                          tuple(k for k, _o in readers_of), tuple(dict.fromkeys(needed[entry])),
                                          tuple(o for _k, o in readers_of)))
        # Nothing held: the change stands as previewed.
        if not held:
            changes.append(change)
            continue
        # Every entry held: the file does not change, so it is not listed and nothing is written to it.
        if not gone:
            continue
        adapter = adapters.get(change.ref.adapter)
        after = adapter.render(change.before, {f: None for _k, f, _o, _s in gone})
        # The owners and English files go along with their keys, so the write path still finds each entry.
        changes.append(FileChange(change.ref, change.before, after, tuple(p[0] for p in gone),
                                  tuple(p[1] for p in gone), tuple(p[2] for p in gone), tuple(p[3] for p in gone)))
    preview.changes = changes
    return preview


def _guard_formats(root: Path, all_cfgs: list[Mapping], previews: list[RemovalPreview]) -> None:
    """Refuse to rewrite a language file that another resource of the settings reads in a different format."""
    # Language file -> the formats that are about to rewrite it.
    writing: dict[str, set[str]] = {}
    for preview in previews:
        for change in preview.changes:
            # The English file is never written, so how others read it does not matter here.
            if not change.ref.is_source:
                writing.setdefault(change.ref.path, set()).add(change.ref.adapter)
    if not writing:
        return
    for cfg in all_cfgs:
        try:
            refs = listed_refs(root, cfg)
        except KeyScanError:
            # A resource that cannot list its files cannot be shown to share one.
            continue
        for ref in refs:
            formats = writing.get(ref.path)
            if formats is not None and not ref.is_source and formats != {ref.adapter}:
                readers = sorted(formats | {ref.adapter})
                raise ResourceClash(t("keyscan.clash.formats", path=ref.path, formats=", ".join(readers)))


def _unchecked(root: Path, all_cfgs: list[Mapping], taken: list[Mapping], preview: RemovalPreview) -> tuple[str, ...]:
    """Names of resources not scanned that list a file of this removal and define one of its keys."""
    touched = {c.ref.path for c in preview.changes} | set(preview.manual_edits)
    names: list[str] = []
    for cfg in all_cfgs:
        # A scanned resource took its part through the rule; a selected one is the removal itself.
        if is_scanned(cfg) or any(cfg.get("name") == other.get("name") for other in taken):
            continue
        try:
            refs = listed_refs(root, cfg)
        except KeyScanError:
            # Its files cannot be listed, so nothing shows it shares one.
            continue
        if not touched & {r.path for r in refs}:
            continue
        try:
            shares = bool(set(preview.keys) & set(defining_files(root, cfg)))
        except KeyScanError:
            # It shares a file and cannot be read: say it was not checked rather than assume it is clear.
            shares = True
        if shares:
            names.append(str(cfg.get("name")))
    return tuple(names)


def _merged(root: Path, previews: list[RemovalPreview]) -> RemovalPreview:
    """*previews* as one: each file once, so the shared English file (or a shared language file) is not repeated."""
    changes: dict[str, FileChange] = {}
    for preview in previews:
        for change in preview.changes:
            first = changes.get(change.ref.path)
            if first is None:
                changes[change.ref.path] = change
                continue
            # Two resources list this file: only the entries the first did not already take are added. Fix
            # (review finding 4): this compared IDs only, so a second resource's entry with the same ID but its
            # own English (ts_registry) was dropped: left in the file and listed nowhere. Review item 2: the owner
            # is part of what is "the same" too, so a second resource's text on a shared entry is still listed
            # under its own resource (its row is matched by it); the entry itself is written once (apply_removal).
            seen = {(k, f, o) for k, f, o, _s in first.pairs()}
            extra = [p for p in change.pairs() if p[:3] not in seen]
            if not extra:
                continue
            after = adapters.get(first.ref.adapter).render(first.after, {p[1]: None for p in extra})
            # Each key keeps its own resource (review finding 3) and English file, not the first resource's.
            whole = first.pairs() + extra
            changes[change.ref.path] = FileChange(first.ref, first.before, after, tuple(p[0] for p in whole),
                                                  tuple(p[1] for p in whole), tuple(p[2] for p in whole),
                                                  tuple(p[3] for p in whole))
    names = tuple(dict.fromkeys(p.resource for p in previews))
    return RemovalPreview(
        root, ", ".join(names), tuple(dict.fromkeys(k for p in previews for k in p.keys)), list(changes.values()),
        list(dict.fromkeys(path for p in previews for path in p.missing_files)),
        list(dict.fromkeys(path for p in previews for path in p.manual_edits)), names)


def apply_removal(preview: RemovalPreview, *, project: str, target: str, confirmed_by: str | None,
                  writer: Writer | None = None) -> AppliedRemoval | ChangeSet:
    """Carry out a confirmed *preview*: through C6 where allowed, else as a change set.

    Refuses without a ``click``, ``cli`` or ``agent`` confirmation, and refuses a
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
    refused: list[RefusedValue] = []
    # Texts whose value left a language file (written, or gone with the entry another picked ID removed), as
    # (owning resource, ID): review item 2, the same ID in two resources is two texts.
    gone: list[tuple[str, str]] = []
    # English sources are never written by C6; they are left for a manual edit.
    sources = [c.ref.path for c in preview.changes if c.ref.is_source] + list(preview.manual_edits)
    check = getattr(writer, "check", None)
    # Fix (review, keyscan_undo): an error or a stop after some values were written lost what was already removed,
    # so no screen could name it or offer Undo. The values written so far travel on the exception as
    # ``partial_removal`` (an AppliedRemoval of the same shape), and the caller records the run and says so.
    try:
        for change in preview.changes:
            if change.ref.is_source:
                continue
            # Entries of this file already settled: removed, or held by a refusal (its message and reason codes).
            removed: set[str] = set()
            held: dict[str, tuple[str, tuple[str, ...]]] = {}
            ids_of: dict[str, list[tuple[str, str, str]]] = {}
            for key, entry, owner, source in change.pairs():
                ids_of.setdefault(entry, []).append((key, owner, source))
            # Fix (review): an entry several picked IDs read was deleted through the first ID, and a later ID's
            # refusal (blocked, protected) came too late to keep it. Every ID of a shared entry is asked first; one
            # refusal keeps the entry for all of them (reported below through ``held``).
            if check is not None:
                for entry, ids in ids_of.items():
                    # One ID: its own write applies the same guards, so nothing is asked twice.
                    if len(ids) < 2:
                        continue
                    for key, owner, source in ids:
                        try:
                            check(change.ref, key, change.ref.locale, resource=owner, source=source)
                        except RefusedWrite as exc:
                            held[entry] = (str(exc), _codes(exc))
                            break
            for key, entry, owner, source in change.pairs():
                # Fix (counts): two picked IDs with one English share one ts_registry entry; the second call
                # changed nothing yet counted as a second removed value. One entry is one write.
                if entry in removed:
                    gone.append((owner, key))
                    continue
                # Another ID of this entry was refused (blocked, protected): removing it through this one would
                # delete the value the refusal protects, so this ID is refused with the same reason.
                if entry in held:
                    message, codes = held[entry]
                    refused.append(RefusedValue(change.ref.path, key, change.ref.locale, message, owner, entry, codes))
                    continue
                try:
                    # The owning resource goes along: the write path looks the key up in that resource's English, in
                    # the English file this entry came from (review item 5: one ID may have an entry per English file).
                    writer(change.ref, key, change.ref.locale, resource=owner, source=source)
                except RefusedWrite as exc:
                    # One refused value (blocked, protected) must not stop the others; it is reported.
                    refused.append(RefusedValue(change.ref.path, key, change.ref.locale, str(exc), owner, entry,
                                                _codes(exc)))
                    held[entry] = (str(exc), _codes(exc))
                    continue
                removed.add(entry)
                gone.append((owner, key))
                writes += 1
    except BaseException as exc:
        done = {key for _owner, key in gone}
        exc.partial_removal = AppliedRemoval(  # type: ignore[attr-defined]
            preview, writes, tuple(refused), tuple(dict.fromkeys(sources)),
            tuple(k for k in preview.keys if k in done), tuple(dict.fromkeys(gone)))
        raise
    gone_keys = {key for _owner, key in gone}
    return AppliedRemoval(preview, writes, tuple(refused), tuple(dict.fromkeys(sources)),
                          tuple(k for k in preview.keys if k in gone_keys), tuple(dict.fromkeys(gone)))


def _codes(exc: RefusedWrite) -> tuple[str, ...]:
    """The write path's reason codes of a refusal (``blocked``, ...), for a caller that words the fix by cause."""
    return tuple(str(code) for code in (getattr(exc, "reasons", None) or ()))
