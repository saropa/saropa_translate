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

# Source files plus the config formats that hold locale lists (l10n.yaml,
# package.json fields, settings JSON).
_LIST_SUFFIXES = files.CODE_SUFFIXES | {".json", ".yaml", ".yml"}

# A folder listing call, in Python, Node, Dart and PowerShell. Each name must
# end at a word boundary and be called. Fix: "glob" with no boundary and an
# optional "(" matched globalState, globPinned and global:: (TS, C#, jQuery).
_LISTS_DIR = re.compile(r"\b(?:r?glob(?:Sync)?|glob\.sync|iglob|listdir|scandir|iterdir|readdirSync|readdir)"
                        r"\s*\(|\bGet-ChildItem\b|Directory\([^)]*\)\.list")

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

# Shortest list compared: two-entry lists are usually examples or pairs.
_MIN_LIST = 3

# ``pt`` mapped to the plain name "Portuguese" (a prompt label or a picker).
_PT_PLAIN = re.compile(r"""(?:^|[\s{(\[,])["']?pt["']?\s*(?::|=>|=|,)\s*["']Portuguese["']""",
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


def _literal_tags(opening: str, body: str) -> list[str] | None:
    """Locale candidates of one literal: list items, or a map's keys; None for per-locale data.

    A map whose values are numbers (``"ara": 42``, ``"de": 3``) is data about
    each locale (a share, a count), not a list of targets. Fix: such maps in
    country data files and report files were read as locale lists.
    """
    entries = _MAP_KEY.findall(body) if opening == "{" else []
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
        for match in _LIST_ASSIGN.finditer(text):
            body = _body(text, match.end() - 1)
            # Every assignment of the name is recorded for the repeated-record test.
            bodies.setdefault((name, match.group(1).lower()), []).append(body or "")
            # A subset list (script groups, skip lists) is not a target list.
            if _SUBSET_NAME.search(match.group(1)):
                continue
            # An unclosed or overlong literal cannot be read as a list.
            if body is None:
                continue
            items = _literal_tags(text[match.end() - 1], body)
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


def _check_from_disk(root: Path) -> list[ConfigFinding]:
    """A locale-file listing in a file that never names an expected locale list."""
    out = []
    for name, path, text in files.code_files(root):
        # A file holding an expected list can compare disk against it.
        if _EXPECTED_LIST.search(text):
            continue
        for number, line in files.code_lines(path):
            if _LISTS_DIR.search(line) and _LOCALE_WORD.search(line):
                out.append(finding(FROM_DISK, f"{name}:{number}",
                                   "Locales come from the files on disk with no expected list, so a "
                                   "deleted or never-created locale passes"))
                break
    return out


def _check_lists_disagree(root: Path) -> list[ConfigFinding]:
    """Locale lists whose target sets differ from the most common set in the project."""
    lists = [item for item in locale_lists(root) if item[3]]
    # One list (or none) cannot disagree with anything.
    if len(lists) < 2:
        return []
    counts = Counter(item[3] for item in lists)
    # Reference: the set most lists hold; ties go to the larger set.
    reference = max(counts, key=lambda s: (counts[s], len(s)))
    out = []
    for path, line, var, tags in lists:
        # Lists equal to the reference agree.
        if tags == reference:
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
        for number, line in enumerate(text.splitlines(), start=1):
            if not files.is_comment(line) and pattern.search(line):
                out.append(finding(rule, f"{name}:{number}", detail))
    return out


def _check_pt(root: Path) -> list[ConfigFinding]:
    """``pt`` labeled "Portuguese" with no variant."""
    return _check_pattern(PT_NO_VARIANT, _PT_PLAIN,
                          "pt is labeled 'Portuguese' with no variant; the model and the runtime may "
                          "disagree on pt-BR or pt-PT", root)


def _check_zh_bare(root: Path) -> list[ConfigFinding]:
    """Bare ``zh`` mapped to a Simplified locale in a file that names no Traditional tag.

    Fix for a missed case (contacts: ``'zh': Locale('zh', 'CN')``): a lookup by
    language code then sends zh-TW and zh-HK users to Simplified, and the
    old patterns needed a Traditional tag literal on the line.
    """
    out = []
    for name, text in _text_files(root):
        # A file that maps a Traditional tag itself resolves Chinese by region or script.
        if _ZH_TRADITIONAL_TAG.search(text):
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if _ZH_BARE_SIMPLIFIED.search(line):
                out.append(finding(ZH_TO_SIMPLIFIED, f"{name}:{number}",
                                   "zh is mapped to Simplified Chinese and no Traditional tag is mapped, "
                                   "so zh-TW and zh-HK resolve to Simplified"))
    return out


def _check_zh(root: Path) -> list[ConfigFinding]:
    """A Traditional Chinese tag mapped to Simplified Chinese, or bare zh mapped to Simplified only."""
    return (_check_pattern(ZH_TO_SIMPLIFIED, _ZH_TO_SIMPLIFIED,
                           "Traditional Chinese tag mapped to a Simplified Chinese tag", root)
            + _check_pattern(ZH_TO_SIMPLIFIED, _ZH_SIMPLIFIED_LABEL,
                             "Traditional Chinese tag labeled as Simplified Chinese", root)
            + _check_zh_bare(root))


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
