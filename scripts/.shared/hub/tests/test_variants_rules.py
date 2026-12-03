"""Language-neutral variety rule engine (WS27 tasks 5 and 6): row ids, loader guards, spans kept.

Engine tests use made-up words ("alpha" -> "beta"), so no regional spelling
sits in this file (the repository's US spelling gate scans ``.py`` files).
Expected text for the real language tables lives in
``fixtures/variants/variety_cases.json``.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.locale_tags import is_traditional_chinese  # noqa: E402
from hub.variants import english  # noqa: E402
from hub.variants import rules  # noqa: E402
from hub.variants import varieties  # noqa: E402

NNBSP = " "
CASES = json.loads((_hub_env.fixture_dir("variants") / "variety_cases.json").read_text(encoding="utf-8"))["cases"]


def _set(*pairs, tag="xx-AA", **kw):
    """A rule set for *tag* from ``(from, to)`` pairs."""
    return rules.build_rule_set(tag, [rules.Row(tag, s, t) for s, t in pairs], **kw)


class RowIdTests(unittest.TestCase):
    """Row ids are computed from the row, never typed."""

    def test_id_is_hash_of_row(self):
        """The id is the first 12 hex digits of sha256 over the canonical [tag, from, to, flags]."""
        row = rules.Row("xx-AA", "alpha", "beta")
        want = hashlib.sha256(json.dumps(["xx-AA", "alpha", "beta", []], separators=(",", ":"))
                              .encode("utf-8")).hexdigest()[:12]
        self.assertEqual(row.row_id, want)

    def test_id_changes_with_any_field(self):
        """Editing tag, from, to or flags makes a new id; flag order does not."""
        base = rules.Row("xx-AA", "alpha", "beta").row_id
        for other in (rules.Row("xx-BB", "alpha", "beta"), rules.Row("xx-AA", "alphas", "beta"),
                      rules.Row("xx-AA", "alpha", "betas"), rules.Row("xx-AA", "alpha", "beta", ("punct",))):
            self.assertNotEqual(other.row_id, base)
        self.assertEqual(rules.row_id("t", "a", "b", ["y", "x"]), rules.row_id("t", "a", "b", ["x", "y"]))

    def test_set_hash_follows_row_ids(self):
        """rule_set_hash is stable for the same rows and changes when a row is added."""
        one = _set(("alpha", "beta"))
        self.assertEqual(one.rule_set_hash, _set(("alpha", "beta")).rule_set_hash)
        self.assertNotEqual(one.rule_set_hash, _set(("alpha", "beta"), ("gamma", "delta")).rule_set_hash)


class GuardTests(unittest.TestCase):
    """The loader refuses rows that would break "apply twice equals apply once"."""

    def test_self_growing_row_refused(self):
        """A target holding its own source as a whole word would grow on every pass."""
        with self.assertRaisesRegex(rules.RulesError, "its own source"):
            _set(("alpha", "alpha beta"))

    def test_chain_refused(self):
        """A target holding another row's source makes the result depend on order."""
        with self.assertRaisesRegex(rules.RulesError, "chain"):
            _set(("alpha", "beta"), ("beta", "gamma"))

    def test_part_of_longer_word_is_not_a_chain(self):
        """In word match, a source inside a longer target word is not a hit."""
        _set(("alpha", "betas"), ("beta", "gamma"))

    def test_stoplist_identity_duplicate_and_tag(self):
        """Stop-listed source, identity row, two targets for one source and a foreign tag are refused."""
        with self.assertRaisesRegex(rules.RulesError, "stop list"):
            _set(("alpha", "beta"), stoplist=["ALPHA"])
        with self.assertRaisesRegex(rules.RulesError, "changes nothing"):
            _set(("alpha", "Alpha"))
        with self.assertRaisesRegex(rules.RulesError, "two targets"):
            _set(("alpha", "beta"), ("Alpha", "gamma"))
        with self.assertRaises(rules.RulesError):
            rules.build_rule_set("xx-AA", [rules.Row("xx-BB", "alpha", "beta")])

    def test_simplified_refused_in_traditional_tag(self):
        """A zh-TW row with a Simplified character is refused (D1: vocabulary only, no conversion table)."""
        with self.assertRaisesRegex(rules.RulesError, "Simplified"):
            _set(("软件", "軟體"), tag="zh-TW", match=rules.MATCH_SUBSTRING)
        _set(("軟件", "軟體"), tag="zh-TW", match=rules.MATCH_SUBSTRING)

    def test_english_tables_pass_guards(self):
        """Every English locale's word map builds under the same guards."""
        for tag in english.load_rules().locales:
            with self.subTest(tag=tag):
                self.assertTrue(english.load_rules().rule_set(tag).rows)


class ApplyTests(unittest.TestCase):
    """Applying a rule set to catalog values."""

    def test_whole_word_and_case(self):
        """Whole words only; lower, Title and UPPER case kept; digits and underscores end no word."""
        rs = _set(("alpha", "beta"))
        self.assertEqual(rules.apply_text("alpha Alpha ALPHA alphabet alpha_1 2alpha", rs),
                         "beta Beta BETA alphabet alpha_1 2alpha")

    def test_phrase_row_wins_over_word(self):
        """A longer phrase row is matched before a shorter row at the same place."""
        rs = _set(("alpha beta", "gamma"), ("alpha", "delta"))
        self.assertEqual(rules.apply_text("alpha beta alpha", rs), "gamma delta")

    def test_spans_icu_and_protected_kept(self):
        """Placeholders, ICU frames, URLs and protected phrases are never edited."""
        rs = _set(("alpha", "beta"), protected_phrases=("Alpha Lab",))
        got = rules.apply_rules("{alpha, plural, one{1 alpha} other{# alpha}} at Alpha Lab and "
                                "https://x.test/alpha", "xx-AA", rs, profile="arb")
        self.assertEqual(got, "{alpha, plural, one{1 beta} other{# beta}} at Alpha Lab and https://x.test/alpha")
        self.assertEqual(rules.apply_rules("alpha alpha", "xx_aa", rs, protected_phrases=["alpha alpha"]),
                         "alpha alpha")

    def test_substring_match(self):
        """Substring match edits a source inside a longer run (scripts without spaces)."""
        rs = _set(("軟件", "軟體"), tag="zh-TW", match=rules.MATCH_SUBSTRING)
        self.assertEqual(rules.apply_text("下載軟件包", rs), "下載軟體包")

    def test_traced_fired_rows(self):
        """apply_rules_traced returns the ids of the rows that changed the value, sorted."""
        rs = _set(("alpha", "beta"), ("gamma", "delta"))
        text, fired = rules.apply_rules_traced("alpha only", "xx-AA", rs)
        self.assertEqual(text, "beta only")
        self.assertEqual(fired, (rules.Row("xx-AA", "alpha", "beta").row_id,))
        self.assertEqual(rules.apply_rules_traced("nothing", "xx-AA", rs), ("nothing", ()))

    def test_wrong_locale_and_bad_icu(self):
        """Another tag's rule set is a programming error; an unbalanced ICU message is never guessed at."""
        rs = _set(("alpha", "beta"))
        with self.assertRaises(ValueError):
            rules.apply_rules("alpha", "xx-BB", rs)
        with self.assertRaises(rules.VariantError):
            rules.apply_rules("Open {0", "xx-AA", rs, profile="arb")
        self.assertIs(english.VariantError, rules.VariantError)

    def test_punctuation_insert_and_remove(self):
        """A punctuation row sets the space before a mark; code-like marks and entities are left alone."""
        add = rules.build_rule_set("xx-AA", [rules.Row("xx-AA", "!", NNBSP + "!", ("punct",))])
        self.assertEqual(rules.apply_text("Go! Now !", add), f"Go{NNBSP}! Now{NNBSP}!")
        self.assertEqual(rules.apply_text("a!b ?!", add), "a!b ?!")
        semi = rules.build_rule_set("xx-AA", [rules.Row("xx-AA", ";", NNBSP + ";", ("punct",))])
        self.assertEqual(rules.apply_text("Tom &amp; me", semi), "Tom &amp; me")
        drop = rules.build_rule_set("xx-AA", [rules.Row("xx-AA", NNBSP + "?", "?", ("punct",))])
        self.assertEqual(rules.apply_text(f"Yes{NNBSP}? No ? Ok ?", drop), "Yes? No? Ok?")

    def test_idempotent_on_english_rows(self):
        """apply(apply(x)) == apply(x) for every English row in every locale."""
        loaded = english.load_rules()
        for tag in loaded.locales:
            rs = loaded.rule_set(tag)
            for row in rs.rows:
                once = rules.apply_text(f"A {row.source} and {row.target}.", rs)
                self.assertEqual(rules.apply_text(once, rs), once, f"{tag}: {row.source}")


class LanguageTableTests(unittest.TestCase):
    """The pt, es, fr and zh rule files (WS27 task 6)."""

    def test_every_file_loads_and_is_marked_unverified(self):
        """Each language file loads with every direction guarded and states it is unreviewed."""
        for code, name in rules.RULE_FILES.items():
            with self.subTest(language=code):
                loaded = rules.load_language_rules(code)
                self.assertEqual(loaded.language, code)
                data = json.loads((Path(rules.__file__).with_name(name)).read_text(encoding="utf-8"))
                self.assertTrue(data["native_review"].startswith("unverified"))

    def test_varieties_match_the_defaults_table(self):
        """Every tag a rule file knows is a variety of varieties.json, and covers the language's list."""
        for code in rules.RULE_FILES:
            with self.subTest(language=code):
                self.assertEqual(set(rules.load_language_rules(code).varieties),
                                 set(varieties.language(code).varieties))

    def test_expected_cases(self):
        """Fixture cases: forward and reverse directions, stop list, spans, punctuation, vocabulary."""
        for case in CASES:
            with self.subTest(base=case["base"], target=case["target"], text=case["text"]):
                rs = rules.rule_set_for(case["base"], case["target"])
                got = rules.apply_rules(case["text"], case["target"], rs, profile=case.get("profile", "generic"))
                self.assertEqual(got, case["expected"])

    def test_idempotent_for_every_row_of_every_table(self):
        """apply(apply(x)) == apply(x) for each row of each direction of each file."""
        for code in rules.RULE_FILES:
            for rs in rules.load_language_rules(code).all_rule_sets():
                for row in rs.rows:
                    once = rules.apply_text(f"x {row.source} y {row.target} z.", rs)
                    self.assertEqual(rules.apply_text(once, rs), once, f"{rs.tag}: {row.source!r}")

    def test_chinese_is_vocabulary_only(self):
        """zh has no base pairs, rows only for Traditional tags, and none for zh-CN (D1)."""
        zh = rules.load_language_rules("zh")
        self.assertEqual(zh.pairs, ())
        for rs in zh.all_rule_sets():
            # Rows exist only where the target is written in Traditional characters.
            if not is_traditional_chinese(rs.tag):
                self.assertEqual(rs.rows, (), rs.tag)
        self.assertTrue(rules.rule_set_for("zh-CN", "zh-TW").rows)

    def test_casing_and_cross_language(self):
        """Tags fold (pt_pt), unknown pairs and cross-language pairs are refused."""
        self.assertEqual(rules.rule_set_for("pt_br", "PT-pt").tag, "pt-PT")
        with self.assertRaises(ValueError):
            rules.rule_set_for("pt-BR", "es-ES")
        with self.assertRaises(ValueError):
            rules.rule_set_for("pt-BR", "pt-AO")

    def test_broken_file_refused(self):
        """A wrong schema, a foreign variety, a stop-listed row and an unreadable file all raise RulesError."""
        good = {"schema": rules.SCHEMA, "language": "pt", "native_review": "unverified",
                "varieties": ["pt-BR", "pt-PT"], "pairs": [{"words": {"pt-BR": "alpha", "pt-PT": "beta"}}]}
        rules.parse_language_rules(good, "pt")
        for bad in ({**good, "schema": "x"}, {**good, "varieties": ["pt-BR", "es-ES"]},
                    {**good, "stoplist": {"alpha": "ambiguous"}}, {**good, "native_review": None}):
            with self.assertRaises(rules.RulesError):
                rules.parse_language_rules(bad, "pt")
        with self.assertRaises(rules.RulesError):
            rules.parse_language_rules(good, "es")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(rules.RulesError):
                rules.load_language_rules("pt", path)


if __name__ == "__main__":
    unittest.main()
