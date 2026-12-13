"""Locale-list rules: lists from disk, lists that disagree, bare ``pt``, Traditional to Simplified (WS06 task 2).

Source: the audit's cross-project patterns ("Locale gates discover locales
from disk with no expected list", "``pt`` is labeled Portuguese with no
variant", "Traditional Chinese is mapped to Simplified") and the hand-copied
lists found in drift, saropa.com and jupiter (agreeing today, unchecked).
The rules parse files themselves (WS05's locale readers are per adapter, and
these lists live in pipeline code, not in catalogs).
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding
from hub.project_config import detect

# Source files plus the config formats that hold locale lists (l10n.yaml,
# package.json fields, settings JSON).
_LIST_SUFFIXES = files.CODE_SUFFIXES | {".json", ".yaml", ".yml"}

# A folder listing call, in Python, Node, Dart and PowerShell. Each name must
# end at a word boundary and be called. Fix: "glob" with no boundary and an
# optional "(" matched globalState, globPinned and global:: (TS, C#, jQuery).
_LISTS_DIR = re.compile(r"\b(?:r?glob(?:Sync)?|glob\.sync|iglob|listdir|scandir|iterdir|readdirSync|readdir)"
                        r"\s*\(|\bGet-ChildItem\b|Directory\([^)]*\)\.list")

# Text before a listing call that makes it an existence or count probe:
# ``any(d.glob(``, ``len(list(d.glob(``, ``len(os.listdir(``. Fix: "is there a
# bundle at all?" tests were reported as locale discovery, but they yield no
# locale names, so no gate can iterate them and miss a deleted one.
_PROBE_PREFIX = re.compile(r"\b(?:any|len)\s*\(\s*(?:list\s*\(\s*)?(?:[\w.]+\.)?$")

# Words that mark a listing as being about locale files.
_LOCALE_WORD = re.compile(r"l10n|locale|nls|i18n|\.arb\b|lang", re.IGNORECASE)

# Names of a configured, expected list; a file that has one compares against it.
_EXPECTED_LIST = re.compile(r"(?:expected|supported|target|configured|required)_?locales", re.IGNORECASE)

# An assignment of a bracketed literal to a name about locales or languages:
# ``LOCALES = [``, ``"locales": [``, ``const targetLanguages = [``,
# ``LOCALES: tuple[str, ...] = (``, ``frozenset({``, ``= <String, Locale>{``.
# Group 1 is the name; the match ends at the opening bracket, and the body is
# read with bracket balancing (_body) so a map whose values hold brackets
# (``'de': Locale('de')``) is read whole. Fix: the body used to stop at the
# first closing bracket and Dart's ``<K, V>{`` type arguments were not allowed,
# so map literals were missed.
_LIST_ASSIGN = re.compile(
    r"""(?<!\w)["']?(\w*?(?:locales?|languages?|langs?)\w*)["']?\s*(?::\s*[^=\n\[(]*)?(?::|=)\s*"""
    r"""(?:const\s+)?(?:<[^>\n]{0,80}>\s*)?(?:[\w.]+\()?\s*[\[({]""",
    re.IGNORECASE)

# Longest literal body read, in characters.
_MAX_BODY = 4000

# A map entry key: a quoted string followed by ":" or "=>" (not "::").
_MAP_KEY = re.compile(r"""["']([^"'\n]{1,40})["']\s*(?::(?!:)|=>)\s*(\S)""")

# An unquoted object key in TS/JS (``de: 'German'``), at the start of an entry. Fix:
# drift's ``LANGUAGE_NAMES`` quotes only the hyphenated keys ('pt-br': ...) and
# writes the rest bare, so only 3 of its 10 locales were read and the map was
# reported as missing 7. Python and Dart are left out: a bare name there is a variable.
_BARE_KEY = re.compile(r"""(?:^|[{,])\s*([A-Za-z]{2,3})\s*:(?!:)\s*(\S)""", re.MULTILINE)

# Files whose object literals may have unquoted keys (see _BARE_KEY).
_BARE_KEY_SUFFIXES = frozenset({".ts", ".js", ".mjs", ".cjs", ".tsx", ".jsx"})

# Least share of a list that must match the project's locales, both ways, for the
# list to be a copy of the target list. Fix: data lists (the languages Yandex
# accepts, ISO 639 names, script or linguistic groups, the voice-command
# languages) share a few tags with the targets but are not copies of them, and
# made most lists_disagree notes. A target list that drops or adds a few
# locales still shares most of its tags and is compared as before.
_MIN_SHARE = 0.5

# A list name used this many times in one file, with different values, is a
# field of repeated records (a country table's "languages"), not a list the
# project keeps in sync.
_RECORD_REPEAT = 3

# A locale tag: a 2-3 letter language, then optional script, region or
# numeric region subtags, joined with "-" or "_".
_TAG = re.compile(r"^[a-z]{2,3}(?:[-_](?:[A-Za-z]{4}|[A-Za-z]{2}|\d{3}))*$")

# Entries some lists carry that are choices, not locales (VS Code "auto").
_NOT_LOCALES = frozenset({"auto", "system", "default"})

# Names of lists that are subsets by design (script groups, skip lists):
# comparing them with the full target list would report every one.
_SUBSET_NAME = re.compile(r"rtl|ltr|cjk|latin|script|skip|exclud|ignore|special|only|non_|fallback",
                          re.IGNORECASE)

# Marker a project writes in a comment on the list's line, or the line above it, to declare
# the list a deliberate subset of the targets. Fix: the tags alone cannot tell a subset kept
# on purpose from a list that lost a language, so the intent has to be declared.
_SUBSET_MARKER = re.compile(r"l10n[:\s_-]+subset", re.IGNORECASE)

# Shortest list compared: two-entry lists are usually examples or pairs.
_MIN_LIST = 3

# ``pt`` mapped to the plain name "Portuguese" (a prompt label or a picker).
_PT_PLAIN = re.compile(r"""(?:^|[\s{(\[,])["']?pt["']?\s*(?::|=>|=|,)\s*["']Portuguese["']""",
                       re.IGNORECASE)

# A Portuguese variant tag given its own name in the same file. Fix: a language
# table that names pt-BR or pt-PT beside bare pt (the hub's own tables) already
# tells the variants apart, so its bare pt is the deliberate unqualified entry.
_PT_VARIANT = re.compile(r"""["']pt[-_](?:br|pt)["']\s*(?::|=>|=|,)\s*["'][^"'\n]*(?:Portug|Brazil)""",
                         re.IGNORECASE)

# A Traditional Chinese tag mapped to a Simplified tag or to "zh".
_ZH_TO_SIMPLIFIED = re.compile(
    r"""["']?(zh[-_](?:tw|hk|mo|hant)\w*)["']?\s*(?::|=>|=|,)\s*["'](zh(?:[-_](?:cn|sg|hans))?)["']""",
    re.IGNORECASE)

# A Traditional Chinese tag labeled with a name that says Simplified.
_ZH_SIMPLIFIED_LABEL = re.compile(
    r"""["']?(zh[-_](?:tw|hk|mo|hant)\w*)["']?\s*(?::|=>|=|,)\s*["'][^"'\n]*simplified""",
    re.IGNORECASE)


# Bare "zh" as a map key whose value is a runtime Simplified locale object:
# Dart/Flutter Locale('zh', 'CN') or Locale.fromSubtags(... 'Hans'). Tag
# strings ("zh": "zh-CN") are left out: machine-translation engine maps use
# them correctly when the project ships Simplified as "zh".
_ZH_BARE_SIMPLIFIED = re.compile(
    r"""["']zh["']\s*(?::(?!:)|=>)\s*(?:const\s+)?"""
    r"""(?:Locale\s*\(\s*["']zh["']\s*,\s*["'](?:CN|SG)["']|Locale\.fromSubtags\([^)]*["']Hans["'])""",
    re.IGNORECASE)

# Any Traditional Chinese tag or script written in a file.
_ZH_TRADITIONAL_TAG = re.compile(r"""["']zh[-_](?:TW|HK|MO|Hant)|["']Hant["']|["'](?:TW|HK|MO)["']""",
                                 re.IGNORECASE)

# A line that tests a value (contains, indexOf, startsWith, ==, in, case, a regex test).
_TEST_OP = re.compile(r"""\.(?:contains|indexOf|startsWith|endsWith|includes|test|match|search)\s*\(|"""
                      r"""==|!=|\bin\b|\bcase\b""")

# A quoted literal naming a Traditional Chinese marker: "-tw", "_HK", "hant",
# "zh-mo", "zh_Hant_TW". Group 1 is the last marker (region or script).
_ZH_MARKER = re.compile(r"""["'](?:zh)?[-_]?(?:hant[-_]?)?(tw|hk|mo|hant)["']""", re.IGNORECASE)

# The regions that use Traditional Chinese; a detector must test all three.
_TRADITIONAL_REGIONS = ("tw", "hk", "mo")

# A Traditional result tag ("zh-tw", "zh_Hant") and a Simplified fallback tag
# ("zh", "zh-cn", "zh_Hans") written after the detector.
_ZH_TRADITIONAL_RESULT = re.compile(r"""["']zh[-_](?:tw|hk|mo|hant)\w*["']|["']Hant["']""", re.IGNORECASE)
_ZH_SIMPLIFIED_RESULT = re.compile(r"""["']zh(?:[-_](?:cn|sg|hans)\w*)?["']|["']Hans["']""", re.IGNORECASE)

# Lines between marker tests that still belong to one detector (a condition split over lines).
_DETECTOR_GAP = 2

# Lines after a detector searched for its Traditional result and its Simplified fallback.
_RESULT_LINES = 4
_FALLBACK_LINES = 8

# A Flutter locale matched by language code against a non-literal value
# (``s.languageCode == code``, ``a == d.languageCode``): the region and
# script of the device locale are ignored.
_LANGUAGE_ONLY_MATCH = re.compile(r"""\.languageCode\s*==\s*(?!["'])[A-Za-z_]|[\w)\]]\s*==\s*[\w.]*\.languageCode\b""")

# Words that show a file reads a locale's script or region itself.
_SCRIPT_OR_REGION = re.compile(r"scriptCode|countryCode", re.IGNORECASE)

# The project ships Chinese as one Simplified or bare-zh catalog (zh, zh-cn, zh-hans, zh-sg).
_SIMPLIFIED_CATALOG = re.compile(r"^zh(?:-(?:cn|sg|hans)\b.*)?$")
_TRADITIONAL_CATALOG = re.compile(r"^zh-(?:tw|hk|mo|hant)\b")


# The word each line pattern cannot match without. One search of a whole file for it rules the file
# out before it is split into lines (fix for a slow settings check: every line of every source and
# config file was tested against each pattern).
_NEEDS: dict[re.Pattern[str], re.Pattern[str]] = {
    _PT_PLAIN: re.compile("portuguese", re.IGNORECASE),
    _ZH_TO_SIMPLIFIED: re.compile("zh", re.IGNORECASE),
    _ZH_SIMPLIFIED_LABEL: re.compile("simplified", re.IGNORECASE),
    _ZH_BARE_SIMPLIFIED: re.compile("zh", re.IGNORECASE),
}

# The words one of which every list assignment's name holds (see _list_assignments).
_LIST_WORD = re.compile("locale|lang", re.IGNORECASE)


def _cannot_match(pattern: re.Pattern[str], text: str) -> bool:
    """True when no line of *text* can match *pattern*, told by the word it needs (_NEEDS)."""
    needed = _NEEDS.get(pattern)
    return needed is not None and needed.search(text) is None


def _list_assignments(text: str):
    """The matches ``_LIST_ASSIGN.finditer(text)`` gives, tried only where one can start.

    A match starts at the name or at the quote before it, and the name holds
    "locale" or "lang", so only the starts of words with one of them are
    tried. Fix for a slow settings check: ``finditer`` tried the pattern at
    every character of every file.
    """
    end = 0         # Where the last match ended; a later one may not start before it.
    done = -1       # Start of the word tried last: a word is tried once.
    for hit in _LIST_WORD.finditer(text):
        start = hit.start()
        # Back to the first character of the word that holds the hit.
        while start and (text[start - 1].isalnum() or text[start - 1] == "_"):
            start -= 1
        if start == done:
            continue
        done = start
        quoted = start > 0 and text[start - 1] in "\"'"
        # The earlier position first, as a left-to-right search would find it.
        for position in (start - 1, start) if quoted else (start,):
            if position < end:
                continue
            match = _LIST_ASSIGN.match(text, position)
            if match is not None:
                end = match.end()
                yield match
                break


def _always(_root: Path) -> bool:
    """Text rules apply to every project; a project without matches yields nothing."""
    return True


def _line_of(text: str, index: int) -> int:
    """1-based line number of character *index* in *text*."""
    return text.count("\n", 0, index) + 1


def _text_files(root: Path):
    """(relative path, text) for non-test source and config files under *root*, comments blanked.

    Comments and Python docstrings are blanked (files.code_text) so a list
    quoted in prose is not configuration; line numbers are unchanged.
    """
    for name, path, _text in files.code_files(root, _LIST_SUFFIXES):
        yield name, files.code_text(path)


def _body(text: str, open_index: int) -> str | None:
    """Text inside the bracket at *open_index* up to its matching close, or None when unclosed.

    Quotes are skipped so a bracket inside a string does not count.
    """
    pairs = {"[": "]", "(": ")", "{": "}"}
    stack = [pairs[text[open_index]]]
    i = open_index + 1
    limit = min(len(text), open_index + 1 + _MAX_BODY)
    while i < limit:
        c = text[i]
        if c in "\"'":
            # Skip the string (one line at most) so its brackets are ignored.
            end = text.find(c, i + 1)
            newline = text.find("\n", i + 1)
            i = (end if end != -1 and (newline == -1 or end < newline) else i) + 1
            continue
        if c in pairs:
            stack.append(pairs[c])
        elif stack and c == stack[-1]:
            stack.pop()
            # The opening bracket is closed: the literal ends here.
            if not stack:
                return text[open_index + 1:i]
        i += 1
    return None


def _literal_tags(opening: str, body: str, bare_keys: bool = False) -> list[str] | None:
    """Locale candidates of one literal: list items, or a map's keys; None for per-locale data.

    A map whose values are numbers (``"ara": 42``, ``"de": 3``) is data about
    each locale (a share, a count), not a list of targets. Fix: such maps in
    country data files and report files were read as locale lists. With
    *bare_keys* (TS/JS), unquoted keys count too (_BARE_KEY).
    """
    entries = _MAP_KEY.findall(body) if opening == "{" else []
    # TS/JS object keys may be unquoted; they are entries like the quoted ones.
    if opening == "{" and bare_keys:
        entries += _BARE_KEY.findall(body)
    # Not a map (a list, a tuple or a set): every quoted item is a candidate.
    if not entries:
        return files.QUOTED.findall(body)
    # Numeric values mean the map measures locales; it does not list them.
    if all(value.isdigit() or value in "-." for _key, value in entries):
        return None
    return [key for key, _value in entries]


def _record_names(bodies: dict[tuple[str, str], list[str]]) -> set[tuple[str, str]]:
    """(path, name) pairs assigned many different literals in one file: fields of repeated records.

    Fix for country, contact and currency data ("languages" per country,
    ``locales:`` per CurrencyModel) that made thousands of disagreement
    findings: a target list is written once per file, while a record field
    repeats with a different value per record. Every assignment counts here,
    including ones too short to compare, so a data file with one long entry
    among many short ones is still recognized.
    """
    # Repeated identical copies stay: they are a hand-copied list, still compared.
    return {key for key, values in bodies.items() if len(values) >= _RECORD_REPEAT and len(set(values)) > 1}


def locale_lists(root: Path) -> list[tuple[str, int, str, frozenset[str]]]:
    """Every locale list literal: (path, line, name, normalized tags without English).

    Tags are lowercased with ``_`` as ``-`` so ``pt_BR`` and ``pt-br`` agree;
    ``en`` and ``en-*`` are dropped because some lists include the source
    language and some do not, which is not a disagreement about targets.
    Map literals contribute their keys; record fields and per-locale data
    maps are left out (_literal_tags, _record_names).
    """
    found = []
    bodies: dict[tuple[str, str], list[str]] = {}
    for name, text in _text_files(root):
        for match in _list_assignments(text):
            body = _body(text, match.end() - 1)
            # Every assignment of the name is recorded for the repeated-record test.
            bodies.setdefault((name, match.group(1).lower()), []).append(body or "")
            # A subset list (script groups, skip lists) is not a target list.
            if _SUBSET_NAME.search(match.group(1)):
                continue
            # An unclosed or overlong literal cannot be read as a list.
            if body is None:
                continue
            items = _literal_tags(text[match.end() - 1], body,
                                  bare_keys=Path(name).suffix.lower() in _BARE_KEY_SUFFIXES)
            # A map of numbers is per-locale data, not a list.
            if items is None:
                continue
            tags = [item for item in items if item.lower() not in _NOT_LOCALES]
            # Only lists made of locale tags, long enough to compare.
            if len(tags) < _MIN_LIST or not all(_TAG.match(tag) for tag in tags):
                continue
            normalized = frozenset(tag for tag in (t.lower().replace("_", "-") for t in tags)
                                   if tag != "en" and not tag.startswith("en-"))
            found.append((name, _line_of(text, match.start()), match.group(1), normalized))
    records = _record_names(bodies)
    return [item for item in found if (item[0], item[2].lower()) not in records]


def _lists_names(line: str) -> bool:
    """True when *line* lists files for their names, not only to test or count them."""
    return any(not _PROBE_PREFIX.search(line[:match.start()]) for match in _LISTS_DIR.finditer(line))


def _check_from_disk(root: Path) -> list[ConfigFinding]:
    """A locale-file listing in a file that never names an expected locale list."""
    out = []
    for name, path, text in files.code_files(root):
        # A file holding an expected list can compare disk against it.
        if _EXPECTED_LIST.search(text):
            continue
        # A line can only list files when the file's code does somewhere.
        if not _LISTS_DIR.search(files.code_text(path)):
            continue
        for number, line in files.code_lines(path):
            if _lists_names(line) and _LOCALE_WORD.search(line):
                out.append(finding(FROM_DISK, f"{name}:{number}",
                                   "Locales come from the files on disk with no expected list, so a "
                                   "deleted or never-created locale passes"))
                break
    return out


def _catalog_locales(root: Path) -> frozenset[str]:
    """Target locales of the project's catalog files (``app_de.arb``, ``bundle.l10n.de.json``), normalized.

    Read from file names by the same detection ``projects add`` uses, so the
    set is what the project ships, independent of any list in its code.
    Empty when no catalog set is detected (HTML TM, data-only projects).
    """
    found = detect.kept(files.detected(root))
    tags = (tag.lower().replace("_", "-") for item in found for tag in item.locales)
    return frozenset(tag for tag in tags if tag != "en" and not tag.startswith("en-"))


def _shares_targets(tags: frozenset[str], anchor: frozenset[str]) -> bool:
    """True when *tags* and *anchor* share at least _MIN_SHARE of each (a copy of the target list)."""
    common = len(tags & anchor)
    return common >= _MIN_SHARE * len(tags) and common >= _MIN_SHARE * len(anchor)


def _marked_subsets(root: Path) -> set[tuple[str, int]]:
    """(path, line) of every list line a ``l10n: subset`` comment covers (its own line and the next).

    Read from the raw text because _text_files blanks comments; line numbers match those of
    locale_lists, which are computed on the blanked text of the same file.
    """
    marked: set[tuple[str, int]] = set()
    for name, _path, text in files.code_files(root, _LIST_SUFFIXES):
        for number, line in enumerate(text.splitlines(), start=1):
            if _SUBSET_MARKER.search(line):
                # A trailing comment covers its own line; a comment above covers the next one.
                marked.update({(name, number), (name, number + 1)})
    return marked


def _check_lists_disagree(root: Path) -> list[ConfigFinding]:
    """Locale lists whose target sets differ from the most common set in the project.

    Only lists that are copies of the target list are compared: each must
    share most of its tags with the project's catalog locales, or, with no
    catalogs detected, with the most common list (_shares_targets). Fix for
    data lists (a service's supported languages, linguistic groups) that
    made most of the notes.
    """
    lists = [item for item in locale_lists(root) if item[3]]
    # One list (or none) cannot disagree with anything.
    if len(lists) < 2:
        return []
    counts = Counter(item[3] for item in lists)
    shipped = _catalog_locales(root)
    # The shipped catalogs are the best sign of the target list; with none, the most common list.
    anchor = shipped or max(counts, key=lambda s: (counts[s], len(s)))
    lists = [item for item in lists if _shares_targets(item[3], anchor)]
    # After data lists are dropped, one list cannot disagree with anything.
    if len(lists) < 2:
        return []
    counts = Counter(item[3] for item in lists)
    # Reference: the set most lists hold; ties go to the set closest to the
    # shipped catalogs, then to the larger set. Fix: with every list unique,
    # the largest one (a list with one extra locale) was the reference and
    # the list matching the catalogs was reported against it.
    reference = max(counts, key=lambda s: (counts[s], len(s & shipped) - len(s ^ shipped) if shipped else 0, len(s)))
    out = []
    marked = _marked_subsets(root)
    for path, line, var, tags in lists:
        # Lists equal to the reference agree.
        if tags == reference:
            continue
        # Fix: a list declared a deliberate subset stays silent while it holds only reference
        # locales; an extra tag is still a mistake, so it still fires.
        if (path, line) in marked and tags < reference:
            continue
        missing = ", ".join(sorted(reference - tags)) or "none"
        extra = ", ".join(sorted(tags - reference)) or "none"
        out.append(finding(LISTS_DISAGREE, f"{path}:{line}",
                           f"{var} differs from the {len(reference)}-locale list used in {counts[reference]} "
                           f"place(s): missing {missing}; extra {extra}"))
    return out


def _check_pattern(rule: Rule, pattern: re.Pattern[str], detail: str, root: Path) -> list[ConfigFinding]:
    """One finding per non-comment line of a source or config file that *pattern* matches."""
    out = []
    for name, text in _text_files(root):
        # No line of this file can match.
        if _cannot_match(pattern, text):
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            # The pattern first: both tests are pure, and the one C-level search rules out almost
            # every line before the slower comment test runs (fix for a slow settings check).
            if pattern.search(line) and not files.is_comment(line):
                out.append(finding(rule, f"{name}:{number}", detail))
    return out


def _check_pt(root: Path) -> list[ConfigFinding]:
    """``pt`` labeled "Portuguese" in a file that names no Portuguese variant."""
    found = _check_pattern(PT_NO_VARIANT, _PT_PLAIN,
                           "pt is labeled 'Portuguese' with no variant; the model and the runtime may "
                           "disagree on pt-BR or pt-PT", root)
    # A table that names a variant itself distinguishes them (see _PT_VARIANT).
    return [item for item in found
            if not _PT_VARIANT.search(files.code_text(root / item.evidence.rsplit(":", 1)[0]))]


def _check_zh_bare(root: Path) -> list[ConfigFinding]:
    """Bare ``zh`` mapped to a Simplified locale in a file that names no Traditional tag.

    Fix for a missed case (contacts: ``'zh': Locale('zh', 'CN')``): a lookup by
    language code then sends zh-TW and zh-HK users to Simplified, and the
    old patterns needed a Traditional tag literal on the line.
    """
    out = []
    for name, text in _text_files(root):
        # No line of this file can match.
        if _cannot_match(_ZH_BARE_SIMPLIFIED, text):
            continue
        # A file that maps a Traditional tag itself resolves Chinese by region or script.
        if _ZH_TRADITIONAL_TAG.search(text):
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if _ZH_BARE_SIMPLIFIED.search(line):
                out.append(finding(ZH_TO_SIMPLIFIED, f"{name}:{number}",
                                   "zh is mapped to Simplified Chinese and no Traditional tag is mapped, "
                                   "so zh-TW and zh-HK resolve to Simplified"))
    return out


def _detector_regions(lines: list[str], index: int) -> tuple[set[str], int]:
    """Traditional regions tested by the detector starting on line *index*, and its last line index.

    A detector is a run of test lines (_TEST_OP) holding marker literals
    (_ZH_MARKER), at most _DETECTOR_GAP lines apart, so a condition split
    over lines (``contains('hant') ||\\n contains('-tw') ||\\n ...``) is one.
    """
    regions: set[str] = set()
    last = index
    i = index
    while i < len(lines) and i <= last + _DETECTOR_GAP:
        line = lines[i]
        markers = _ZH_MARKER.findall(line) if _TEST_OP.search(line) else []
        # A test of a Traditional marker extends the detector.
        if markers:
            regions.update(marker.lower() for marker in markers)
            last = i
        i += 1
    return regions & set(_TRADITIONAL_REGIONS), last


def _check_zh_detector(root: Path) -> list[ConfigFinding]:
    """Function logic that sends Chinese to Simplified unless the tag names some Traditional regions.

    Fix for a missed case (drift advisor #24): three normalizers test
    ``hant``, ``-tw`` and ``-hk``, return ``zh-tw`` when one matches and
    ``zh-cn`` otherwise, so ``zh-MO`` (Macau, Traditional) gets Simplified.
    No tag maps Traditional to Simplified on one line, so the line patterns
    missed it. A detector is reported when it tests at least one Traditional
    region but not all three (tw, hk, mo), a Traditional result follows it
    and a Simplified fallback comes after.
    """
    out = []
    for name, text in _text_files(root):
        # A detector needs a Traditional marker literal; a file without one has no detector.
        if not _ZH_MARKER.search(text):
            continue
        lines = text.splitlines()
        index = 0
        while index < len(lines):
            line = lines[index]
            # A detector starts on a test line with a Traditional marker literal.
            if not (_TEST_OP.search(line) and _ZH_MARKER.search(line)):
                index += 1
                continue
            regions, last = _detector_regions(lines, index)
            # The result is read after the detector, so the tested literal ('zh-tw' in
            # ``tl in {"zh-tw", "zh-hant"}``) is not taken for the Traditional result.
            result = "\n".join(lines[last + 1:last + 1 + _RESULT_LINES])
            fallback = "\n".join(lines[last + 1:last + 1 + _FALLBACK_LINES])
            missing = [region for region in _TRADITIONAL_REGIONS if region not in regions]
            # Only an incomplete region test that picks Traditional, then falls back to Simplified.
            if (regions and missing and _ZH_TRADITIONAL_RESULT.search(result)
                    and _ZH_SIMPLIFIED_RESULT.search(fallback)):
                tags = ", ".join(f"zh-{region.upper()}" for region in missing)
                # Verb agrees with the number of missing regions.
                verb = "falls" if len(missing) == 1 else "fall"
                out.append(finding(ZH_TO_SIMPLIFIED, f"{name}:{index + 1}",
                                   f"Traditional Chinese is detected by {', '.join(sorted(regions))} only; "
                                   f"{tags} {verb} back to Simplified"))
            index = last + 1
    return out


def _check_zh_language_only(root: Path) -> list[ConfigFinding]:
    """Flutter locale resolution by language code alone in a project that ships only Simplified Chinese.

    Fix for a missed case (jupiter-tablet J12): ``_supportedFor`` matches
    ``s.languageCode == code`` against the device languages, so a zh-TW or
    zh-Hant tablet gets the only Chinese catalog, Simplified. Reported only
    when the project's catalogs hold Chinese and no Traditional catalog, and
    the file names no Traditional tag and never reads a script or region
    code itself (then it resolves Traditional on purpose).
    """
    shipped = _catalog_locales(root)
    # Without a Simplified-only Chinese catalog, matching by language cannot pick the wrong script.
    if not any(_SIMPLIFIED_CATALOG.match(tag) for tag in shipped) or any(
            _TRADITIONAL_CATALOG.match(tag) for tag in shipped):
        return []
    out = []
    for name, text in _text_files(root):
        # Flutter's Locale.languageCode is Dart; supported-locale matching names the supported list.
        if not name.endswith(".dart") or "supported" not in text.lower():
            continue
        # _LANGUAGE_ONLY_MATCH reads "languageCode"; without it no line can match.
        if "languageCode" not in text:
            continue
        # A file that names a Traditional tag or reads script/region codes resolves Chinese itself.
        if _ZH_TRADITIONAL_TAG.search(text) or _SCRIPT_OR_REGION.search(text):
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if _LANGUAGE_ONLY_MATCH.search(line):
                out.append(finding(ZH_TO_SIMPLIFIED, f"{name}:{number}",
                                   "Locale matched by language code only and the only Chinese catalog is "
                                   "Simplified, so zh-TW and zh-Hant devices get Simplified"))
                # One note per file: every match in it has the same cause.
                break
    return out


def _check_zh(root: Path) -> list[ConfigFinding]:
    """A Traditional Chinese tag mapped to Simplified Chinese, or bare zh mapped to Simplified only.

    Also function logic that falls back to Simplified: an incomplete
    Traditional detector (_check_zh_detector) and Flutter matching by
    language code alone (_check_zh_language_only). A location reported by
    one form is not reported again by a later one.
    """
    out = (_check_pattern(ZH_TO_SIMPLIFIED, _ZH_TO_SIMPLIFIED,
                          "Traditional Chinese tag mapped to a Simplified Chinese tag", root)
           + _check_pattern(ZH_TO_SIMPLIFIED, _ZH_SIMPLIFIED_LABEL,
                            "Traditional Chinese tag labeled as Simplified Chinese", root)
           + _check_zh_bare(root) + _check_zh_detector(root))
    # A file already reported (bare zh map) needs no second note for its language-only fallback.
    reported = {found.evidence.rsplit(":", 1)[0] for found in out}
    out += [found for found in _check_zh_language_only(root) if found.evidence.rsplit(":", 1)[0] not in reported]
    return out


FROM_DISK = Rule(
    rule_id="locales.discovered_from_disk", severity="low",
    summary="Locale list discovered from disk with no expected list",
    applies=_always, check=_check_from_disk,
    audit_refs={"saropa_workspace": "saropa_workspace #11", "saropa-log-capture": "saropa-log-capture #16",
                "saropa_drift_advisor": "saropa_drift_advisor (manifest audit)"})

LISTS_DISAGREE = Rule(
    rule_id="locales.lists_disagree", severity="medium",
    summary="Locale lists in one project disagree",
    applies=_always, check=_check_lists_disagree,
    audit_refs={"saropa.com": "saropa.com #17", "jupiter-tablet": "jupiter-tablet J10",
                "saropa_drift_advisor": "saropa_drift_advisor (consistent: list hand-copied in 6+ places)"})

PT_NO_VARIANT = Rule(
    rule_id="locales.pt_without_variant", severity="low",
    summary="pt labeled Portuguese with no variant",
    applies=_always, check=_check_pt,
    audit_refs={"saropa_lints": "saropa_lints #9", "contacts": "contacts #9", "jupiter-tablet": "jupiter-tablet J13"})

ZH_TO_SIMPLIFIED = Rule(
    rule_id="locales.zh_traditional_to_simplified", severity="medium",
    summary="Traditional Chinese mapped to Simplified",
    applies=_always, check=_check_zh,
    audit_refs={"saropa_lints": "saropa_lints #8", "jupiter-tablet": "jupiter-tablet J12",
                "saropa_drift_advisor": "saropa_drift_advisor #24"})

RULES = [FROM_DISK, LISTS_DISAGREE, PT_NO_VARIANT, ZH_TO_SIMPLIFIED]
