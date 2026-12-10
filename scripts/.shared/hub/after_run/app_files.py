"""The app's own copies of the translation files, and which translations have not reached them.

Why this exists (owner report, contacts): Repair and translation runs write a
project's translation files (contacts: ``lib/l10n``), but the app ships and
uploads other files (contacts: ``assets/l10n``) that the project's own step
merges from them (contacts' ``regen_l10n.py``, an after-run step). 125 repair
fixes never reached the app's files and the tool could not say so: it only
knew when a step last ran, not what the files hold.

This module gives the tool that knowledge, per project, without anyone
writing it by hand:

* **Detection.** For each translation-file set with a ``pattern`` the tool
  looks for another folder of the project holding files named exactly like
  that set's language files (``app_de.arb`` beside ``app_de.arb``) whose
  values mostly equal the translation files' values. Such a folder is the
  app's copy. A folder the tool itself writes as a translation-file set is
  never a copy: the tool keeps it current on every write.
* **Record.** A single unambiguous copy is kept in the tool's data folder
  (``<data>/after_run/app_files.json``, per project folder), never in the
  project. Several candidates are not guessed between: the best one is used
  as the default and the Setup page offers a picker (``choose``), which keeps
  the owner's choice, including "the app has no copy".
* **Comparison.** Per language, the texts whose value in the translation file
  differs from (or is missing in) the app's copy. Content is compared, never
  file times, so a run that wrote nothing, or a step run at the wrong moment,
  cannot make the answer wrong.

What the comparison does not model: a project step may do more than copy
values. Contacts' step is a three-way merge (``regen_l10n.py``): a value the
app's copy changed since the last commit while the translation file did not
is kept from the app's copy, and the translation file takes it. Such a text
is counted here as not reached, although the step would keep the app's value.
The tool never runs the project's script or Git to decide that case.

Only reads the project: nothing here writes into it, runs a step or a model.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from hub import adapters, project_config
from hub.adapters import base
from hub.project_config import ConfigError
from hub.project_config import detect as _detect
from hub.project_config._io import JsonFileError, read_object, write_json_atomic
from hub.settings import paths

from . import steps

# The record of each project's app copies, beside the after-run records.
LINK_FILE = "app_files.json"
LINK_SCHEMA = "app-files-link.v1"
# The answer of ``after_run <folder> app-files`` (docs/contracts/after-run.v1.md).
RESULT_SCHEMA = "app-files.v1"
# How a link was decided: the owner's pick, the only candidate found, or the best of several (not kept).
CHOSEN = "chosen"
FOUND = "found"
DEFAULT = "default"
# The word that records "the app has no copy of this set" (the picker's None) and "decide again" (Find Again).
NONE_WORD = "none"
AUTO_WORD = "auto"
# A folder is a copy when at least this share of the texts both hold carry the same value. Half: a copy that is
# far behind (contacts' French missed 4,247 texts) is still a copy, while a folder of unrelated files is not.
SAME_SHARE = 0.5
# Languages read to judge one candidate folder: enough to tell a copy from look-alike names, cheap on big files.
SAMPLE_LANGUAGES = 3
# Texts listed per language in the answer; the rest is a count, so a screen never gets a raw dump.
LISTED_TEXTS = 20
# Folders that hold snapshots and scratch files, never what the app reads (matched by name, any case).
TEMP_DIRS = frozenset({"tmp", "temp"})
# The comparison's results per language, kept until a file they came from changes (a check runs often).
CACHE_FILE = "app_files_cache.json"
# 2: a kept gap names its unreadable file; an older entry has no name to show, so it is computed again.
CACHE_VERSION = 2
# A language tag as written in a file name (same rule as the project scan).
_TAG = r"(?P<tag>[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*)"


@dataclass(frozen=True)
class Candidate:
    """One folder that holds a copy of a translation-file set: its path pattern and how alike it is."""

    pattern: str          # the copy's language-file path with {file_tag}, relative to the project
    same: float           # share of the texts both hold that carry the same value (0 to 1)
    languages: int        # language files of the set that the folder also holds


@dataclass
class LanguageGap:
    """The texts of one language that the app's copy does not hold as the translation file has them."""

    locale: str
    pending: int = 0
    # The app's copy of this language does not exist: every translated text is pending.
    app_missing: bool = False
    # A file could not be read; its texts are not counted (the words say which file and why).
    unreadable: str | None = None
    # The project path of the file that could not be read, so the screen can open the one to correct.
    file: str | None = None
    texts: list[dict] = field(default_factory=list)

    def view(self) -> dict:
        """The language as the answer lists it: count, first texts, and how many more."""
        return {"locale": self.locale, "pending": self.pending, "app_missing": self.app_missing,
                "unreadable": self.unreadable, "file": self.file, "texts": self.texts[:LISTED_TEXTS],
                "more": max(0, self.pending - min(len(self.texts), LISTED_TEXTS))}


# ---- the record ----------------------------------------------------------------------


def _record_path(hub: Path) -> Path:
    """``<data>/after_run/app_files.json``: one record for every project folder on this PC."""
    return steps.data_folder(hub) / LINK_FILE


def _read_record(hub: Path) -> dict:
    """The whole record; absent is empty. A damaged record raises, so a choice is never forgotten silently."""
    path = _record_path(hub)
    data = read_object(path, label=f"{steps.DATA_FOLDER}/{LINK_FILE}")
    if data is None:
        return {"schema": LINK_SCHEMA, "projects": {}}
    # Another shape is damage: refusing beats overwriting the owner's choices with a guess.
    if data.get("schema") != LINK_SCHEMA or not isinstance(data.get("projects"), dict):
        raise JsonFileError(f"{steps.DATA_FOLDER}/{LINK_FILE}: not an {LINK_SCHEMA} record")
    return data


def kept_links(hub: Path, folder: Path) -> dict[str, dict]:
    """``{resource name: {"pattern": str | None, "how": "chosen" | "found"}}`` kept for one project folder."""
    found = _read_record(hub)["projects"].get(steps.folder_key(folder))
    links = found.get("links") if isinstance(found, dict) else None
    return links if isinstance(links, dict) else {}


def keep_link(hub: Path, folder: Path, resource: str, pattern: str | None, how: str) -> None:
    """Keep one resource's app copy (*pattern*; None: the app has no copy), atomically; other entries stay."""
    data = _read_record(hub)
    entry = data["projects"].setdefault(steps.folder_key(folder), {"links": {}})
    entry.setdefault("links", {})[resource] = {"pattern": pattern, "how": how}
    write_json_atomic(_record_path(hub), data)


def forget_link(hub: Path, folder: Path, resource: str) -> bool:
    """Drop one resource's kept link, so the next read detects again; True when there was one."""
    data = _read_record(hub)
    entry = data["projects"].get(steps.folder_key(folder))
    links = entry.get("links") if isinstance(entry, dict) else None
    # Nothing kept: the file is left as it is.
    if not isinstance(links, dict) or resource not in links:
        return False
    del links[resource]
    # No link left: the folder's entry goes, so the file lists only real choices.
    if not links:
        data["projects"].pop(steps.folder_key(folder), None)
    write_json_atomic(_record_path(hub), data)
    return True


# ---- the project's settings ----------------------------------------------------------


def load_config(hub: Path, folder: Path) -> tuple[project_config.ProjectConfig | None, str | None]:
    """The project's settings, read in the order a translation run reads them; ``(None, problem)`` when unusable."""
    folder = Path(folder).resolve()
    entry = steps._entry(hub, folder)
    name = entry.name if entry else folder.name
    held = paths.hub_config_file(hub, entry.name) if entry else None
    # No settings anywhere: the tool has no translation files to compare, which is not an error.
    if project_config.config_path(folder) is None and not (held and held.is_file()):
        return None, None
    try:
        return project_config.load(folder, name, fallback=held), None
    except ConfigError as exc:
        return None, "; ".join(exc.problems)


def _pattern_of(resource: project_config.Resource) -> str | None:
    """The resource's language-file pattern when it has one with ``{file_tag}`` (others cannot have a twin)."""
    pattern = resource.cfg.get("pattern")
    return pattern.replace("\\", "/") if isinstance(pattern, str) and base.FILE_TAG_FIELD in pattern else None


def _folder_of(pattern: str) -> str:
    """The folder part of a pattern, folded for comparison (Windows paths ignore case)."""
    return PurePosixPath(pattern).parent.as_posix().casefold()


# ---- reading one set -----------------------------------------------------------------


def _source_ref(root: Path, resource: project_config.Resource) -> base.ResourceRef | None:
    """The resource's English file ref (the first, for a set whose English is spread over files)."""
    adapter = adapters.get(resource.adapter)
    return next((r for r in adapter.discover(root, resource.cfg) if r.is_source), None)


class _Reader:
    """Reads one set's files for the comparison, parsing the English file once.

    Why not ``adapter.read`` for every file: it builds the English map again on each call, and contacts' English
    file is 6 MB, so 46 reads took 32 seconds. JSON adapters expose ``load``, ``source_map`` and ``locale_map``
    on their ``ADAPTER`` object; those are used when present, and ``read`` otherwise (same values either way).
    """

    def __init__(self, root: Path, resource: project_config.Resource, source: base.ResourceRef) -> None:
        """Keep what each read needs; the English is read on first use only."""
        self.root = Path(root)
        self.module = adapters.get(resource.adapter)
        self.source = source
        inner = getattr(self.module, "ADAPTER", None)
        # The fast path needs all three parts of the JSON catalog machinery.
        self.inner = inner if all(hasattr(inner, n) for n in ("load", "source_map", "locale_map", "file_key_for")) else None
        self._english: dict[str, str] | None = None

    def english(self) -> dict[str, str]:
        """``{text id: English}`` of the set (raises AdapterReadError when the English cannot be read)."""
        if self._english is None:
            if self.inner is not None:
                found = self.inner.source_map(self.inner.load(self.root, self.source), self.source)
                self._english = {key: text for key, (text, _meta) in found.items()}
            else:
                self._english = {e.key: e.english for e in self.module.read(self.root, self.source, self.source)}
        return self._english

    def values(self, ref: base.ResourceRef) -> dict[str, str | None]:
        """``{text id: value or None}`` of one language file over the English texts; raises AdapterReadError."""
        if self.inner is None:
            return {e.key: e.value for e in self.module.read(self.root, ref, self.source)}
        base.check_pair(ref, self.source)
        found = self.inner.locale_map(self.inner.load(self.root, ref), ref)
        # The file key can differ from the id (a bundle keyed by its English); the same rule as ``read``.
        return {key: found.get(self.inner.file_key_for(key, text)) for key, text in self.english().items()}


def _app_ref(ref: base.ResourceRef, app_pattern: str) -> base.ResourceRef:
    """The app copy's file of the same language: the same file tag in the copy's pattern."""
    return base.ResourceRef(ref.adapter, app_pattern.replace(base.FILE_TAG_FIELD, ref.file_tag), ref.locale,
                            ref.file_tag, False)


def _signature(path: Path) -> list[int] | None:
    """``[size, change time in ns]`` of a file, or None when absent (same rule as the project check's cache)."""
    try:
        stat = Path(path).stat()
    except OSError:
        return None
    return [stat.st_size, stat.st_mtime_ns]


# ---- detection -----------------------------------------------------------------------


def _name_regex(pattern: str) -> re.Pattern:
    """A regex for the pattern's file name with the tag captured (``app_{file_tag}.arb`` -> ``app_(?P<tag>..).arb``)."""
    name = PurePosixPath(pattern).name
    before, _, after = name.partition(base.FILE_TAG_FIELD)
    return re.compile(f"^{re.escape(before)}{_TAG}{re.escape(after)}$", re.IGNORECASE)


def _same_share(root: Path, resource: project_config.Resource, refs: list[base.ResourceRef],
                app_pattern: str) -> float | None:
    """Share of the texts both files hold with the same value, over a few languages; None when none can be read."""
    try:
        source = _source_ref(root, resource)
    except base.AdapterError:
        # Fix: a set the adapter refuses crashed the whole command; it is simply no evidence of a copy.
        return None
    if source is None:
        return None
    reader = _Reader(root, resource, source)
    both = same = 0
    for ref in refs[:SAMPLE_LANGUAGES]:
        try:
            ours = reader.values(ref)
            theirs = reader.values(_app_ref(ref, app_pattern))
        except base.AdapterError:
            # A file of another shape (or another language inside) is not evidence either way.
            continue
        for key, value in ours.items():
            other = theirs.get(key)
            # Only texts both files hold say whether the values are copies; a missing one only says "behind".
            if value is None or other is None:
                continue
            both += 1
            same += value == other
    return same / both if both else None


def candidates(root: Path, config: project_config.ProjectConfig) -> dict[str, list[Candidate]]:
    """``{resource name: [Candidate, best first]}``: the folders that hold a copy of each set's language files.

    A folder is offered to one set only (the one it matches best), and never when the tool writes that folder as
    a translation-file set itself.
    """
    root = Path(root)
    own = {name: p for name, p in ((r.name, _pattern_of(r)) for r in config.resources) if p}
    written = {_folder_of(p) for p in own.values()}
    regexes = {name: _name_regex(p) for name, p in own.items()}
    by_resource = {r.name: r for r in config.resources}
    # Each resource's language refs by folded file tag, from the settings (never from a folder listing).
    refs: dict[str, dict[str, base.ResourceRef]] = {}
    for name in own:
        try:
            listed = adapters.get(by_resource[name].adapter).discover(root, by_resource[name].cfg)
        except base.AdapterError:
            # A set whose settings the adapter refuses has no files to compare; the settings check says why.
            continue
        refs[name] = {r.file_tag.casefold(): r for r in listed if not r.is_source}
    best: dict[str, tuple[str, Candidate]] = {}
    for folder, files in _detect._walk(root):
        # The tool's own sets are kept current by its writes: never an app copy.
        if folder.casefold() in written:
            continue
        # Fix (contacts): its tmp/l10n_pre_run snapshots of both folders looked like two more copies, which made
        # the one real copy (assets/l10n) a choice for the owner. A temporary folder is never what the app reads.
        if any(part.casefold() in TEMP_DIRS for part in PurePosixPath(folder).parts):
            continue
        for name, regex in regexes.items():
            matched = [refs.get(name, {}).get(m.group("tag").casefold()) for m in map(regex.match, files) if m]
            matched = [r for r in matched if r is not None and (root / folder / Path(r.path).name).is_file()]
            if not matched:
                continue
            file_name = PurePosixPath(own[name]).name
            app_pattern = f"{folder}/{file_name}" if folder else file_name
            share = _same_share(root, by_resource[name], matched, app_pattern)
            # Look-alike names with other values (or nothing readable) are not a copy.
            if share is None or share < SAME_SHARE:
                continue
            found = Candidate(app_pattern, round(share, 3), len(matched))
            held = best.get(folder.casefold())
            # One folder copies one set: the set it matches best (more shared languages break a tie).
            if held is None or (found.same, found.languages) > (held[1].same, held[1].languages):
                best[folder.casefold()] = (name, found)
    out: dict[str, list[Candidate]] = {}
    for name, found in best.values():
        out.setdefault(name, []).append(found)
    for name in out:
        out[name].sort(key=lambda c: (-c.same, -c.languages, c.pattern))
    return out


# ---- comparison ----------------------------------------------------------------------


def _compare_one(reader: _Reader, ref: base.ResourceRef, app_pattern: str) -> LanguageGap | None:
    """One language's gap; None when the language has no translation file (nothing of it to deliver).

    Raises AdapterError when the English cannot be read: that stops the whole set, not this one language.
    """
    gap = LanguageGap(ref.locale)
    # Read first and outside the per-language handlers: an unreadable English file must be reported as itself,
    # not as every language's translation file being broken.
    reader.english()
    try:
        ours = reader.values(ref)
    except base.MissingResourceError:
        # No translation file for this language: nothing translated can be missing from the app.
        return None
    except base.AdapterError as exc:
        gap.unreadable, gap.file = str(exc), ref.path
        return gap
    try:
        theirs = reader.values(_app_ref(ref, app_pattern))
    except base.MissingResourceError:
        # The app has no file for this language yet: every translated text still has to reach it.
        gap.app_missing = True
        theirs = {}
    except base.AdapterError as exc:
        gap.unreadable, gap.file = str(exc), _app_ref(ref, app_pattern).path
        return gap
    english = reader.english()
    for key, value in ours.items():
        # A text the translation file does not hold is not the tool's to deliver; the app keeps its own.
        if value is None or theirs.get(key) == value:
            continue
        gap.pending += 1
        # Only the first texts are listed: the screen shows a few, and the count says the rest.
        if len(gap.texts) < LISTED_TEXTS:
            gap.texts.append({"key": key, "english": english.get(key, ""), "translation": value, "app": theirs.get(key)})
    return gap


def _cache_path(hub: Path) -> Path:
    """``<data>/after_run/app_files_cache.json``: the last comparison of each language, by file signatures."""
    return steps.data_folder(hub) / CACHE_FILE


def _read_cache(hub: Path) -> dict:
    """The cache, or an empty one when absent, damaged or of another version (it is only a cache)."""
    try:
        data = read_object(_cache_path(hub), label=f"{steps.DATA_FOLDER}/{CACHE_FILE}")
    except JsonFileError:
        data = None
    if not isinstance(data, dict) or data.get("version") != CACHE_VERSION or not isinstance(data.get("projects"), dict):
        return {"version": CACHE_VERSION, "projects": {}}
    return data


def compare(root: Path, resource: project_config.Resource, app_pattern: str,
            hub: Path | None = None) -> list[LanguageGap]:
    """Per language of *resource*, the translated texts whose value the app's copy does not hold.

    With *hub*, a language whose English, translation and app files are unchanged since the last comparison
    reuses that result: the check runs after every project check, and re-reading 46 large files each time would
    keep the PC busy for half a minute.
    """
    root = Path(root)
    source = _source_ref(root, resource)
    if source is None:
        return []
    reader = _Reader(root, resource, source)
    cache = _read_cache(hub) if hub is not None else {"version": CACHE_VERSION, "projects": {}}
    slot = cache["projects"].setdefault(steps.folder_key(root), {}).setdefault(resource.name, {})
    kept = {} if not isinstance(slot, dict) else slot
    english_sig = _signature(root / source.path)
    fresh: dict[str, dict] = {}
    gaps: list[LanguageGap] = []
    changed = False
    for ref in adapters.get(resource.adapter).discover(root, resource.cfg):
        if ref.is_source:
            continue
        app = _app_ref(ref, app_pattern)
        sig = [app_pattern, english_sig, _signature(root / ref.path), _signature(root / app.path)]
        old = kept.get(ref.locale)
        if isinstance(old, dict) and old.get("sig") == sig and "gap" in old:
            # Nothing it was computed from changed: the kept result is the answer (None: no translation file).
            fresh[ref.locale] = old
            if old["gap"] is not None:
                gaps.append(LanguageGap(**old["gap"]))
            continue
        gap = _compare_one(reader, ref, app_pattern)
        changed = True
        fresh[ref.locale] = {"sig": sig, "gap": None if gap is None else {
            "locale": gap.locale, "pending": gap.pending, "app_missing": gap.app_missing,
            "unreadable": gap.unreadable, "file": gap.file, "texts": gap.texts}}
        if gap is not None:
            gaps.append(gap)
    # Only a run that computed something rewrites the cache; a fully reused answer writes nothing.
    if hub is not None and (changed or set(fresh) != set(kept)):
        cache["projects"][steps.folder_key(root)][resource.name] = fresh
        try:
            write_json_atomic(_cache_path(hub), cache)
        except OSError:
            # A locked cache only costs the next check a full read; the answer itself is complete.
            pass
    return gaps


# ---- the answer ----------------------------------------------------------------------


def _usable(root: Path, pattern: str | None) -> bool:
    """True when a kept pattern can still be used: None ("no copy"), or a folder that still exists."""
    return pattern is None or (Path(root) / PurePosixPath(pattern).parent).is_dir()


def links(hub: Path, root: Path, config: project_config.ProjectConfig) -> list[dict]:
    """Each set's app copy as decided now: kept, found (and kept), or the best of several (offered, not kept).

    Detection runs only for a set with no usable kept link, so a project read once costs one folder walk.
    """
    kept = kept_links(hub, root)
    own = [r for r in config.resources if _pattern_of(r)]
    pending = [r for r in own if not (r.name in kept and _usable(root, kept[r.name].get("pattern")))]
    found = candidates(root, config) if pending else {}
    out: list[dict] = []
    for resource in own:
        options = [c.pattern for c in found.get(resource.name, [])]
        entry = kept.get(resource.name)
        if entry is not None and _usable(root, entry.get("pattern")):
            out.append({"resource": resource.name, "app": entry.get("pattern"), "how": entry.get("how", CHOSEN),
                        "options": options})
            continue
        if not options:
            # No copy anywhere: the set is the app's file itself (or the app is built elsewhere).
            continue
        if len(options) == 1:
            # One copy and no doubt: kept, so the owner never has to write it down.
            keep_link(hub, root, resource.name, options[0], FOUND)
            out.append({"resource": resource.name, "app": options[0], "how": FOUND, "options": options})
        else:
            # Several look like copies: the best is used until the owner picks one on Setup > Languages.
            out.append({"resource": resource.name, "app": options[0], "how": DEFAULT, "options": options})
    return out


def answer(hub: Path, folder: Path) -> dict:
    """The ``app-files.v1`` document of one project folder."""
    folder = Path(folder).resolve()
    doc: dict = {"schema": RESULT_SCHEMA, "folder": str(folder), "error": None, "sets": [], "links": [], "pending": 0}
    config, problem = load_config(hub, folder)
    if config is None:
        # Unusable settings are reported with their problem; no settings at all is simply "no copy known".
        if problem:
            doc["error"] = {"detail": problem}
        return doc
    # Every set a copy can be kept for, with its pattern: the Setup page matches a picked app file against these.
    doc["sets"] = [{"resource": r.name, "translation": _pattern_of(r)} for r in config.resources if _pattern_of(r)]
    total = 0
    for link in links(hub, folder, config):
        resource = next(r for r in config.resources if r.name == link["resource"])
        link["translation"] = _pattern_of(resource)
        link["error"] = None
        try:
            gaps = compare(folder, resource, link["app"], hub) if link["app"] else []
        except base.AdapterError as exc:
            # Fix: an unreadable English file (or settings the adapter refuses) crashed the command, so no set
            # was compared at all. The set carries its own problem and the other sets are still answered.
            source = resource.cfg.get("source")
            link["error"] = {"detail": str(exc), "file": source if isinstance(source, str) else None}
            gaps = []
        link["languages"] = [g.view() for g in gaps if g.pending or g.unreadable or g.app_missing]
        link["pending"] = sum(g.pending for g in gaps)
        total += link["pending"]
        doc["links"].append(link)
    doc["pending"] = total
    return doc


class TranslationFolderError(ValueError):
    """The picked folder holds the translation files themselves, so it cannot be the app's copy of them."""

    def __init__(self, folder: str) -> None:
        """Keep the folder as picked, for the refusal's words."""
        super().__init__(folder)
        self.folder = folder


def valid_pattern(folder: Path, value: str, config: project_config.ProjectConfig | None = None) -> str | None:
    """*value* as a kept pattern when it is a path inside the project with ``{file_tag}``; else None.

    With *config*, a folder the tool writes translation files into raises TranslationFolderError.
    """
    text = value.strip().replace("\\", "/")
    # Absolute paths, drive letters and ".." would point outside the project (another PC, another folder).
    if not text or base.FILE_TAG_FIELD not in text or text.startswith("/") or re.match(r"^[A-Za-z]:", text):
        return None
    parts = PurePosixPath(text).parts
    if any(p == ".." for p in parts):
        return None
    # Fix: the translation folder itself could be picked as the app's copy. The files then always match
    # themselves, which silently turned the "App files not updated" warning off.
    own = {_folder_of(p) for p in map(_pattern_of, config.resources) if p} if config else set()
    if _folder_of(text) in own:
        raise TranslationFolderError(PurePosixPath(text).parent.as_posix())
    # The folder must exist now: a pick names a folder that was offered or typed from what is on disk.
    return text if (Path(folder) / PurePosixPath(text).parent).is_dir() else None


def resource_names(config: project_config.ProjectConfig | None) -> list[str]:
    """The sets a link can be kept for: those with a language-file pattern."""
    return [r.name for r in config.resources if _pattern_of(r)] if config else []
