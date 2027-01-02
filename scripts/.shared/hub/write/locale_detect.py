"""Finding a project's own language lists from its files, so nobody writes ``locale_lists`` by hand.

Why: registering a new language in the project's lists (``hub.write.locale_register``) used to need a
hand-written ``locale_lists`` block in the project's translation settings. Owner ruling: nobody edits that by
hand. The tool now looks at where the project already names its languages and learns the lists and their
formats from there.

How: the project's own languages (its configured languages plus English) are the anchor. A file counts as a
language list when it holds a list in one of the known formats that names at least three of those languages
(fewer when the project has fewer). Known formats and where they live:

* ``py_dict``: a top-level ``NAME = {"de": "German", ...}`` in a ``.py`` file;
* ``dart_locale_list``: a ``List<Locale> name = [Locale('de'), ...]`` in a ``.dart`` file (generated files skipped);
* ``android_locale_config``: ``<locale-config>`` in an ``.xml`` file;
* ``ios_localizations``: ``CFBundleLocalizations`` in an ``Info.plist``;
* ``quoted_list``: Gradle ``localeFilters`` / ``resourceConfigurations`` / ``resConfigs`` with a bracketed list.

Several files that each look like THE list never stop a run (owner report: five languages were skipped with an
instruction to edit a settings file). The tool settles it itself and keeps ONE list up to date, with a backup and Undo:

* a table that holds no language names (``{"de": "deu_Latn"}``, a code or address map) never competes, because the
  tool writes ``"tag": "Name"`` entries; several of them and no table of names means there is no Python list to keep;
* a Python file that names clearly fewer of the project's languages than the best one (under 80% of its count) is
  a script's own map and is ignored;
* of the rest, the likeliest one is kept (``_rank``). The competing files are returned as ``choices``, so a person
  can still pick another on Setup > Languages.

The result is "unclear" only when a list exists in a shape the tool cannot write (``blocked``):

* the only table is built from others (``**OTHER``) next to literal entries, or holds more than names;
* a file that names a platform list (``<locale-config>``, ``CFBundleLocalizations``, ``localeFilters``) the tool cannot read.

Even then a language the unreadable file already mentions goes ahead (``mentions``); only a language it does not
mention is left out, and the screen's Fix button (``projconf change --op set-locale-lists --value auto``) settles that.

Several Android, iOS or Gradle files are NOT ambiguous: each is a separate declaration of the same languages
(``ios`` and ``macos`` each have an Info.plist), and every one of them must name a new language.

An explicit ``locale_lists`` block in the project's settings still wins over everything here (``lists_of``).
Reads only; nothing here writes a file.
"""
from __future__ import annotations

import os
import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from hub.configcheck.files import OUT_PREFIX, SKIP_DIRS
from hub.project_config.schema import LocaleListFile
from hub.project_config.vendored import VENDORED_PARTS

# Detection states.
FOUND = "found"      # every list is known and unambiguous: new languages are added automatically
NONE = "none"        # the project names its languages in no list the tool knows: nothing to add
UNCLEAR = "unclear"  # a list exists in a shape the tool cannot write (``Detection.blocked``)

# Source of the lists: the project's explicit settings, or what detection found.
FROM_CONFIG = "config"
FROM_FILES = "files"

# Folders the walk never enters: the shared skip list plus vendored, example, build and test folders (a
# language table in a fixture or a dependency is not the project's own list).
_SKIP = {name.lower() for name in SKIP_DIRS | VENDORED_PARTS} | {"ephemeral", ".symlinks", "_build", ".saropa", ".cache"}
# Files read, by suffix; anything bigger is data, not a list.
_SUFFIXES = {".py", ".dart", ".xml", ".plist", ".gradle", ".kts"}
_MAX_BYTES = 400_000
# Walk cap: a runaway tree must not make a check or a run wait.
_MAX_FILES = 20_000

# A language tag as lists write it: ``de``, ``fil``, ``pt-BR``, ``en_AU``, ``zh-Hant``.
_TAG = re.compile(r"^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*$")
# A top-level dictionary assignment (column 0), the shape ``locale_register`` writes into.
_DICT = re.compile(r"^([A-Za-z_]\w*)\b[^=\n]*=\s*\{", re.MULTILINE)
# A Dart list of Locale values and its name.
_DART_LIST = re.compile(r"List<Locale>\s+(\w+)\s*=\s*(?:const\s*)?(?:<Locale>\s*)?\[")
# Gradle names that hold a language filter.
_GRADLE_NAME = re.compile(r"\b(localeFilters|resourceConfigurations|resConfigs)\b")
# Generated Dart (gen-l10n's ``app_localizations.dart``) is rewritten by tooling: never a list to edit.
_GENERATED = re.compile(r"GENERATED CODE|DO NOT EDIT|@generated", re.IGNORECASE)


@dataclass(frozen=True)
class ListChoice:
    """Several files that each list the languages: *kind* (``python`` or ``dart``), the competing *files* (sorted)
    and *best*, the file detection chose, which the picker on Setup > Languages preselects.
    """

    kind: str
    files: tuple[str, ...]
    best: str


@dataclass(frozen=True)
class Detection:
    """What the project's language lists are, and whether the tool may write them.

    *entries* are the lists the tool writes into (also when unclear: a language that is not held back still joins
    them). *blocked* are the lists it cannot write, as ``(file, detail, refusal code)``; *file* and *detail* repeat the
    first one. *source* says where the lists came from.
    """

    state: str
    entries: tuple[LocaleListFile, ...] = ()
    source: str = FROM_FILES
    file: str = ""
    detail: str = ""
    # The files that competed; the tool chose ``best``, and a person may pick another.
    choices: tuple["ListChoice", ...] = ()
    blocked: tuple[tuple[str, str, str], ...] = ()

    @property
    def usable(self) -> bool:
        """True when the tool may add languages to ``entries`` on its own."""
        return self.state == FOUND


def _posix(path: str) -> str:
    """A project-relative path as detection spells it (forward slashes, no leading ``./``)."""
    return path.strip().replace("\\", "/").removeprefix("./")


def _norm(tag: str) -> str:
    """A tag as lists compare it: lower case, ``-`` between subtags."""
    return tag.strip().lower().replace("_", "-")


def mentions(text: str, tag: str) -> bool:
    """True when *text* names the language *tag* as a whole quoted word (or XML value).

    For a list the tool cannot parse: a language the file already names needs no write, so it must not be held
    back. Android spellings of a region (``pt-rBR``, ``b+pt+BR``) count as the same language.
    """
    parts = [re.escape(p) for p in _norm(tag).split("-")]
    return re.search(r"""["'>](?:b\+)?""" + r"(?:[-_+]|-r)".join(parts) + r"""["'<]""", text, re.IGNORECASE) is not None


def _walk(root: Path):
    """Yield ``(relative path with forward slashes, absolute path)`` of every candidate file, in sorted order."""
    seen = 0
    for folder, dirs, names in os.walk(root):
        # Pruned in place so os.walk never enters them; sorted so the answer never depends on disk order.
        dirs[:] = sorted(d for d in dirs if d.lower() not in _SKIP and not d.startswith(OUT_PREFIX))
        for name in sorted(names):
            if Path(name).suffix.lower() not in _SUFFIXES:
                continue
            path = Path(folder) / name
            seen += 1
            if seen > _MAX_FILES:
                return
            yield path.relative_to(root).as_posix(), path


def _read(path: Path) -> str | None:
    """The file's text, or None when it is too big, unreadable or not UTF-8 (such a file is never a list)."""
    try:
        if path.stat().st_size > _MAX_BYTES:
            return None
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def detect(root: Path, languages: Collection[str], picks: Collection[str] = ()) -> Detection:
    """The language lists of the project at *root*, anchored on *languages* (the project's own language tags).

    *picks* are project-relative files a person chose instead of the tool's own choice (``ListChoice``): among the
    Python tables (or the Dart lists) only those in a picked file count. A pick that names no table or list found is
    ignored.
    """
    # Imported here: ``locale_register`` imports this module for ``lists_of``; its readers are the one parser.
    from . import locale_register as lr  # noqa: PLC0415

    anchors = {_norm(tag) for tag in languages if tag} | {"en"}
    # Three shared languages tell a language list from any other table; a project with fewer needs all it has.
    need = min(3, len(anchors))
    py_hits: list[_PyTable] = []
    dart_hits: list[tuple[str, LocaleListFile, int]] = []
    platform: list[LocaleListFile] = []
    problems: list[tuple[str, str]] = []

    def shares(tags: set[str]) -> bool:
        """True when *tags* name enough of the project's own languages to be its language list."""
        return len(tags & anchors) >= need

    for rel, path in _walk(Path(root)):
        text = _read(path)
        if text is None:
            continue
        suffix = path.suffix.lower()
        try:
            if suffix == ".py":
                _scan_py(rel, text, lr, shares, py_hits, problems)
            elif suffix == ".dart":
                _scan_dart(rel, text, lr, shares, anchors, dart_hits)
            elif suffix == ".xml" and "<locale-config" in text:
                _scan_platform(rel, text, "android_locale_config", "", lr, shares, platform, problems)
            elif suffix == ".plist" and "CFBundleLocalizations" in text:
                _scan_platform(rel, text, "ios_localizations", "", lr, shares, platform, problems)
            elif suffix in (".gradle", ".kts") and _GRADLE_NAME.search(text):
                _scan_gradle(rel, text, lr, shares, platform, problems)
        except lr.Unrecognized as exc:
            # A list this file clearly holds but the tool cannot read: a person edits it.
            problems.append((rel, exc.detail or "the list in it cannot be read"))

    # A person's pick settles a competition: only the picked file's tables (or lists) stay. A pick that matches
    # nothing of that kind leaves the hits alone, so a stale pick can never empty a list.
    wanted = {_posix(p) for p in picks}
    if wanted and any(tb.file in wanted for tb in py_hits):
        py_hits = [tb for tb in py_hits if tb.file in wanted]
    if wanted and any(hit[0] in wanted for hit in dart_hits):
        dart_hits = [hit for hit in dart_hits if hit[0] in wanted]
    choices: list[ListChoice] = []
    entries = _py_entries(py_hits, anchors, problems, choices) + _single(dart_hits, choices) + platform
    if problems:
        file, detail = problems[0]
        return Detection(UNCLEAR, tuple(entries), FROM_FILES, file, detail, tuple(choices),
                         tuple((f, d, lr.AMBIGUOUS) for f, d in problems))
    if not entries:
        return Detection(NONE)
    return Detection(FOUND, tuple(entries), choices=tuple(choices))


@dataclass(frozen=True)
class _PyTable:
    """One Python dictionary that looks like a table of the project's languages, before ambiguity is judged.

    *issue* is why the tool must not write into it ("" when it can); an issue only matters when no clean table of
    names exists. *names* is True when the values are the languages' names (see ``_py_entries``).
    """

    file: str
    entry: LocaleListFile
    tags: frozenset[str]
    issue: str = ""
    names: bool = False


def _scan_py(rel: str, text: str, lr, shares, hits: list, problems: list) -> None:
    """Record every top-level dictionary of *text* that is a table of the project's languages."""
    for match in _DICT.finditer(text):
        name = match.group(1)
        entry = LocaleListFile(rel, "py_dict", name)
        try:
            open_at, close = lr.py_dict_span(text, name)
        except lr.Unrecognized:
            continue
        # Only the dictionary this very match opened (two dictionaries of one name are one problem, below).
        if open_at != match.end() - 1:
            continue
        keys = lr.py_dict_read(text, entry)
        body = text[open_at + 1:close]
        # A table of something else: no keys, a key that is no language tag, or too few of the project's languages.
        if not keys or not all(_TAG.match(k) for k in keys) or not shares(keys):
            continue
        issue = ""
        if "**" in body:
            # ``{**A, **B, "x": ...}``: the literal part is not the whole table, so writing into it would be a guess.
            issue = f"{name} is built from other tables"
        else:
            # Values must be plain quoted names: the tool writes ``"tag": "Name"`` lines.
            pairs = len(re.findall(r"""["'][A-Za-z][\w-]*["']\s*:\s*["']""", re.sub(r"#[^\n]*", "", body)))
            if pairs != len(keys):
                issue = f"{name} holds more than names"
        hits.append(_PyTable(rel, entry, frozenset(keys), issue, lr.holds_names(body)))


def _scan_dart(rel: str, text: str, lr, shares, anchors: set[str], hits: list) -> None:
    """Record every ``List<Locale>`` of a hand-kept Dart file that names the project's languages."""
    # Tool-written files are overwritten on the next generation: never offered as a list to edit.
    if _GENERATED.search(text[:600]):
        return
    for match in _DART_LIST.finditer(text):
        entry = LocaleListFile(rel, "dart_locale_list", match.group(1))
        try:
            tags = lr.dart_read(text, entry)
        except lr.Unrecognized:
            continue
        if shares(tags):
            hits.append((rel, entry, len(tags & anchors)))


def _scan_platform(rel: str, text: str, fmt: str, name: str, lr, shares, out: list, problems: list) -> None:
    """Record an Android or iOS declaration; one that is not a list of the project's languages is skipped."""
    entry = LocaleListFile(rel, fmt, name)
    read = lr.android_read if fmt == "android_locale_config" else lr.ios_read
    tags = read(text, entry)
    if shares(tags):
        out.append(entry)
    elif not tags:
        # The element is there but holds nothing the tool can read: a person says which languages it lists.
        problems.append((rel, "the declaration is empty or in a shape the tool does not read"))


def _scan_gradle(rel: str, text: str, lr, shares, out: list, problems: list) -> None:
    """Record a Gradle language filter written as a list (``[...]`` or ``listOf(...)``); any other shape is reported, never guessed."""
    found = False
    for match in _GRADLE_NAME.finditer(text):
        entry = LocaleListFile(rel, "quoted_list", match.group(1))
        try:
            tags = lr.quoted_read(text, entry)
        except lr.Unrecognized:
            continue
        found = True
        if shares(tags):
            out.append(entry)
            return
    # A filter is named but not written as a list the tool reads (a variable, ``"en", "de"``): not guessed.
    if not found and re.search(r"\blocaleFilters\b", text):
        problems.append((rel, "localeFilters is not written as a list of languages"))


def _py_entries(tables: list[_PyTable], anchors: set[str], problems: list,
                choices: list | None = None) -> list[LocaleListFile]:
    """The one Python table (or PRIMARY/SECONDARY pair in one file) to keep up to date; none when nothing fits."""
    if not tables:
        return []
    # A dict the tool cannot write into (a validator's ``_LOCALE_SCRIPTS = {'ar': {'arabic'}}``, a union of other
    # tables) is not THE list when a clean table exists. Dropped before measuring coverage, so it cannot inflate
    # ``best`` or block the run; with no clean table at all it stays, so the refusal still names the file.
    clean = [tb for tb in tables if not tb.issue]
    tables = clean or tables
    # A map from language to code or address is no list of names: writing a name into it would break the program
    # that reads it. It only counts when it is the only table there is.
    if clean and len(clean) > 1:
        tables = [tb for tb in clean if tb.names]
        if not tables:
            return []
    # Per file, how many of the project's languages its tables name together. A file far below the best one is a
    # script's own small map of languages (a tool's table), not a competing list: it is ignored, issues and all.
    cover: dict[str, int] = {}
    for table in tables:
        cover[table.file] = len({t for tb in tables if tb.file == table.file for t in tb.tags} & anchors - {"en"})
    best = max(cover.values())
    kept = [tb for tb in tables if cover[tb.file] * 5 >= best * 4]
    if kept[0].issue:
        # No clean table: nothing is written into any of them, and each file is named.
        problems.extend((tb.file, tb.issue) for tb in kept)
        return []
    files = sorted({tb.file for tb in kept})
    best_file = min(files, key=lambda file: _rank(file, kept, cover))
    # Several files compete: the likeliest is kept; the others are offered so a person may pick another.
    if choices is not None and len(files) > 1:
        choices.append(ListChoice("python", tuple(files), best_file))
    mine = [tb for tb in kept if tb.file == best_file]
    pair = _pair(mine)
    if pair:
        # The tier only picks the table a new language goes into (the secondary one); it is never shown.
        return [LocaleListFile(tb.entry.file, tb.entry.format, tb.entry.name, tier)
                for tb, tier in zip(pair, ("primary", "secondary"))]
    # Several tables in one file: the one named as the list, else the fullest, else the first in the file.
    return [min(mine, key=lambda tb: (not _LISTY.search(tb.entry.name.upper()), -len(tb.tags & anchors))).entry]


# Words in a table's name that say it is the language list.
_LISTY = re.compile(r"LANGUAGES|LOCALES")


def _pair(tables: list[_PyTable]) -> tuple[_PyTable, _PyTable] | None:
    """The (primary, secondary) tables when *tables* hold exactly one of each, else None."""
    first = [tb for tb in tables if "PRIMARY" in tb.entry.name.upper()]
    second = [tb for tb in tables if "SECONDARY" in tb.entry.name.upper()]
    return (first[0], second[0]) if len(first) == 1 and len(second) == 1 else None


def _rank(file: str, tables: list[_PyTable], cover: dict[str, int]) -> tuple:
    """Sort key of one competing Python file (smaller is likelier).

    In order: a PRIMARY/SECONDARY pair in the file (what a project's own language setup looks like); a table whose
    name says it is the language list (LANGUAGES, LOCALES); the most of the project's languages named; then the
    path, so the answer never depends on disk order.
    """
    mine = [tb for tb in tables if tb.file == file]
    listy = any(_LISTY.search(tb.entry.name.upper()) for tb in mine)
    return (_pair(mine) is None, not listy, -cover.get(file, 0), file)


def _single(hits: list[tuple[str, LocaleListFile, int]], choices: list) -> list[LocaleListFile]:
    """The one Dart list to keep up to date: the list named as the supported languages, else the fullest one.

    A list of some of the languages (right-to-left ones) must never be chosen over the full list, so the number of
    the project's languages a list names ranks right after its name.
    """
    if not hits:
        return []
    rel, entry, _count = min(hits, key=lambda h: ("supported" not in h[1].name.lower(), -h[2], h[0]))
    files = sorted({h[0] for h in hits})
    if len(files) > 1:
        choices.append(ListChoice("dart", tuple(files), rel))
    return [entry]


def lists_for(root: Path, config) -> Detection:
    """The lists to keep for the project at *root* with settings *config*: explicit ``locale_lists``, else the files.

    Explicit entries that went stale (the file was moved or the list renamed) are replaced by what detection finds
    now, so a refactoring of the project never stops its languages. A stale entry detection cannot replace is dropped
    when its file is gone (a file that is not there rejects nothing) and blocks when the file is there.
    """
    from . import locale_register as lr  # noqa: PLC0415 - see detect()

    explicit = config.locale_lists
    if not explicit:
        # An explicit empty list is the stored answer of the Fix button: the tool keeps no list in this project.
        return Detection(NONE, source=FROM_CONFIG) if config.locale_lists_none else detect(Path(root), config.locales)
    good: list[LocaleListFile] = []
    blocked: list[tuple[str, str, str]] = []
    gone = False
    for entry in explicit:
        try:
            lr.read_entry(Path(root), entry)
            good.append(entry)
        except lr.Unrecognized as exc:
            if exc.code == lr.NO_FILE:
                gone = True
            else:
                blocked.append((entry.file, exc.detail, exc.code))
    if not blocked and not gone:
        return Detection(FOUND, tuple(good), FROM_CONFIG)
    now = detect(Path(root), config.locales)
    if now.state == FOUND:
        return now
    if blocked:
        return Detection(UNCLEAR, tuple(good), FROM_CONFIG, blocked[0][0], blocked[0][1], (), tuple(blocked))
    return Detection(FOUND if good else NONE, tuple(good), FROM_CONFIG)


def lists_of(project) -> Detection:
    """The lists to keep for a ``ProjectRef`` (see :func:`lists_for`)."""
    return lists_for(project.root, project.config)


def resolve(root: Path, languages: Collection[str], picks: Collection[str]) -> Detection:
    """The lists once a person has picked file(s) to settle the ambiguity (``detect`` with *picks*).

    Used by ``projconf change --op set-locale-lists``: the answer is stored as the project's explicit
    ``locale_lists`` only when it is ``found``; anything else is refused with the file to edit.
    """
    return detect(Path(root), languages, picks)
