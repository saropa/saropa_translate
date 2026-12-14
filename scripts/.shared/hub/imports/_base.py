"""Shared pieces of the legacy importers: the item model, the tally, the source readers and the context.

A legacy import reads the data files of an OLD project (read only, never written, never imported as code) and
brings them into the hub's own data: the hub settings copy of the project, the known-bad store, or a converted
file for the existing ``import`` command. Each source kind is one module of this package; this module holds what
they share so the rules (what counts as unreadable, how a skipped item is explained, how many items a preview
lists) exist once.

Every item that is not brought in carries what / why / what to do (``reason_texts``): no item is only counted.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from hub.l10n import t

# What happens to one source entry.
ADD = "add"
ALREADY = "already"
SKIPPED = "skipped"
UNREADABLE = "unreadable"
STATUSES = (ADD, ALREADY, SKIPPED, UNREADABLE)

# Where a kind writes (the UI says it next to the kind).
WRITES_SETTINGS = "settings"
WRITES_PROJECT = "project"
WRITES_HUB_FILE = "hub_file"

# State of one source file.
FILE_FOUND = "found"
FILE_MISSING = "missing"
FILE_UNREADABLE = "unreadable"

# State of one kind as a whole.
KIND_READY = "ready"
KIND_MISSING = "missing"
KIND_PARTIAL = "partial"
KIND_UNREADABLE = "unreadable"
KIND_EMPTY = "empty"

# Largest JSON source read whole. The files come from another project (possibly hand edited): one far larger than
# any real list is refused before it is loaded, so a wrong folder cannot exhaust memory. The ledger is streamed
# line by line and has no such limit.
MAX_JSON_BYTES = 64 * 1024 * 1024
# Longest ledger line read: a single line past this is damage, not a record.
MAX_LINE_BYTES = 4 * 1024 * 1024
# Items listed per status in a preview; the counts always cover every entry.
DEFAULT_MAX_ITEMS = 50
# Examples kept per reason group.
GROUP_EXAMPLES = 3
# Longest text of a value shown in an item's detail.
_SHOWN = 80


@dataclass(frozen=True)
class SourceSpec:
    """One file a kind reads: its path below the source folder (forward slashes), and whether the kind needs it."""

    rel: str
    required: bool = True


@dataclass(frozen=True)
class Kind:
    """One source kind: its stable id, plain-language texts (catalog keys), source files and writing module.

    *title_key* names it ("Known bad translations"), *brings_key* says what it brings in, *destination_key* says
    where it goes in the hub, *unit_key* names one source entry ("lines"). *module* is the importer (its
    ``inventory`` and ``plan`` functions).
    """

    id: str
    title_key: str
    brings_key: str
    destination_key: str
    unit_key: str
    writes: str
    files: tuple[SourceSpec, ...]
    module: object


@dataclass
class SourceFile:
    """What was found at one source path: ``state`` is found, missing or unreadable, with the cause when not found."""

    rel: str
    path: Path
    required: bool
    state: str = FILE_MISSING
    size: int = 0
    # Reason code (``legacy_import.reason.<code>``) when the file is missing or unreadable.
    code: str = ""
    detail: str = ""

    def as_dict(self) -> dict:
        """The file as a document row; a file that is not usable says what / why / what to do."""
        row = {"file": self.rel, "path": str(self.path), "required": self.required, "state": self.state,
               "bytes": self.size}
        if self.state != FILE_FOUND:
            row.update(reason_texts(self.code, label=self.rel, file=self.rel, detail=self.detail))
            row["reason"] = self.code
        return row


@dataclass
class Item:
    """One source entry and what becomes of it; a skipped or unreadable one carries its reason code."""

    status: str
    label: str
    detail: str = ""
    code: str = ""
    file: str = ""


class Tally:
    """Counts every entry by status and keeps only a bounded sample, so a 50,000-line ledger stays small.

    Reasons are grouped by (status, code): a group has its count and a few examples, and the texts that tell the
    person what happened, why and what to do (every skipped or unreadable entry belongs to one).
    """

    def __init__(self, max_items: int = DEFAULT_MAX_ITEMS) -> None:
        """Start empty; *max_items* is the number of items kept per status."""
        self.max_items = max_items
        self.counts: Counter[str] = Counter()
        self._kept: dict[str, list[Item]] = {s: [] for s in STATUSES}
        self._groups: dict[tuple[str, str], dict] = {}
        self.truncated = False

    def add(self, status: str, label: str, *, detail: str = "", code: str = "", file: str = "") -> None:
        """Count one entry and keep it when the sample for its status has room."""
        self.counts[status] += 1
        item = Item(status, label, detail, code, file)
        kept = self._kept[status]
        if len(kept) < self.max_items:
            kept.append(item)
        else:
            self.truncated = True
        # Only entries with a reason form groups (an add or an exact already has nothing to explain, except
        # an "already" with a code such as a duplicate in the source).
        if code:
            group = self._groups.setdefault((status, code), {"count": 0, "examples": [], "file": file})
            group["count"] += 1
            if len(group["examples"]) < GROUP_EXAMPLES:
                group["examples"].append(item)

    def counts_dict(self) -> dict[str, int]:
        """All four counts, zeros included, so a screen never has to guess a missing key."""
        return {s: self.counts.get(s, 0) for s in STATUSES}

    def items(self) -> list[dict]:
        """The kept items in status order, as document rows (a skipped one with its what / why / what to do)."""
        rows: list[dict] = []
        for status in STATUSES:
            for item in self._kept[status]:
                rows.append(item_dict(item))
        return rows

    def groups(self) -> list[dict]:
        """One row per reason: how many entries, the plain texts, and a few examples."""
        rows: list[dict] = []
        for (status, code), group in sorted(self._groups.items()):
            first = group["examples"][0]
            count = group["count"]
            # One text for the whole group: the first example's name, and how many more share the reason.
            label = first.label if count == 1 else t("legacy_import.group.label", first=first.label, more=count - 1)
            rows.append({"status": status, "reason": code, "count": count,
                         **reason_texts(code, label=label, file=group["file"], detail=first.detail),
                         "examples": [i.label for i in group["examples"]]})
        return rows


def item_dict(item: Item) -> dict:
    """One item as a document row."""
    row = {"status": item.status, "label": item.label, "detail": item.detail}
    # An entry with a reason explains itself in the same row.
    if item.code:
        row["reason"] = item.code
        row.update(reason_texts(item.code, label=item.label, file=item.file, detail=item.detail))
    return row


def reason_texts(code: str, **params: str) -> dict[str, str]:
    """``{what, why, do}`` for a reason code: what happened, why, and what the person can do about it."""
    # Dynamic keys: every ``legacy_import.reason.<code>.<part>`` is in the English catalog (a test lists them).
    return {part: t(f"legacy_import.reason.{code}.{part}", **params) for part in ("what", "why", "do")}


def shown(text: str) -> str:
    """A value shortened for an item's detail line."""
    one_line = " ".join(str(text).split())
    return one_line if len(one_line) <= _SHOWN else one_line[: _SHOWN - 1] + "…"


@dataclass
class Context:
    """Everything an importer may read: the source folder, the project, the hub and the working settings.

    *settings* is the project's settings as they are now (a deep copy the planning may read and the settings
    kinds change in turn, so two kinds never plan against stale data). It is None for a kind that does not touch
    settings, and ``settings_error`` is set instead when the settings cannot be read.
    """

    source: Path
    project: str
    root: Path
    hub: Path
    hub_config: Path | None
    max_items: int = DEFAULT_MAX_ITEMS
    settings: dict | None = None
    settings_error: str = ""
    # Filled by the service for kinds that write into the project or read its files.
    extras: dict = field(default_factory=dict)


@dataclass
class Plan:
    """What one kind would do (preview) and the means to do it (apply).

    *mutate* (settings kinds) changes the working settings in place; *write* (the other kinds) performs the
    write and returns extra document fields. *blocked* is set instead when the kind cannot run at all (the
    settings or project cannot be read): ``{code, detail}``. *apply_blocked* says why a real write would be
    refused even though the preview could be made (the project is not approved yet).
    """

    kind: str
    files: list[SourceFile]
    tally: Tally
    entries: int = 0
    mutate: Callable[[dict], None] | None = None
    write: Callable[[], dict] | None = None
    blocked: dict | None = None
    apply_blocked: dict | None = None
    extra: dict = field(default_factory=dict)

    def state(self) -> str:
        """The kind's state from its files and entries."""
        return kind_state(self.files, self.entries)


def kind_state(files: list[SourceFile], entries: int) -> str:
    """ready / partial / missing / unreadable / empty, from the source files and how many entries were found."""
    found = [f for f in files if f.state == FILE_FOUND]
    broken = [f for f in files if f.state == FILE_UNREADABLE]
    required_missing = [f for f in files if f.required and f.state != FILE_FOUND]
    if not found and broken:
        return KIND_UNREADABLE
    if not found:
        return KIND_MISSING
    if broken or required_missing:
        return KIND_PARTIAL
    return KIND_READY if entries else KIND_EMPTY


# ---- reading the source (read only) ----------------------------------------------------------------


def locate(source: Path, rel: str, required: bool = True) -> SourceFile:
    """The file at *rel* below *source*: found with its size, missing, or unreadable (not a regular file)."""
    # rel is a constant of the importer written with forward slashes; PurePosixPath keeps it from ever leaving the folder.
    path = Path(source).joinpath(*PurePosixPath(rel).parts)
    found = SourceFile(rel, path, required)
    try:
        if not path.exists():
            found.code = "file_missing"
            return found
        if not path.is_file():
            found.state, found.code = FILE_UNREADABLE, "file_not_a_file"
            return found
        found.size = path.stat().st_size
    except OSError as exc:
        found.state, found.code, found.detail = FILE_UNREADABLE, "file_unreadable", str(exc)
        return found
    found.state = FILE_FOUND
    return found


def read_text(found: SourceFile) -> str | None:
    """The text of a found file (UTF-8, a BOM allowed), or None after marking the file unreadable with the cause."""
    if found.state != FILE_FOUND:
        return None
    if found.size > MAX_JSON_BYTES:
        found.state, found.code, found.detail = FILE_UNREADABLE, "file_too_large", f"{found.size}"
        return None
    try:
        return found.path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        found.state, found.code, found.detail = FILE_UNREADABLE, "file_unreadable", str(exc)
        return None


def read_json(found: SourceFile) -> object | None:
    """The parsed JSON of a found file, or None after marking the file unreadable with the cause."""
    text = read_text(found)
    if text is None:
        return None
    try:
        return json.loads(text)
    except (ValueError, RecursionError) as exc:
        # Not JSON (or nested absurdly deep): the file is unusable as a whole.
        found.state, found.code, found.detail = FILE_UNREADABLE, "file_not_json", str(exc)
        return None


def read_object(found: SourceFile) -> dict | None:
    """The JSON object of a found file; a file holding another JSON type is unreadable, not empty."""
    data = read_json(found)
    if data is None:
        return None
    if not isinstance(data, dict):
        found.state, found.code, found.detail = FILE_UNREADABLE, "file_not_object", type(data).__name__
        return None
    return data


def blocked(code: str, detail: str = "") -> dict:
    """The ``blocked`` marker of a plan: the reason code and a plain what / why / what to do."""
    return {"reason": code, "detail": detail, **reason_texts(code, label="", file="", detail=detail)}
