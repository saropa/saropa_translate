"""Key scan result types (contract C17, workstream WS23, owner ruling R31).

A key scan answers two questions per project: which keys the source code
uses that its catalogs lack (``missing_from_catalog``), and which catalog
keys the source never uses (``unused_in_source``). Keys the scanner cannot
decide are never called unused: a call whose argument is not a string
literal is listed in ``undetermined_calls``, and a catalog key that matches
the literal prefix of such a call is listed in ``possibly_used`` (R31:
dynamic keys are reported, never removed automatically).

C17 joins the audit JSON (C5, WS07) under ``key_scan``. Like C5 it holds no
absolute paths: files and resources are relative to the project root with
forward slashes, so a report can be shared.

C17 fields beyond the plan's sketch, all additive: every item names its
``resource`` (a project can have several catalogs), and
``skipped_resources`` lists catalogs that were not scanned with the reason
(for example a format without a scanner), so a skipped catalog is visible
instead of silently counted as clean.

Python note: written for 3.11 or newer; nothing here needs a newer feature.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

# Version of the scanner rules; bump when a pattern change can change results,
# so a stored scan can be told apart from a newer one.
SCANNER_VERSION = "keyscan.1"
# Top-level key under which C17 joins the C5 audit JSON.
C17_KEY = "key_scan"
# The four result kinds, in report order (also the CSV "kind" column values).
MISSING = "missing_from_catalog"
UNUSED = "unused_in_source"
POSSIBLY_USED = "possibly_used"
UNDETERMINED = "undetermined_calls"
KINDS = (MISSING, UNUSED, POSSIBLY_USED, UNDETERMINED)
# Longest expression text kept for an undetermined call; longer ones are cut
# so a minified line cannot fill a report.
MAX_EXPRESSION = 160
# Reasons a resource was not scanned.
SKIP_NO_SCANNER = "no_scanner"
SKIP_DISABLED = "disabled"


class KeyScanError(RuntimeError):
    """The scan cannot give a trustworthy answer (unreadable file, bad config).

    Never answered with an empty result: an empty "unused" list from a scan
    that could not read the catalog would look clean, and a full "unused"
    list from a scan that could not read the source would invite removing
    every key (the drift advisor orphan prune, config audit section 4,
    finding 10).
    """


@dataclass(frozen=True)
class KeyUse:
    """One literal key found in a source file."""

    key: str
    file: str      # relative to the project root, forward slashes
    line: int      # 1-based
    english: bool = False  # True when the key is the English text (vscode.l10n.t), resolved by file key


@dataclass(frozen=True)
class DynamicCall:
    """A lookup call whose key is not a single string literal.

    ``prefix`` is the literal text the key starts with when the argument
    begins with one (``'status.' + name`` gives ``status.``); empty when
    nothing is known.
    """

    file: str
    line: int
    expression: str
    prefix: str = ""


@dataclass
class SourceScan:
    """What one format scanner found in a resource's source files."""

    uses: list[KeyUse] = field(default_factory=list)
    dynamic: list[DynamicCall] = field(default_factory=list)
    files: int = 0


@dataclass(frozen=True)
class MissingKey:
    """A key used in source but absent from the resource's English catalog."""

    key: str
    file: str
    line: int
    resource: str


@dataclass(frozen=True)
class UnusedKey:
    """A catalog key that no scanned source file uses."""

    key: str
    resource: str


@dataclass(frozen=True)
class PossiblyUsed:
    """A catalog key matched only by a dynamic call's prefix or a configured family."""

    key: str
    pattern: str
    file: str
    line: int
    resource: str


@dataclass(frozen=True)
class UndeterminedCall:
    """A dynamic call no configured family explains."""

    file: str
    line: int
    expression: str
    resource: str


@dataclass(frozen=True)
class SkippedResource:
    """A catalog that was not scanned, and why."""

    resource: str
    adapter: str
    reason: str


@dataclass
class KeyScanResult:
    """The whole C17 result for one project."""

    missing_from_catalog: list[MissingKey] = field(default_factory=list)
    unused_in_source: list[UnusedKey] = field(default_factory=list)
    possibly_used: list[PossiblyUsed] = field(default_factory=list)
    undetermined_calls: list[UndeterminedCall] = field(default_factory=list)
    skipped_resources: list[SkippedResource] = field(default_factory=list)
    scanned_files: int = 0
    scanner_version: str = SCANNER_VERSION

    def items(self, kind: str) -> list:
        """The list for one of :data:`KINDS`."""
        # Unknown kinds are a caller bug; refuse rather than return nothing.
        if kind not in KINDS:
            raise KeyError(f"unknown key scan kind {kind!r}")
        return getattr(self, kind)

    def unused_keys(self, resource: str) -> set[str]:
        """Keys of *resource* reported unused (the only keys removal may touch)."""
        return {item.key for item in self.unused_in_source if item.resource == resource}

    def as_dict(self) -> dict:
        """The C17 object, ready to place under ``key_scan`` in C5."""
        return {
            MISSING: [asdict(i) for i in self.missing_from_catalog],
            UNUSED: [asdict(i) for i in self.unused_in_source],
            POSSIBLY_USED: [asdict(i) for i in self.possibly_used],
            UNDETERMINED: [asdict(i) for i in self.undetermined_calls],
            "skipped_resources": [asdict(i) for i in self.skipped_resources],
            "scanned_files": self.scanned_files,
            "scanner_version": self.scanner_version,
        }

    def as_c5_fragment(self) -> dict:
        """``{"key_scan": {...}}``, the form WS07 merges into a project of the audit JSON."""
        return {C17_KEY: self.as_dict()}
