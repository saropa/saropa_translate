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

Conservative on purpose (a wrong guess writes into a file nobody asked for): the result is "found" only when
every list is in a known format and nothing is ambiguous. Otherwise the result is "unclear" and names the file
a person must edit; the caller turns that into the in-card refusal with an Open File button. Ambiguous means:

* two Python or two Dart files (or two dictionaries that are not a PRIMARY/SECONDARY pair) each look like THE list.
  A Python file that names clearly fewer of the project's languages than the best one (under 80% of its count) is
  other data (a script's own language map), not a competing list, and is ignored;
* a dictionary that is built from others (``**OTHER``) next to literal entries, so the literal part is not all of it;
* a file that names a platform list (``<locale-config>``, ``CFBundleLocalizations``, ``localeFilters``) the tool cannot read.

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
UNCLEAR = "unclear"  # a list is ambiguous or unreadable: a person edits the named file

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
    """One ambiguity a person settles by picking a file: *kind* (``python`` or ``dart``), the competing *files*
    (sorted) and *best*, the file detection would choose, which the picker preselects.
    """

    kind: str
    files: tuple[str, ...]
    best: str


@dataclass(frozen=True)
class Detection:
    """What the project's language lists are, and whether the tool may write them.

    *entries* are the lists found (also when unclear, so a language already in every one of them is not refused).
    *file* and *detail* say what to edit when the state is ``unclear``; *source* says where the lists came from.
    """

    state: str
    entries: tuple[LocaleListFile, ...] = ()
    source: str = FROM_FILES
    file: str = ""
    detail: str = ""
    # The competing files a person can pick between when the state is ``unclear`` because several files each look
    # like THE list (empty for any other cause: nothing to pick, the person edits ``file``).
    choices: tuple["ListChoice", ...] = ()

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

    *picks* are project-relative files a person chose to settle an ambiguity (``ListChoice``): among the Python
    tables (or the Dart lists) only those in a picked file count, so the competing files stop competing. A pick
    that names no table or list found is ignored (the ambiguity then stays and is reported as before).
    """
    # Imported here: ``locale_register`` imports this module for ``lists_of``; its readers are the one parser.
    from . import locale_register as lr  # noqa: PLC0415

    anchors = {_norm(tag) for tag in languages if tag} | {"en"}
    # Three shared languages tell a language list from any other table; a project with fewer needs all it has.
    need = min(3, len(anchors))
    py_hits: list[_PyTable] = []
    dart_hits: list[tuple[str, LocaleListFile]] = []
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
                _scan_dart(rel, text, lr, shares, dart_hits)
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
    if wanted and any(rel in wanted for rel, _entry in dart_hits):
        dart_hits = [(rel, entry) for rel, entry in dart_hits if rel in wanted]
    choices: list[ListChoice] = []
    entries = _py_entries(py_hits, anchors, problems, choices) + _single(dart_hits, "Dart", problems, choices) + platform
    if problems:
        file, detail = problems[0]
        return Detection(UNCLEAR, tuple(entries), FROM_FILES, file, detail, tuple(choices))
    if not entries:
        return Detection(NONE)
    return Detection(FOUND, tuple(entries))


@dataclass(frozen=True)
class _PyTable:
    """One Python dictionary that looks like a table of the project's languages, before ambiguity is judged.

    *issue* is why the tool must not write into it ("" when it can); an issue only matters when the table's file
    turns out to be a real candidate (a script's own small map with an odd shape is ignored, see ``_py_entries``).
    """

    file: str
    entry: LocaleListFile
    tags: frozenset[str]
    issue: str = ""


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
        hits.append(_PyTable(rel, entry, frozenset(keys), issue))


def _scan_dart(rel: str, text: str, lr, shares, hits: list) -> None:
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
            hits.append((rel, entry))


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
    """Record a Gradle language filter written as a bracketed list; any other shape is reported, never guessed."""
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
    # A filter is named but not written as a list the tool reads (``listOf(...)``, ``"en", "de"``): not guessed.
    if not found and re.search(r"\blocaleFilters\b", text):
        problems.append((rel, "localeFilters is not written as a bracketed list"))


def _py_entries(tables: list[_PyTable], anchors: set[str], problems: list,
                choices: list | None = None) -> list[LocaleListFile]:
    """The Python tables, kept only when they are one table or one PRIMARY/SECONDARY pair in one file."""
    if not tables:
        return []
    # A dict whose values are not quoted strings (e.g. a validator's ``_LOCALE_SCRIPTS = {'ar': {'arabic'}}``)
    # is metadata, not a table of language names. When at least one valid name table is present, drop those
    # metadata maps before measuring coverage so they cannot inflate ``best``, block detection, or appear as
    # competing language-list files; if no valid table exists, keep them so the refusal still names the file.
    if any(not tb.issue for tb in tables):
        tables = [tb for tb in tables if not tb.issue.endswith(" holds more than names")]
    # Per file, how many of the project's languages its tables name together. A file far below the best one is a
    # script's own small map of languages (a tool's table), not a competing list: it is ignored, issues and all.
    cover: dict[str, int] = {}
    for table in tables:
        cover[table.file] = len({t for tb in tables if tb.file == table.file for t in tb.tags} & anchors - {"en"})
    best = max(cover.values())
    kept = [tb for tb in tables if cover[tb.file] * 5 >= best * 4]
    for table in kept:
        if table.issue:
            problems.append((table.file, table.issue))
    entries = [tb.entry for tb in kept]
    if len(kept) == 1:
        return entries
    files = {tb.file for tb in kept}
    names = [e.name.upper() for e in entries]
    pair = (len(kept) == 2 and len(files) == 1
            and sum("PRIMARY" in n for n in names) == 1 and sum("SECONDARY" in n for n in names) == 1)
    if pair:
        # The tier only picks the table a new language goes into (the secondary one); it is never shown.
        return [LocaleListFile(e.file, e.format, e.name, "primary" if "PRIMARY" in e.name.upper() else "secondary")
                for e in entries]
    # Several files compete: a person can pick one (the picker's default is the likeliest, see _best_file).
    if choices is not None and len(files) > 1:
        ordered = sorted(files)
        choices.append(ListChoice("python", tuple(ordered), _best_file(kept, cover, ordered)))
    # The second table's file is the one a person has to look at: the first is where detection started.
    problems.append((kept[1].file,
                     "more than one Python table lists the project's languages: "
                     + ", ".join(f"{tb.file} ({tb.entry.name})" for tb in kept)))
    return entries


def _best_file(tables: list[_PyTable], cover: dict[str, int], files: list[str]) -> str:
    """The file detection would choose among competing Python files: the picker's preselected default.

    Ranked by, in order: a PRIMARY/SECONDARY pair in the file (the shape the tool writes into, and what a project's
    own language setup looks like); a table whose name says it is the language list (LANGUAGES, LOCALES); the most
    of the project's languages named; then the path, so the answer never depends on disk order.
    """
    def rank(file: str):
        """Sort key of one file: smaller is better."""
        names = [tb.entry.name.upper() for tb in tables if tb.file == file]
        pair = any("PRIMARY" in n for n in names) and any("SECONDARY" in n for n in names)
        listy = any(re.search(r"LANGUAGES|LOCALES", n) for n in names)
        return (not pair, not listy, -cover.get(file, 0), file)

    return min(files, key=rank)


def _single(hits: list[tuple[str, LocaleListFile]], kind: str, problems: list,
            choices: list | None = None) -> list[LocaleListFile]:
    """The Dart lists, kept only when exactly one list names the project's languages."""
    if len(hits) > 1:
        files = sorted({rel for rel, _entry in hits})
        # Two lists in ONE file cannot be settled by picking a file; several files can.
        if choices is not None and len(files) > 1:
            choices.append(ListChoice("dart", tuple(files), files[0]))
        problems.append((hits[1][0], f"more than one {kind} list names the project's languages: "
                         + ", ".join(f"{f} ({e.name})" for f, e in hits)))
    return [entry for _file, entry in hits]


def lists_for(root: Path, config) -> Detection:
    """The lists to keep for the project at *root* with settings *config*: explicit ``locale_lists``, else the files."""
    explicit = config.locale_lists
    # The project's own statement wins over any guess.
    if explicit:
        return Detection(FOUND, tuple(explicit), FROM_CONFIG)
    return detect(Path(root), config.locales)


def lists_of(project) -> Detection:
    """The lists to keep for a ``ProjectRef`` (see :func:`lists_for`)."""
    return lists_for(project.root, project.config)


def resolve(root: Path, languages: Collection[str], picks: Collection[str]) -> Detection:
    """The lists once a person has picked file(s) to settle the ambiguity (``detect`` with *picks*).

    Used by ``projconf change --op set-locale-lists``: the answer is stored as the project's explicit
    ``locale_lists`` only when it is ``found``; anything else is refused with the file to edit.
    """
    return detect(Path(root), languages, picks)
