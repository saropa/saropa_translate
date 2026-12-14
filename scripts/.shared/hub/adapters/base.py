"""Catalog format adapter contract (C4, workstream WS05, hub plan section 11).

One adapter per catalog format turns English and translated values into
uniform :class:`Entry` records and, for the write path, renders a changed
file as bytes. Adapters never write to disk; the write path (WS09) does.

Why the contract looks like this:

* ``discover`` works from the project's configuration, never from what
  happens to be on disk. The config audit found locale gates that list the
  locale folder and therefore pass when a locale file was deleted or never
  created; here every configured locale yields a :class:`ResourceRef` whether
  or not its file exists, and reading a missing file raises
  :class:`MissingResourceError`, so the gap is reported instead of skipped.
* ``read`` never returns an empty list for a file it could not read or
  parse: it raises :class:`AdapterReadError` (hub plan 11.1, invariant 3:
  unreadable state stops the run; starting empty and saving over it is how
  catalogs were lost).
* ``render`` returns the full new file bytes and leaves every key that is
  not in ``changes`` byte-identical (invariant 6). A ``None`` change removes
  the key, so the app shows English (ruling D14).

Config keys every adapter reads (one resource entry of
``.saropa/translate/config.yaml``; adapters add their own, listed in each
module):

``source``
    English file, relative to the project root (forward slashes or
    backslashes).
``pattern``
    Locale file path with a ``{file_tag}`` placeholder, for example
    ``l10n/bundle.l10n.{file_tag}.json``.
``locales``
    Hub locale tags (BCP 47 as the hub uses them: ``pt-BR``, ``zh-Hans``).
``file_tags``
    Optional map from hub tag to the tag as written in the file name
    (``{"pt-BR": "pt-br"}``); a tag not in the map is used as written.
``source_tag``
    Optional file tag of the English file (default ``en``).

Python note: written for 3.11 or newer (the owner runs 3.14); nothing here
needs a feature newer than 3.11.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Protocol, runtime_checkable

# WS02 span profile names (contract C1, ws02_spans.md "Profiles"). Kept here
# so an adapter that names a profile WS02 does not define fails the contract
# test before WS02 is merged; WS02's profiles.py is the source of truth.
PROFILES = ("generic", "arb", "vscode_l10n", "vscode_json", "nls", "web_json", "html_tm", "static_json")

# The placeholder a locale path pattern must contain, in one place.
FILE_TAG_FIELD = "{file_tag}"
# Default file tag of the English file when the config names none.
DEFAULT_SOURCE_TAG = "en"
# Meta key that names the key as written in the locale file when it differs
# from Entry.key (ts_registry: the symbolic key is Entry.key, the locale
# bundle is keyed by the English text). render() takes file keys.
FILE_KEY = "file_key"
# Meta key set (to "1") when the project's own records say this value is the
# English left in place because translating failed; the audit counts it apart.
ENGLISH_FALLBACK = "english_fallback"
# Meta key set (to "1") when a project's older made-by record marks the value as curated by a person or a
# dictionary (saropa.com labels manual, dictionary, cognate). The write path treats it like a protected value:
# the machine never overwrites, prunes or clears it.
LEGACY_PROTECTED = "legacy_protected"
# How a region variety's file is filled (WS27 Design 7): every text ("full") or only the texts that
# differ from the base language's file ("base": the app must fall back to the base file for a text
# the region file lacks). Each adapter module carries ``variety_fallback_default``; every format
# defaults to full because no adapter models its app's runtime lookup, and a full file is correct
# in every format. An adapter moves to "base" only with a recorded proof (docs/VARIETY_FALLBACK.md).
VARIETY_FALLBACK_FULL = "full"
VARIETY_FALLBACK_BASE = "base"
# A Windows drive prefix ("C:" or "C:\"); config paths must be relative.
_DRIVE = re.compile(r"^[A-Za-z]:")


class AdapterError(RuntimeError):
    """Base of every adapter failure, so callers can stop on any of them."""


class AdapterReadError(AdapterError):
    """A file could not be read or parsed. Never answered with an empty list."""


class DuplicateKeysError(AdapterReadError):
    """A JSON catalog lists one key twice in one object.

    Its own class (a subclass of :class:`AdapterReadError`, so every caller
    that stops on an unreadable file still stops) because this failure has a
    fix the tool can make: ``hub.write.duplicate_keys`` keeps one copy of a
    key whose values agree and removes a key whose values differ. The cause
    code (``hub.causes``: ``duplicate_keys``) lets a screen offer that fix
    instead of only "correct that file". *key* is the first duplicate found.
    """

    def __init__(self, message: str, key: str = ""):
        """Keep the message as every reader shows it, and the key for the fix."""
        super().__init__(message)
        self.key = key


class DuplicateKeysLockedError(DuplicateKeysError):
    """A file with a duplicate key that a run could not fix because the project's changes are not allowed.

    Owner decision: a run fixes a duplicate before translating
    (``hub.write.duplicate_keys.settle``), but only where it may write. In a
    project whose changes are not allowed the language is skipped instead, and
    this class gives it its own cause code (``duplicate_keys_not_allowed``), so
    the screen offers Allow Changes rather than a fix that would be refused.
    """


class ConflictMarkersError(AdapterReadError):
    """A JSON catalog still holds git merge-conflict markers (``<<<<<<<``, ``=======``, ``>>>>>>>``).

    Owner bug report (contacts, app_bn.arb after a ``git stash pop``): the file is not JSON, so every reader
    stopped with "invalid JSON" and no fix. Its own class (a subclass of :class:`AdapterReadError`, so every
    caller that stops on an unreadable file still stops) lets the screens offer Resolve Conflict
    (``hub.write.conflict_markers``). *line* is the 1-based line of the first marker, *blocks* the number of
    conflict blocks in the file.
    """

    def __init__(self, message: str, line: int = 0, blocks: int = 0):
        """Keep the message as every reader shows it, and the position for the fix."""
        super().__init__(message)
        self.line = line
        self.blocks = blocks


class InvalidJsonError(AdapterReadError):
    """A JSON catalog is not valid JSON for a reason the tool cannot repair (no automatic fix exists).

    *line* and *column* are 1-based and name where the reader gave up, so the screen says where to look.
    """

    def __init__(self, message: str, line: int = 0, column: int = 0):
        """Keep the message as every reader shows it, and the position for the card."""
        super().__init__(message)
        self.line = line
        self.column = column


class MissingResourceError(AdapterReadError):
    """A configured file does not exist.

    Subclass of :class:`AdapterReadError` so a caller that only stops on
    unreadable state still stops; the audit catches it separately to report
    "configured locale has no file" (config audit: locale gates that
    discover locales from disk pass when a locale file is missing).
    """


@dataclass(frozen=True)
class UnreadableFile:
    """One language file a reader skipped because it cannot be read (the run, its count, Repair).

    Fix (owner bug report, contacts): one damaged Arabic file stopped every language. A reader that may go on
    without a language keeps it here with the adapter's own *error*, so the caller reports it
    (``hub.causes.skipped_rows`` and ``report_skipped``) and the error is never hidden.
    """

    resource: str     # the resource's name in the project settings
    path: str         # the language file, relative to the project root
    locale: str
    error: AdapterError


class AdapterConfigError(AdapterError, ValueError):
    """The resource config is incomplete or contradictory."""


class AdapterRenderError(AdapterError):
    """``render`` was asked for a change the file's structure cannot hold."""


@dataclass(frozen=True)
class ResourceRef:
    """One catalog file of one locale, as the configuration names it."""

    adapter: str          # adapter name, e.g. "arb"
    path: str             # path relative to the project root, forward slashes
    locale: str           # BCP 47 tag as the hub uses it ("pt-BR", "zh-Hans")
    file_tag: str         # tag exactly as it appears in the file name
    is_source: bool       # True for the English file


@dataclass(frozen=True)
class Entry:
    """One string: its key, the English text and this locale's value."""

    key: str
    english: str
    value: str | None     # None when the locale file lacks the key
    profile: str          # WS02 profile name for this value
    meta: Mapping[str, str] = field(default_factory=dict)  # description, placeholders, comments


@runtime_checkable
class Adapter(Protocol):
    """What every adapter module provides (each module also exposes these at module level)."""

    name: str

    def discover(self, root: Path, cfg: Mapping) -> list[ResourceRef]:
        """Refs for the English file and every configured locale, from config only."""
        ...

    def read(self, root: Path, ref: ResourceRef, source: ResourceRef) -> list[Entry]:
        """Entries of *source*'s keys with *ref*'s values; raises AdapterReadError."""
        ...

    def render(self, original: bytes, changes: Mapping[str, str | None]) -> bytes:
        """Full new bytes of a locale file; keys not in *changes* stay byte-identical."""
        ...


def repeated_keys(defined: Mapping[tuple, Mapping[str, str]]) -> list[tuple[str, list[str], bool]]:
    """Symbolic keys that two or more source files of one bundle define.

    *defined* maps ``(bundle pattern, key)`` to ``{source path: English}``.
    Returns ``(key, sorted paths, same text)``. One file listed by two
    resources is one definition. Used by the audit and the catalog gate, so
    they cannot disagree.
    """
    ordered = sorted(defined.items(), key=lambda item: str(item[0]))
    return [(key, sorted(by_path), len(set(by_path.values())) == 1)
            for (_pattern, key), by_path in ordered if len(by_path) > 1]


def file_key(entry: Entry) -> str:
    """The key ``render`` expects for *entry*: the locale file's own key.

    Equal to ``entry.key`` for every format except where the locale file is
    keyed differently (ts_registry), which records it in ``meta``.
    """
    return entry.meta.get(FILE_KEY, entry.key)


def relative_path(value: object, what: str) -> str:
    """Normalize a config path to a root-relative POSIX path, or refuse it.

    Backslashes are accepted because the owner's configs are written on
    Windows. Absolute paths, drive letters and ``..`` are refused: a resource
    path must stay inside the project root, and an absolute path would tie
    a committed config to one machine.
    """
    # A missing or non-text value is a config mistake, not an empty path.
    if not isinstance(value, str) or not value.strip():
        raise AdapterConfigError(f"{what} must be a non-empty path")
    text = value.strip().replace("\\", "/")
    # Leading slash or drive letter: absolute on POSIX or Windows.
    if text.startswith("/") or _DRIVE.match(text):
        raise AdapterConfigError(f"{what} must be relative to the project root, got {value!r}")
    parts = PurePosixPath(text).parts
    # ".." would leave the project root.
    if ".." in parts:
        raise AdapterConfigError(f"{what} must not contain '..', got {value!r}")
    return PurePosixPath(*parts).as_posix()


def locale_list(cfg: Mapping) -> list[tuple[str, str]]:
    """``(hub tag, file tag)`` pairs from ``locales`` and ``file_tags``, in config order.

    Refuses duplicates and a locale equal to the English tag, both of which
    would make two refs point at one file.
    """
    raw = cfg.get("locales", [])
    # A bare string would iterate as characters and yield one ref per letter.
    if isinstance(raw, str) or not isinstance(raw, Iterable):
        raise AdapterConfigError("locales must be a list of locale tags")
    tags = cfg.get("file_tags") or {}
    # file_tags is optional; when present it must be a mapping.
    if not isinstance(tags, Mapping):
        raise AdapterConfigError("file_tags must map hub tags to file tags")
    source_tag = source_file_tag(cfg)
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for locale in raw:
        # Empty or non-text tags cannot name a file.
        if not isinstance(locale, str) or not locale.strip():
            raise AdapterConfigError(f"locale tags must be non-empty text, got {locale!r}")
        tag = tags.get(locale, locale)
        # Case-insensitive: Windows paths fold case, so "pt-br" and "pt-BR"
        # name one file there.
        folded = tag.lower()
        if folded in seen:
            raise AdapterConfigError(f"locale {locale!r} is listed twice (file tag {tag!r})")
        # The English file is the source ref; listing it as a target would
        # read English as its own translation.
        if folded == source_tag.lower():
            raise AdapterConfigError(f"locale {locale!r} has the English file tag {source_tag!r}")
        seen.add(folded)
        out.append((locale, tag))
    return out


def source_file_tag(cfg: Mapping) -> str:
    """File tag of the English file (``source_tag``, default ``en``)."""
    tag = cfg.get("source_tag", DEFAULT_SOURCE_TAG)
    # Same rule as locale tags: it is spliced into nothing but compared.
    if not isinstance(tag, str) or not tag:
        raise AdapterConfigError("source_tag must be non-empty text")
    return tag


def locale_path(cfg: Mapping, file_tag: str, key: str = "pattern") -> str:
    """Fill ``{file_tag}`` in the configured pattern (*key*) and normalize it."""
    pattern = cfg.get(key)
    # Without the placeholder every locale would map to the same file.
    if not isinstance(pattern, str) or FILE_TAG_FIELD not in pattern:
        raise AdapterConfigError(f"{key} must be a path containing {FILE_TAG_FIELD}")
    return relative_path(pattern.replace(FILE_TAG_FIELD, file_tag), key)


def standard_refs(name: str, cfg: Mapping, source_paths: Iterable[str]) -> list[ResourceRef]:
    """Source refs for *source_paths* plus one ref per configured locale.

    Shared by every adapter: the locale refs come from the config list, never
    from a folder listing, so a configured locale without a file still gets a
    ref and is reported when read.
    """
    source_tag = source_file_tag(cfg)
    refs = [ResourceRef(name, path, DEFAULT_SOURCE_TAG, source_tag, True) for path in source_paths]
    # Built before the loop so a config error surfaces before any ref is used.
    pairs = locale_list(cfg)
    for locale, tag in pairs:
        refs.append(ResourceRef(name, locale_path(cfg, tag), locale, tag, False))
    return refs


def read_bytes(root: Path, ref: ResourceRef) -> bytes:
    """Bytes of *ref*'s file; missing raises MissingResourceError, other I/O AdapterReadError."""
    path = Path(root) / ref.path
    # Checked first so a missing locale is reported as missing, not as an
    # opaque OS error.
    if not path.is_file():
        raise MissingResourceError(f"{ref.adapter}: {ref.locale} file not found: {ref.path}")
    try:
        return path.read_bytes()
    except OSError as exc:  # permissions, locks: unreadable, so stop
        raise AdapterReadError(f"{ref.adapter}: cannot read {ref.path}: {exc}") from exc


def check_pair(ref: ResourceRef, source: ResourceRef) -> None:
    """Refuse a read whose *source* is not an English ref of the same adapter."""
    # Mixing adapters would parse a file with the wrong grammar.
    if ref.adapter != source.adapter:
        raise AdapterReadError(f"ref adapter {ref.adapter!r} differs from source adapter {source.adapter!r}")
    # The English values must come from the source file.
    if not source.is_source:
        raise AdapterReadError(f"source ref {source.path} is not the English file")


def glob_sources(root: Path, cfg: Mapping, key: str) -> list[str]:
    """Root-relative files matching the configured glob(s) under *key*, sorted.

    For formats whose English is spread over several files (TS registries,
    saropa.com catalogs). The glob comes from config, so this is not disk
    guessing. No match raises MissingResourceError: in saropa_drift_advisor
    a missing registry folder or empty glob read as "no strings" and every
    translation was pruned as an orphan (config audit section 4, finding 10).
    """
    raw = cfg.get(key)
    patterns = [raw] if isinstance(raw, str) else raw
    # One pattern or a list of them; anything else is a config mistake.
    if not isinstance(patterns, Iterable) or isinstance(patterns, Mapping) or not patterns:
        raise AdapterConfigError(f"{key} must be a glob or a list of globs")
    found: set[str] = set()
    for pattern in patterns:
        rel = relative_path(pattern, key)
        for path in Path(root).glob(rel):
            # Folders can match a glob too; only files hold strings.
            if path.is_file():
                found.add(path.relative_to(root).as_posix())
    # Nothing matched: stop, never read as an empty source.
    if not found:
        raise MissingResourceError(f"{key}: no file matches {patterns!r} under the project root")
    return sorted(found)
