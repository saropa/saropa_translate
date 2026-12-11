"""Read-only access to the old generators' translation caches.

The generators the hub took over (``i18n/generate_locales.py`` and its
copies in the projects) keep two JSON files in an ``i18n/.cache`` folder:

* ``mt_strings.json``: cache key -> translated value;
* ``mt_provenance.json``: cache key -> the engine that produced it
  (``qwen``, ``nllb``, ``google``, ``english``, ``manual``, ``legacy``).

The key is a hash of the locale and the English text (``mt_fallback._cache_key``):
``<locale>:<sha256>`` for Google and legacy entries, ``<engine>:<locale>:<sha256>``
for the Qwen and NLLB keyspaces. ``cache_key`` below repeats that rule; a
test checks it against ``mt_fallback`` so the two cannot drift apart.

The old provenance stores only the word ``qwen``: it cannot tell a value
from qwen2.5 from one from qwen3. Every report that shows such a value says
so (``QWEN_VERSION_UNKNOWN``).

These files belong to other projects: this module opens them for reading
only and never writes, moves or deletes them.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from hub.project_folder import OLD_PROJECT_FOLDER, SHARED_FOLDER

STRINGS_FILE = "mt_strings.json"
PROVENANCE_FILE = "mt_provenance.json"
# Keyspaces in the order mt_fallback.cache_lookup_any probes them.
KEYSPACES: tuple[str, ...] = ("qwen", "nllb", "google")
# Engine words of the old provenance file, mapped to the engine families the
# reports show. "legacy" and "" are values whose engine was never recorded.
_ENGINE_OF_PROVENANCE = {"qwen": "qwen", "nllb": "nllb", "google": "google", "english": "english",
                         "manual": "manual", "legacy": "unknown", "": "unknown"}
# The note every old Qwen match carries (owner request: say it plainly).
QWEN_VERSION_UNKNOWN = "qwen_version_unknown"
# Folders never searched for caches: build output, dependencies, version control.
_SKIP_DIRS = frozenset({".git", "node_modules", ".dart_tool", "build", "dist", "out", ".venv", "venv",
                        "__pycache__", "worktrees", SHARED_FOLDER, OLD_PROJECT_FOLDER})
# How deep below the project root a cache folder may sit (i18n/.cache under
# extension/scripts/ is four levels down in saropa_lints).
MAX_DEPTH = 6


class OldCacheError(ValueError):
    """An old cache file exists but cannot be read as a JSON object of strings."""


def cache_key(locale: str, text: str, keyspace: str = "google") -> str:
    """The old generators' cache key of (*locale*, *text*) in *keyspace* (``mt_fallback._cache_key``)."""
    digest = hashlib.sha256(f"v2|{locale}\n{text}".encode()).hexdigest()
    # Google and legacy entries use the bare form; other engines are namespaced.
    return f"{locale}:{digest}" if keyspace == "google" else f"{keyspace}:{locale}:{digest}"


def locale_variants(locale: str) -> tuple[str, ...]:
    """Spellings of *locale* an old generator may have used (``zh-CN`` and ``zh_CN``), the given one first."""
    out = [locale]
    # Old generators wrote either separator; both are tried, never guessed further.
    for other in (locale.replace("-", "_"), locale.replace("_", "-")):
        if other not in out:
            out.append(other)
    return tuple(out)


def engine_of(provenance: str | None, keyspace: str) -> str:
    """The engine family of an old entry: its recorded provenance, else what its keyspace proves.

    Only the NLLB keyspace proves its engine (only NLLB wrote there). A Qwen or
    bare entry with no provenance record is ``unknown``: the bare keyspace held
    Google and legacy values alike, and promoted values were copied into the
    Qwen keyspace from other engines.
    """
    if provenance is not None:
        # qwen2.5 and qwen3 both wrote plain "qwen"; any qwen* word is the qwen family.
        if provenance.startswith("qwen"):
            return "qwen"
        return _ENGINE_OF_PROVENANCE.get(provenance, "unknown")
    return "nllb" if keyspace == "nllb" else "unknown"


@dataclass(frozen=True)
class CacheHit:
    """One old cache entry for a (locale, English) pair."""

    folder: Path
    keyspace: str
    value: str
    provenance: str | None

    @property
    def engine(self) -> str:
        """The engine family (``engine_of``)."""
        return engine_of(self.provenance, self.keyspace)


@dataclass
class OldCache:
    """One cache folder's two files, loaded once, read only."""

    folder: Path
    strings: dict[str, str] = field(default_factory=dict)
    provenance: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, folder: Path) -> OldCache:
        """Read both files of *folder*; a missing file is empty, a damaged one raises OldCacheError."""
        folder = Path(folder)
        return cls(folder, _read(folder / STRINGS_FILE), _read(folder / PROVENANCE_FILE))

    def hits(self, locale: str, english: str) -> list[CacheHit]:
        """Every entry of this cache for (*locale*, *english*), keyspaces in lookup order."""
        out = []
        for tag in locale_variants(locale):
            for keyspace in KEYSPACES:
                key = cache_key(tag, english, keyspace)
                value = self.strings.get(key)
                # Only real string values count; a damaged entry is not a translation.
                if isinstance(value, str):
                    out.append(CacheHit(self.folder, keyspace, value, self.provenance.get(key)))
        return out


def _read(path: Path) -> dict[str, str]:
    """A cache file as a dict; {} when absent. Raises OldCacheError when unreadable."""
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OldCacheError(f"{path}: {exc}") from exc
    # A list or a number is damage, never "no entries" (same rule as mt_fallback's loader).
    if not isinstance(data, dict):
        raise OldCacheError(f"{path}: not a JSON object")
    return {str(k): v for k, v in data.items() if isinstance(v, str)}


def discover(project_root: Path, max_depth: int = MAX_DEPTH) -> list[Path]:
    """Cache folders under *project_root*: folders holding ``mt_strings.json`` or ``mt_provenance.json``.

    Walks at most *max_depth* levels and skips build, dependency and
    version-control folders. Read only; the order is sorted for stable output.
    """
    root = Path(project_root)
    found: list[Path] = []
    for folder, dirs, files in _walk(root, max_depth):
        # Either file marks a cache folder; a lone provenance file still names engines.
        if STRINGS_FILE in files or PROVENANCE_FILE in files:
            found.append(folder)
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
    return sorted(found)


def _walk(root: Path, max_depth: int) -> Iterator[tuple[Path, list[str], list[str]]]:
    """``os.walk`` limited to *max_depth* levels below *root* (callers may prune *dirs*)."""
    base_depth = len(root.parts)
    for current, dirs, files in os.walk(root):
        here = Path(current)
        yield here, dirs, files
        # Stop descending once the depth limit is reached.
        if len(here.parts) - base_depth >= max_depth:
            dirs[:] = []


def load_all(folders: Iterable[Path]) -> list[OldCache]:
    """Every cache folder loaded, in the given order (OldCacheError on a damaged file)."""
    return [OldCache.load(Path(f)) for f in folders]


def matching_hit(caches: Iterable[OldCache], locale: str, english: str, value: str | None) -> CacheHit | None:
    """The first cache entry whose value equals the shipped *value* exactly, or None.

    Owner rule: a cache match is reported only when the shipped value is the
    cached value; a cache entry with a different value says nothing about
    where the shipped value came from.
    """
    if value is None:
        return None
    for cache in caches:
        for hit in cache.hits(locale, english):
            if hit.value == value:
                return hit
    return None


def any_hit(caches: Iterable[OldCache], locale: str, english: str) -> CacheHit | None:
    """The first entry an old generator would serve for (*locale*, *english*), whatever its value."""
    for cache in caches:
        hits = cache.hits(locale, english)
        # The first hit is the one cache_lookup_any would return.
        if hits:
            return hits[0]
    return None
