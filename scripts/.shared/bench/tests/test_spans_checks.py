"""Span tokenizer, codec round trip, and hard checks (incl. the plan 3.12 golden values)."""
import sys
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402

import unittest  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from unittest import mock  # noqa: E402

from bench import checks, codec, icu, locales, runner, testset  # noqa: E402
from bench import spans as sp  # noqa: E402
# Adapters and the hub validator: the prompt wording and what both accept are tested together.
from bench.adapters import base, hy_mt2, index_translate, qwen_chat  # noqa: E402
from hub.validate import ValidateContext, cldr_plurals, validate  # noqa: E402


def ids(findings, severity=checks.HARD):
    """Finding IDs of one severity."""
    return {f.id for f in findings if f.severity == severity}


def score_ids(row: dict, locale: str, answer: str) -> list[str]:
    """Every finding ID (any severity) the runner's own scoring gives *answer*, in order: the real call path."""
    adapter = qwen_chat.QwenChatAdapter()
    planned = SimpleNamespace(candidate=SimpleNamespace(adapter=adapter), row=row, locale=locale, output="plain")
    built = SimpleNamespace(encoded=codec.encode(row["english"], "raw"))
    _restored, found = runner.Executor._score(None, planned, built, {"message": {"content": answer}})
    return [f.id for f in found]


class TokenizeTest(unittest.TestCase):
    """The tokenizer finds each span type once, in priority order."""

    def test_code_span_swallows_inner_brace(self):
        """A brace inside backticks is part of the code span, not a second span."""
        found = sp.tokenize("Delete `{filePath}` now")
        self.assertEqual([s.type for s in found], ["code"])

    def test_edges_icu_and_codicon(self):
        """Edge whitespace, an ICU block, a codicon and a dollar variable are all found."""
        found = sp.tokenize(" $(warning) {n, plural, one{x} other{y}} $_keyword ")
        self.assertEqual([s.type for s in found], ["lead_ws", "codicon", "icu", "dollar", "trail_ws"])

    def test_printf_not_inside_words(self):
        """'50%ige' and '{pct}% scanned' hold no printf token; '%1$s' is one."""
        self.assertEqual(sp.tokenize("50%ige"), [])
        self.assertEqual([s.type for s in sp.tokenize("{pct}% scanned")], ["brace"])
        self.assertEqual([s.text for s in sp.tokenize("Got %1$s")], ["%1$s"])

    def test_url_stops_before_punctuation(self):
        """Plan 3.2: a URL ends before trailing sentence punctuation."""
        found = sp.tokenize("See https://example.com/a.")
        self.assertEqual(found[0].text, "https://example.com/a")

    def test_markdown_link_halves_pair(self):
        """'[' and '](url)' are linked spans around translatable link text."""
        found = sp.tokenize("Read the [guide](https://pub.dev/x) now")
        self.assertEqual([s.type for s in found], ["md_link_open", "md_link_target"])


class CodecTest(unittest.TestCase):
    """Encoding then decoding the unchanged text gives back the English exactly."""

    def test_round_trip_every_set_row(self):
        """For all 167 rows and all three modes, decode(encode(s)) == s."""
        for row in testset.load(_bench_env.SET_PATH):
            for mode in codec.MODES:
                enc = codec.encode(row["english"], mode)
                self.assertEqual(codec.decode(enc.text, enc), row["english"], (row["id"], mode))

    def test_tag_mode_keeps_braces_raw_and_tags_the_rest(self):
        """Plan 3.6: braces raw; URL becomes <x1/>; markup pairs become <gN>...</gN>."""
        enc = codec.encode("[[a]]Hi {name}[[/a]] at https://x.org", "tag")
        self.assertEqual(enc.text, "<g1>Hi {name}</g1> at <x2/>")

    def test_decode_never_appends_or_deletes(self):
        """A dropped stand-in stays dropped; a mangled one stays as residue."""
        enc = codec.encode("Open {count} at https://x.org", "sentinel")
        self.assertEqual(codec.decode("Ouvrir ZZ0ZZ", enc), "Ouvrir {count}")
        self.assertIn("Z Z1", codec.decode("Ouvrir ZZ0ZZ Z Z1ZZ", enc))


class ChecksTest(unittest.TestCase):
    """Hard findings fire on real damage and stay quiet on a faithful copy."""

    def test_identical_copy_has_no_hard_finding(self):
        """The English itself as 'translation' breaks no hard rule (echo is soft)."""
        for row in testset.load(_bench_env.SET_PATH):
            found = checks.check(row["english"], row["english"], "de")
            self.assertEqual(ids(found), set(), row["id"])

    def test_golden_bad_values_are_rejected(self):
        """Every committed bad value from plan 3.12 gets its expected finding."""
        rows = [r for r in testset.load(_bench_env.SET_PATH) if "golden" in r]
        self.assertEqual(len(rows), 16)
        for row in rows:
            g = row["golden"]
            found = checks.check(row["english"], g["bad_value"], g["locale"])
            self.assertIn(g["expected_finding"], ids(found), (row["id"], [f.as_dict() for f in found]))

    def test_duplicate_token_is_caught(self):
        """Counts matter, not sets: a repeated {name} fails (defect T4)."""
        self.assertIn("span_multiset", ids(checks.check("Hi {name}", "Hallo {name} {name}", "de")))

    def test_icu_good_translation_passes(self):
        """A frame-preserving German plural passes every hard check."""
        en = "{count, plural, =0{No files} one{1 file} other{{count} files}}"
        de = "{count, plural, =0{Keine Dateien} one{1 Datei} other{{count} Dateien}}"
        self.assertEqual(ids(checks.check(en, de, "de")), set())

    def test_icu_rules(self):
        """Translated keyword, renamed argument and broken braces are hard."""
        en = "{count, plural, one{1 file} other{{count} files}}"
        self.assertIn("icu_skeleton", ids(checks.check(en, "{n, plural, one{1 Datei} other{{n} Dateien}}", "de")))
        self.assertIn("icu_parse", ids(checks.check(en, "{count, plural, one{1 Datei} other{{count} Dateien}", "de")))
        sel = "{g, select, male{he} other{they}}"
        self.assertIn("icu_skeleton", ids(checks.check(sel, "{g, select, maschile{lui} other{loro}}", "it")))

    def test_missing_needed_form_fails(self):
        """A form the language needs and the answer lacks fails, for plural and selectordinal."""
        for kind, locale, tr_forms in (("plural", "ru", ("one", "other")), ("selectordinal", "uk", ("other",))):
            en = "{n, " + kind + ", one{# a} other{# b}}"
            tr = "{n, " + kind + ", " + " ".join(f + "{# x}" for f in tr_forms) + "}"
            self.assertIn("icu_category_missing", ids(checks.check(en, tr, locale)), kind)

    def test_extra_form_is_only_noted(self):
        """A form the language does not use is soft, whether or not English had it."""
        for kind, locale, tr_forms in (("plural", "ja", ("one", "two", "other")),
                                       ("selectordinal", "de", ("two", "few", "other"))):
            en = "{n, " + kind + ", one{# a} other{# b}}"
            tr = "{n, " + kind + ", " + " ".join(f + "{# x}" for f in tr_forms) + "}"
            found = checks.check(en, tr, locale)
            self.assertEqual(ids(found), set(), kind)
            self.assertIn("icu_category_unused", ids(found, checks.SOFT), kind)

    def test_translated_category_name_stays_hard(self):
        """A selector that is no CLDR category name is a translated keyword."""
        for kind in ("plural", "selectordinal"):
            en = "{count, " + kind + ", one{1 file} other{{count} files}}"
            tr = en.replace("one{", "plurale{")
            self.assertIn("icu_category_invalid", ids(checks.check(en, tr, "de")), kind)

    def test_prompt_lists_target_forms(self):
        """The shared instructions and every adapter prompt name the forms the language needs."""
        en = "{n, plural, =0{none} one{# file} other{# files}} {r, selectordinal, one{#st} two{#nd} other{#th}}"
        text = base.icu_instructions(en, "ar")
        self.assertIn("for n, write exactly these forms, each one and no others: =0, one, two, few, many, other.",
                      text[1])
        self.assertIn("for r, write exactly these forms, each one and no others: other.", text[2])
        self.assertNotIn("every selector", " ".join(text))
        self.assertIn("：=0、other。", base.icu_instructions(en, "ja", "zh")[1])
        for adapter, phrase in ((qwen_chat.QwenChatAdapter(), "write exactly these forms"),
                                (index_translate.IndexTranslateAdapter(), "只写这些形式"),
                                (hy_mt2.HyMt2Adapter(), "只写这些形式")):
            body = adapter.build("m", {}, {"english": en, "icu": True}, "ar", adapter.default_mode, "structured").body
            self.assertIn(phrase, body["messages"][-1]["content"], adapter.name)

    def test_arb_row_prompt_and_check_use_flutter_forms(self):
        """A Latvian ARB row is asked for "zero" in place of "=0" (never both), and the run's scoring agrees."""
        en = "{n, plural, =0{none} one{# file} other{# files}}"
        # "=0" writes the count because Flutter shows it for 10-20 too.
        kept = "{n, plural, =0{# x} one{# x} other{# x}}"
        # What the ARB prompt asks for: "zero" with the count in place of "=0" (hub.prompts.units).
        swapped = "{n, plural, zero{# x} one{# x} other{# x}}"
        arb = {"english": en, "icu": True, "source": {"file": "lib/l10n/app_en.arb"}}
        other = {"english": en, "icu": True, "source": {"file": "l10n/bundle.l10n.json"}}
        # Latvian is not a benchmark locale, so the adapters' language names are added for this test only.
        with mock.patch.dict(locales.ENGLISH_NAMES, {"lv": "Latvian"}), \
                mock.patch.dict(locales.CHINESE_NAMES, {"lv": "拉脱维亚语"}):
            for adapter in (qwen_chat.QwenChatAdapter(), index_translate.IndexTranslateAdapter(),
                            hy_mt2.HyMt2Adapter()):
                # Fix (review): the ARB row used to list "=0, one, other"; Flutter shows that "=0" for 10-20 too.
                for row, listed, unlisted in ((arb, ("zero", "one", "other"), "=0"),
                                              (other, ("=0", "zero", "one", "other"), None)):
                    built = adapter.build("m", {}, row, "lv", adapter.default_mode, "structured")
                    prompt = built.body["messages"][-1]["content"]
                    # English prompts join forms with ", ", Chinese ones with the ideographic comma.
                    self.assertTrue(any(sep.join(listed) in prompt for sep in (", ", "、")), (adapter.name, prompt))
                    # The form list must not name it; the English source line at the end still does.
                    if unlisted:
                        self.assertNotIn(unlisted, prompt.split(en)[0], adapter.name)
        # The runner's own scoring: both ARB answers are clean. Elsewhere "=0" without "zero" is incomplete,
        # and the "#" added in "=0" still counts there (the ARB-only count exemption, checks._branch_spans).
        for row, answer, expected in ((arb, kept, []), (arb, swapped, []),
                                      (other, kept, ["icu_category_missing", "icu_pound"])):
            self.assertEqual(expected, score_ids(row, "lv", answer), (row["source"], answer))

    def test_arb_spreading_exact_form_scored_like_the_hub(self):
        """Russian and French ARB "=1" rows: the asked-for keyword passes, a fixed-number "=1" fails, as in the hub.

        Flutter shows an "=1" text for the whole "one" category (Russian 21, 31; French 0). Each case asserts
        the whole finding list of the run's scoring (runner.Executor._score) and the hub's hard verdict.
        """
        en = "{n, plural, =1{one file} other{# files}}"
        row = {"english": en, "icu": True, "source": {"file": "lib/l10n/app_en.arb"}}
        cases = {
            "ru": ("one, few, many, other", [
                ("{n, plural, one{# файл} few{# файла} many{# файлов} other{# файла}}", []),
                # "один файл" would be shown for 21 files as well.
                ("{n, plural, =1{один файл} few{# файла} many{# файлов} other{# файла}}",
                 ["icu_exact_form_shared"]),
                # Kept "=1" writing the count is right for 21 and 31, and the hub accepts it (was icu_pound).
                ("{n, plural, =1{# файл} few{# файла} many{# файлов} other{# файла}}", []),
            ]),
            "fr": ("one, other", [
                ("{n, plural, one{# fichier} other{# fichiers}}", []),
                # "un fichier" would be shown for 0 as well.
                ("{n, plural, =1{un fichier} other{# fichiers}}", ["icu_exact_form_shared"]),
                # The count as a placeholder in a kept "=1" (was icu_branch_spans).
                ("{n, plural, =1{{n} fichier} other{# fichiers}}", []),
            ]),
        }
        for locale, (listed, answers) in cases.items():
            prompt = qwen_chat.QwenChatAdapter().build("m", {}, row, locale, qwen_chat.QwenChatAdapter().default_mode, "plain").body["messages"][-1]
            self.assertIn(f"write exactly these forms, each one and no others: {listed}.", prompt["content"], locale)
            for answer, expected in answers:
                self.assertEqual(expected, score_ids(row, locale, answer), (locale, answer))
                hub_hard = [f.check_id for f in validate(en, answer, ValidateContext(locale=locale, profile="arb"))
                            if f.severity == "hard"]
                # The same verdict as the hub validator, so a re-score does not flip it.
                self.assertEqual(bool(expected), bool(hub_hard), (locale, answer, hub_hard))

    def test_arb_count_outside_keeps_exact_form(self):
        """A count written outside the block keeps "=1" in the request, and that answer scores clean."""
        en = "{n} {n, plural, =1{file} other{files}}"
        row = {"english": en, "icu": True, "source": {"file": "lib/l10n/app_en.arb"}}
        prompt = qwen_chat.QwenChatAdapter().build("m", {}, row, "ru", qwen_chat.QwenChatAdapter().default_mode, "plain").body["messages"][-1]
        self.assertIn("no others: =1, few, many, other.", prompt["content"])
        self.assertEqual([], score_ids(row, "ru", "{n} {n, plural, =1{файл} few{файла} many{файлов} other{файла}}"))

    def test_arb_prompt_states_the_hubs_number_rules(self):
        """The ARB prompt carries the number rules the hub's plan sends, in the hub's own words (code review fix).

        Russian "=1{1 file}" is asked for as "one" from "{n} file" with the keep-the-number hint; a French
        "one{(1 file)}" beside a count written outside gets the number-outside hint. Without them the benchmark
        failed answers (icu_exact_form_shared) for rules its prompt never stated.
        """
        from hub.prompts import units  # noqa: PLC0415 - the hub's sentences the prompt must reuse
        adapter = qwen_chat.QwenChatAdapter()

        def prompt(english: str, locale: str) -> str:
            """The ARB row's prompt for *locale*."""
            row = {"english": english, "icu": True, "source": {"file": "lib/l10n/app_en.arb"}}
            return adapter.build("m", {}, row, locale, adapter.default_mode, "plain").body["messages"][-1]["content"]

        swapped = prompt("{n, plural, =1{1 file} other{{n} files}}", "ru")
        self.assertIn('For the "one" form of n:' + units.SINGULAR_WITH_COUNT_HINT + ' English text: "{n} file"', swapped)
        outside = prompt("{n} {n, plural, one{(1 file)} other{files}}", "fr")
        self.assertIn('For the "one" form of n:' + units.NUMBER_OUTSIDE_HINT, outside)
        # A plain row with no such form gets no rule line, and a non-ARB row never does.
        self.assertNotIn("For the ", prompt("{n, plural, one{# file} other{# files}}", "de"))
        self.assertEqual([], [x for x in base.icu_instructions("{n, plural, =1{1 file} other{{n} files}}", "ru")
                              if x.startswith("For the ")])
        # The Chinese prompts carry the same English rule with the hub's Chinese label for an English note.
        zh = base.icu_instructions("{n, plural, =1{1 file} other{{n} files}}", "ru", "zh", flutter=True)
        self.assertTrue(any(x.startswith("（英文说明）") and units.SINGULAR_WITH_COUNT_HINT in x for x in zh), zh)

    def test_exact_shared_retry_names_the_number_rule(self):
        """The retry after icu_exact_form_shared names the hub's rule: its retry line outside, the finding elsewhere."""
        from hub.prompts import builder  # noqa: PLC0415

        def shared(english: str, locale: str, answer: str) -> list[str]:
            """The icu_exact_form_shared details the runner's own scoring gives *answer* on an ARB row."""
            row = {"english": english, "icu": True, "source": {"file": "lib/l10n/app_en.arb"}}
            planned = SimpleNamespace(candidate=SimpleNamespace(adapter=qwen_chat.QwenChatAdapter()), row=row,
                                      locale=locale, output="plain")
            built = SimpleNamespace(encoded=codec.encode(english, "raw"))
            _restored, found = runner.Executor._score(None, planned, built, {"message": {"content": answer}})
            return [f.detail for f in found if f.id == "icu_exact_form_shared"]

        enc = codec.encode("x", "raw")
        # The count is written outside the block: the hub's own retry line.
        outside = shared("{n} {n, plural, one{(1 file)} other{files}}", "fr",
                         "{n} {n, plural, one{(1 fichier)} other{fichiers}}")
        self.assertTrue(outside)
        self.assertIn(builder.EXACT_SHARED_LINE, base.defect_lines(enc, "x", ["icu_exact_form_shared"], outside))
        # Elsewhere the form must become its keyword: the finding's own sentence says so, not the outside line.
        inside = shared("{n, plural, =1{one file} other{# files}}", "ru",
                        "{n, plural, =1{один файл} few{# файла} many{# файлов} other{# файла}}")
        self.assertTrue(inside)
        lines = base.defect_lines(enc, "x", ["icu_exact_form_shared"], inside)
        self.assertIn(f"{inside[0]}.", lines)
        self.assertNotIn(builder.EXACT_SHARED_LINE, lines)

    def test_prompt_unknown_locale_keeps_old_rule(self):
        """With no table entry the prompt still says to keep every selector."""
        text = base.icu_instructions("{n, plural, one{a} other{b}}", "xx")
        self.assertEqual(len(text), 1)
        self.assertIn("every selector", text[0])

    def test_listed_forms_are_accepted(self):
        """An answer with exactly the listed forms passes the benchmark checks and the hub validator."""
        for kind in ("plural", "selectordinal"):
            en = "{n, " + kind + ", =0{none} one{# file} other{# files}}"
            for locale in sorted(cldr_plurals.CARDINAL):
                forms = cldr_plurals.listed_forms(locale, ["=0", "one", "other"], kind == "selectordinal")
                # "=0" keeps its own text (no "#"); category branches carry one "#".
                tr = "{n, " + kind + ", " + " ".join(f + ("{x}" if f[0] == "=" else "{# x}") for f in forms) + "}"
                found = ids(checks.check(en, tr, locale))
                self.assertEqual({i for i in found if i.startswith("icu")}, set(), (kind, locale))
                # The hub check is an ARB one, where gen-l10n keeps only one of "=0" and "zero": the
                # forms listed for Flutter (Latvian "zero" is 0, 10-20 ... so "=0" does not cover it).
                arb = cldr_plurals.listed_forms(locale, ["=0", "one", "other"], kind == "selectordinal", flutter=True)
                # Flutter shows an "=N" text for its whole category (Latvian "=0" for 10-20 too): there the
                # hub rightly asks the text to write the count, so the answer does (icu.exact_form_shared).
                spread = cldr_plurals.flutter_exact_spread(locale, tuple(arb)) if kind == "plural" else {}
                tr = "{n, " + kind + ", " + " ".join(
                    f + ("{x}" if f[0] == "=" and f not in spread else "{# x}") for f in arb) + "}"
                hub = validate(en, tr, ValidateContext(locale, "arb"))
                self.assertEqual([f.check_id for f in hub if f.severity == "hard" and f.check_id.startswith("icu")],
                                 [], (kind, locale))

    def test_brand_next_to_non_latin_letter_counts(self):
        """Kana, CJK and Arabic letters may touch a brand name directly."""
        for en, tr, locale in (("on pub.dev now", "pub.devで公開中", "ja"),
                               ("the VS Code tools", "أدوات وVS Code", "ar"),
                               ("Saropa Lints runs", "Saropa Lintsが実行", "ja"),
                               ("Open Drift", "打开Drift服务", "zh")):
            self.assertEqual(ids(checks.check(en, tr, locale)), set(), tr)

    def test_brand_inside_longer_word_is_missing(self):
        """A brand run on by Latin letters, digits, '_' or a combining mark is not the brand."""
        for tr in ("Darts", "Dart2", "my_Dart", "Dart\u0308", "éDart", "ダート"):
            self.assertIn("brand_count", ids(checks.check("Dart", tr, "de")), tr)

    def test_reordered_icu_blocks_pass(self):
        """Two independent blocks may change places, at top level and inside a branch."""
        a = "{a, plural, one{{a} x} other{{a} xs}}"
        b = "{b, plural, one{{b} y} other{{b} ys}}"
        self.assertEqual(ids(checks.check(f"Share {a} from {b}", f"Von {b} teilen: {a}", "de")), set())
        wrap = "{g, select, m{%s} other{none}}"
        self.assertEqual(ids(checks.check(wrap % f"{a} {b}", wrap % f"{b} {a}", "de")), set())

    def test_reordered_icu_blocks_with_damage_stay_hard(self):
        """Reordering does not excuse a renamed or duplicated block, or a lost span."""
        a = "{a, plural, one{{a} x} other{{a} xs}}"
        b = "{b, plural, one{{b} y {n}} other{{b} ys {n}}}"
        en = f"{a} and {b}"
        renamed = b.replace("{b, plural", "{c, plural")
        self.assertIn("icu_skeleton", ids(checks.check(en, f"{renamed} und {a}", "de")))
        self.assertIn("icu_skeleton", ids(checks.check(en, f"{a} und {a}", "de")))
        lost = b.replace(" {n}", "")
        self.assertIn("icu_branch_spans", ids(checks.check(en, f"{lost} und {a}", "de")))
        # One unparseable block is a parse failure; the reordered good one adds nothing.
        found = ids(checks.check(en, "{b, plural, eins zwei} und " + a, "de"))
        self.assertIn("icu_parse", found)
        self.assertNotIn("icu_skeleton", found)

    def test_leak_control_and_residue(self):
        """Prompt leaks, think tags and leftover tags are hard."""
        self.assertIn("prompt_leak", ids(checks.check("Open", "Return only the translation: Öffnen", "de")))
        self.assertIn("control_token", ids(checks.check("Open", "<think></think>Öffnen", "de")))
        self.assertIn("residue", ids(checks.check("See {x}", "Siehe {x} <x2/>", "de")))

    def test_pair_order(self):
        """A close before its open fails nesting even when counts match."""
        found = checks.check("[[a]]x[[/a]] [[b]]y[[/b]]", "[[/a]]x[[a]] [[b]]y[[/b]]", "de")
        self.assertIn("pair_order", ids(found))

    def test_icu_parser_round_trip_on_set(self):
        """Every ICU block in the set parses (the source must be readable)."""
        for row in testset.load(_bench_env.SET_PATH):
            for span in sp.tokenize(row["english"]):
                if span.type == "icu":
                    icu.parse(span.text)


if __name__ == "__main__":
    unittest.main()
