"""Committed-data rules for QA queue reports (``bugs/qa_queue/``).

Facts about data files that one report states and a read-only look can
re-test. As in ``rules_catalogs``, a file a rule must judge but cannot read or
parse is a finding, because the QA engine closes a report when its rule ran and
found nothing; and ``applies`` stays true after the reported fix.

* Empty translation glossary (jupiter-tablet J11).
* A baseline citing a bug file that does not exist (saropa_drift_advisor #23).
* Concatenated registry values cut at the first literal (saropa_drift_advisor #8,
  saropa-log-capture #1) and registry keys defined twice (saropa-log-capture #21).
* Provenance records for keys gone from the bundles (saropa-log-capture #20).
* Walkthrough pages with one fixed English path (saropa-log-capture #14).
* Manual overrides naming keys English no longer has (contacts #18).
* A second, stale English ARB, English listed for download and a manifest
  behind the template (contacts #4, #14, #15).
* A .NET language list offering cultures with no resources (web.app.dotnet N2,
  web.prototype.vb V3) and two copies of the default sets (web.prototype.vb V5).
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

from hub.configcheck import files, rules_catalogs
from hub.configcheck.rules_qa_files import line_of, load_json, named, suffixed
from hub.configcheck.runner import ConfigFinding, Rule, finding

SHOWN = rules_catalogs.SHOWN

GLOSSARY = "translation_glossary.json"
OVERRIDES = "manual_translation_overrides.json"
# One JS/TS string literal in single or double quotes (no template literals).
_LITERAL = r"""(?:'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*")"""
# 'symbolic.key': 'first part ' + 'second part'
_CONCAT = re.compile(rf"""^[ \t]*(['"])(?P<key>[\w-]+(?:\.[\w-]+)+)\1\s*:\s*"""
                     rf"""(?P<value>{_LITERAL}(?:\s*\+\s*{_LITERAL})+)""", re.M)
# The start of a registry entry; a dotted key keeps ordinary object properties out.
_ENTRY = re.compile(r"""^[ \t]*(['"])(?P<key>[\w-]+(?:\.[\w-]+)+)\1\s*:""", re.M)
_ESCAPE = re.compile(r"\\(u[0-9a-fA-F]{4}|.)", re.S)
# "en-AU:English (AU)|en-US:..." in a <data name="...Language"> resx entry.
_LANGUAGE_LIST = re.compile(r"""<data name="[^"]*Language"[^>]*>\s*<value>(?P<v>[a-z]{2}(?:-\w+)?:[^<|]+"""
                            r"""(?:\|[a-z]{2}(?:-\w+)?:[^<|]+)+)</value>""")
# The language the default resource files themselves are written in.
_DEFAULT_CULTURE = "en-us"


def _has(name: str):
    """An ``applies`` predicate: the project holds a file called *name*."""
    return lambda root: bool(named(root, name))


def _check_glossary(root: Path) -> list[ConfigFinding]:
    """A translation glossary with no concepts, so no term is ever offered or checked."""
    out = []
    for path in named(root, GLOSSARY):
        data, problem = load_json(path)
        concepts = data.get("concepts") if isinstance(data, dict) else None
        if problem or not concepts:
            out.append(finding(EMPTY_GLOSSARY, files.rel(root, path),
                               f"glossary {problem or 'has no concepts'}: the prompt hint and warning do nothing"))
    return out


def _baselines(root: Path) -> list[Path]:
    """Baseline JSON files (``*baseline*.json``)."""
    return [p for p in suffixed(root, ".json") if "baseline" in p.name.lower()]


def _check_baseline_bug(root: Path) -> list[ConfigFinding]:
    """``_meta.bug`` of a baseline naming a Markdown file the project does not have."""
    out = []
    for path in _baselines(root):
        data, problem = load_json(path)
        rel = files.rel(root, path)
        if problem:
            # Other tools keep non-JSON "baseline" files; only one with a _meta block is this rule's.
            if '"_meta"' in (files.read_text(path) or ""):
                out.append(finding(BASELINE_BUG, rel, f"baseline {problem}; its bug reference was not checked"))
            continue
        meta = data.get("_meta") if isinstance(data, dict) else None
        bug = meta.get("bug") if isinstance(meta, dict) else None
        # Only a path to a Markdown report is a reference that can be tested.
        if isinstance(bug, str) and bug.endswith(".md") and not (root / bug).is_file() \
                and not (path.parent / bug).is_file():
            out.append(finding(BASELINE_BUG, rel, f"_meta.bug cites {bug}, which does not exist"))
    return out


def _registries(root: Path) -> list[Path]:
    """Extension host string registries: ``src/l10n/strings*.ts``."""
    return [p for p in suffixed(root, ".ts")
            if p.name.startswith("strings") and not p.name.endswith(".d.ts")
            and p.parent.name == "l10n" and p.parent.parent.name == "src"]


def _unescape(literal: str) -> str:
    """The text of a quoted JS literal."""
    def one(match: re.Match) -> str:
        """One backslash escape."""
        code = match.group(1)
        if code.startswith("u") and len(code) == 5:
            return chr(int(code[1:], 16))
        return {"n": "\n", "t": "\t", "r": "\r"}.get(code, code)

    return _ESCAPE.sub(one, literal[1:-1])


def _bundle_keys(root: Path) -> tuple[set[str], list[str]]:
    """(keys of every ``bundle.l10n.json``, bundles that could not be read)."""
    keys: set[str] = set()
    bad = []
    for path in named(root, "bundle.l10n.json"):
        data, problem = load_json(path)
        if problem or not isinstance(data, dict):
            bad.append(files.rel(root, path))
            continue
        keys |= set(data)
    return keys, bad


def _check_concatenated(root: Path) -> list[ConfigFinding]:
    """A ``'a' + 'b'`` registry value whose joined text is not a bundle key, so it shows in English."""
    keys, bad = _bundle_keys(root)
    out = [finding(CONCATENATED, rel, "English bundle could not be read; values not checked") for rel in bad]
    # Without a readable bundle every value would look missing.
    if bad:
        return out
    for path in _registries(root):
        rel = files.rel(root, path)
        text = files.read_text(path)
        if text is None:
            out.append(finding(CONCATENATED, rel, "registry could not be read; values not checked"))
            continue
        for match in _CONCAT.finditer(text):
            joined = "".join(_unescape(m) for m in re.findall(_LITERAL, match.group("value")))
            # Joining the literals is exactly what the runtime does.
            if joined not in keys:
                out.append(finding(CONCATENATED, f"{rel}:{line_of(text, match.start())}",
                                   f"{match.group('key')}: the joined value is not in bundle.l10n.json, so it "
                                   f"shows in English"))
    return out


def _check_duplicate_keys(root: Path) -> list[ConfigFinding]:
    """A symbolic key defined more than once in one registry folder, where merge order picks the value."""
    out = []
    folders: dict[Path, dict[str, list[str]]] = {}
    for path in _registries(root):
        rel = files.rel(root, path)
        text = files.read_text(path)
        if text is None:
            out.append(finding(DUPLICATE_KEY, rel, "registry could not be read; keys not checked"))
            continue
        places = folders.setdefault(path.parent, {})
        for match in _ENTRY.finditer(text):
            places.setdefault(match.group("key"), []).append(f"{rel}:{line_of(text, match.start())}")
    for places in folders.values():
        twice = sorted(key for key, where in places.items() if len(where) > 1)
        if twice:
            out.append(finding(DUPLICATE_KEY, places[twice[0]][1],
                               f"{len(twice)} key(s) defined more than once: {rules_catalogs._names(twice)}"))
    return out


def _provenance_pairs(root: Path) -> Iterator[tuple[Path, object, object, str | None]]:
    """(provenance file, records, bundle, problem) for ``l10n/provenance/<tag>.json`` and its bundle."""
    for path in suffixed(root, ".json"):
        if path.parent.name != "provenance" or path.parent.parent.name != "l10n":
            continue
        bundle = path.parent.parent / f"bundle.l10n.{path.stem}.json"
        # A provenance file without a bundle belongs to another surface.
        if not bundle.is_file():
            continue
        records, problem = load_json(path)
        values, second = load_json(bundle)
        yield path, records, values, problem or second


def _keyed_by_bundle(records: object, values: object) -> bool:
    """True when some record names a bundle key (other projects key provenance by symbolic id)."""
    return isinstance(records, dict) and isinstance(values, dict) and bool(records.keys() & values.keys())


def _has_provenance(root: Path) -> bool:
    """Applies where provenance is keyed like its bundle, or where that cannot be told."""
    return any(problem or _keyed_by_bundle(r, v) for _path, r, v, problem in _provenance_pairs(root))


def _check_orphans(root: Path) -> list[ConfigFinding]:
    """Provenance records whose key is no longer in the locale bundle."""
    out = []
    for path, records, values, problem in _provenance_pairs(root):
        rel = files.rel(root, path)
        if problem:
            out.append(finding(ORPHANS, rel, f"provenance or its bundle {problem}; records not checked"))
            continue
        if not _keyed_by_bundle(records, values):
            continue
        orphans = len(records.keys() - values.keys())
        if orphans:
            out.append(finding(ORPHANS, rel, f"{orphans} provenance record(s) for keys not in the bundle"))
    return out


def _walkthrough_manifests(root: Path) -> Iterator[tuple[Path, list]]:
    """(manifest, walkthroughs) of translated extensions (a ``package.nls.<tag>.json`` sits beside it)."""
    for path in named(root, "package.json"):
        # An untranslated extension has nothing for a localized page to match.
        if not any(path.parent.glob("package.nls.*.json")):
            continue
        data, _problem = load_json(path)
        contributes = data.get("contributes") if isinstance(data, dict) else None
        walks = contributes.get("walkthroughs") if isinstance(contributes, dict) else None
        if isinstance(walks, list) and walks:
            yield path, walks


def _check_walkthrough(root: Path) -> list[ConfigFinding]:
    """Walkthrough steps whose markdown page is a literal path, the same for every language."""
    out = []
    for path, walks in _walkthrough_manifests(root):
        pages = []
        for walk in walks:
            for step in (walk.get("steps") or []) if isinstance(walk, dict) else []:
                media = step.get("media") if isinstance(step, dict) else None
                page = media.get("markdown") if isinstance(media, dict) else None
                # "%key%" is looked up per language; anything else is one file.
                if isinstance(page, str) and not page.startswith("%"):
                    pages.append(page)
        if pages:
            text = files.read_text(path) or ""
            line = line_of(text, max(text.find(pages[0]), 0))
            out.append(finding(WALKTHROUGH, f"{files.rel(root, path)}:{line}",
                               f"{len(pages)} walkthrough page(s) use a fixed English path: "
                               f"{rules_catalogs._names(pages)}"))
    return out


def _templates(root: Path) -> Iterator[tuple[Path, Path, dict | None, str | None]]:
    """(app folder, template path, parsed template, problem) for each ``l10n.yaml``."""
    for config, _text, settings in rules_catalogs._l10n_configs(root):
        path = rules_catalogs._arb_dir(config, settings) / settings.get(
            "template-arb-file", rules_catalogs.DEFAULT_TEMPLATE)
        # A missing template is gen-l10n's own error, as in rules_catalogs.
        if not path.is_file():
            continue
        data, problem = load_json(path)
        if not problem and not isinstance(data, dict):
            problem = "not a JSON object"
        yield config.parent, path, data, problem


def _check_overrides(root: Path) -> list[ConfigFinding]:
    """Manual override entries naming a key no template ARB has."""
    keys: set[str] = set()
    for _app, path, data, problem in _templates(root):
        # Keys cannot be called missing when a template was not seen.
        if problem:
            return [finding(OVERRIDE_KEYS, files.rel(root, path), f"template ARB {problem}; overrides not checked")]
        keys |= set(data)
    out = []
    for path in named(root, OVERRIDES):
        data, problem = load_json(path)
        rel = files.rel(root, path)
        entries = data.get("overrides") if isinstance(data, dict) else None
        if problem or not isinstance(entries, list):
            out.append(finding(OVERRIDE_KEYS, rel, f"override file {problem or 'has no overrides list'}; not checked"))
            continue
        gone = [str(e.get("key")) for e in entries if isinstance(e, dict) and e.get("key") not in keys]
        if keys and gone:
            out.append(finding(OVERRIDE_KEYS, rel, f"{len(gone)} of {len(entries)} override(s) name a key that is "
                                                   f"not in the template: {rules_catalogs._names(sorted(set(gone)))}"))
    return out


def _check_second_english(root: Path) -> list[ConfigFinding]:
    """``assets/l10n/<template>`` that is committed beside the template and differs from it."""
    out = []
    for app, path, data, problem in _templates(root):
        copy = app / "assets" / "l10n" / path.name
        # No copy, or the assets folder is the template folder itself.
        if not copy.is_file() or copy == path:
            continue
        other, second = load_json(copy)
        rel = files.rel(root, copy)
        if problem or second or not isinstance(other, dict):
            out.append(finding(SECOND_ENGLISH, rel, f"English copy not compared: {problem or second or 'not an object'}"))
            continue
        mine = set(rules_catalogs._messages(data))
        theirs = set(rules_catalogs._messages(other))
        changed = sum(1 for k in mine & theirs if data[k] != other[k])
        if mine - theirs or theirs - mine or changed:
            out.append(finding(SECOND_ENGLISH, rel,
                               f"stale second English source: {len(mine - theirs)} key(s) missing, "
                               f"{len(theirs - mine)} no longer in the template, {changed} different value(s)"))
    return out


def _download_manifests(root: Path) -> Iterator[tuple[Path, Path, dict | None, str | None]]:
    """(app folder, ``assets/l10n/manifest.json``, parsed, problem) beside each ``l10n.yaml``."""
    for config, _text, _settings in rules_catalogs._l10n_configs(root):
        path = config.parent / "assets" / "l10n" / "manifest.json"
        if not path.is_file():
            continue
        data, problem = load_json(path)
        if not problem and not isinstance(data, dict):
            problem = "not a JSON object"
        yield config.parent, path, data, problem


def _check_source_published(root: Path) -> list[ConfigFinding]:
    """A download manifest that offers ``en``, which the app compiles in and never downloads."""
    out = []
    for _app, path, data, problem in _download_manifests(root):
        rel = files.rel(root, path)
        if problem or not isinstance(data.get("locales"), list):
            out.append(finding(SOURCE_PUBLISHED, rel, f"manifest {problem or 'has no locales list'}; not checked"))
            continue
        if any(isinstance(row, dict) and row.get("code") == "en" for row in data["locales"]):
            out.append(finding(SOURCE_PUBLISHED, rel, "the download manifest lists en: the source language is "
                                                      "published although the app compiles it in"))
    return out


def _check_manifest_behind(root: Path) -> list[ConfigFinding]:
    """A committed manifest whose ``templateKeys`` is not the template's count, or a warn-only regeneration."""
    out = []
    counts = {app: (len(rules_catalogs._messages(data)) if not problem else None)
              for app, _path, data, problem in _templates(root)}
    for app, path, data, problem in _download_manifests(root):
        rel = files.rel(root, path)
        recorded = None if problem else data.get("templateKeys")
        actual = counts.get(app)
        # Either side missing means the comparison was not made.
        if recorded is None or actual is None:
            out.append(finding(MANIFEST_BEHIND, rel, "manifest or template could not be compared"))
        elif recorded != actual:
            out.append(finding(MANIFEST_BEHIND, rel, f"templateKeys is {recorded}, the template has {actual}"))
    for path in named(root, "l10n_cloudflare_publish.py"):
        text = files.read_text(path) or ""
        at = text.find("WARN: manifest regeneration failed")
        if at >= 0:
            out.append(finding(MANIFEST_BEHIND, f"{files.rel(root, path)}:{line_of(text, at)}",
                               "a failed manifest regeneration only warns, so publish continues with the old one"))
    return out


def _list_files(root: Path) -> list[Path]:
    """``List*.resx`` files, where the audited .NET sites keep their option lists."""
    return [p for p in suffixed(root, ".resx") if p.name.lower().startswith("list")]


def _check_offered_cultures(root: Path) -> list[ConfigFinding]:
    """A language option list offering a culture that no ``.resx`` file or folder is written for."""
    resx = suffixed(root, ".resx")
    names = [p.stem.lower() for p in resx]
    folders = {p.parent.name.lower() for p in resx}
    out = []
    for path in _list_files(root):
        rel = files.rel(root, path)
        text = files.read_text(path)
        if text is None:
            out.append(finding(OFFERED_CULTURES, rel, "list resource could not be read; offered cultures not checked"))
            continue
        for match in _LANGUAGE_LIST.finditer(text):
            missing = []
            for option in match.group("v").split("|"):
                code = option.split(":", 1)[0].strip()
                low, flat = code.lower(), code.lower().replace("-", "")
                # Pages.zh-CHT.resx, Language_enAU.resx or an enAU/ folder all provide the culture.
                if low != _DEFAULT_CULTURE and flat not in folders \
                        and not any(n.endswith((f".{low}", f"_{flat}")) for n in names):
                    missing.append(code)
            if missing:
                out.append(finding(OFFERED_CULTURES, f"{rel}:{line_of(text, match.start('v'))}",
                                   f"offered with no resource files: {', '.join(missing)}"))
    return out


def _default_sets(root: Path) -> dict[str, Path]:
    """``List.zh-CHS`` style name -> the ``List__default.zh-CHS.resx`` file under App_GlobalResources."""
    return {p.name.lower().replace("__default", ""): p for p in suffixed(root, ".resx")
            if "__default" in p.name.lower() and "App_GlobalResources" in p.parts}


def _check_duplicate_sets(root: Path) -> list[ConfigFinding]:
    """A "My Project" folder holding its own copy of the website's default resource sets."""
    defaults = _default_sets(root)
    copies = [p for p in suffixed(root, ".resx") if p.parent.name == "My Project" and p.name.lower() in defaults]
    # One finding for the whole second set, not one per file.
    if not copies:
        return []
    return [finding(DUPLICATE_SETS, files.rel(root, copies[0]),
                    f"{len(copies)} file(s) are a second copy of the default sets: "
                    f"{rules_catalogs._names([p.name for p in copies])}")]


EMPTY_GLOSSARY = Rule(
    rule_id="dictionary.glossary_empty", severity="medium",
    summary="Translation glossary has no concepts",
    applies=_has(GLOSSARY), check=_check_glossary,
    audit_refs={"jupiter-tablet": "jupiter-tablet J11"})

BASELINE_BUG = Rule(
    rule_id="validator.baseline_cites_missing_file", severity="low",
    summary="Baseline cites a bug file that does not exist",
    applies=lambda root: bool(_baselines(root)), check=_check_baseline_bug,
    audit_refs={"saropa_drift_advisor": "saropa_drift_advisor #23"})

CONCATENATED = Rule(
    rule_id="registry.concatenated_value_truncated", severity="high",
    summary="Concatenated registry value missing from the English bundle",
    applies=lambda root: bool(_registries(root) and named(root, "bundle.l10n.json")), check=_check_concatenated,
    audit_refs={"saropa_drift_advisor": "saropa_drift_advisor #8", "saropa-log-capture": "saropa-log-capture #1"})

DUPLICATE_KEY = Rule(
    rule_id="registry.duplicate_key", severity="low",
    summary="Registry key defined more than once",
    applies=lambda root: bool(_registries(root)), check=_check_duplicate_keys,
    audit_refs={"saropa-log-capture": "saropa-log-capture #21"})

ORPHANS = Rule(
    rule_id="provenance.orphan_records", severity="low",
    summary="Provenance records for keys that are gone",
    applies=_has_provenance, check=_check_orphans,
    audit_refs={"saropa-log-capture": "saropa-log-capture #20"})

WALKTHROUGH = Rule(
    rule_id="manifest.walkthrough_literal_path", severity="low",
    summary="Walkthrough pages with a fixed English path",
    applies=lambda root: any(True for _ in _walkthrough_manifests(root)), check=_check_walkthrough,
    audit_refs={"saropa-log-capture": "saropa-log-capture #14"})

OVERRIDE_KEYS = Rule(
    rule_id="arb.override_key_missing", severity="low",
    summary="Manual overrides name keys English no longer has",
    applies=lambda root: bool(named(root, OVERRIDES) and rules_catalogs._has_l10n_yaml(root)),
    check=_check_overrides, audit_refs={"contacts": "contacts #18"})

SECOND_ENGLISH = Rule(
    rule_id="arb.second_english_stale", severity="high",
    summary="A second English ARB differs from the template",
    applies=rules_catalogs._has_l10n_yaml, check=_check_second_english,
    audit_refs={"contacts": "contacts #4"})

SOURCE_PUBLISHED = Rule(
    rule_id="arb.source_locale_published", severity="low",
    summary="Download manifest lists the source language",
    applies=lambda root: any(True for _ in _download_manifests(root)), check=_check_source_published,
    audit_refs={"contacts": "contacts #14"})

MANIFEST_BEHIND = Rule(
    rule_id="arb.download_manifest_behind", severity="low",
    summary="Download manifest behind the template ARB",
    applies=lambda root: any(True for _ in _download_manifests(root)), check=_check_manifest_behind,
    audit_refs={"contacts": "contacts #15"})

OFFERED_CULTURES = Rule(
    rule_id="resx.offered_culture_without_resources", severity="medium",
    summary="Language list offers cultures with no resources",
    applies=lambda root: bool(_list_files(root)), check=_check_offered_cultures,
    audit_refs={"web.app.dotnet": "web.app.dotnet N2", "web.prototype.vb": "web.prototype.vb V3"})

DUPLICATE_SETS = Rule(
    rule_id="resx.duplicate_default_sets", severity="low",
    summary="Two copies of the default resource sets",
    applies=lambda root: bool(_default_sets(root)), check=_check_duplicate_sets,
    audit_refs={"web.prototype.vb": "web.prototype.vb V5"})

RULES = [EMPTY_GLOSSARY, BASELINE_BUG, CONCATENATED, DUPLICATE_KEY, ORPHANS, WALKTHROUGH, OVERRIDE_KEYS,
         SECOND_ENGLISH, SOURCE_PUBLISHED, MANIFEST_BEHIND, OFFERED_CULTURES, DUPLICATE_SETS]
