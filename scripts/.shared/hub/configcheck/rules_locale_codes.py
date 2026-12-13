"""Locale-code rules: legacy language codes, platform locale folders that disagree with the catalogs (C04).

Source: the 2026-11-30 error-type report, type C04 (inconsistent, legacy or
unchecked language codes; plan ``plans/history/2026.12/2026.12.13/detect_missed_error_types.md``,
Part 1 check 2):

* ``locales.legacy_code``: a catalog file or a locale list uses a withdrawn
  tag (``iw`` for Hebrew, ``in`` for Indonesian, ``ji`` for Yiddish, ``zh-CHS``
  and ``zh-CHT`` for Chinese) or ``no`` where Norwegian Bokmål (``nb``) is
  meant. Platforms, engines and translation services resolve these
  differently, so the language a user gets depends on the tool.
* ``locales.platform_codes_disagree``: iOS ``<tag>.lproj`` folders and
  Android ``values-<qualifier>`` folders compared with the catalog tags,
  after the platforms' own spellings are normalized (``zh-rCN``,
  ``b+zh+Hans``, ``zh-Hans``). A platform locale with no catalog, or a
  catalog with no platform locale, is one note each.

Not built (plan): a check that a ``--locales`` argument is validated;
telling validation code apart from other code gives more false hits than real ones.
"""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from hub.configcheck import files
from hub.configcheck.rules_locales import (_LIST_SUFFIXES, _MIN_LIST, _SUBSET_NAME, _body, _catalog_locales,
                                           _line_of, _list_assignments, _literal_tags)
from hub.configcheck.runner import ConfigFinding, Rule, finding

# Withdrawn or ambiguous tag (lower case, "-" separators) -> the tag to use instead.
LEGACY = {"iw": "he", "in": "id", "ji": "yi", "jw": "jv", "zh-chs": "zh-Hans", "zh-cht": "zh-Hant",
          "no": "nb (Norwegian Bokmål) or nn (Nynorsk)"}
# The language-part swaps of LEGACY (iw -> he, no -> nb), derived so the codes are written once.
_LANGUAGE_SWAP = {old: new.split(" ", 1)[0] for old, new in LEGACY.items() if "-" not in old}
# A locale-list item: a tag shape loose enough to hold the legacy Chinese forms (zh-CHS).
_LOOSE_TAG = re.compile(r"^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*$")
# Platform folders: iOS/macOS <tag>.lproj and Android res/values-<qualifier>.
_LPROJ = re.compile(r"^(?P<tag>[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*)\.lproj$")
_VALUES = re.compile(r"^values-(?P<q>.+)$")
# Android qualifiers: language, optional -r region (values-pt-rBR), or BCP 47 b+ form (values-b+zh+Hans).
_ANDROID_LANG = re.compile(r"^(?P<lang>[a-z]{2,3})(?:-r(?P<region>[A-Z]{2}|\d{3}))?(?:-|$)")
# Platform-only folders that are not a locale: iOS Base and the source language.
_NOT_TARGETS = frozenset({"base", "en"})
# Files that make a values-* folder a strings folder (a values-night folder holds colors).
_ANDROID_STRINGS = ("strings.xml",)
# Chinese folds by script: Simplified for cn, sg and Hans; Traditional for tw, hk, mo and Hant.
_SIMPLIFIED = frozenset({"cn", "sg", "hans", "chs"})
_TRADITIONAL = frozenset({"tw", "hk", "mo", "hant", "cht"})


def _always(_root: Path) -> bool:
    """These rules apply to every project; a project without catalogs or lists yields nothing."""
    return True


def normalize(tag: str) -> str:
    """One comparable spelling of a tag: lower case, "-" separators, legacy codes replaced, Chinese by script."""
    parts = tag.replace("_", "-").lower().split("-")
    whole = "-".join(parts)
    if whole in ("zh-chs", "zh-cht"):
        return "zh-hans" if whole == "zh-chs" else "zh-hant"
    language = _LANGUAGE_SWAP.get(parts[0], parts[0])
    if language == "zh":
        # zh alone is Simplified in every platform default; any Traditional marker wins.
        return "zh-hant" if _TRADITIONAL & set(parts[1:]) else "zh-hans"
    return "-".join([language, *parts[1:]])


def _legacy_of(tag: str) -> str | None:
    """The tag to use instead of *tag*, when *tag* is withdrawn or ambiguous; else None."""
    lower = tag.replace("_", "-").lower()
    if lower in LEGACY:
        return LEGACY[lower]
    # A region form of a withdrawn language (iw-IL, in-ID) is withdrawn too.
    language = lower.split("-", 1)[0]
    return LEGACY[language] if language in _LANGUAGE_SWAP else None


def _check_legacy(root: Path) -> list[ConfigFinding]:
    """Withdrawn or ambiguous tags in catalog file names and in locale lists in code and settings."""
    out: list[ConfigFinding] = []
    for item in files.detected(root):
        for file_tag in item.locales.values():
            modern = _legacy_of(file_tag)
            if modern:
                path = item.pattern.replace("{file_tag}", file_tag)
                out.append(finding(LEGACY_CODE, path,
                                   f"catalog uses the withdrawn or ambiguous code '{file_tag}'; use {modern}"))
    for name, path, _raw in files.code_files(root, _LIST_SUFFIXES):
        text = files.code_text(path)
        for match in _list_assignments(text):
            # Subset lists (skip lists, script groups) still name real tags, so they are read too;
            # only a list that is not made of tags is passed over.
            body = _body(text, match.end() - 1)
            if body is None:
                continue
            items = _literal_tags(text[match.end() - 1], body)
            if items is None or len(items) < _MIN_LIST or not all(_LOOSE_TAG.match(i) for i in items):
                continue
            for tag in dict.fromkeys(items):
                modern = _legacy_of(tag)
                # "no" in a list of exclusions can mean the word, not Norwegian; such lists are left out.
                if modern and not (tag.lower() == "no" and _SUBSET_NAME.search(match.group(1))):
                    out.append(finding(LEGACY_CODE, f"{name}:{_line_of(text, match.start())}",
                                       f"locale list '{match.group(1)}' uses the withdrawn or ambiguous code "
                                       f"'{tag}'; use {modern}"))
    return out


def _platform_locales(root: Path) -> dict[str, dict[str, str]]:
    """{platform: {normalized tag: folder}} for iOS/macOS .lproj folders and Android values-* folders."""
    found: dict[str, dict[str, str]] = {"iOS": {}, "Android": {}}
    for path in files.walk(root, frozenset({".strings", ".stringsdict", ".xml"})):
        folder = path.parent
        rel = files.rel(root, folder)
        lproj = _LPROJ.match(folder.name)
        if lproj and path.suffix in (".strings", ".stringsdict"):
            tag = normalize(lproj.group("tag"))
            if tag.split("-", 1)[0] not in _NOT_TARGETS:
                found["iOS"].setdefault(tag, rel)
            continue
        values = _VALUES.match(folder.name)
        # Only a values-* folder of an Android res folder that holds the app's strings.
        if values and path.name in _ANDROID_STRINGS and folder.parent.name == "res":
            tag = _android_tag(values.group("q"))
            if tag and tag.split("-", 1)[0] not in _NOT_TARGETS:
                found["Android"].setdefault(tag, rel)
    return found


def _android_tag(qualifier: str) -> str | None:
    """The normalized tag of an Android values qualifier, or None for a non-locale qualifier (night, v21)."""
    if qualifier.startswith("b+"):
        # BCP 47 form: b+sr+Latn, b+es+419.
        return normalize("-".join(qualifier[2:].split("+")))
    match = _ANDROID_LANG.match(qualifier)
    # values-night, values-v21, values-land: not a language (two or three lower-case letters first).
    if not match or qualifier.split("-", 1)[0] in ("night", "land", "port", "notnight"):
        return None
    region = match.group("region")
    return normalize(match.group("lang") + (f"-{region}" if region else ""))


def _covers(tag: str, others: set[str]) -> bool:
    """True when *tag* matches one of *others*: the same tag, or the same language where one side is bare."""
    if tag in others:
        return True
    language = tag.split("-", 1)[0]
    # A bare language on one side (pt) is taken to mean the region form on the other (pt-br).
    return any(other.split("-", 1)[0] == language and ("-" not in other or "-" not in tag) for other in others)


def _check_platform_codes(root: Path) -> list[ConfigFinding]:
    """iOS and Android locale folders compared with the catalog tags, after normalizing both."""
    catalogs = {normalize(tag) for tag in _catalog_locales(root)}
    # No catalogs to compare with: the project's languages are unknown here.
    if not catalogs:
        return []
    out: list[ConfigFinding] = []
    for platform, tags in _platform_locales(root).items():
        # A platform with no locale folders declares languages elsewhere (Info.plist, localeConfig).
        if not tags:
            continue
        base = str(PurePosixPath(next(iter(tags.values()))).parent)
        for tag, folder in sorted(tags.items()):
            if not _covers(tag, catalogs):
                out.append(finding(PLATFORM_CODES, folder,
                                   f"{platform} has a '{tag}' locale folder, but no catalog has that language"))
        for tag in sorted(catalogs):
            if not _covers(tag, set(tags)):
                out.append(finding(PLATFORM_CODES, base,
                                   f"catalog language '{tag}' has no {platform} locale folder, so the app does "
                                   f"not offer it there"))
    return out


LEGACY_CODE = Rule(
    rule_id="locales.legacy_code", severity="medium",
    summary="Withdrawn or ambiguous language code (iw, in, ji, no, zh-CHS, zh-CHT)",
    applies=_always, check=_check_legacy)

PLATFORM_CODES = Rule(
    rule_id="locales.platform_codes_disagree", severity="medium",
    summary="iOS or Android locale folders disagree with the catalog languages",
    applies=_always, check=_check_platform_codes)

RULES = [LEGACY_CODE, PLATFORM_CODES]
