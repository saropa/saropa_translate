#!/usr/bin/env python3
"""Detect (and optionally purge) machine translations that are mechanically wrong.

No network, no MT engine, stdlib only. Three entry points share one detector:

  * CLI report   python bad_translations.py            -> per-locale counts + candidates file
  * CLI gate     python bad_translations.py --check    -> exit 1 if any HARD flag ships
  * Auto-prune   prune_bad_cache_entries() is called by generate_locales.py on every
                 generation run, so a flagged cache entry becomes a gap that the normal
                 gap-fill re-translates -- no manual purge step.

HARD flags are unambiguous defects (safe to auto-delete). SOFT flags are heuristics
that need a human glance, so they are reported but never auto-purged.
Measured failure classes this targets (see project_i18n_mt_engine memory): NLLB bare
"ZZ" sentinel leaks, "⁇" for em-dash, hallucinated continuations on short labels,
Qwen word-sense errors on domain terms (via the blocklist).

``--check|--purge --project PATH [--json]`` looks at the old tool's *saved
translations* (its cache) of one project's English texts, not at the
project's files; see docs/contracts/bad-translations.v1.md. ``--purge``
removes the bad ones from the cache only (manual values are never removed),
after recording them in an undo journal; ``--undo ID --project PATH``
puts them back (UI plan 6b and 9.8: the screens run the purge on one click
and offer Undo instead of asking first).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # sibling imports work whether run as script or module

from verify_locales import (  # noqa: E402  (path tweak above must run first)
    BACKTICK, PH, PRODUCT_NAMES, URL, WORD, discover, flatten, placeholder_problems, suspicious,
)

import target_paths  # noqa: E402  (sibling; HERE is already on sys.path)
import machine_defaults  # noqa: E402  (scripts/.shared, put on sys.path by target_paths)
import sys as _sys  # noqa: E402 - the shared folder must be importable before safe_read
from pathlib import Path as _Path  # noqa: E402
if str(_Path(__file__).resolve().parent.parent) not in _sys.path:
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
import safe_read  # noqa: E402 - scripts/.shared: reads that fail naming the file and purpose

# saropa_translate: target from target_paths.py, not this file's location.
EXT = target_paths.target_root()
BLOCKLIST_PATH = HERE / "bad_translations_blocklist.json"

# Leaked shield sentinel (any digit-dropped variant), the "⁇" an engine emits for
# characters it cannot render, the raw shield code points, and LLM chat-template
# tokens. A bare "ZZ" is only a leak when English did not contain it.
#  "_PH0_" / "PH1__" / Cyrillic "ПХ0" are placeholder-shield variants an engine
# echoed back as text (seen in tr/uk/sw/ko output).
_LEAK_RE = re.compile(r"ZZ|q\d+q|⁇|[﷐﷑]|<\||\|>|\[/?INST\]|/no_think|_?PH\d+_*|ПХ\d")

# Characters that prove a locale's output is in its own script. A string that is
# real English prose but has none of these was left untranslated or mangled.
_SCRIPT_RANGES = {
    "ar": "؀-ۿ", "fa": "؀-ۿ", "ur": "؀-ۿ", "he": "֐-׿",
    "hi": "ऀ-ॿ", "bn": "ঀ-৿", "th": "฀-๿",
    "ja": "぀-ヿ一-鿿", "zh": "一-鿿", "ko": "가-힣ᄀ-ᇿ",
    "ru": "Ѐ-ӿ", "uk": "Ѐ-ӿ",
}
_SCRIPT_RE = {loc: re.compile(f"[{rng}]") for loc, rng in _SCRIPT_RANGES.items()}

# Output more than this many times the English length (plus slack) is a model
# running on past the source (hallucinated continuation), not a translation.
_BLOWUP_FACTOR = 4
_BLOWUP_SLACK = 10
# Low floor on purpose: NLLB's measured failure was hallucinated continuations on
# SHORT labels ("Refresh" -> a full invented sentence), so short sources must count.
_MIN_EN_LEN_FOR_BLOWUP = 3

# Qwen echoed its own numbered instructions ("Strict rules:\n1. Return ONLY the
# translated string...") into values, sometimes with no translation after them.
# UI copy never starts a line with "1.", so a numbered line the English lacks is
# the prompt. The second branch is the same leak with its newlines collapsed.
_PROMPT_LIST_RE = re.compile(r"(?m)^\s*[1-4]\.\s|\b1\.\s.*\b2\.\s.*\b3\.\s", re.S)

# NLLB looped words and clauses: "Linea Linea Linea Linea", "PR PR PR ...",
# "kwa kipindi kwa kipindi ...". One to three words repeated 3+ times in a row.
_LOOP_RE = re.compile(r"(?<!\w)((?:\w+[\s,]+){0,2}\w+)(?:[\s,]+\1(?!\w)){2,}", re.I)

# Whole-value length check for long sources, separate from the prose blowup above:
# a leaked prompt keeps the source's code spans and links, so prose stripping can
# hide it. Every 40+ character value above 2.5x English on 2026-11-27 was a leak or
# a loop; after the repairs the highest remaining ratio was 2.50.
_OVERLONG_MIN_EN = 40
_OVERLONG_FACTOR = 2.5

# CJK labels loop without spaces ("メニューメニューメヌー", "版本版本版本的版本"),
# which _LOOP_RE cannot see because it needs word breaks. Flag a 3+ character run
# repeated back to back, a 2-character run three times, or one character four
# times. Thai is left out: it legitimately doubles words (ที่ที่, นาทีที่).
# Measured 2026-11-27: 50 hits in the old zh/ja/ko catalogs, 0 after the repairs.
_CJK = "[぀-ヿ㐀-鿿가-힯]"
_CJK_LOOP_RE = re.compile(rf"({_CJK}{{3,}})\1|({_CJK}{{2}})\2\2|({_CJK})\3\3\3")

# Sentences NLLB invented ("Es el nombre de la persona que tiene", "là người có
# thể", "没有一个人"), shared with the TypeScript parity test. A phrase is excused
# only when the English matches its en_excuse regex.
INVENTED_PHRASES_PATH = HERE / "invented_phrases.json"
_invented_cache: dict[str, list[tuple[str, re.Pattern | None]]] | None = None


# Sindhi shares the Arabic script with Urdu, so the wrong-script check passes it, and
# NLLB wrote Sindhi into ur values ("Remove" shipped as a Sindhi word). These code
# points belong to Sindhi (some also to Saraiki or Pashto) and none is in the Urdu
# alphabet, whose own retroflex and nasal letters are U+0679, U+0688, U+0691, U+06BA.
# Sindhi text that uses only shared letters still passes.
_SINDHI_ONLY_RE = re.compile(
    "[ٺٻٽٿڀڃڄڇڊڌڍڏ"
    "ڙڦڪڱڳڻ۽۾]"
)


# Arabic code points Urdu does not write: yeh U+064A, kaf U+0643, teh marbuta
# U+0629, alef maksura U+0649 (Urdu uses U+06CC, U+06A9, U+06C1/U+06C3). Arabic
# words spelled only with shared letters still pass; a check on the "al-" article
# would also hit real Urdu such as "fi al-hal". Same set as ARABIC_IN_UR in the
# TS parity test.
_ARABIC_IN_UR_RE = re.compile("[\u064a\u0643\u0629\u0649]")

def _unexcused(rx: re.Pattern, en: str, loc: str) -> str | None:
    """First character of *loc* matching *rx* that English does not itself contain.

    Every match is examined: an excused letter earlier in the value must not hide
    a later one that English lacks.
    """
    return next((ch for ch in rx.findall(loc) if ch not in en), None)


def _brand_terms(project: str | None = None) -> tuple[str, ...]:
    """Do-not-translate terms: the one brand list, legacy-shield scope, the same terms the shield protects.

    *project* adds that project's stored layers (accepted terms, switched-off defaults); None is tool-wide only.
    """
    # bad_translations imports target_paths above, so scripts/.shared is on sys.path and the hub list imports.
    from hub.spans import brand_list  # noqa: PLC0415 - kept lazy so the CLI loads without the hub unless used

    return brand_list.effective(brand_list.SCOPE_SHIELD, project=project)


def _strip_literals(s: str, project: str | None = None) -> str:
    """Remove placeholders, code spans, URLs and brand names so only prose remains."""
    s = BACKTICK.sub(" ", s)
    s = URL.sub(" ", s)
    s = PH.sub(" ", s)
    for term in _brand_terms(project):
        s = s.replace(term, " ")
    return s


def load_blocklist(path: Path = BLOCKLIST_PATH) -> list[dict]:
    """Known-wrong renderings: {locale, en_regex, bad_regex}. Missing file = empty."""
    if not path.is_file():
        return []
    return safe_read.read_json(path, "bad_translations.load_blocklist", encoding="utf-8").get("entries", [])


def detect(en: str, loc: str, locale: str, blocklist: list[dict],
           project: str | None = None) -> list[tuple[str, str]]:
    """Return [(severity, reason)] for one translation; severity is 'hard' or 'soft'."""
    out: list[tuple[str, str]] = []
    if not loc.strip():
        # Empty output for a non-empty source is never valid.
        return [("hard", "empty")] if en.strip() else []

    # Leaked sentinels / control tokens. A token is excused only if English itself
    # contains it (e.g. a source that legitimately says "PH2" or "ZZ").
    for m in _LEAK_RE.finditer(loc):
        # Strip the "_" wrapper the regex adds so "PH2" in English excuses "_PH2_".
        if m.group(0).strip("_") in en:
            continue
        out.append(("hard", f"leak:{m.group(0)}"))
        break

    # Placeholder / code span / link drift versus English.
    for msg in placeholder_problems(en, loc):
        out.append(("hard", f"placeholder:{msg}"))

    prose = _strip_literals(en, project)
    letters = WORD.findall(prose)
    # Wrong script: real English prose in, none of the locale's script out.
    rx = _SCRIPT_RE.get(locale)
    # Require >=2 words (WORD = 3+ letter runs): a lone acronym/token ("URL",
    # "JSON") is legitimately kept in Latin by a correct translation; flagging it
    # made prune delete it on every run so the pending count never settled.
    if rx and loc != en and len(letters) >= 2 and not rx.search(loc):
        out.append(("hard", "wrong-script"))

    # Sindhi or Arabic letters in an Urdu value, unless English carries the letter.
    if locale == "ur":
        for label, ur_rx in (("sindhi", _SINDHI_ONLY_RE), ("arabic-letter", _ARABIC_IN_UR_RE)):
            ch = _unexcused(ur_rx, en, loc)
            if ch:
                out.append(("hard", f"{label}:U+{ord(ch):04X}"))

    # A product name (PRODUCT_NAMES, case-sensitive) translated or dropped. Counted, so a sentence naming it twice
    # cannot keep one and translate the other.
    for name in PRODUCT_NAMES:
        if loc.count(name) < en.count(name):
            out.append(("hard", f"product-name:{name}"))

    # Hallucinated continuation: output vastly longer than the source.
    # Compare PROSE to PROSE: placeholders/brands are stripped from both sides, or a
    # placeholder-heavy source ("{pkg} {to} needs {dep} {range}") looks short in
    # English but long in the locale and false-flags a correct translation.
    n_en = len(prose.strip())
    n_loc = len(_strip_literals(loc, project).strip())
    if n_en >= _MIN_EN_LEN_FOR_BLOWUP and n_loc > _BLOWUP_FACTOR * n_en + _BLOWUP_SLACK:
        out.append(("hard", f"blowup:{n_loc}>{_BLOWUP_FACTOR}x{n_en}"))
    out.extend(_mt_echo_flags(en, loc))
    out.extend(_invented_flags(en, loc, locale))

    # Known-wrong renderings of domain terms (data-driven; add entries as found).
    for entry in blocklist:
        if entry.get("locale") not in (locale, "*"):
            continue
        if re.search(entry["en_regex"], en, re.I) and re.search(entry["bad_regex"], loc):
            out.append(("hard", f"blocklist:{entry['bad_regex']}"))

    # Short-label heuristics (verify_locales) are noisy -> soft, never auto-purged.
    sus = suspicious(en, loc)
    if sus:
        out.append(("soft", f"label:{sus[1]}"))
    return out


def _strip_marks(s: str) -> str:
    """Drop combining marks so Devanagari/Bengali/Thai words stay whole for \\w.

    Python's \\w excludes vowel signs (category M*), so "संदेश संदेश संदेश" split
    into fragments and the loop check missed it. Removing the marks changes every
    copy of a word the same way, so a repeat is still a repeat.
    """
    return "".join(ch for ch in s if not unicodedata.category(ch).startswith("M"))


def _mt_echo_flags(en: str, loc: str) -> list[tuple[str, str]]:
    """HARD flags for a leaked MT prompt, a looped word/clause, or an overlong value.

    Each check is excused when the English itself has the pattern, so a source that
    really is a numbered list or repeats a word is never flagged.
    """
    out: list[tuple[str, str]] = []
    if _PROMPT_LIST_RE.search(loc) and not _PROMPT_LIST_RE.search(en):
        out.append(("hard", "prompt-leak"))
    loop = _LOOP_RE.search(_strip_marks(loc))
    if loop and not _LOOP_RE.search(_strip_marks(en)):
        out.append(("hard", f"loop:{loop.group(1)[:20]}"))
    # Whole-string lengths on purpose; see the _OVERLONG_* comment.
    if len(en) >= _OVERLONG_MIN_EN and len(loc) > _OVERLONG_FACTOR * len(en):
        out.append(("hard", f"overlong:{len(loc)}>{_OVERLONG_FACTOR}x{len(en)}"))
    # Spaceless loop; English never contains CJK, so no excuse check is needed.
    cjk = _CJK_LOOP_RE.search(loc)
    if cjk:
        out.append(("hard", f"loop:{cjk.group(0)[:20]}"))
    return out


def load_invented_phrases(path: Path | None = None) -> dict[str, list[tuple[str, re.Pattern | None]]]:
    """Locale -> [(lowercased phrase, compiled en_excuse or None)], cached.

    A missing file yields {} so the detector degrades instead of crashing a run.
    """
    global _invented_cache
    if path is None and _invented_cache is not None:
        return _invented_cache
    p = path or INVENTED_PHRASES_PATH
    table: dict[str, list[tuple[str, re.Pattern | None]]] = {}
    if p.is_file():
        data = safe_read.read_json(p, "bad_translations.load_invented_phrases", encoding="utf-8").get("phrases", {})
        for locale, items in data.items():
            # An empty en_excuse means the phrase is never legitimate.
            table[locale] = [
                (it["phrase"].lower(), re.compile(it["en_excuse"], re.I) if it.get("en_excuse") else None)
                for it in items
            ]
    if path is None:
        _invented_cache = table
    return table


def _invented_flags(en: str, loc: str, locale: str) -> list[tuple[str, str]]:
    """HARD flag for a known NLLB-invented phrase that the English does not justify."""
    low = loc.lower()
    for phrase, excuse in load_invented_phrases().get(locale, []):
        # Excused when the English really talks about the same thing (e.g. "person").
        if phrase in low and not (excuse and excuse.search(en)):
            return [("hard", f"invented:{phrase[:30]}")]
    return []


def prune_bad_cache_entries(
    cache: dict[str, str], locale: str, texts: list[str], dict_table: dict[str, str],
) -> int:
    """Auto-prune hook: drop cached translations with a HARD flag so the next
    gap-fill re-translates them. Checks every engine namespace, since the cache
    key depends on the engine that produced the entry. Returns number removed."""
    from mt_fallback import _cache_key, _provenance  # lazy: heavy module
    blocklist = load_blocklist()
    removed = 0
    for text in texts:
        if not text or text in dict_table:
            continue  # curated dictionary entries are never machine output
        for engine in ("qwen", "nllb", "google"):
            key = _cache_key(locale, text, engine)
            val = cache.get(key)
            if val is None:
                continue
            if _provenance.get(key) == "manual":
                continue  # manual overrides are authoritative, never auto-deleted
            if any(sev == "hard" for sev, _ in detect(text, val, locale, blocklist)):
                cache.pop(key, None)
                _provenance.pop(key, None)
                removed += 1
    return removed


def scan_shipped(ext: Path) -> dict[str, list[dict]]:
    """Scan shipped locale files (runtime + manifest) -> {locale: [finding]}."""
    blocklist = load_blocklist()
    fams, locales = discover(ext)
    found: dict[str, list[dict]] = {l: [] for l in locales}
    for fam, (src, pathfn) in fams.items():
        en = flatten(safe_read.read_json(src, "bad_translations.scan_shipped", encoding="utf-8"))
        for locale in locales:
            p = pathfn(locale)
            if not p.is_file():
                continue
            loc_map = flatten(safe_read.read_json(p, "bad_translations.scan_shipped", encoding="utf-8"))
            for key, ev in en.items():
                lv = loc_map.get(key)
                if not isinstance(lv, str) or not isinstance(ev, str):
                    continue
                for sev, reason in detect(ev, lv, locale, blocklist):
                    found[locale].append({"family": fam, "key": key, "severity": sev,
                                          "reason": reason, "en": ev, "value": lv})
    return found


# The cache namespaces of the old pipeline (the same three prune_bad_cache_entries walks).
_CACHE_ENGINES = ("qwen", "nllb", "google")


def _plain_reason(reason: str) -> str:
    """A detector id such as ``prompt-leak`` as words a person can read."""
    from hub.l10n import t  # lazy: the old target mode must not need the hub

    # Detector ids carry details after ":" ("loop:..."); the part before names the kind.
    kind = reason.split(":", 1)[0].replace("-", "_")
    return t(f"bad_translations.reason.{kind}")


def check_cache(project, *, purge: bool = False) -> dict:
    """The ``bad-translations.v1`` document: saved translations of the project's texts.

    The cache is keyed by (language, English), so only the project's own
    texts are looked up. Another project with the same English in the same
    language shares the entry, as it always has.
    """
    import mt_fallback  # lazy: heavy module
    import project_mode

    # Collect every (language, English); the old tool wrote either spelling of the tag.
    wanted: dict[tuple[str, str], tuple[str, ...]] = {}
    for item in project_mode.locale_files(project):
        tags = tuple(dict.fromkeys((item.ref.locale, item.ref.file_tag)))
        for entry in item.entries:
            if entry.english.strip():
                wanted[(item.ref.locale, entry.english)] = tags
    judged = judge_saved(wanted, project.name)
    undo_id = None
    # Save only when something goes, so a clean purge leaves the files and their backups alone.
    if purge and judged.doomed:
        # The removed values are journaled first (no journal, no purge), so Undo can put exactly them back.
        undo_id = _journal_purge({key: {"value": judged.cache[key], "provenance": mt_fallback._provenance.get(key)}
                                  for key in judged.doomed if key in judged.cache})
        for key in judged.doomed:
            judged.cache.pop(key, None)
            mt_fallback._provenance.pop(key, None)
        mt_fallback.save_mt_cache(judged.cache)
        mt_fallback.save_provenance()
    found = len(judged.doomed)
    doc = {"schema": "bad-translations.v1", "project": project.name, "checked": judged.checked, "found": found,
           "purged": found if purge else 0, "bad": judged.bad, "bad_truncated": found > len(judged.bad)}
    # Additive (plan 9.8): a purge that removed something names the journal its Undo reads.
    if undo_id is not None:
        doc["undo_id"] = undo_id
    return doc


# The purge undo journal: one file per purge beside the saved translations, so the removed values can be put back.
UNDO_FOLDER = "bad_translations_undo"
# Why an Undo did nothing (the screen words each one).
UNDO_UNKNOWN, UNDO_ALREADY = "unknown", "already"
_UNDO_ID = re.compile(r"^[0-9a-f]{12}$")


def _undo_folder():
    """The journal folder, beside the saved translations (tests point the cache folder at a temp folder)."""
    import mt_fallback  # lazy: heavy module

    return mt_fallback._CACHE_DIR / UNDO_FOLDER


def _journal_purge(removed: dict) -> str:
    """Write the removed entries (value and provenance per cache key) to a new journal file; returns its id.

    Written through a temp file and a rename, so a crash leaves no half journal; an OSError stops the purge.
    """
    import os  # noqa: PLC0415 - only the purge writes
    import uuid  # noqa: PLC0415

    folder = _undo_folder()
    folder.mkdir(parents=True, exist_ok=True)
    undo_id = uuid.uuid4().hex[:12]
    path = folder / f"{undo_id}.json"
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"schema": "bad-translations-journal.v1", "entries": removed, "undone": False},
                              ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return undo_id


def undo_purge(undo_id: str) -> dict:
    """Put back the saved translations purge *undo_id* removed; the ``bad-translations-undo.v1`` document.

    A key that holds a value again (a later run saved a new translation for it) is left alone and counted in
    ``kept``: Undo never writes over a newer value. A journal undone before refuses (``already``), so a second
    Undo cannot put old values back over later work.
    """
    import os  # noqa: PLC0415
    import mt_fallback  # lazy: heavy module

    doc = {"schema": "bad-translations-undo.v1", "ok": False, "restored": 0, "kept": 0, "refused_reason": None}
    path = _undo_folder() / f"{undo_id}.json" if _UNDO_ID.fullmatch(undo_id or "") else None
    if path is None or not path.is_file():
        return {**doc, "refused_reason": UNDO_UNKNOWN}
    journal = safe_read.read_json(path, "bad_translations.undo_purge", encoding="utf-8")
    entries = journal.get("entries") if isinstance(journal, dict) else None
    # Fix (review): a damaged journal ended in a KeyError traceback part-way through the loop. Every entry is
    # checked before the cache is touched, so a damaged one refuses the whole Undo (ValueError, which
    # run_project reports) and nothing is written.
    if not isinstance(entries, dict) or not all(isinstance(e, dict) and "value" in e for e in entries.values()):
        raise ValueError(f"undo journal {path.name} is damaged")
    if journal.get("undone"):
        return {**doc, "refused_reason": UNDO_ALREADY}
    # Both loads fail loudly on a damaged file, so an Undo never saves over it.
    cache = mt_fallback.load_mt_cache()
    mt_fallback.load_provenance()
    restored = kept = 0
    for key, entry in entries.items():
        # A newer value owns this key now: it stays.
        if key in cache:
            kept += 1
            continue
        cache[key] = entry["value"]
        if entry.get("provenance") is not None:
            mt_fallback._provenance[key] = entry["provenance"]
        restored += 1
    if restored:
        mt_fallback.save_mt_cache(cache)
        mt_fallback.save_provenance()
    journal["undone"] = True
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(journal, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return {**doc, "ok": True, "restored": restored, "kept": kept}


@dataclass
class Judged:
    """What :func:`judge_saved` found."""

    checked: int            # saved translations looked at
    bad: list[dict]         # the listed rows (capped)
    doomed: list[str]       # cache keys of every bad one
    cache: dict[str, str]   # the loaded cache, for a purge to save


def judge_saved(wanted: dict[tuple[str, str], tuple[str, ...]], project: str | None = None) -> Judged:
    """Judge the saved translations of ``(language, English) -> tag spellings``; writes nothing.

    One judge for ``--check``/``--purge`` and for the project check, so their counts agree.
    """
    import mt_fallback  # lazy: heavy module
    import project_mode

    # Both loads fail loudly on a damaged file, so a purge never saves over it.
    cache = mt_fallback.load_mt_cache()
    mt_fallback.load_provenance()
    provenance = mt_fallback._provenance
    blocklist = load_blocklist()
    bad: list[dict] = []
    doomed: list[str] = []
    seen: set[str] = set()
    for (locale, english), tags in wanted.items():
        for tag in tags:
            for engine in _CACHE_ENGINES:
                key = mt_fallback._cache_key(tag, english, engine)
                value = cache.get(key)
                if value is None or key in seen:
                    continue
                seen.add(key)
                # A value a person set by hand is theirs: not judged, never removed.
                if provenance.get(key) == "manual":
                    continue
                hard = [r for s, r in detect(english, value, project_mode.base_language(locale), blocklist, project)
                        if s == "hard"]
                if not hard:
                    continue
                doomed.append(key)
                if len(bad) < project_mode.LIST_CAP:
                    bad.append({"locale": locale, "english": english, "value": value,
                                "reason": _plain_reason(hard[0])})
    return Judged(len(seen), bad, doomed, cache)


def run_project(args) -> int:
    """``--project``: check (or purge) saved translations; exit 0 when it ran, 2 when it cannot."""
    import mt_fallback
    import project_mode

    try:
        project = project_mode.open_project(args.project, args.settings_dir)
        # --undo (plan 9.8): the Undo of one purge; the project is opened only to refuse an unknown one.
        if args.undo:
            undone = undo_purge(args.undo)
            project_mode.print_json(undone) if args.json else project_mode.say(
                f"restored {undone['restored']}, kept {undone['kept']} newer" if undone["ok"]
                else f"not undone: {undone['refused_reason']}")
            return project_mode.OK if undone["ok"] else project_mode.FAILED
        doc = check_cache(project, purge=args.purge)
    except (project_mode.ProjectError, mt_fallback.CacheLoadError, OSError, ValueError) as exc:
        return project_mode.fail(f"bad_translations: {exc}")
    if args.json:
        project_mode.print_json(doc)
    else:
        for row in doc["bad"]:
            project_mode.say(f"  [{row['locale']}] {row['reason']}: {row['value'][:80]!r}")
        project_mode.say(f"saved translations: {doc['checked']} checked, {doc['found']} bad, "
                         f"{doc['purged']} removed")
    return project_mode.OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if any HARD flag ships")
    ap.add_argument("--purge", action="store_true",
                    help="delete HARD-flagged entries from the MT cache (next generate refills)")
    # The scratch folder (SAROPA_TRANSLATE_SCRATCH_DIR, else the system temp folder), never a fixed drive.
    ap.add_argument("--out", default=machine_defaults.scratch_file("bad_translations.json"), help="candidates JSON")
    # None, not the default folder, so an explicit --ext beside --project can be refused.
    ap.add_argument("--ext")
    ap.add_argument("--project", help="check a project's saved translations: folder or registered name")
    ap.add_argument("--settings-dir", help="the tool's data folder (for --project)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON (with --project)")
    ap.add_argument("--undo", metavar="ID", help="put back the saved translations the purge with this undo_id removed (with --project)")
    args = ap.parse_args(argv)

    if args.project:
        if args.ext:
            ap.error("use --project or --ext, not both")
        # --check promises to write nothing, so it cannot be combined with --purge.
        if args.check and args.purge:
            ap.error("use --check or --purge, not both")
        # An Undo is its own action: never combined with a check or a purge.
        if args.undo and (args.check or args.purge):
            ap.error("use --undo alone")
        return run_project(args)
    if args.json:
        ap.error("--json needs --project")
    # The Undo reads the saved translations of a project's tool folder, like the purge it takes back.
    if args.undo:
        ap.error("--undo needs --project")

    # Refuse an unset or protected target and output path up front.
    ext = target_paths.require_target("bad_translations", args.ext or str(EXT))
    if args.out and not args.check:
        target_paths.require_writable(args.out, "bad_translations --out")
    found = scan_shipped(ext)
    hard = Counter()
    soft = Counter()
    for locale, items in found.items():
        for it in items:
            (hard if it["severity"] == "hard" else soft)[locale] += 1
    print(f"{'locale':8}{'hard':>6}{'soft':>6}")
    for locale in sorted(found):
        print(f"{locale:8}{hard[locale]:>6}{soft[locale]:>6}")
    total_hard = sum(hard.values())
    print(f"TOTAL hard={total_hard} soft={sum(soft.values())}")

    if args.out and not args.check:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"candidates -> {out}")

    if args.purge:
        # Purge works on the cache (the generator's source of truth); the shipped
        # files are rewritten from it on the next generate run.
        from mt_fallback import (
            _CACHE_PATH, load_mt_cache, load_provenance, save_mt_cache, save_provenance,
        )
        # No backup is made here: both saves below copy the current file to
        # <name>.bak first, so a wrong purge can be undone by copying it back.
        # A copy of our own used to run before the load, and with a damaged
        # cache it replaced the only good backup with the damaged file.
        had_cache = _CACHE_PATH.is_file()
        cache = load_mt_cache()
        load_provenance()
        removed = 0
        for locale, items in found.items():
            # Only English sources that carry a HARD flag are candidates; the prune
            # re-runs the detector on the CACHED value, so a clean cache entry stays.
            texts = sorted({it["en"] for it in items if it["severity"] == "hard"})
            removed += prune_bad_cache_entries(cache, locale, texts, {})
        try:
            save_mt_cache(cache)
            save_provenance()
        except OSError as exc:
            # A held or unwritable file: the message already names it, so show
            # that instead of a traceback. Running --purge again is safe.
            sys.stderr.write(f"bad_translations: purge not fully saved: {exc}\n")
            return 2
        # Tell the owner where the pre-purge cache is. Only when there was one:
        # otherwise any .bak on disk is from an earlier run, not this purge.
        if had_cache:
            print(f"cache backup -> {_CACHE_PATH.with_name(_CACHE_PATH.name + '.bak')}")
        print(f"purged {removed} cache entr{'y' if removed == 1 else 'ies'}; "
              "run generate_translations.py to refill them")
    if args.check:
        return 1 if total_hard else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
