"""Dismissing the "suspicious short label" warnings of the project check, and honoring every "It's fine".

The project check also drops a validator finding the owner accepted with
``set --accept-finding`` (:func:`drop_dismissed`), read from the same store.

The warning comes from the old ``verify_locales`` rule (``oldchecks``), not
from a validator, so ``set --accept-finding`` cannot record it. It is
dismissed here with the same records as any "It's fine": an
``accept_finding`` (and the protection that goes with it) in
``protected.jsonl``, tied to the exact translated text, so a changed text
warns again.

Where the records live:

* a normal project: ``<project>/.saropa/translate/protected.jsonl``, the
  same file every other "It's fine" is written to;
* a protected project (``target_paths.is_protected``, read only): the same
  file format in the tool's data folder, because nothing may be written
  into such a project.

The known-problems list (``baseline.json``) also covers these warnings:
:func:`baseline_items` hands them to ``catalog_check`` when it writes or
shrinks the list.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from hub.project_folder import project_folder
from hub.memory._common import StringId
from hub.memory.protected import FILE_NAME, ProtectedStore

from . import catalogs, store
from . import kinds as K


@dataclass(frozen=True)
class Label:
    """One translated text the short-label rule warns about."""

    resource: str  # the language file, project-relative
    key: str
    locale: str
    value: str

    @property
    def sid(self) -> StringId:
        """The string identity the stores use."""
        return StringId(self.resource, self.key, self.locale)


def is_protected_project(folder: Path) -> bool:
    """True when nothing may be written into *folder*."""
    from hub.engines.gate import _target_paths  # noqa: PLC0415 - the repo's gate module, imported flat

    return _target_paths().is_protected(Path(folder))


def dismissal_store(folder: Path, hub: Path) -> ProtectedStore:
    """The store that holds this project's dismissals (see the module docstring for which)."""
    if is_protected_project(folder):
        return ProtectedStore(store.project_folder(hub, folder) / FILE_NAME)
    return ProtectedStore(project_folder(folder) / FILE_NAME)


def of(judged: catalogs.Catalogs, kind: str = K.SHORT_LABEL) -> list[Label]:
    """Every warning of *kind* (short label by default, or outdated) of a judged project, once per string."""
    found: dict[StringId, Label] = {}
    for pair in judged.pairs:
        for item in pair.result["old_findings"]:
            if item["kind"] == kind:
                label = Label(pair.path, item["key"], pair.locale, item["value"])
                found.setdefault(label.sid, label)
    return list(found.values())


def is_dismissed(accepted: ProtectedStore, label: Label) -> bool:
    """True when the owner accepted this exact translated text."""
    return K.LABEL_CHECK in accepted.accepted_findings(label.sid, label.value)


def drop_dismissed(judged: catalogs.Catalogs, folder: Path, hub: Path) -> None:
    """Take the dismissed warnings and the accepted validator findings out of *judged* before anything is counted.

    Done on the judged files, not on the rows, so the language counts, the
    totals, the groups and the rows always agree. Each changed result is a
    copy: the per-file cache keeps the full verdicts, so undoing a dismissal
    needs no file to change.

    Fix: only short labels were dropped, so "It's fine" on any other row
    (``set --accept-finding``, stored in the same file) came back at the next
    check. A validator finding now leaves when its check id is accepted for
    that exact text, as the catalog gate (``baseline.scan``) already treats it.
    """
    accepted = dismissal_store(folder, hub)
    # No record at all is the common case; nothing to look up.
    if not accepted.path.exists():
        return
    for index, pair in enumerate(judged.pairs):
        # Old-check rows with a check id of their own (short labels, outdated texts) can be dismissed.
        kept_old = [item for item in pair.result["old_findings"]
                    if item["kind"] not in K.OWN_CHECKS
                    or K.OWN_CHECKS[item["kind"]] not in accepted.accepted_findings(
                        StringId(pair.path, item["key"], pair.locale), item["value"])]
        kept = [item for item in pair.result["findings"]
                if item["check_id"] not in accepted.accepted_findings(
                    StringId(pair.path, item["key"], pair.locale), item["value"])]
        # Only a result that lost something is copied; the rest stay shared with the cache.
        if len(kept_old) != len(pair.result["old_findings"]) or len(kept) != len(pair.result["findings"]):
            judged.pairs[index] = replace(pair, result={**pair.result, "old_findings": kept_old, "findings": kept})


@dataclass(frozen=True)
class _Finding:
    """The two fields of a validator finding a baseline entry and its report line use."""

    check_id: str = K.LABEL_CHECK
    detail: str = "suspicious short label"


def baseline_items(root: Path, config, hub: Path) -> list:
    """The warnings not dismissed, as ``baseline.Item`` entries for the known-problems list."""
    from hub.write.baseline import Item  # noqa: PLC0415 - the write path loads only for the list

    judged = catalogs.read(root, config, previous={}, incremental=False)
    drop_dismissed(judged, root, hub)
    return [Item(x.resource, x.key, x.locale, x.value, _Finding()) for x in of(judged)]


@dataclass(frozen=True)
class Kept:
    """One validator finding of a judged text, as the bulk "keep as is" records it: the text and the check."""

    label: Label
    check: str


def findings_of(judged: catalogs.Catalogs, *, kind: str | None = None, check: str | None = None,
                locales: frozenset[str] = frozenset()) -> list[Kept]:
    """Every validator finding of *kind* (or of the one *check*), once per (text, check), optionally for some languages.

    Why: the short-label and outdated warnings have a check id of their own (``OWN_CHECKS``), but the other
    kinds (english_left, garbage) are validator findings with many check ids. "Keep as is" for a whole rule code
    must accept each text's own check ids, because ``drop_dismissed`` removes a finding only when its own id is
    accepted for that exact text. *check* is the Undo's way in: it names the one id a record was made with.
    Findings with no value (a missing text has none) are skipped: there is no exact text to keep.
    """
    found: dict[tuple[StringId, str], Kept] = {}
    for pair in judged.pairs:
        # A language filter keeps the action inside the language whose card the person clicked.
        if locales and pair.locale not in locales:
            continue
        for item in pair.result["findings"]:
            if not item.get("value"):
                continue
            # The kind is worked out from the check and its span, exactly as the project check groups its rows.
            if check is not None and item["check_id"] != check:
                continue
            if kind is not None and K.kind_of(item["check_id"], item.get("span_kind")) != kind:
                continue
            label = Label(pair.path, item["key"], pair.locale, item["value"])
            found.setdefault((label.sid, item["check_id"]), Kept(label, item["check_id"]))
    return list(found.values())
