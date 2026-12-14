"""The project's translation files in memory, reread when they change on disk.

Why a cache: a hover asks for one text, and parsing a large catalog for
every hover would take seconds. Each file is parsed once and kept with its
size and modification time; both are compared before every answer.

Which files: the project's own config, else the tool's copy for a registered
project, else what detection finds. Nothing is ever written, so a project
that was never checked is still not registered by a hover.

The per-value rules (identical allowed, English fallback, English only,
which findings apply) mirror ``hub.audit.run._count_entries``, so a hover
never calls a text broken that the project check calls clean.
"""
from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from hub.project_folder import project_folder
from hub import adapters, project_config
from hub.adapters import base
from hub.project_config import detect
from hub.prompts import languages
from hub.settings import paths, registry
from hub.validate import ValidateContext, validate

from . import kinds

# After a state that cannot be watched file by file (nothing found, a resource that failed), look again
# at most this often, so repeated hovers do not walk the project tree each time.
RETRY_SECONDS = 5.0
# What a catalog read can raise; any of them means "this file cannot be read", never "it is empty".
_READ_ERRORS = (base.AdapterError, OSError, ValueError, RecursionError)
# Name given to a detected config; it is never stored or shown.
_DETECTED_NAME = "project"


class NoFiles(LookupError):
    """No English translation file can be read for the project."""


class UnknownKey(LookupError):
    """No English file has the key."""


@dataclass
class _Resource:
    """One config resource with the file refs the adapter named."""

    spec: project_config.Resource
    adapter: object
    sources: list
    targets: dict  # locale -> ResourceRef


@dataclass
class _State:
    """The loaded project: its config, its resources and what to watch for changes."""

    config: project_config.ProjectConfig | None
    resources: list = field(default_factory=list)
    watched: dict = field(default_factory=dict)  # path -> signature
    incomplete: bool = False  # something failed that no watched file would reveal
    loaded_at: float = 0.0


def _signature(path: Path) -> tuple[int, int] | None:
    """``(modification time, size)`` of *path*, or None when it does not exist."""
    try:
        info = os.stat(path)
    except OSError:
        return None
    # A folder's size is meaningless; its time changes when a file is added or removed.
    return info.st_mtime_ns, info.st_size


class ProjectIndex:
    """Look up one key in every language of the project at *folder*."""

    def __init__(self, folder: Path, hub_root: Path, *, clock: Callable[[], float] = time.monotonic,
                 warn: Callable[[str], None] = lambda message: None):
        """*warn* receives one line per file that cannot be read (stderr, for the log)."""
        self._folder = Path(folder)
        self._hub_root = Path(hub_root)
        self._clock = clock
        self._warn = warn
        self._state: _State | None = None
        # (resource, source path, target path) -> (signatures, {key: Entry} or None, readable)
        self._entries: dict = {}

    # ----- loading -----------------------------------------------------

    def _fresh(self) -> _State:
        """The loaded state, rebuilt when a config or an English file changed."""
        state = self._state
        if state is not None and not self._stale(state):
            return state
        self._state = self._load()
        return self._state

    def _stale(self, state: _State) -> bool:
        """True when a watched file changed, or an incomplete state is old enough to retry."""
        if state.incomplete and self._clock() - state.loaded_at >= RETRY_SECONDS:
            return True
        return any(_signature(path) != seen for path, seen in state.watched.items())

    def _hub_entry(self) -> tuple[str | None, Path | None]:
        """``(registered name, tool-side config file)`` of this folder, or ``(None, None)``."""
        try:
            entries = registry.load(self._hub_root)
        except registry.RegistryError as exc:
            # A damaged registry is reported elsewhere; the project's own files still answer.
            self._warn(str(exc))
            return None, None
        mine = os.path.normcase(str(self._folder.resolve()))
        for entry in entries:
            if os.path.normcase(str(entry.path.resolve())) == mine:
                return entry.name, paths.hub_config_file(self._hub_root, entry.name)
        return None, None

    def _config(self, state: _State) -> project_config.ProjectConfig | None:
        """The project's config, or the tool's copy, or a detected one; None when there is none."""
        # Watched even when absent, so a config saved later is picked up.
        own = project_folder(self._folder)
        candidates = [own / n for n in project_config.CONFIG_NAMES]
        candidates += [self._hub_root / n for n in paths.REGISTRY_FILES]
        name, copy = self._hub_entry()
        if copy is not None:
            candidates.append(copy)
        for path in candidates:
            state.watched[path] = _signature(path)
        try:
            if project_config.config_path(self._folder) is not None or (copy is not None and copy.is_file()):
                return project_config.load(self._folder, name, fallback=copy)
            data = detect.build_config(_DETECTED_NAME, detect.detect(self._folder))
            # No config and nothing detected: new files may appear anywhere, so look again later.
            if data is None:
                state.incomplete = True
                return None
            return project_config.parse(data, _DETECTED_NAME)
        except (project_config.ConfigError, OSError) as exc:
            # A broken config is not "no problems": answer "no files" and say why in the log.
            self._warn(str(exc))
            state.incomplete = True
            return None

    def _load(self) -> _State:
        """Read the config and ask each adapter which files it covers."""
        state = _State(None, loaded_at=self._clock())
        state.watched[self._folder] = _signature(self._folder)
        state.config = self._config(state)
        if state.config is None:
            return state
        for spec in state.config.resources:
            try:
                adapter = adapters.get(spec.adapter)
                refs = adapter.discover(self._folder, spec.cfg)
            except _READ_ERRORS as exc:
                self._warn(f"{spec.name}: {exc}")
                state.incomplete = True
                continue
            sources = [r for r in refs if r.is_source]
            for source in sources:
                path = self._folder / source.path
                # The folder too: a new file matching a glob changes the folder's time.
                for watched in (path, path.parent):
                    state.watched[watched] = _signature(watched)
            targets = {r.locale: r for r in refs if not r.is_source}
            state.resources.append(_Resource(spec, adapter, sources, targets))
        return state

    def _read(self, resource: _Resource, ref, source) -> tuple[dict | None, bool]:
        """``(key -> Entry, readable)`` of *ref* read against *source*, cached by file signature.

        A missing file is ``(None, True)``: every key is missing. A file that
        cannot be parsed is ``(None, False)``: nothing can be said about it.
        """
        cache_key = (resource.spec.name, source.path, ref.path, ref.locale)
        signatures = (_signature(self._folder / source.path), _signature(self._folder / ref.path))
        held = self._entries.get(cache_key)
        if held is not None and held[0] == signatures:
            return held[1], held[2]
        entries, readable = None, True
        try:
            entries = {e.key: e for e in resource.adapter.read(self._folder, ref, source)}
        except base.MissingResourceError as exc:
            # A missing English file is a fault; a missing language file is just untranslated.
            readable = not ref.is_source
            if not readable:
                self._warn(str(exc))
        except _READ_ERRORS as exc:
            self._warn(str(exc))
            readable = False
        self._entries[cache_key] = (signatures, entries, readable)
        return entries, readable

    # ----- the answer --------------------------------------------------

    def lookup(self, key: str) -> dict:
        """``{english, values, defined_in}`` for *key*; raises NoFiles or UnknownKey."""
        state = self._fresh()
        read_any = False
        # Config order: the first resource that has the key answers (contract).
        for resource in state.resources:
            for source in resource.sources:
                english, readable = self._read(resource, source, source)
                if not readable or english is None:
                    continue
                read_any = True
                entry = english.get(key)
                if entry is not None:
                    return {"english": entry.english,
                            "values": self._values(state.config, resource, source, key),
                            "defined_in": self._defined_in(resource, source, key)}
        # "No such text" is only true when something could be searched.
        if not read_any:
            raise NoFiles(key)
        raise UnknownKey(key)

    def _values(self, config: project_config.ProjectConfig, resource: _Resource, source, key: str) -> list[dict]:
        """One row per language the resource targets, in project order."""
        rows = []
        for locale in config.locales:
            ref = resource.targets.get(locale)
            if ref is not None:
                rows.append(self._value(config, resource, source, ref, key))
        return rows

    def _value(self, config: project_config.ProjectConfig, resource: _Resource, source, ref, key: str) -> dict:
        """``{locale, name, value, problems}`` of one language.

        ``note`` is added only when the value is null for another reason than
        a missing translation: ``unreadable`` or ``english_only``.
        """
        name = config.language_name(ref.locale)
        if name is None:
            try:
                name = languages.name(ref.locale)
            except languages.UnknownLanguage:
                # A language the tool has no name for is shown by its tag.
                name = ref.locale
        row = {"locale": ref.locale, "name": name, "value": None, "problems": []}
        entries, readable = self._read(resource, ref, source)
        # An unreadable file must not be reported as missing text.
        if not readable:
            row["note"] = "unreadable"
            return row
        entry = entries.get(key) if entries is not None else None
        spec = resource.spec
        if entry is None or entry.value is None:
            if config.english_only_ok(spec.name, key, ref.locale):
                row["note"] = "english_only"
            else:
                row["problems"] = [kinds.missing(ref.path, key, ref.locale)]
            return row
        row["value"] = entry.value
        same = entry.value == entry.english
        # Allowed to equal English, or recorded English left as it is: nothing to validate.
        if same and (config.identical_ok(spec.name, key, ref.locale, entry.english) or entry.meta.get(base.ENGLISH_FALLBACK)):
            return row
        context = ValidateContext(locale=ref.locale, profile=spec.profile or entry.profile,
                                  dnt_terms=config.dnt_terms,
                                  project=config.name,
                                  parity_exception=config.parity_exception(spec.name, key, ref.locale))
        row["problems"] = kinds.problems(validate(entry.english, entry.value, context), ref.path, key, ref.locale)
        return row

    def _defined_in(self, resource: _Resource, source, key: str) -> dict | None:
        """``{file, line}`` of the English entry, or None when the line cannot be told."""
        try:
            line = _line_of(resource.adapter, base.read_bytes(self._folder, source), source, key)
        except Exception as exc:  # noqa: BLE001 - the line is extra; it must never cost the answer
            self._warn(f"{source.path}: {exc}")
            return None
        return {"file": source.path, "line": line} if line else None


def _line_of(adapter, data: bytes, source, key: str) -> int | None:
    """1-based line of *key* in the English file *data*, or None."""
    if source.path.endswith((".ts", ".tsx")):
        return _ts_line(data.decode("utf-8-sig"), source.path, key)
    from hub.adapters._jsontext import JsonDoc  # noqa: PLC0415 - only needed once a key is found

    doc = JsonDoc.parse(data, source.path)
    # The adapter knows how its key maps to a JSON path (flat, nested or "message" objects).
    node = doc.find(adapter.ADAPTER.set_path(doc, key))
    return None if node is None else doc.text.count("\n", 0, node.start) + 1


def _ts_line(text: str, label: str, key: str) -> int | None:
    """Line of a TypeScript registry key, only when exactly one property can be it."""
    from hub.adapters import ts_registry  # noqa: PLC0415 - only for TypeScript sources

    tokens = ts_registry.tokenize(text, label)
    # The full key first; a nested key is written as its last part.
    for name in dict.fromkeys((key, key.rsplit(".", 1)[-1])):
        found = [t for i, t in enumerate(tokens[:-1])
                 if t.kind in ("str", "ident") and t.text == name and tokens[i + 1].text == ":"]
        # Two candidates would be a guess.
        if len(found) == 1:
            return text.count("\n", 0, found[0].pos) + 1
    return None
