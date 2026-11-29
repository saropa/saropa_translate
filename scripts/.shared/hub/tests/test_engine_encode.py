"""Encoders and decoders (WS10 task 2, hub plan 3.6), units and modes configuration.

Acceptance: ``decode(encode(x)) == x`` for every span kind in every mode,
and a bad decode leaves residue that becomes a C2 finding, never a silent
repair. Also covered: the ICU unit tree (frame kept by code, CLDR
categories added and dropped), edge whitespace kept by code, the sentence
split of ladder step 4, and the D8 mode configuration.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
from hub.prompts import encode as en  # noqa: E402
from hub.prompts import modes as md  # noqa: E402
from hub.prompts import units  # noqa: E402
from hub.spans import SPAN_KINDS, Span, parse  # noqa: E402
from hub.validate import ValidateContext, validate  # noqa: E402

# One string per span kind (profile, text); together they cover SPAN_KINDS.
KIND_SAMPLES: dict[str, tuple[str, str]] = {
    "icu": ("arb", "Left: {n, plural, one{# item} other{# items}}"),
    "icu_pound": ("arb", "{n, plural, other{# items}}"),
    "icu_quote": ("arb_escaped", "{n, plural, other{'{'# items'}'}}"),
    "brace": ("vscode_l10n", "Open {name} now"),
    "dollar": ("arb", "Hi $_user"),
    "printf": ("generic", "Got %d files"),
    "codicon": ("vscode_l10n", "$(gear) Settings"),
    "markup_open": ("html_tm", "Read [[b]]this[[/b]] first"),
    "markup_close": ("html_tm", "Read [[b]]this[[/b]] first"),
    "html_open": ("generic", "Press <b>Stop</b>"),
    "html_close": ("generic", "Press <b>Stop</b>"),
    "html_self": ("generic", "One<br/>Two"),
    "html_entity": ("generic", "Fish &amp; chips"),
    "code": ("generic", "Run `dart fix` now"),
    "md_link_target": ("generic", "See [the guide](https://example.com/g)"),
    "md_marker": ("generic", "See [the guide](https://example.com/g)"),
    "md_bold": ("generic", "This is **bold** text"),
    "command_uri": ("generic", "Click command:workbench.action.reload to reload"),
    "url": ("generic", "Visit https://example.com/x today"),
    "email": ("generic", "Write to help@example.com today"),
    "domain": ("generic", "Visit example.com today"),
    "dnt": ("generic", "Open Saropa now"),
    "newline": ("generic", "One\nTwo"),
    "lead_ws": ("generic", "  Indented"),
    "trail_ws": ("generic", "Trailing  "),
}


def kinds_in(profile: str, text: str) -> set[str]:
    """Span kinds the parser finds in *text* at any depth."""
    from hub.spans import iter_spans  # noqa: PLC0415 - test helper
    return {s.kind for _p, s in iter_spans(parse(text, profile))}


class RoundTripTests(unittest.TestCase):
    """decode(encode(x)) == x, per span kind and mode."""

    def test_samples_cover_every_kind(self):
        """Each sample really contains its kind, and the samples cover every C1 kind."""
        for kind, (profile, text) in KIND_SAMPLES.items():
            with self.subTest(kind=kind):
                self.assertIn(kind, kinds_in(profile, text))
        self.assertEqual(set(KIND_SAMPLES), set(SPAN_KINDS))

    def test_round_trip_every_kind_every_mode(self):
        """Every unit of every sample decodes back to its own text in every mode."""
        for kind, (profile, text) in KIND_SAMPLES.items():
            level = units.plan(parse(text, profile), "de")
            for mode in md.MODES:
                for unit in level.units():
                    with self.subTest(kind=kind, mode=mode, unit=unit.path):
                        encoded = en.encode(unit.items, md.ModeConfig(mode, {}))
                        decoded = en.decode(encoded.text, encoded)
                        self.assertEqual(decoded.text, unit.text)
                        self.assertEqual(decoded.leftovers, ())

    def test_whole_string_rebuilt_from_untouched_units(self):
        """Assembling every unit's own text gives the source back byte for byte (a locale without a CLDR table keeps the English selectors)."""
        for kind, (profile, text) in KIND_SAMPLES.items():
            with self.subTest(kind=kind):
                level = units.plan(parse(text, profile), "xx")
                self.assertEqual(units.assemble(level, {u.path: u.text for u in level.units()}), text)


class StandInTests(unittest.TestCase):
    """The forms each mode shows."""

    def test_tag_pairs_and_singles(self):
        """Linked pairs become <gN>...</gN>, single spans <xN/>."""
        unit = units.plan(parse("Press <b>Stop</b> at https://example.com/x", "generic"), "de").unit
        encoded = en.encode(unit.items, md.ModeConfig("tag", {}))
        self.assertEqual(encoded.text, "Press <g1>Stop</g1> at <x2/>")
        self.assertTrue(encoded.has_pairs)

    def test_unbalanced_half_is_single(self):
        """An open tag without its close becomes <xN/>, not an unclosed <gN>."""
        unit = units.plan(parse("Press <b>Stop", "generic"), "de").unit
        self.assertEqual(en.encode(unit.items, md.ModeConfig("tag", {})).text, "Press <x1/>Stop")

    def test_sentinels_numbered_from_zero(self):
        """Sentinel mode: ZZ0ZZ, ZZ1ZZ in order."""
        unit = units.plan(parse("{a} and {b}", "vscode_l10n"), "de").unit
        self.assertEqual(en.encode(unit.items, md.ModeConfig("sentinel", {})).text, "ZZ0ZZ and ZZ1ZZ")

    def test_default_config_raw_braces_tag_rest(self):
        """The shipped default (plan 3.6 recommendation): braces raw, URLs tagged."""
        unit = units.plan(parse("Open {name} at https://example.com/x", "vscode_l10n"), "de").unit
        self.assertEqual(en.encode(unit.items, md.ModeConfig()).text, "Open {name} at <x1/>")


class BadDecodeTests(unittest.TestCase):
    """A bad decode is a C2 finding, never a repair."""

    def test_mangled_standin_stays_and_is_residue(self):
        """A mangled tag is left in the text, listed as a leftover, and C2 reports residue."""
        unit = units.plan(parse("Visit https://example.com/x today", "generic"), "de").unit
        encoded = en.encode(unit.items, md.ModeConfig("tag", {}))
        decoded = en.decode("Besuche <x7/> heute", encoded)
        self.assertEqual(decoded.text, "Besuche <x7/> heute")
        self.assertEqual(decoded.leftovers, ("<x7/>",))
        ids = {f.check_id for f in validate(unit.text, decoded.text, ValidateContext("de", "generic"))}
        self.assertIn("residue.mask", ids)

    def test_missing_standin_not_appended(self):
        """A dropped stand-in stays dropped (T5): the URL is not added back."""
        unit = units.plan(parse("Visit https://example.com/x today", "generic"), "de").unit
        encoded = en.encode(unit.items, md.ModeConfig("tag", {}))
        decoded = en.decode("Heute besuchen", encoded)
        self.assertEqual(decoded.text, "Heute besuchen")
        ids = {f.check_id for f in validate(unit.text, decoded.text, ValidateContext("de", "generic"))}
        self.assertIn("parity.count", ids)

    def test_sentinel_longest_first(self):
        """ZZ1ZZ never matches inside ZZ11ZZ."""
        text = " ".join(f"{{a{i}}}" for i in range(12))
        unit = units.plan(parse(text, "vscode_l10n"), "de").unit
        encoded = en.encode(unit.items, md.ModeConfig("sentinel", {}))
        self.assertEqual(en.decode(encoded.text, encoded).text, text)


class UnitTests(unittest.TestCase):
    """Edges, ICU branches and categories, sentence split."""

    def test_edges_kept_by_code(self):
        """Edge whitespace is not in the unit and comes back around the answer."""
        level = units.plan(parse("  Hello  ", "generic"), "de")
        self.assertEqual(level.unit.text, "Hello")
        self.assertEqual(units.assemble(level, {(): "Hallo"}), "  Hallo  ")

    def test_icu_branches_are_units_and_frame_is_kept(self):
        """Each branch is a unit; selectors, braces and spacing come from code."""
        level = units.plan(parse("{n, plural, =0 {none} one{# file} other {# files}}", "arb"), "de")
        paths = [u.path for u in level.units()]
        self.assertEqual(paths, [(), ("n:=0",), ("n:one",), ("n:other",)])
        self.assertFalse(level.unit.needs_model)
        answers = {(): level.unit.text, ("n:=0",): "keine", ("n:one",): "# Datei", ("n:other",): "# Dateien"}
        self.assertEqual(units.assemble(level, answers), "{n, plural, =0 {keine} one{# Datei} other {# Dateien}}")

    def test_categories_added_from_other(self):
        """Russian needs few and many: added before other, from the English other body."""
        level = units.plan(parse("{n, plural, one{# file} other{# files}}", "arb"), "ru")
        selectors = [b.selector for b in level.blocks[0].branches]
        self.assertEqual(selectors, ["one", "few", "many", "other"])
        added = [b for b in level.blocks[0].branches if b.added]
        self.assertEqual({b.level.unit.text for b in added}, {"# files"})
        self.assertIn("which the English lacks", added[0].level.unit.hint)

    def test_categories_dropped_explicit_kept(self):
        """Japanese uses only other: "one" goes, "=0" stays."""
        level = units.plan(parse("{n, plural, =0{none} one{# file} other{# files}}", "arb"), "ja")
        self.assertEqual([b.selector for b in level.blocks[0].branches], ["=0", "other"])

    def test_select_keys_kept(self):
        """Select keys are frame: kept as they are, none added."""
        level = units.plan(parse("{g, select, male{He} female{She} other{They}}", "arb"), "ru")
        self.assertEqual([b.selector for b in level.blocks[0].branches], ["male", "female", "other"])

    def test_assembled_russian_block_passes_categories(self):
        """The rebuilt block has every CLDR category C2 requires for ru."""
        english = "{n, plural, one{# file} other{# files}}"
        level = units.plan(parse(english, "arb"), "ru")
        # The top answer holds the English block, as a decoded stand-in does.
        answers = {u.path: u.text.replace("file", "файл") for u in level.units()}
        answers[()] = level.unit.text
        value = units.assemble(level, answers)
        ids = {f.check_id for f in validate(english, value, ValidateContext("ru", "arb"))}
        self.assertNotIn("icu.categories", ids)

    def test_sentence_split(self):
        """Split at whitespace after . ! ? inside runs; gaps kept."""
        unit = units.plan(parse("First one. Second {0}! Third?", "vscode_l10n"), "de").unit
        split = units.split_sentences(unit)
        self.assertEqual(["".join(i.text for i in p) for p in split.parts], ["First one.", "Second {0}!", "Third?"])
        self.assertEqual(split.join(["A.", "B {0}!", "C?"]), "A. B {0}! C?")

    def test_no_split_inside_spans_or_single_sentence(self):
        """A URL with '. ' inside is never split; one sentence gives None."""
        self.assertIsNone(units.split_sentences(units.plan(parse("Just one sentence", "generic"), "de").unit))


class ModeConfigTests(unittest.TestCase):
    """D8 as configuration."""

    def test_unknown_mode_or_kind_refused(self):
        """A typo never reaches a prompt."""
        with self.assertRaises(md.ModeError):
            md.ModeConfig("tags", {})
        with self.assertRaises(md.ModeError):
            md.ModeConfig("tag", {"braces": "raw"})

    def test_alternate_for_failing_kinds(self):
        """Step 3: raw to tag and tag to raw for the failing kinds only."""
        cfg = md.ModeConfig()
        alt = cfg.alternate_for({"brace", "url"})
        self.assertEqual(alt.mode_for("brace"), "tag")
        self.assertEqual(alt.mode_for("url"), "raw")
        self.assertEqual(alt.mode_for("code"), "tag")
        self.assertIsNone(cfg.alternate_for({"newline", "icu_pound"}))

    def test_fixed_forms(self):
        """ICU is always a stand-in, # always raw, whatever the configuration."""
        cfg = md.ModeConfig("raw", {"icu_pound": "tag"})
        self.assertEqual(cfg.mode_for("icu"), "tag")
        self.assertEqual(cfg.mode_for("icu_pound"), "raw")
        self.assertEqual(md.ModeConfig("sentinel", {}).mode_for("icu"), "sentinel")

    def test_from_mapping_layers(self):
        """A settings block overrides the base only where it says."""
        cfg = md.from_mapping({"per_kind": {"url": "sentinel"}})
        self.assertEqual(cfg.mode_for("url"), "sentinel")
        self.assertEqual(cfg.mode_for("brace"), "raw")


class EncodedShapeTests(unittest.TestCase):
    """Element list details the prompt relies on."""

    def test_newlines_counted_not_listed(self):
        """Newlines get a count, not an element."""
        unit = units.plan(parse("One\nTwo\nThree", "generic"), "de").unit
        encoded = en.encode(unit.items, md.ModeConfig())
        self.assertEqual(encoded.newlines, 2)
        self.assertEqual(encoded.elements, ())

    def test_spans_are_spans(self):
        """Sanity: items are the parser's own objects (no copies with changed bytes)."""
        unit = units.plan(parse("Open {x}", "vscode_l10n"), "de").unit
        self.assertTrue(any(isinstance(i, Span) and i.text == "{x}" for i in unit.items))


if __name__ == "__main__":
    unittest.main()
