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

# A folder listing call, in Python, Node, Dart and PowerShell.
_LISTS_DIR = re.compile(r"\b(?:r?glob|iglob|listdir|scandir|iterdir|readdirSync|readdir|Get-ChildItem)\s*\(?|"
                        r"Directory\([^)]*\)\.list")

# Words that mark a listing as being about locale files.
_LOCALE_WORD = re.compile(r"l10n|locale|nls|i18n|\.arb\b|lang", re.IGNORECASE)

# Names of a configured, expected list; a file that has one compares against it.
_EXPECTED_LIST = re.compile(r"(?:expected|supported|target|configured|required)_?locales", re.IGNORECASE)

# An assignment of a bracketed literal to a name about locales or languages:
# ``LOCALES = [``, ``"locales": [``, ``const targetLanguages = [``,
# ``LOCALES: tuple[str, ...] = (``, ``frozenset({``. Group 1 is the name and
# group 2 the body up to the first closing bracket.
_LIST_ASSIGN = re.compile(
    r"""(?<!\w)["']?(\w*?(?:locales?|languages?|langs?)\w*)["']?\s*(?::\s*[^=\n\[(]*)?(?::|=)\s*"""
    r"""(?:const\s+)?(?:[\w.]+\()?\s*[\[({]([^\])}]{0,4000})[\])}]""",
    re.IGNORECASE)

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


def _always(_root: Path) -> bool:
    """Text rules apply to every project; a project without matches yields nothing."""
    return True


def _line_of(text: str, index: int) -> int:
    """1-based line number of character *index* in *text*."""
    return text.count("\n", 0, index) + 1


def _is_comment_at(text: str, index: int) -> bool:
    """True when the line holding *index* is a whole-line comment."""
    start = text.rfind("\n", 0, index) + 1
    end = text.find("\n", index)
    return files.is_comment(text[start:end if end != -1 else len(text)])


def _text_files(root: Path):
    """(relative path, text) for non-test source and config files under *root*."""
    for name, _path, text in files.code_files(root, _LIST_SUFFIXES):
        yield name, text


def locale_lists(root: Path) -> list[tuple[str, int, str, frozenset[str]]]:
    """Every locale list literal: (path, line, name, normalized tags without English).

    Tags are lowercased with ``_`` as ``-`` so ``pt_BR`` and ``pt-br`` agree;
    ``en`` and ``en-*`` are dropped because some lists include the source
    language and some do not, which is not a disagreement about targets.
    """
    found = []
    for name, text in _text_files(root):
        for match in _LIST_ASSIGN.finditer(text):
            # A commented-out list is not configuration; a subset list is not a target list.
            if _is_comment_at(text, match.start()) or _SUBSET_NAME.search(match.group(1)):
                continue
            items = files.QUOTED.findall(match.group(2))
            tags = [item for item in items if item.lower() not in _NOT_LOCALES]
            # Only lists made of locale tags, long enough to compare.
            if len(tags) < _MIN_LIST or not all(_TAG.match(tag) for tag in tags):
                continue
            normalized = frozenset(tag for tag in (t.lower().replace("_", "-") for t in tags)
                                   if tag != "en" and not tag.startswith("en-"))
            found.append((name, _line_of(text, match.start()), match.group(1), normalized))
    return found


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


def _check_zh(root: Path) -> list[ConfigFinding]:
    """A Traditional Chinese tag mapped to Simplified Chinese."""
    return (_check_pattern(ZH_TO_SIMPLIFIED, _ZH_TO_SIMPLIFIED,
                           "Traditional Chinese tag mapped to a Simplified Chinese tag", root)
            + _check_pattern(ZH_TO_SIMPLIFIED, _ZH_SIMPLIFIED_LABEL,
                             "Traditional Chinese tag labeled as Simplified Chinese", root))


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
