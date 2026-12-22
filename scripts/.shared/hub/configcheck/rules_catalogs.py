"""Catalog and platform rules: Flutter ARB templates, iOS/Android locale declarations, .NET resx (QA queue links).

Source: the 2026-11-29 config audit findings filed in ``bugs/qa_queue/``
whose problem is a fact about committed files, so a read-only rule can say
both "still there" and "gone":

* ARB template keys without ``@key`` metadata or without a description
  (saropa_kykto K4, saropa_radiance_vector R1), and an empty template value
  nothing marks as intentional (saropa_kykto K4).
* ``l10n.yaml`` without ``untranslated-messages-file`` (saropa_kykto K3,
  saropa_radiance_vector R3): ``flutter gen-l10n`` then reports no missing
  keys for any locale.
* A Flutter app with several ARB locales whose iOS ``Info.plist`` has no
  ``CFBundleLocalizations`` (contacts #12) or whose Android manifest has no
  ``localeConfig`` and whose Gradle file does not generate one (contacts #13).
* Empty values in default ASP.NET global resources (web.app.dotnet N4).
* An English ARB text with a count placeholder and no ICU plural (error
  type A17, 2026-11-30 report): "{count} files" reads "1 files" in English
  and cannot take the plural forms other languages need.

A file a rule must judge but cannot read or parse is itself a finding: a
rule that ran must never pass on a file it did not see, because the QA
engine closes a report when its rule ran and found nothing.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path

from hub.configcheck import files
from hub.configcheck.runner import ConfigFinding, Rule, finding
from hub.spans import SpanParseError, parse
from hub.validate.icu import selector_overlaps

L10N_YAML = "l10n.yaml"
# flutter gen-l10n defaults when l10n.yaml leaves a setting out.
DEFAULT_ARB_DIR = "lib/l10n"
DEFAULT_TEMPLATE = "app_en.arb"
# ARB templates are data, often far above files.MAX_BYTES (one has 130,000
# keys); this cap only guards against reading a runaway file.
ARB_MAX_BYTES = 64_000_000
# Key names shown in one finding; the count beside them stays exact.
SHOWN = 10

# "key: value" in l10n.yaml (flat YAML; comments and quotes stripped by the reader).
_YAML_LINE = re.compile(r"^(?P<k>[A-Za-z][\w-]*)\s*:\s*(?P<v>.*?)\s*$")
# An empty .resx value: <value />, <value></value> or only whitespace inside.
_RESX_EMPTY = re.compile(r"<value\s*/>|<value>\s*</value>")
# A culture-specific resx name (Pages.en-AU.resx, Pages.zh-CHS.resx).
_RESX_CULTURE = re.compile(r"\.[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")
# Words in an ARB description that mark an empty English value as deliberate.
_EMPTY_ON_PURPOSE = re.compile(r"\b(?:empty|blank|intentional(?:ly)?|on purpose)\b", re.IGNORECASE)


def _yaml_settings(text: str) -> dict[str, str]:
    """Flat ``key: value`` settings of an ``l10n.yaml`` (the file gen-l10n reads is flat)."""
    out = {}
    for raw in text.splitlines():
        # Whole-line comments and indented continuation lines carry no top-level setting.
        if raw.lstrip().startswith("#") or raw[:1].isspace():
            continue
        match = _YAML_LINE.match(raw.split(" #", 1)[0])
        if match:
            out[match.group("k")] = match.group("v").strip().strip("'\"")
    return out


def _l10n_configs(root: Path) -> Iterator[tuple[Path, str, dict[str, str]]]:
    """(path, text, settings) of each readable ``l10n.yaml`` outside test folders."""
    for path in files.walk(root, frozenset({".yaml"})):
        # Fixture apps in test folders are not the project's configuration.
        if path.name != L10N_YAML or files.is_test_path(files.rel(root, path)):
            continue
        text = files.read_text(path)
        if text is not None:
            yield path, text, _yaml_settings(text)


def _has_l10n_yaml(root: Path) -> bool:
    """Flutter gen-l10n rules apply only where an ``l10n.yaml`` exists."""
    return any(True for _ in _l10n_configs(root))


def _arb_dir(config_path: Path, settings: dict[str, str]) -> Path:
    """The ARB folder an ``l10n.yaml`` names, relative to the app folder that holds it."""
    return config_path.parent / settings.get("arb-dir", DEFAULT_ARB_DIR)


def _read_arb(path: Path) -> tuple[dict | None, list[str], str | None]:
    """(parsed object, lines, problem) of an ARB file; problem is set when it cannot be judged."""
    try:
        # Size guard first; a protected name is never opened (credential ruling).
        if files.is_protected(path.name) or path.stat().st_size > ARB_MAX_BYTES:
            return None, [], "too large or protected to read"
        text = path.read_bytes().decode("utf-8", errors="replace").lstrip("﻿")
    except OSError as exc:
        return None, [], f"unreadable ({type(exc).__name__})"
    try:
        data = json.loads(text)
    except ValueError:
        return None, [], "not valid JSON"
    # An ARB file is one JSON object; anything else cannot hold messages.
    if not isinstance(data, dict):
        return None, [], "not a JSON object"
    return data, text.splitlines(), None


def _key_line(lines: list[str], key: str) -> int:
    """1-based line of ``"key":`` in an ARB file (1 when not found, e.g. a one-line file)."""
    needle = json.dumps(key) + ":"
    for number, line in enumerate(lines, start=1):
        # Compare without spaces before the colon, which formatters vary.
        if needle in line.replace('" :', '":'):
            return number
    return 1


def _templates(root: Path) -> Iterator[tuple[str, dict | None, list[str], str | None]]:
    """(relative path, parsed, lines, problem) of each template ARB the l10n.yaml files name."""
    for config, _text, settings in _l10n_configs(root):
        path = _arb_dir(config, settings) / settings.get("template-arb-file", DEFAULT_TEMPLATE)
        # A named template that does not exist is gen-l10n's own error, not a metadata gap.
        if not path.is_file():
            continue
        data, lines, problem = _read_arb(path)
        yield files.rel(root, path), data, lines, problem


def _messages(data: dict) -> list[str]:
    """Message keys of an ARB object, in file order (``@key`` metadata and ``@@locale`` excluded)."""
    return [k for k in data if not k.startswith("@")]


def _description(data: dict, key: str) -> str:
    """The ``@key.description`` text, or "" when the key has none."""
    meta = data.get("@" + key)
    return str(meta.get("description") or "").strip() if isinstance(meta, dict) else ""


def _names(keys: list[str]) -> str:
    """The first SHOWN key names, then "and N more"."""
    shown = ", ".join(keys[:SHOWN])
    rest = len(keys) - SHOWN
    # A long list is cut so one big catalog cannot flood the report.
    return shown + (f" and {rest} more" if rest > 0 else "")


def _check_no_metadata(root: Path) -> list[ConfigFinding]:
    """One finding per template ARB with message keys that have no ``@key`` entry at all."""
    out = []
    for rel, data, lines, problem in _templates(root):
        # A template this rule cannot read is not clean (module docstring).
        if problem:
            out.append(finding(NO_METADATA, rel, f"template ARB {problem}; metadata not checked"))
            continue
        bare = [k for k in _messages(data) if "@" + k not in data]
        if bare:
            out.append(finding(NO_METADATA, f"{rel}:{_key_line(lines, bare[0])}",
                               f"{len(bare)} of {len(_messages(data))} key(s) have no @metadata "
                               f"(no context, no do-not-translate marker): {_names(bare)}"))
    return out


def _check_no_description(root: Path) -> list[ConfigFinding]:
    """One finding per template ARB with message keys that have no description."""
    out = []
    for rel, data, lines, problem in _templates(root):
        # A template this rule cannot read is not clean (module docstring).
        if problem:
            out.append(finding(NO_DESCRIPTION, rel, f"template ARB {problem}; descriptions not checked"))
            continue
        bare = [k for k in _messages(data) if not _description(data, k)]
        if bare:
            out.append(finding(NO_DESCRIPTION, f"{rel}:{_key_line(lines, bare[0])}",
                               f"{len(bare)} of {len(_messages(data))} key(s) have no description, so a "
                               f"translator or model gets no context: {_names(bare)}"))
    return out


def _check_empty_value(root: Path) -> list[ConfigFinding]:
    """A template message whose English is empty and whose description does not say it is empty on purpose."""
    out = []
    for rel, data, lines, problem in _templates(root):
        # A template this rule cannot read is not clean (module docstring).
        if problem:
            out.append(finding(EMPTY_VALUE, rel, f"template ARB {problem}; values not checked"))
            continue
        for key in _messages(data):
            value = data[key]
            # Only a description that says the value is empty on purpose records
            # the decision; a plain description (saropa_kykto's "Subtitle shown
            # when ...") still leaves a translator guessing, which K4 reports.
            if isinstance(value, str) and not value.strip() and not _EMPTY_ON_PURPOSE.search(_description(data, key)):
                out.append(finding(EMPTY_VALUE, f"{rel}:{_key_line(lines, key)}",
                                   f"key {key} is empty in the template and nothing marks it as intentional"))
    return out


def _check_untranslated_unset(root: Path) -> list[ConfigFinding]:
    """An ``l10n.yaml`` without ``untranslated-messages-file`` and no comment recording why."""
    out = []
    for path, text, settings in _l10n_configs(root):
        # A comment naming the setting is a recorded decision to leave it out.
        if "untranslated-messages-file" in settings or "untranslated-messages-file" in text:
            continue
        out.append(finding(UNTRANSLATED_UNSET, f"{files.rel(root, path)}:1",
                           "no untranslated-messages-file: gen-l10n reports no missing keys for any locale"))
    return out


def _app_locales(config: Path, settings: dict[str, str]) -> int:
    """How many ARB files the app's ARB folder holds (one per locale)."""
    folder = _arb_dir(config, settings)
    return len(list(folder.glob("*.arb"))) if folder.is_dir() else 0


def _check_ios(root: Path) -> list[ConfigFinding]:
    """A multi-locale Flutter app whose ``ios/Runner/Info.plist`` declares no ``CFBundleLocalizations``."""
    out = []
    for config, _text, settings in _l10n_configs(root):
        plist = config.parent / "ios" / "Runner" / "Info.plist"
        # English-only apps and apps without an iOS target have nothing to declare.
        if _app_locales(config, settings) < 2 or not plist.is_file():
            continue
        text = files.read_text(plist)
        # An unreadable plist is not a declared one (module docstring).
        if text is None or "CFBundleLocalizations" not in text:
            out.append(finding(IOS_LOCALES, files.rel(root, plist),
                               "Info.plist has no CFBundleLocalizations: iOS shows system text and "
                               "permission prompts in English only"))
    return out


def _check_android(root: Path) -> list[ConfigFinding]:
    """A multi-locale Flutter app whose Android manifest has no ``localeConfig`` and Gradle generates none."""
    out = []
    for config, _text, settings in _l10n_configs(root):
        app = config.parent / "android" / "app"
        manifest = app / "src" / "main" / "AndroidManifest.xml"
        # English-only apps and apps without an Android target have nothing to declare.
        if _app_locales(config, settings) < 2 or not manifest.is_file():
            continue
        text = files.read_text(manifest) or ""
        gradle = "".join(files.read_text(app / name) or "" for name in ("build.gradle", "build.gradle.kts"))
        # Either a hand-written localeConfig or the Gradle-generated one declares the locales.
        if "localeConfig" in text or "generateLocaleConfig" in gradle:
            continue
        # The element itself, not a comment that mentions it (contacts has one above it).
        line = next((n for n, raw in enumerate(text.splitlines(), start=1)
                     if raw.lstrip().startswith("<application")), 1)
        out.append(finding(ANDROID_LOCALES, f"{files.rel(root, manifest)}:{line}",
                           "no android:localeConfig and no generateLocaleConfig: Android 13+ per-app "
                           "language settings do not list the app's locales"))
    return out


def _default_resx(root: Path) -> Iterator[Path]:
    """Default (culture-neutral) ``.resx`` files directly in an ``App_GlobalResources`` folder."""
    for path in files.walk(root, frozenset({".resx"})):
        # Culture folders (enAU/) and culture names (Pages.en-AU.resx) are overrides, not defaults.
        if path.parent.name == "App_GlobalResources" and not _RESX_CULTURE.search(path.stem):
            yield path


def _has_global_resx(root: Path) -> bool:
    """The resx rule applies only to ASP.NET projects with global resources."""
    return any(True for _ in _default_resx(root))


def _check_resx_empty(root: Path) -> list[ConfigFinding]:
    """One finding per default global resource file holding empty values."""
    out = []
    for path in _default_resx(root):
        rel = files.rel(root, path)
        lines = files.lines(path)
        # An unreadable resource file is not a clean one (module docstring).
        if not lines:
            out.append(finding(RESX_EMPTY, rel, "resource file could not be read; values not checked"))
            continue
        empty = [n for n, line in enumerate(lines, start=1) if _RESX_EMPTY.search(line)]
        if empty:
            out.append(finding(RESX_EMPTY, f"{rel}:{empty[0]}",
                               f"{len(empty)} empty default value(s): every culture falls back to an "
                               f"empty string unless each one is intentional"))
    return out


NO_METADATA = Rule(
    rule_id="arb.template_key_no_metadata", severity="low",
    summary="Template ARB keys without @key metadata",
    applies=_has_l10n_yaml, check=_check_no_metadata,
    audit_refs={"saropa_kykto": "saropa_kykto K4"})

NO_DESCRIPTION = Rule(
    rule_id="arb.template_key_no_description", severity="medium",
    summary="Template ARB keys without a description",
    applies=_has_l10n_yaml, check=_check_no_description,
    audit_refs={"saropa_radiance_vector": "saropa_radiance_vector R1"})

EMPTY_VALUE = Rule(
    rule_id="arb.template_empty_value", severity="low",
    summary="Empty template ARB value not marked as intentional",
    applies=_has_l10n_yaml, check=_check_empty_value,
    audit_refs={"saropa_kykto": "saropa_kykto K4"})

def _check_plural_overlap(root: Path) -> list[ConfigFinding]:
    """One finding per template message whose plural holds ``=N`` and its keyword (Flutter keeps one).

    Translations are judged by the validator (``icu.selector_overlap``); this
    covers the English template, which no translation check reads as a value.
    """
    out = []
    for rel, data, lines, problem in _templates(root):
        # An unreadable template is not a clean one (module docstring).
        if data is None:
            out.append(finding(PLURAL_OVERLAP, rel, f"template could not be checked: {problem}"))
            continue
        for key in _messages(data):
            value = data[key]
            if not isinstance(value, str):
                continue
            try:
                found = selector_overlaps(parse(value, "arb"))
            except SpanParseError:
                # A message that does not parse is gen-l10n's own error and the validator's finding.
                continue
            # One finding per message and pair, each at the message's own line.
            for item in found:
                out.append(finding(PLURAL_OVERLAP, f"{rel}:{_key_line(lines, key)}", f"{key}: {item.detail}"))
    return out


PLURAL_OVERLAP = Rule(
    rule_id="arb.template_plural_overlap", severity="high",
    summary="Template plural with =N and its keyword form, so one text is overridden",
    applies=_has_l10n_yaml, check=_check_plural_overlap)

def crlf_arb_by_folder(root: Path) -> dict[Path, list[Path]]:
    """The ARB files under *root* that hold CRLF line endings, grouped by folder (test folders left out).

    One scan for two callers: the ``arb.crlf_line_endings`` check below and the one-click fix of that
    finding (``hub.issues.setting_fixes``), so the fix rewrites exactly the files the finding names and a
    change to what counts as "CRLF" is made in one place. Call inside ``files.session()`` like a rule.
    """
    by_folder: dict[Path, list[Path]] = {}
    for path in files.walk(root, frozenset({".arb"})):
        # Fixture catalogs in test folders are not the project's files.
        if files.is_test_path(files.rel(root, path)):
            continue
        try:
            # Same size guard as _read_arb: a runaway file is not opened.
            if path.stat().st_size > ARB_MAX_BYTES:
                continue
            raw = path.read_bytes()
        except OSError:
            # An unreadable file cannot be judged here; _read_arb reports it where it matters.
            continue
        if b"\r\n" in raw:
            by_folder.setdefault(path.parent, []).append(path)
    return by_folder


def _check_arb_crlf(root: Path) -> list[ConfigFinding]:
    """One finding per folder whose ARB files hold CRLF line endings (the consumers' rule is LF).

    Why: a Windows text-mode writer turns every line break into CRLF; git then warns once per file on each
    diff, status and commit and the working copy never matches the stored LF form. The finding is per folder
    so 20 bad files in ``lib/l10n`` are one line, with the first file named.
    """
    out = []
    for folder, bad in sorted(crlf_arb_by_folder(root).items()):
        out.append(finding(ARB_CRLF, files.rel(root, bad[0]),
                           f"{len(bad)} ARB file(s) in {files.rel(root, folder)} use CRLF line endings: "
                           f"{_names([p.name for p in bad])}"))
    return out


ARB_CRLF = Rule(
    rule_id="arb.crlf_line_endings", severity="low",
    summary="ARB files with CRLF line endings",
    applies=_has_l10n_yaml, check=_check_arb_crlf)

# A placeholder or plural/select argument used in a message: "{name}" or "{count, plural, ...}".
# A branch body ("other{items}") that happens to equal a declared name reads as a use: a missed
# finding, never a false one, which is the safe side for a rule that asks a person to delete a name.
_USED_NAME = re.compile(r"\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*[,}]")


def _check_placeholder_unused(root: Path) -> list[ConfigFinding]:
    """One finding per template ARB whose ``@key.placeholders`` names a placeholder the English never uses.

    Ported from contacts ``scripts/l10n/tools/sync_arb_placeholders.py`` (2026-12-04): flutter
    gen-l10n builds each method from the declared names and the names in the text together, so a
    declared name the text dropped becomes an extra argument every call site must pass. Contacts
    rewrote the block automatically; here it is reported, because removing an argument changes the
    generated code and its callers (a person's decision).
    """
    out = []
    for rel, data, lines, problem in _templates(root):
        # A template this rule cannot read is not clean (module docstring).
        if problem:
            out.append(finding(PLACEHOLDER_UNUSED, rel, f"template ARB {problem}; placeholders not checked"))
            continue
        stale: list[str] = []
        for key in _messages(data):
            meta = data.get("@" + key)
            value = data[key]
            # Only a text with a placeholders block can declare a name it does not use.
            if not isinstance(value, str) or not isinstance(meta, dict) or not isinstance(meta.get("placeholders"), dict):
                continue
            used = set(_USED_NAME.findall(value))
            stale += [f"{key}.{name}" for name in meta["placeholders"] if name not in used]
        if stale:
            first = stale[0].split(".", 1)[0]
            out.append(finding(PLACEHOLDER_UNUSED, f"{rel}:{_key_line(lines, '@' + first)}",
                               f"{len(stale)} declared placeholder(s) the English text does not use: {_names(stale)}"))
    return out


PLACEHOLDER_UNUSED = Rule(
    rule_id="arb.template_placeholder_unused", severity="medium",
    summary="Template @key placeholders that the English text no longer uses",
    applies=_has_l10n_yaml, check=_check_placeholder_unused)

# A placeholder name that holds a number of things: count, n, num, total, itemCount, file_count.
_COUNT_NAME = re.compile(r"^(?:n|num|number|count|total|amount|quantity|qty|\w*_?[cC]ount|num_?\w+|\w+_total)$")
# A plain use of a placeholder in an ICU text: {name} with nothing after the name.
_PLAIN_SLOT = re.compile(r"\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}")
# An ICU plural or select on any placeholder: {count, plural, ...}.
_ICU_PLURAL = re.compile(r"\{\s*[A-Za-z_][A-Za-z0-9_]*\s*,\s*plural\s*,")


def _check_count_without_plural(root: Path) -> list[ConfigFinding]:
    """One finding per template ARB with English texts that show a count with no ICU plural.

    ARB is ICU, so the fix is always available: ``{count, plural, =1{1 file} other{{count} files}}``.
    A text that already has a plural for any placeholder is left alone (it chose its form on purpose).
    """
    out = []
    for rel, data, lines, problem in _templates(root):
        # A template this rule cannot read is not clean (module docstring).
        if problem:
            out.append(finding(COUNT_NO_PLURAL, rel, f"template ARB {problem}; counts not checked"))
            continue
        found = [key for key in _messages(data)
                 if isinstance(data[key], str) and not _ICU_PLURAL.search(data[key])
                 and any(_COUNT_NAME.match(name) for name in _PLAIN_SLOT.findall(data[key]))]
        if found:
            out.append(finding(COUNT_NO_PLURAL, f"{rel}:{_key_line(lines, found[0])}",
                               f"{len(found)} English text(s) show a count with no ICU plural: {_names(found)}"))
    return out


COUNT_NO_PLURAL = Rule(
    rule_id="plural.count_without_plural", severity="low",
    summary="English ARB text shows a count with no ICU plural",
    applies=_has_l10n_yaml, check=_check_count_without_plural)

UNTRANSLATED_UNSET = Rule(
    rule_id="arb.untranslated_messages_unset", severity="low",
    summary="l10n.yaml sets no untranslated-messages-file",
    applies=_has_l10n_yaml, check=_check_untranslated_unset,
    audit_refs={"saropa_kykto": "saropa_kykto K3", "saropa_radiance_vector": "saropa_radiance_vector R3"})

IOS_LOCALES = Rule(
    rule_id="platform.ios_locales_undeclared", severity="medium",
    summary="Multi-locale Flutter app without CFBundleLocalizations in Info.plist",
    applies=_has_l10n_yaml, check=_check_ios,
    audit_refs={"contacts": "contacts #12"})

ANDROID_LOCALES = Rule(
    rule_id="platform.android_locale_config_missing", severity="low",
    summary="Multi-locale Flutter app without an Android localeConfig",
    applies=_has_l10n_yaml, check=_check_android,
    audit_refs={"contacts": "contacts #13"})

RESX_EMPTY = Rule(
    rule_id="resx.default_empty_value", severity="low",
    summary="Empty values in default ASP.NET global resources",
    applies=_has_global_resx, check=_check_resx_empty,
    audit_refs={"web.app.dotnet": "web.app.dotnet N4"})

RULES = [NO_METADATA, NO_DESCRIPTION, EMPTY_VALUE, PLURAL_OVERLAP, PLACEHOLDER_UNUSED, COUNT_NO_PLURAL,
         UNTRANSLATED_UNSET, IOS_LOCALES, ANDROID_LOCALES, RESX_EMPTY, ARB_CRLF]
