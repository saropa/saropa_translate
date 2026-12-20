"""Check ratings (n/10), the minimum-sample rule, null handling, the paired comparison and the note sentences.

Synthetic answers only: no model, no network, no real data folder (the isolation helper loads first and every
store lives in a temporary folder).
"""
import sys
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from bench import rating  # noqa: E402
from hub.models import model_quality  # noqa: E402


def rec(locale: str, row: str, hard: int = 0, hard_unrepaired: int | None = None, findings: list | None = None,
        repairs: list | None = None) -> dict:
    """One final answer: hard count after the automatic fixes, before them, hard findings and repair kinds."""
    out = {"locale": locale, "row_id": row, "hard": hard, "findings": findings or [], "repairs": repairs or []}
    if hard_unrepaired is not None:
        out["hard_unrepaired"] = hard_unrepaired
    return out


def hard_finding(check_id: str, detail: str = "") -> dict:
    """A hard finding in the stored form."""
    return {"id": check_id, "severity": "hard", "detail": detail}


def rows(locale: str, count: int, failing: set | None = None, prefix: str = "r") -> dict:
    """``(locale, row_id)`` to a final answer; the ids in *failing* fail one check."""
    failing = failing or set()
    return {(locale, f"{prefix}{i}"): rec(locale, f"{prefix}{i}", hard=int(i in failing),
                                          findings=[hard_finding("parity.count")] if i in failing else [])
            for i in range(count)}


class RatingMathTests(unittest.TestCase):
    """Rating = 10 x passed / tested, one decimal, half up, null below the minimum."""

    def test_formula(self):
        """467 of 501 is 9.3; all passing is 10.0; none passing is a measured 0.0, not a missing value."""
        self.assertEqual(model_quality.rating_value(467, 501), 9.3)
        self.assertEqual(model_quality.rating_value(50, 50), 10.0)
        self.assertEqual(model_quality.rating_value(0, 50), 0.0)

    def test_rounds_half_up(self):
        """37 of 40 is exactly 9.25: half up gives 9.3 (binary float rounding would give 9.2)."""
        self.assertEqual(model_quality.rating_value(37, 40), 9.3)

    def test_minimum_is_forty(self):
        """39 strings are not tested (None); 40 are rated."""
        self.assertIsNone(model_quality.rating_value(39, 39))
        self.assertEqual(model_quality.rating_value(40, 40), 10.0)
        self.assertEqual(rating.MINIMUM, 40)

    def test_nothing_tested_is_none_not_zero(self):
        """No strings gives None, never 0."""
        self.assertIsNone(model_quality.rating_value(0, 0))


class CellTests(unittest.TestCase):
    """The per-language cell: counts, status and both verdicts."""

    def test_cell_keeps_both_verdicts(self):
        """The repaired verdict decides the rating; the unrepaired count is kept beside it."""
        answers = [rec("he", "a", 0, hard_unrepaired=1, repairs=["edge_whitespace"])] + \
                  [rec("he", f"r{i}") for i in range(49)]
        cell = rating._cell("he", answers)
        self.assertEqual((cell["passed"], cell["passed_unrepaired"], cell["tested"], cell["repaired"]), (50, 49, 50, 1))
        self.assertEqual(cell["rating"], 10.0)

    def test_under_minimum_is_not_tested(self):
        """39 strings: rating null, status 'not tested', a note saying why and the fixed sentence last."""
        cell = rating._cell("de", [rec("de", f"r{i}") for i in range(39)])
        self.assertIsNone(cell["rating"])
        self.assertEqual(cell["status"], "not tested")
        self.assertEqual(cell["note"][0]["key"], "bench.rating.not_tested")
        self.assertEqual(cell["note"][-1]["key"], "bench.rating.scope")

    def test_no_rows_is_not_tested(self):
        """A language with no answers is null with zero tested."""
        cell = rating._cell("ja", [])
        self.assertEqual((cell["rating"], cell["tested"]), (None, 0))


class NoteTests(unittest.TestCase):
    """The plain-words lines built from the counts after the repair."""

    def test_hebrew_two_is_its_own_line(self):
        """A missing 'two' form is its own line with its own count, apart from other structure problems."""
        answers = [rec("he", "a", 1, findings=[hard_finding("icu.categories", "count: he needs ['two']")]),
                   rec("he", "b", 1, findings=[hard_finding("icu.categories", "hidden: he needs ['two']")]),
                   rec("he", "c", 1, findings=[hard_finding("icu.parse", "broken")])] + \
                  [rec("he", f"r{i}") for i in range(37)]
        lines = rating.note_lines("he", answers)
        plural = [x for x in lines if x["key"] == "bench.rating.plural_missing"]
        self.assertEqual(len(plural), 1)
        self.assertEqual((plural[0]["params"]["count"], plural[0]["params"]["category"], plural[0]["params"]["total"]),
                         (2, "two", 40))
        self.assertIn("Hebrew", plural[0]["text"])
        self.assertIn('"two"', plural[0]["text"])
        # The structure break is a different line: not merged into the plural line.
        self.assertEqual([x["params"]["count"] for x in lines if x["key"] == "bench.rating.icu_broken"], [1])

    def test_a_string_counts_once_per_line(self):
        """Two placeholder findings in one string are one string in the line."""
        answers = [rec("de", "a", 2, findings=[hard_finding("parity.count"), hard_finding("parity.count")])]
        lines = rating.note_lines("de", answers)
        self.assertEqual(lines[0]["params"]["count"], 1)

    def test_missing_categories_parse(self):
        """The validator's detail names every missing form."""
        self.assertEqual(rating.missing_categories("one: ar needs ['two', 'few']"), ["two", "few"])
        self.assertEqual(rating.missing_categories("no names here"), [])

    def test_clean_language_and_fixed_line(self):
        """A language with no problems says so; strings fixed automatically get their own line."""
        lines = rating.note_lines("de", [rec("de", "a", repairs=["edge_whitespace"]), rec("de", "b")])
        self.assertEqual([x["key"] for x in lines], ["bench.rating.clean", "bench.rating.fixed"])
        self.assertEqual(lines[1]["params"]["count"], 1)

    def test_unknown_check_has_a_plain_fallback(self):
        """A check with no sentence yet is still counted, under a plain 'other' line."""
        lines = rating.note_lines("de", [rec("de", "a", 1, findings=[hard_finding("brand.new_check")])])
        self.assertEqual(lines[0]["key"], "bench.rating.other")

    def test_every_note_ends_with_the_fixed_sentence(self):
        """The scope sentence closes the note of a rated cell, exactly as the owner worded it."""
        cell = rating._cell("de", [rec("de", f"r{i}") for i in range(40)])
        self.assertEqual(cell["note"][-1]["text"], "The score measures that placeholders, plural forms and "
                                                   "structure survive, not how natural the wording is.")

    def test_note_text_has_no_banned_words_or_first_person(self):
        """Style guide 3.2 and 3.3: no first person, none of the banned words, at most 20 words a sentence."""
        banned = ("finding", "severity", "hard ", "locale", "catalog", "baseline", "registry", "hub ")
        answers = [rec("he", "a", 1, findings=[hard_finding(i, "x needs ['two']") for i in sorted(rating._GROUP_OF)],
                       repairs=["edge_whitespace"])] + [rec("he", f"r{i}") for i in range(39)]
        for line in rating.note_lines("he", answers) + [rating._scope_line()]:
            text = line["text"].lower()
            self.assertFalse(any(b in text for b in banned), text)
            self.assertFalse(any(w in text.split() for w in ("i", "we", "our", "my")), text)
            self.assertLessEqual(len(text.split()), 20, text)


class PairedTests(unittest.TestCase):
    """Win, tie and loss counts against the default on the same rows."""

    def test_win_tie_loss_counts(self):
        """Candidate fails rows 0-2 and the default fails rows 2-5: wins 3,4,5; loss 0,1; tie_fail 2."""
        candidate, default = rows("de", 50, {0, 1, 2}), rows("de", 50, {2, 3, 4, 5})
        result = rating.pair(candidate, default)
        self.assertEqual((result["wins"], result["losses"], result["ties_fail"], result["ties_pass"]), (3, 2, 1, 44))
        self.assertEqual((result["paired"], result["differ"], result["verdict"]), (50, 5, "pass"))

    def test_worse_candidate_fails(self):
        """More losses than wins fails the gate."""
        result = rating.pair(rows("de", 50, {0, 1}), rows("de", 50, set()))
        self.assertEqual((result["wins"], result["losses"], result["verdict"]), (0, 2, "fail"))

    def test_equal_is_no_worse(self):
        """Wins equal to losses is 'no worse' and passes; identical results pass with nothing differing."""
        self.assertEqual(rating.pair(rows("de", 50, {0}), rows("de", 50, {1}))["verdict"], "pass")
        same = rating.pair(rows("de", 50, {7}), rows("de", 50, {7}))
        self.assertEqual((same["differ"], same["verdict"]), (0, "pass"))

    def test_alignment_is_by_language_and_id(self):
        """The same id in another language is a different row: it is not paired."""
        result = rating.pair({**rows("de", 45), **rows("he", 5)}, rows("de", 45))
        self.assertEqual((result["paired"], result["unpaired_candidate"]), (45, 5))
        self.assertEqual(rating.pair(rows("he", 45), rows("de", 45))["paired"], 0)

    def test_missing_rows_are_unpaired_not_ties(self):
        """Rows only one side answered are counted apart and never added to the ties."""
        candidate, default = rows("de", 60), rows("de", 55)
        for key in list(default)[:5]:
            del candidate[key]
        result = rating.pair(candidate, default)
        # 55 default rows, 5 of which the candidate lacks; the candidate has 55 rows, 5 of which the default lacks.
        self.assertEqual((result["paired"], result["unpaired_candidate"], result["unpaired_default"]), (50, 5, 5))
        self.assertEqual(result["ties_pass"] + result["ties_fail"] + result["wins"] + result["losses"], 50)

    def test_too_few_paired_rows_is_not_tested(self):
        """Fewer than 40 paired rows: no verdict."""
        self.assertEqual(rating.pair(rows("de", 39), rows("de", 39))["verdict"], "not_tested")

    def test_overall_pools_only_qualifying_languages(self):
        """A language under the minimum is counted apart and does not move the overall counts."""
        candidate = {**rows("de", 50, {0}), **rows("ja", 10, set(range(10)))}
        default = {**rows("de", 50, set()), **rows("ja", 10, set())}
        block = rating._paired_block(candidate, default, ["de", "ja"])
        self.assertEqual((block["overall"]["paired"], block["overall"]["losses"]), (50, 1))
        self.assertEqual((block["overall"]["under_minimum_rows"], block["languages"]["ja"]["verdict"]), (10, "not_tested"))


def system(cid: str) -> tuple:
    """The full-set system tuple of a candidate in the synthetic runs."""
    return (cid, "raw", "plain")


def final_for(cid: str, per_locale: dict[str, dict]) -> dict:
    """``blind.final_answers`` shape for one candidate: (candidate, mode, output, locale, row_id) to a record."""
    return {(*system(cid), loc, rid): value for loc, answers in per_locale.items() for (_, rid), value in answers.items()}


class ComputeTests(unittest.TestCase):
    """The whole document for a synthetic run, and its quality records."""

    def setUp(self):
        """Default A and candidate B on de (50 rows) and ja (10 rows, under the minimum)."""
        a = {"de": rows("de", 50, {0, 1}), "ja": rows("ja", 10, {0})}
        b = {"de": rows("de", 50, {0}), "ja": rows("ja", 10, set())}
        self.final = {**final_for("A", a), **final_for("B", b)}
        self.systems = {"A": system("A"), "B": system("B")}
        self.models = {"A": {"model_id": "qwen3.5", "tag": "qwen3.5:9b"},
                       "B": {"model_id": "index-translate-9b", "tag": "hf.co/IndexTeam/Index-Translate-9B-GGUF:Q4_K_M"}}
        self.doc = rating.compute(self.final, self.systems, {"locales": ["de", "ja"]}, "A", self.models)

    def test_ratings_and_minimum(self):
        """German is rated; Japanese (10 strings) is null; overall pools German only and counts the thin strings."""
        a = self.doc["models"][0]
        self.assertEqual((a["languages"]["de"]["rating"], a["languages"]["ja"]["rating"]), (9.6, None))
        self.assertEqual((a["overall"]["rating"], a["overall"]["tested"], a["overall"]["under_minimum_strings"]), (9.6, 50, 10))
        self.assertEqual(a["overall"]["languages_counted"], ["de"])

    def test_default_is_the_reference_and_candidate_gets_a_verdict(self):
        """The default has no comparison; B wins 1 and loses 0 on German, so it passes, with a next action."""
        a, b = self.doc["models"]
        self.assertEqual((a["verdict"], a["paired"]), ("default", None))
        self.assertEqual((b["verdict"], b["paired"]["overall"]["wins"], b["paired"]["overall"]["losses"]), ("pass", 1, 0))
        self.assertIn("no worse than qwen3.5:9b", b["verdict_text"]["text"])
        self.assertIn("qwen3.5:9b", b["next_action"]["text"])
        # Names drop the download site and publisher.
        self.assertEqual(b["name"], "Index-Translate-9B-GGUF:Q4_K_M")

    def test_row_set_is_stated_and_shared(self):
        """The row set says how many rows, per language, and that every model has the same rows."""
        row_set = self.doc["row_set"]
        self.assertEqual((row_set["rows"], row_set["per_language"], row_set["same_rows_for_every_model"]),
                         (60, {"de": 50, "ja": 10}, True))

    def test_no_default_result_is_not_tested(self):
        """A run without the default model cannot compare: verdict not_tested with a sentence saying so."""
        doc = rating.compute({k: v for k, v in self.final.items() if k[0] == "B"}, {"B": system("B")},
                             {"locales": ["de", "ja"]}, "A", self.models)
        self.assertEqual((doc["models"][0]["verdict"], doc["models"][0]["paired"]), ("not_tested", None))

    def test_no_systems_is_none(self):
        """A run with no full-set system has no ratings."""
        self.assertIsNone(rating.compute({}, {}, {}, "A"))

    def test_hebrew_plural_rule_is_reported(self):
        """The code requires one, two, other for Hebrew; a local CLDR copy agrees, so it is verified."""
        rule = rating.plural_rule("he")
        self.assertEqual(rule["categories"], ["one", "two", "other"])
        self.assertEqual(rule["status"], "verified")
        self.assertEqual(rule["local_cldr"]["cldr"], "47.0")
        # A language with no local check stays unverified; one the table lacks has no rule.
        self.assertEqual(rating.plural_rule("de")["status"], "unverified")
        self.assertIsNone(rating.plural_rule("zz"))

    def test_quality_records_keep_null_and_skip_empty(self):
        """German and overall have values; thin Japanese keeps its sample with a null value; empty gets no record."""
        base = {"schema": "quality.v1", "test_id": "t-rating", "test_date": "2026-12-20", "domain": "fixture",
                "judge": "automatic checks"}
        records = rating.quality_records(self.doc, base)
        by = {(r["model_tag"], r["locale"]): r for r in records}
        self.assertEqual(by[("qwen3.5:9b", "de")]["value"], 9.6)
        self.assertIsNone(by[("qwen3.5:9b", "ja")]["value"])
        self.assertEqual((by[("qwen3.5:9b", "ja")]["numerator"], by[("qwen3.5:9b", "ja")]["denominator"]), (9, 10))
        self.assertEqual(by[("qwen3.5:9b", "*")]["denominator"], 50)
        self.assertEqual(len(records), 6)
        # Every record passes the store's own validation (no registry given: field rules only).
        for record in records:
            self.assertEqual(model_quality.validate_record(record), [], record)

    def test_import_is_a_preview_by_default_and_writes_nothing(self):
        """The import function previews unless told otherwise; a temp store stays absent after a dry run."""
        base = {"schema": "quality.v1", "test_id": "t-rating", "test_date": "2026-12-20", "domain": "fixture",
                "judge": "automatic checks"}
        with tempfile.TemporaryDirectory(prefix="bench_rating_") as tmp:
            source, store = Path(tmp) / "rating.v1.json", Path(tmp) / "store.json"
            source.write_text(json.dumps(rating.quality_records(self.doc, base)), encoding="utf-8")
            counts = rating.import_ratings(source, store)
            self.assertEqual((counts["added"], counts["unchanged"]), (6, 0))
            self.assertFalse(store.exists())


if __name__ == "__main__":
    unittest.main()
