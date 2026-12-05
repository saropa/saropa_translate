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
# so a stored scan can be told apart from a newer one. keyscan.2: Dart
# accessors derived from declarations, substitution bodies scanned, and the
# removal safety net (uncertain keys listed as possibly used with a reason).
SCANNER_VERSION = "keyscan.2"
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
# Why a key is possibly used (uncertain) instead of unused. Every one keeps
# the key out of removal; only a key no rule doubts is "unused".
REASON_DYNAMIC_PREFIX = "dynamic_prefix"    # a run-time key starts with the same literal text
REASON_DYNAMIC_UNKNOWN = "dynamic_unknown"  # a run-time key with no known start could be any key
REASON_NAME_IN_SOURCE = "name_in_source"    # the key's name still appears in the scanned code
REASON_SCAN_UNTRUSTED = "scan_untrusted"    # the scan found too little to be believed
UNCERTAIN_REASONS = (REASON_DYNAMIC_PREFIX, REASON_DYNAMIC_UNKNOWN, REASON_NAME_IN_SOURCE,
                     REASON_SCAN_UNTRUSTED)
# A resource whose keys are mostly not found is a scanner that missed the
# project's access pattern (jupiter-tablet: 1,378 of 1,380 "unused" while
# the code read every one), not a project that stopped using its texts.
# Above this share of keys without a literal use the scan is not trusted.
MAX_UNUSED_SHARE = 0.5
# Below this many keys a high share is ordinary (2 of 3 keys unused), so the
# share rule needs at least this many keys.
MIN_KEYS_FOR_SHARE = 20
# Distinct files remembered per name reference: enough to tell a use in code
# from the catalog's own source file (TS registries), small enough that a
# common identifier does not cost memory per file.
REFERENCE_FILES_CAP = 8


class KeyScanError(RuntimeError):
    """The scan cannot give a trustworthy answer (unreadable file, bad config).

    Never answered with an empty result: an empty "unused" list from a scan
    that could not read the catalog would look clean, and a full "unused"
    list from a scan that could not read the source would invite removing
    every key (the drift advisor orphan prune, config audit section 4,
    finding 10).
    """


class UnknownResource(KeyScanError):
    """The settings name no resource for what the caller passed.

    A class of its own so ``hub.causes`` can send a cause for it: pressing a
    button again never changes the settings, so the screens must not say so.
    *resource* is what was asked for; *settings_file* is the file that lists
    the resources (empty when unknown), so a screen can offer to open it.
    """

    def __init__(self, message: str, resource: str, settings_file: str = ""):
        """The console sentence plus the two facts a screen words the cause with."""
        super().__init__(message)
        self.resource = resource
        self.settings_file = settings_file


class ResourceClash(KeyScanError):
    """The settings list resources a removal or a scan cannot tell apart safely.

    Two resources with one report name would mix their unused lists; one
    language file read as two formats cannot be rewritten without breaking one
    reader. Only an edit of the settings file clears either, so it has its own
    class and cause. *settings_file* is filled by the caller that knows it.
    """

    def __init__(self, message: str, settings_file: str = ""):
        """The console sentence plus, when known, the file a screen offers to open."""
        super().__init__(message)
        self.settings_file = settings_file


# State of a SharedText: not called unused because a sharing resource holds it.
SHARED_HELD = "held"
# State of a SharedText: unused in every sharing resource, so listed once per resource.
SHARED_PER_RESOURCE = "listed_per_resource"


@dataclass(frozen=True)
class SharedText:
    """Why the unused list of resources that share files differs from a plain per-resource or per-text reading.

    ``state`` :data:`SHARED_HELD`: *resources* do not use *key* themselves but
    it is left off their unused lists, because a resource sharing *files* reads
    or may read it. :data:`SHARED_PER_RESOURCE`: *key* is listed once for each
    of *resources*, while the project check lists the text once.
    """

    key: str
    files: tuple[str, ...]
    resources: tuple[str, ...]
    state: str


@dataclass(frozen=True)
class KeyUse:
    """One literal key found in a source file."""

    key: str
    file: str      # relative to the project root, forward slashes
    line: int      # 1-based
    english: bool = False  # True when the key is the English text (vscode.l10n.t), resolved by file key
    # True when the accessor was derived from the code (a variable typed as the
    # localizations class), not configured: such a read counts as a use of a
    # catalog key, but a member that is no catalog key is not reported missing
    # (another variable with the same name, "l.length", is not a typo).
    inferred: bool = False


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
    # Every identifier and string text in the scanned code (comments left
    # out) -> up to REFERENCE_FILES_CAP (file, line) places, first per file.
    # The removal safety net: a key whose name is still here is not unused.
    references: dict[str, list[tuple[str, int]]] = field(default_factory=dict)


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
    """A catalog key the scan cannot call unused; ``reason`` is one of :data:`UNCERTAIN_REASONS`.

    ``pattern``, ``file`` and ``line`` point at the evidence: the dynamic
    call's prefix, or the key's name and where it still appears. A key doubted
    because the whole scan is not trusted has an empty file and line 0.
    """

    key: str
    pattern: str
    file: str
    line: int
    resource: str
    # Defaulted so existing callers keep working; additive in C17.
    reason: str = REASON_DYNAMIC_PREFIX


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
    # Filled only where resources share files; written to C17 only when non-empty (additive).
    shared_texts: list[SharedText] = field(default_factory=list)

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
        out = {
            MISSING: [asdict(i) for i in self.missing_from_catalog],
            UNUSED: [asdict(i) for i in self.unused_in_source],
            POSSIBLY_USED: [asdict(i) for i in self.possibly_used],
            UNDETERMINED: [asdict(i) for i in self.undetermined_calls],
            "skipped_resources": [asdict(i) for i in self.skipped_resources],
            "scanned_files": self.scanned_files,
            "scanner_version": self.scanner_version,
        }
        # Absent for the ordinary project, so older readers see the same document.
        if self.shared_texts:
            out["shared_texts"] = [{"key": s.key, "files": list(s.files), "resources": list(s.resources),
                                    "state": s.state} for s in self.shared_texts]
        return out

    def as_c5_fragment(self) -> dict:
        """``{"key_scan": {...}}``, the form WS07 merges into a project of the audit JSON."""
        return {C17_KEY: self.as_dict()}
