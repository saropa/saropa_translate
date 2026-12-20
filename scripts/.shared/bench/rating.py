"""Check ratings (n/10) per model and language, and the paired comparison with the default model.

Owner rulings this module implements (no model judge, no native speakers):

* The rating is 10 x (strings that pass every hard check after the automatic fixes) / (strings tested),
  one decimal, per language and overall. The "automatic fixes" are the whitespace and line-break repair
  (``hub.validate.edge_repair``); a re-scored run (``bench.rescore``) already carries the repaired verdict
  in ``hard`` and the verdict before the repair in ``hard_unrepaired``, and both are kept here.
* A language with fewer than ``RATING_MIN_STRINGS`` (40) tested strings has no rating: ``None``
  ("not tested"), never 0 (R24). The overall rating pools only the languages that reach the minimum, so a
  thin language never moves it and never hides in it; the strings of thin languages are counted apart.
* The pass gate is a paired comparison with the current default on the same rows (same locale and string
  id): a candidate passes when it is no worse (losses do not exceed wins). Wins, ties and losses are counted
  on the rows where they differ; rows only one of the two answered are counted as unpaired, never as ties.
* The score measures that placeholders, plural forms and structure survive, not how natural the wording
  is. Every note ends with that sentence.

Row set and system: each candidate is rated on its full-set system, the one ``bench.report`` uses for the
full set (``run_meta.full_combo``). That system holds the full-phase and matrix-phase answers of one fixed
set of rows (round 1: 501 rows, 167 per language). The 132-row matrix sets of the other systems are never
mixed in. This is a preset, not the best mode found from the matrix (analysis defect 9).

Contract: ``docs/contracts/bench-rating.v1.md``.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict

from bench import locales as bench_locales
from hub.l10n import t
from hub.models import model_quality
from hub.validate import cldr_plurals

RATING_SCHEMA = "bench-rating.v1"
MINIMUM = model_quality.RATING_MIN_STRINGS
# Verdicts of the paired comparison. "default" is the reference model itself.
PASS, FAIL, NOT_TESTED, DEFAULT = "pass", "fail", "not_tested", "default"

# What a local CLDR copy said about Hebrew plural forms. Reproduce with Node.js (nothing to install):
#   node -e "console.log(new Intl.PluralRules('he').resolvedOptions().pluralCategories, process.versions.cldr)"
# Node v25.2.1 with ICU 77.1 printed [ 'one', 'two', 'other' ] and CLDR 47.0 on 2026-12-20. CLDR 42 removed
# the Hebrew "many" form, so the list "one, two, many, other" is the pre-42 rule. The file for CLDR 49 (the
# release the code table cites) is not on this PC, so 49 itself stays unverified; the Hebrew rule did not
# change between 42 and 47. Keys are language codes; a language without an entry is "unverified".
LOCAL_CLDR_CHECKS: dict[str, dict] = {
    "he": {"categories": ["one", "two", "other"], "cldr": "47.0",
           "checked_with": "Node.js v25.2.1, ICU 77.1, Intl.PluralRules", "date": "2026-12-20"},
}

# Finding id (hub validator form first, then the benchmark's own) to the sentence group it is counted under.
# Several ids can share one plain sentence; a string is counted once per group however many ids it has in it.
_GROUP_OF: dict[str, str] = {}
_GROUPS: dict[str, tuple[str, ...]] = {
    "plural_missing": ("icu.categories", "icu_category_missing"),
    "icu_broken": ("icu.parse", "icu.skeleton", "icu.hash_count", "icu.keyword_translated", "icu.selector_overlap",
                   "icu.exact_form_shared", "icu_parse", "icu_skeleton", "icu_branch_spans", "icu_category_invalid",
                   "icu_pound", "icu_exact_form_shared", "icu_source_unparsed"),
    "placeholders": ("parity.count",),
    "protected_words": ("dnt.count", "brand_count"),
    "braces": ("brace.imbalance", "brace_balance"),
    "line_breaks": ("parity.newline_count", "newline.escaped", "newline_count"),
    "edge_spaces": ("parity.whitespace_edge", "markup.spacing", "edge_whitespace"),
    "tag_order": ("parity.pair_order", "pair_order"),
    "stray_marker": ("residue.mask", "residue.qmark", "residue"),
    "instructions_repeated": ("leak.prompt", "leak.code", "leak.commentary", "leak.think_token", "loop.adjacent",
                              "loop.echo", "loop.run", "known_bad", "invented.phrase", "tag.invented",
                              "prompt_leak", "control_token", "echo"),
    "empty": ("empty",),
    "cut_off": ("truncated",),
    "unreadable": ("structured_parse",),
    "too_long": ("length.blowup", "length_ratio"),
    "wrong_letters": ("script.foreign_letters", "script.variant", "wrong_script"),
    "garbled": ("encoding.mojibake",),
}
for _group, _ids in _GROUPS.items():
    for _id in _ids:
        _GROUP_OF[_id] = _group
# Order lines are listed in when counts tie: structure problems first, then text problems.
_GROUP_ORDER = {g: i for i, g in enumerate(list(_GROUPS) + ["other"])}
# "he needs ['two', 'many']" in the validator's detail names the missing categories.
_MISSING = re.compile(r"needs \[(.*?)\]")


def group_of(finding_id: str) -> str:
    """The sentence group of a finding id; ``other`` for an id with no plain sentence yet."""
    return _GROUP_OF.get(finding_id, "other")


def missing_categories(detail: str) -> list[str]:
    """Plural categories named in an ``icu.categories`` detail ("one: he needs ['two']"), in order; [] if none."""
    found = _MISSING.search(detail or "")
    return re.findall(r"[a-z]+", found.group(1)) if found else []


def _passes(rec: dict) -> bool:
    """True when the final answer passes every hard check (after the automatic fixes, for a re-scored run)."""
    return not rec.get("hard")


def _passes_unrepaired(rec: dict) -> bool:
    """True when the answer would pass without the automatic fixes; a record without that field was never repaired."""
    return not rec.get("hard_unrepaired", rec.get("hard"))


def display_name(tag: str, model_id: str) -> str:
    """A model's name for sentences: its tag without the download site and publisher ("Hy-MT3-7B-GGUF:Q4_K_M")."""
    return (tag or model_id).rsplit("/", 1)[-1]


def _language_name(locale: str) -> str:
    """English name of a language for the notes (a screen passes it on to its own translation)."""
    return bench_locales.ENGLISH_NAMES.get(locale, locale)


def _problem_counts(rows: list[dict]) -> Counter:
    """Strings per sentence line: (group, category or '') to the number of rows with a hard finding in it."""
    counts: Counter = Counter()
    for rec in rows:
        seen: set[tuple[str, str]] = set()
        for f in rec.get("findings", []):
            if f.get("severity") != "hard":
                continue
            group = group_of(f["id"])
            if group == "plural_missing":
                # One line per missing form: the Hebrew dual form ("two") is its own line, never merged.
                for category in missing_categories(f.get("detail", "")) or [""]:
                    seen.add((group, category))
            else:
                seen.add((group, ""))
        counts.update(seen)
    return counts


def note_lines(locale: str, rows: list[dict]) -> list[dict]:
    """Plain-words lines for one language: ``{key, params, text}`` each, most strings first.

    Built from the per-language counts after the automatic fixes. Every line is a bundle sentence with named
    values, so a screen can show ``text`` or translate ``key`` with ``params`` itself.
    """
    where, total = _language_name(locale), len(rows)
    lines: list[dict] = []
    repaired = sum(1 for r in rows if r.get("repairs"))
    counts = _problem_counts(rows)
    for (group, category), count in sorted(counts.items(), key=lambda kv: (-kv[1], _GROUP_ORDER[kv[0][0]], kv[0][1])):
        params = {"where": where, "count": count, "total": total}
        if group == "plural_missing":
            params["category"] = category or "?"
        lines.append(_line(f"bench.rating.{group}", params))
    # Nothing failed: say so instead of an empty note.
    if not counts:
        lines.append(_line("bench.rating.clean", {"where": where, "total": total}))
    # What the automatic fixes did, so the repaired verdict is never silent.
    if repaired:
        lines.append(_line("bench.rating.fixed", {"where": where, "count": repaired, "total": total}))
    return lines


def _line(key: str, params: dict) -> dict:
    """One note line: its bundle key, the values and the English text."""
    return {"key": key, "params": params, "text": t(key, **params)}


def _scope_line() -> dict:
    """The fixed sentence every note carries: what the score does and does not measure."""
    return _line("bench.rating.scope", {})


def _cell(locale: str, rows: list[dict]) -> dict:
    """The rating cell of one language: counts, rating (or None) and the note."""
    tested = len(rows)
    passed = sum(1 for r in rows if _passes(r))
    rating = model_quality.rating_value(passed, tested)
    cell = {"rating": rating, "status": "measured" if rating is not None else "not tested",
            "passed": passed, "tested": tested, "passed_unrepaired": sum(1 for r in rows if _passes_unrepaired(r)),
            "repaired": sum(1 for r in rows if r.get("repairs")), "minimum": MINIMUM}
    if rating is None:
        # Fewer strings than the minimum: the note says why there is no number.
        cell["note"] = [_line("bench.rating.not_tested", {"where": _language_name(locale), "minimum": MINIMUM,
                                                          "count": tested})]
    else:
        cell["note"] = note_lines(locale, rows)
    cell["note"].append(_scope_line())
    return cell


def plural_rule(locale: str) -> dict | None:
    """What the code and a local CLDR copy say a language's plural forms are; None when the code has no entry."""
    categories = cldr_plurals.categories(locale)
    # A language the code table does not know has no rule to report.
    if categories is None:
        return None
    local = LOCAL_CLDR_CHECKS.get(locale)
    # Verified only when a local CLDR copy was read and agrees with the code's list.
    agrees = bool(local) and set(local["categories"]) == set(categories)
    return {"language": locale, "categories": [c for c in cldr_plurals.ORDER if c in categories],
            "code_table": "scripts/.shared/hub/validate/cldr_plurals.py (CLDR 49)",
            "local_cldr": local, "status": "verified" if agrees else "unverified"}


def row_set(final_by_candidate: dict[str, dict], meta: dict) -> dict:
    """What fixed set of rows the ratings rest on, with a fingerprint to compare runs."""
    keys = {cid: sorted(rows) for cid, rows in final_by_candidate.items()}
    first = next(iter(keys.values()), [])
    per_language = Counter(locale for locale, _ in first)
    same = all(k == first for k in keys.values())
    digest = hashlib.sha256("\n".join(f"{loc}/{rid}" for loc, rid in first).encode("utf-8")).hexdigest()
    return {"set": meta.get("set"), "set_sha256": meta.get("set_sha256"), "rows": len(first),
            "per_language": dict(sorted(per_language.items())), "ids_sha256": digest,
            "same_rows_for_every_model": same,
            "description": "the full-set system of each model: full-phase and matrix-phase answers on one fixed set of rows"}


def pair(candidate: dict[tuple, dict], default: dict[tuple, dict], locale: str | None = None) -> dict:
    """Win, tie and loss counts of *candidate* against *default* on the rows both answered.

    Both arguments map ``(locale, row_id)`` to the final answer. ``locale`` limits the count to one language.
    A win is a string the candidate passes and the default fails; a loss the reverse; ties are rows both pass
    or both fail. Rows only one side answered are ``unpaired`` and never counted as ties.
    """
    keys = [k for k in candidate if locale is None or k[0] == locale]
    both = [k for k in keys if k in default]
    wins = sum(1 for k in both if _passes(candidate[k]) and not _passes(default[k]))
    losses = sum(1 for k in both if not _passes(candidate[k]) and _passes(default[k]))
    tie_pass = sum(1 for k in both if _passes(candidate[k]) and _passes(default[k]))
    tie_fail = len(both) - wins - losses - tie_pass
    only_default = [k for k in default if (locale is None or k[0] == locale) and k not in candidate]
    return {"paired": len(both), "wins": wins, "losses": losses, "ties_pass": tie_pass, "ties_fail": tie_fail,
            "differ": wins + losses, "unpaired_candidate": len(keys) - len(both), "unpaired_default": len(only_default),
            "verdict": NOT_TESTED if len(both) < MINIMUM else PASS if wins >= losses else FAIL}


def _paired_block(candidate: dict, default: dict, languages: list[str]) -> dict:
    """Paired counts per language and overall (pooling only the languages that reach the minimum)."""
    per_language = {loc: pair(candidate, default, loc) for loc in languages}
    qualifying = {loc for loc, p in per_language.items() if p["verdict"] != NOT_TESTED}
    pooled_c = {k: v for k, v in candidate.items() if k[0] in qualifying}
    pooled_d = {k: v for k, v in default.items() if k[0] in qualifying}
    overall = pair(pooled_c, pooled_d) if qualifying else pair({}, {})
    # Rows of thin languages are counted apart so they are neither lost nor mixed into the pooled figure.
    overall["languages_counted"] = sorted(qualifying)
    overall["under_minimum_rows"] = sum(p["paired"] for loc, p in per_language.items() if loc not in qualifying)
    return {"overall": overall, "languages": per_language}


def verdict_texts(model: str, default: str, paired: dict) -> dict:
    """The plain-words verdict, the languages where the candidate is worse, and the next action."""
    overall = paired["overall"]
    verdict = overall["verdict"]
    params = {"model": model, "default": default, "wins": overall["wins"], "losses": overall["losses"],
              "differ": overall["differ"], "minimum": MINIMUM, "count": overall["paired"]}
    if verdict == NOT_TESTED:
        text, action = "bench.rating.verdict_not_tested", "bench.rating.next_not_tested"
    elif not overall["differ"]:
        text, action = "bench.rating.verdict_even", "bench.rating.next_pass"
    elif verdict == PASS:
        text, action = "bench.rating.verdict_pass", "bench.rating.next_pass"
    else:
        text, action = "bench.rating.verdict_fail", "bench.rating.next_fail"
    out = {"verdict_text": _line(text, params), "next_action": _line(action, params)}
    worse = [_language_name(loc) for loc, p in paired["languages"].items() if p["verdict"] == FAIL]
    # A candidate can be no worse overall and still lose in one language: name it.
    out["worse_in"] = _line("bench.rating.verdict_worse_in", {**params, "languages": ", ".join(worse)}) if worse else None
    return out


def compute(final: dict[tuple, dict], systems: dict[str, tuple], meta: dict, default_id: str,
            models: dict[str, dict] | None = None) -> dict | None:
    """The ``bench-rating.v1`` document for a run, or None when it has no full-set system.

    *final* is ``blind.final_answers`` of the run, *systems* maps a candidate to its full-set system
    (candidate, mode, output), *models* optionally maps a candidate to ``{model_id, tag}``.
    """
    # No full-set system means no fixed row set to rate on.
    if not systems:
        return None
    models = models or {}
    by_candidate = {cid: {(k[3], k[4]): rec for k, rec in final.items() if k[:3] == system}
                    for cid, system in systems.items()}
    languages = list(meta.get("locales") or sorted({loc for rows in by_candidate.values() for loc, _ in rows}))
    default_rows = by_candidate.get(default_id)
    entries = []
    for cid, system in sorted(systems.items()):
        rows_by_lang = {loc: [rec for (l, _), rec in sorted(by_candidate[cid].items()) if l == loc] for loc in languages}
        cells = {loc: _cell(loc, rows) for loc, rows in rows_by_lang.items()}
        counted = [loc for loc, c in cells.items() if c["rating"] is not None]
        pooled = [r for loc in counted for r in rows_by_lang[loc]]
        overall = _cell("", pooled) if pooled else {
            "rating": None, "status": "not tested", "passed": 0, "tested": 0, "passed_unrepaired": 0, "repaired": 0,
            "minimum": MINIMUM, "note": [_line("bench.rating.not_tested", {"where": t("bench.rating.all_languages"),
                                                                           "minimum": MINIMUM, "count": 0}),
                                         _scope_line()]}
        # The overall note lists each counted language on its own (hide nothing), then the fixed sentence once.
        if counted:
            overall["note"] = [line for loc in counted for line in cells[loc]["note"][:-1]] + [_scope_line()]
        overall["languages_counted"] = counted
        overall["under_minimum_strings"] = sum(len(rows_by_lang[loc]) for loc in languages if loc not in counted)
        info = models.get(cid) or {}
        entry = {"id": cid, "model_id": info.get("model_id", cid), "tag": info.get("tag", ""),
                 "name": display_name(info.get("tag", ""), info.get("model_id", cid)),
                 "mode": f"{system[1]}/{system[2]}/{cid}", "is_default": cid == default_id,
                 "overall": overall, "languages": cells,
                 "plural_rules": {loc: rule for loc in languages if (rule := plural_rule(loc))}}
        # The comparison: the default is the reference; others get counts, a verdict and a next action.
        if cid == default_id:
            entry.update(paired=None, verdict=DEFAULT, verdict_text=_line(
                "bench.rating.default_row", {"model": entry["name"]}), next_action=None, worse_in=None)
        elif default_rows is None:
            entry.update(paired=None, verdict=NOT_TESTED, verdict_text=_line(
                "bench.rating.no_default", {"default": default_id}), next_action=None, worse_in=None)
        else:
            block = _paired_block(by_candidate[cid], default_rows, languages)
            default_info = models.get(default_id) or {}
            default_name = display_name(default_info.get("tag", ""), default_info.get("model_id", default_id))
            entry.update(paired=block, verdict=block["overall"]["verdict"],
                         **verdict_texts(entry["name"], default_name, block))
        entries.append(entry)
    return {"schema": RATING_SCHEMA, "formula": "10 x passed / tested, one decimal, half up", "minimum": MINIMUM,
            "default": default_id, "languages": languages,
            "row_set": row_set(by_candidate, meta), "models": entries,
            "rule": "every model on its full-set system (run_meta.full_combo); strings that pass every hard check "
                    "after the whitespace and line-break repair; no model judge, no native speakers"}


def quality_records(doc: dict, base: dict) -> list[dict]:
    """Quality-store records (``quality.v1``) for the ratings of *doc*, one per model and language.

    *base* holds the fields every record shares (test id, date, domain, judge text and so on). A language with
    tested strings but under the minimum gets a record whose value is null, so the store says "not tested" with
    its sample size; a language with no strings gets no record. The overall record covers the languages that
    reach the minimum and is left out when none does. Each record carries its note lines.
    """
    out: list[dict] = []
    for entry in doc["models"]:
        shared = {**base, "model_id": entry["model_id"], "model_tag": entry["tag"],
                  "mode": entry["mode"], "source": "measured", "metric": model_quality.RATING_METRIC}
        cells = [("*", entry["overall"])] + list(entry["languages"].items())
        for locale, cell in cells:
            # Nothing tested: no sample size, so no measured record at all.
            if not cell["tested"]:
                continue
            out.append({**shared, "locale": locale, "numerator": cell["passed"], "denominator": cell["tested"],
                        "value": cell["rating"], "note_lines": cell["note"]})
    return out


def import_ratings(records_path, store_path=None, registry: list[dict] | None = None, *, dry_run: bool = True) -> dict:
    """Validate the rating records in *records_path* and merge them into the quality store; a preview by default.

    This is the existing Compare Models import path (``model_quality.import_records``, the same one
    ``translate.py models quality-import`` uses) with one difference: it previews unless the caller passes
    ``dry_run=False`` on purpose, so calling it by accident never writes into the real store. Returns the
    importer's counts ``{"added", "unchanged", "total"}``. A refusal raises ``model_quality.QualityError``.
    """
    from pathlib import Path  # noqa: PLC0415 - only the importer needs it
    records = model_quality.read_records(Path(records_path))
    return model_quality.import_records(records, Path(store_path) if store_path else None, registry, dry_run=dry_run)
