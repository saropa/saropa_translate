"""Quality notes the project check adds from the English file, the required-keys list and the made-by records.

Ported from Saropa Contacts' quality scripts (read for behavior only), made format-neutral by reading
every file through the adapters:

* ``source.whitespace_runs``  (``print_en_source_quality_check``): English texts with two or more spaces
  in a row. The translations are made from this English, so the run is copied into every language.
* ``source.brand_broken``     (``detect_brand_corruption``): English texts where a brand appears in a
  damaged form ("dice bear" for DiceBear), which every language then translates as ordinary words.
* ``source.length_hint_missing`` (``add_arb_length_hints``): short placeholder-free ARB labels whose
  description has no ``(max N chars)`` hint, so a translator cannot know the layout budget.
* ``required_keys.fell_back`` and ``required_keys.not_in_source`` (``ci_guard_l10n_required_keys``): the
  keys of the project's required-keys guard file must be really translated in every language. A key
  that is missing, or only English left in place, is a class of its own, apart from the ordinary
  missing count, because the guard exists for texts that must never ship in English.
* ``provenance.untracked_suspect`` (``sample_untracked_translations``): translated texts with no record
  of who made them, sampled and sorted by cheap signs of damage, with the sample written to a CSV file
  in the tool's data folder for a native speaker to check.

Every note is read only: the English file and the language files belong to the project, so the note
names what to change and where (``file:line``), and the screen shows the one fix sentence of its rule
(``health.fix.<rule id>``, ``configcheck.notefix``). Nothing here runs a model or writes into the project.
"""
from __future__ import annotations

import csv
import math
import random
import re
from collections import Counter
from pathlib import Path

from hub import adapters
from hub.adapters import base
from hub.configcheck import files as _files
from hub.configcheck import rules_gates
from hub.l10n import t
from hub.locale_tags import language_of
from hub.memory import provenance
from hub.memory import StoreReadError
from hub.spans.profiles import DEFAULT_DNT

from . import catalogs, store

RULE_WHITESPACE = "source.whitespace_runs"
RULE_BRAND = "source.brand_broken"
RULE_LENGTH = "source.length_hint_missing"
RULE_REQUIRED = "required_keys.fell_back"
RULE_REQUIRED_UNKNOWN = "required_keys.not_in_source"
RULE_UNTRACKED = "provenance.untracked_suspect"
# Every rule id this module can emit (the notefix test checks each has its own fix and title).
RULE_IDS = (RULE_WHITESPACE, RULE_BRAND, RULE_LENGTH, RULE_REQUIRED, RULE_REQUIRED_UNKNOWN, RULE_UNTRACKED)

# Keys named in one note; the count beside them stays exact.
SHOWN = 10
# Two or more spaces in a row anywhere in a text.
_SPACE_RUN = re.compile(r" {2,}")
# Link targets keep brand names lower case by convention, so a text with one is not judged for brands.
_URL = re.compile(r"https?://|www\.|\.com/|\.org/|\.io/|\.net/")

# --- length hints (Contacts: scripts/build/tools/add_arb_length_hints.py) ---
# Keys that start with one of these words (then an upper-case letter or the end) are UI-tight labels.
UI_TIGHT_PREFIXES = ("action", "word", "screen", "entity")
# Smallest hint, so a two-letter label such as "OK" still gets room ("Aceptar" has 7 letters).
MIN_MAX_LENGTH = 15
# Room for the usual growth of a translation over its English.
HEADROOM = 1.3
# An existing hint at the end of a description.
_HINT = re.compile(r"\(\s*max\s+\d+\s+chars?\s*\)\s*$", re.IGNORECASE)

# --- untracked sample (Contacts: scripts/audit/reports/sample_untracked_translations.py) ---
SAMPLE_PER_LOCALE = 200
SAMPLE_FILE = "untracked_sample.csv"
KEY_LITERAL = "KEY_LITERAL"
KEY_TITLE_CASE = "KEY_TITLE_CASE"
BROKEN_BRAND = "BROKEN_BRAND"
LIKELY_TRANSLATED = "LIKELY_TRANSLATED"
# A key shorter than this ("ok", "title") appears inside ordinary words, so it is not judged as a copied key name.
_MIN_KEY_LITERAL = 6


def _names(keys: list[str]) -> str:
    """The first SHOWN names, then "and N more"; the count of the whole list is said by the caller."""
    shown = ", ".join(keys[:SHOWN])
    rest = len(keys) - SHOWN
    # A long list is cut so one big catalog cannot flood the card.
    return shown + (t("health.source.and_more", count=rest) if rest > 0 else "")


def _note(rule_id: str, severity: str, evidence: str, detail: str) -> dict:
    """One note in the shape of every settings note (``fix`` and ``title`` are added by the caller)."""
    return {"rule_id": rule_id, "severity": severity, "detail": detail, "evidence": evidence}


def _at(path: str, line: int | None) -> str:
    """``path:line`` evidence, or the bare path when the line is unknown."""
    return f"{path}:{line}" if line else path


# ---------------------------------------------------------------- brand forms


def damaged_forms(term: str) -> list[str]:
    """Known-wrong spellings of one brand that has an inner capital (``DiceBear``, ``iCloud``, ``YouTube``).

    The forms are the ones a generator makes from a camel-case key: split into lower-case words, split
    into capitalized words, run together in lower case, and run together with a capital first letter.
    A brand with no inner capital (``Flutter``, ``Drift``) gets none: its lower-case form is an ordinary
    word ("drift") and would flag correct text. A form that is a piece of the correct spelling is dropped,
    so the correct text can never match.
    """
    # A brand with a space ("VS Code") or no inner capital ("Flutter", "SQLite") has no camel-case damage.
    if " " in term or not re.search(r"[a-z0-9][A-Z]", term):
        return []
    # Words of the camel-case spelling: DiceBear -> Dice, Bear; iCloud -> i, Cloud.
    words = re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", term)
    # One word means nothing was split.
    if len(words) < 2:
        return []
    forms = {" ".join(w.lower() for w in words), " ".join(w.capitalize() for w in words),
             "".join(words).lower(), "".join(words).lower().capitalize()}
    # Never the correct spelling, and never a piece of it (that would match the correct text).
    return sorted(f for f in forms if f != term and f not in term)


def brand_table(dnt_terms: tuple[str, ...] | list[str]) -> dict[str, list[str]]:
    """Brand -> damaged forms for the shared list plus the project's own do-not-translate terms."""
    table: dict[str, list[str]] = {}
    for term in (*DEFAULT_DNT, *dnt_terms):
        forms = damaged_forms(term)
        if forms:
            table[term] = forms
    return table


def broken_brands(value: str, table: dict[str, list[str]]) -> dict[str, list[str]]:
    """``{brand: damaged forms found}`` in *value*; a brand also spelled correctly is trusted, links are skipped."""
    # Link targets are lower case by convention (api.dicebear.com): not a damaged brand.
    if _URL.search(value):
        return {}
    hits: dict[str, list[str]] = {}
    for brand, forms in table.items():
        # One correct spelling vouches for the text: the other form is likely a link or a second brand.
        if brand in value:
            continue
        # A form starts a word: "icloud" inside "xicloud" is not the brand.
        found = [f for f in forms if re.search(r"(?<![A-Za-z0-9])" + re.escape(f), value)]
        if found:
            hits[brand] = found
    return hits


# ---------------------------------------------------------------- English file notes


def _english_files(root: Path, config) -> list[tuple[object, base.ResourceRef, list[base.Entry]]]:
    """``(resource, English ref, entries)`` of every readable English file of the project, once each.

    An English file that cannot be read was already reported by the check itself (it stops there), so a
    failure here only skips that file: a lint note must never hide the rest of the notes.
    """
    out = []
    seen: set[str] = set()
    for res in catalogs.discover(root, config):
        for source in res.sources:
            # Two resources can share one English file; its texts are judged once.
            if source.path in seen:
                continue
            seen.add(source.path)
            try:
                out.append((res, source, res.adapter.read(root, source, source)))
            except base.AdapterError:
                continue
    return out


def _lines(res, root: Path, ref: base.ResourceRef) -> dict[str, int]:
    """Key -> line of an English file; empty when the format cannot locate keys (the note then names the file only)."""
    try:
        return res.adapter.ADAPTER.key_lines(root, ref)
    except (base.AdapterError, AttributeError):
        return {}


def _max_length(english: str) -> int:
    """The suggested hint: 30% headroom over the English length, rounded up to 5, never under the floor."""
    raw = math.ceil(len(english) * HEADROOM)
    return max(math.ceil(raw / 5) * 5, MIN_MAX_LENGTH)


def _ui_tight(key: str) -> bool:
    """True for a key that starts with a UI-tight word followed by an upper-case letter (``actionSave``), not ``actionable``."""
    for prefix in UI_TIGHT_PREFIXES:
        if key.startswith(prefix):
            rest = key[len(prefix):]
            if not rest or rest[0].isupper():
                return True
    return False


def source_notes(root: Path, config) -> list[dict]:
    """Whitespace, brand and length-hint notes: one note per English file and rule that has a hit."""
    table = brand_table(config.dnt_terms)
    notes: list[dict] = []
    for res, ref, entries in _english_files(root, config):
        lines = _lines(res, root, ref)
        runs = [e.key for e in entries if _SPACE_RUN.search(e.english)]
        if runs:
            notes.append(_note(RULE_WHITESPACE, "low", _at(ref.path, lines.get(runs[0])),
                               t("health.source.whitespace_runs", count=len(runs), keys=_names(runs))))
        broken = [(e.key, found) for e in entries for found in [broken_brands(e.english, table)] if found]
        if broken:
            shown = [f"{key} ({', '.join(f'{form!r} for {brand}' for brand, forms in hit.items() for form in forms)})"
                     for key, hit in broken]
            notes.append(_note(RULE_BRAND, "medium", _at(ref.path, lines.get(broken[0][0])),
                               t("health.source.brand_broken", count=len(broken), keys=_names(shown))))
        # Hints go into an ARB description; other formats have no description to put them in.
        needs = [e for e in entries if e.profile == "arb" and _ui_tight(e.key) and "{" not in e.english
                 and not _HINT.search(e.meta.get("description", "") or "")]
        if needs:
            shown = [f"{e.key} (max {_max_length(e.english)} chars)" for e in needs]
            notes.append(_note(RULE_LENGTH, "low", _at(ref.path, lines.get(needs[0].key)),
                               t("health.source.length_hint_missing", count=len(needs), keys=_names(shown))))
    return notes


# ---------------------------------------------------------------- required keys


def required_notes(root: Path, judged: catalogs.Catalogs, english_keys: set[str]) -> list[dict]:
    """Notes for keys the required-keys guard file lists: unknown names, and languages where they fell back.

    Missing keys are counted by the check for every text; this is the class apart: the project said these
    texts must never ship in English. A key counts as fallen back when the language file lacks it, when it
    is English left in place after a failed translation, or when its value is the English text itself.
    The project's own "English is fine here" lists (``identical_allowed``, ``english_only``) are honored
    by the check: such a text is not in ``missing``, ``fallback`` or the identical findings.
    """
    notes: list[dict] = []
    # The walk and JSON reads are shared with the configuration rules, so one session serves them all.
    with _files.session():
        guards = rules_gates.required_key_names(root)
    required: dict[str, str] = {}
    for guard_file, names in guards:
        for name in names:
            required.setdefault(name, guard_file)
        # A name no English file has is a typo (or a retired key): the guard would pass for it forever.
        unknown = [n for n in names if n not in english_keys]
        if unknown:
            notes.append(_note(RULE_REQUIRED_UNKNOWN, "medium", guard_file,
                               t("health.required.not_in_source", count=len(unknown), keys=_names(unknown))))
    if not required:
        return notes
    # One note per language file; two English files sharing a language file are merged by file.
    by_file: dict[str, dict] = {}
    for pair in judged.pairs:
        # English regional files hold English by design: a required text equal to English is right there.
        if language_of(pair.locale) == "en":
            continue
        result = pair.result
        missing = {row[0] for row in result["missing"]}
        fallback = set(result["fallback"])
        # A text that is the English itself, whichever check said so: the validators report it as
        # english.leftover, and only when they stay silent does the old "identical to English" check.
        copied = {f["key"] for f in (*result["findings"], *result["old_findings"]) if f["value"] == f["english"]}
        entry = by_file.setdefault(pair.path, {"locale": pair.locale, "missing": set(), "english": set(), "line": {}})
        entry["missing"] |= missing & required.keys()
        entry["english"] |= (fallback | copied) & required.keys()
        entry["line"].update(result.get("lines") or {})
    for path, hit in sorted(by_file.items()):
        gone, english = sorted(hit["missing"]), sorted(hit["english"] - hit["missing"])
        if not gone and not english:
            continue
        parts = []
        if gone:
            parts.append(t("health.required.part_missing", count=len(gone), keys=_names(gone)))
        if english:
            parts.append(t("health.required.part_english", count=len(english), keys=_names(english)))
        first = (english or gone)[0]
        notes.append(_note(RULE_REQUIRED, "high", _at(path, hit["line"].get(first)),
                           t("health.required.fell_back", locale=hit["locale"], count=len(gone) + len(english),
                             parts="; ".join(parts))))
    return notes


# ---------------------------------------------------------------- untracked sample


def _title_cased_key(key: str) -> str:
    """``avatarStyleDiceBear`` -> ``Avatar style dice bear``: what a generator makes from a key name."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", key)
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", spaced)
    parts = spaced.split(" ")
    return parts[0][:1].upper() + parts[0][1:].lower() + "".join(" " + p.lower() for p in parts[1:])


def classify_untracked(key: str, value: str, table: dict[str, list[str]]) -> str:
    """The first sign of damage a translated text shows, or ``LIKELY_TRANSLATED`` when it shows none.

    Empty values and copies of English are not classified: the sample only takes texts that differ from
    English (the validators already report the others), exactly as the Contacts script left them out.
    """
    # A key name inside the value: the pipeline fed the key to the engine instead of the text.
    # Short keys are skipped: "title" or "ok" occur inside ordinary words.
    if len(key) >= _MIN_KEY_LITERAL and re.search(r"[A-Z_.]", key[1:]) and key in value:
        return KEY_LITERAL
    # The value is the text a generator makes from the key: a faithful translation of junk English.
    if value.strip() == _title_cased_key(key):
        return KEY_TITLE_CASE
    if broken_brands(value, table):
        return BROKEN_BRAND
    return LIKELY_TRANSLATED


def _tracked_keys(root: Path, locale: str) -> set[str] | None:
    """Keys the tool has a made-by record for in one language; None when the records cannot be read."""
    try:
        return {key for (_resource, key) in provenance.latest_by_key(root, locale)}
    except (StoreReadError, ValueError, OSError):
        # An unreadable record store is not "nothing recorded": no sample is drawn from it.
        return None


def untracked_notes(root: Path, hub: Path, config) -> list[dict]:
    """One note per language whose untracked sample shows damage; the whole sample goes to a CSV file.

    "Untracked" is a translated text that differs from English and has no made-by record in
    ``.saropa/translate/provenance``: nothing says how it was made, so only its own look can. A note is
    made only where the sample holds a suspect text, because a note with nothing to fix would be a
    warning without a fix.
    """
    table = brand_table(config.dnt_terms)
    rows: list[tuple[str, str, str, str, str, int]] = []
    # language -> (a language file of it, untracked total, sampled, class counts)
    suspects: dict[str, tuple[str, int, int, Counter]] = {}
    tracked_cache: dict[str, set[str] | None] = {}
    # (locale -> list of (key, english, value, language file path)), gathered across every resource.
    pool: dict[str, list[tuple[str, str, str, str]]] = {}
    for res in catalogs.discover(root, config):
        for source in res.sources:
            for ref in res.targets:
                if language_of(ref.locale) == "en":
                    continue
                if ref.locale not in tracked_cache:
                    tracked_cache[ref.locale] = _tracked_keys(root, ref.locale)
                tracked = tracked_cache[ref.locale]
                if tracked is None:
                    continue
                try:
                    entries = res.adapter.read(root, ref, source)
                except base.AdapterError:
                    # A missing or unreadable language file has no texts to sample.
                    continue
                pool.setdefault(ref.locale, []).extend(
                    (e.key, e.english, e.value, ref.path) for e in entries
                    if e.value is not None and e.value.strip() and e.value != e.english and e.key not in tracked)
    for locale in sorted(pool):
        found = pool[locale]
        # A fixed seed per language: the same files give the same sample, so a check run twice agrees.
        chosen = random.Random(locale).sample(found, min(SAMPLE_PER_LOCALE, len(found)))
        counts: Counter = Counter()
        for key, english, value, path in chosen:
            label = classify_untracked(key, value, table)
            counts[label] += 1
            rows.append((locale, key, english, value, label, len(found)))
        suspect = sum(n for label, n in counts.items() if label != LIKELY_TRANSLATED)
        if suspect:
            suspects[locale] = (chosen[0][3], len(found), len(chosen), counts)
    if not suspects:
        return []
    target = store.project_folder(hub, root) / SAMPLE_FILE
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["locale", "key", "english", "value", "class", "untracked_in_locale"])
            writer.writerows(rows)
        listed = str(target)
    except OSError:
        # The list could not be saved: the note still names the language file, and says so.
        listed = ""
    notes = []
    for locale, (path, total, sampled, counts) in suspects.items():
        bad = {label: n for label, n in counts.items() if label != LIKELY_TRANSLATED}
        kinds = ", ".join(f"{label} {n}" for label, n in sorted(bad.items()))
        notes.append(_note(RULE_UNTRACKED, "low", listed or path,
                           t("health.untracked.suspect", locale=locale, total=total, sampled=sampled,
                             suspect=sum(bad.values()), kinds=kinds)
                           + ("" if listed else " " + t("health.untracked.not_saved"))))
    return notes


# ---------------------------------------------------------------- entry point


def all_notes(root: Path, hub: Path, config, judged: catalogs.Catalogs) -> list[dict]:
    """Every note of this module for one project (``fix`` and ``title`` are added by the caller)."""
    english_keys = {e.key for _res, _ref, entries in _english_files(root, config) for e in entries}
    return (source_notes(root, config) + required_notes(root, judged, english_keys)
            + untracked_notes(root, hub, config))
