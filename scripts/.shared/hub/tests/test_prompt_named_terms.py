"""M2: the prompt names the masked brand term behind each ``<xN/>`` stand-in.

All checks use fake engines or pure encode/decode; no model runs. Covered:
the element line names each term next to its marker (Arabic, French and a
right-to-left term), the term text is escaped, restore puts the real brand
back, a dropped marker is flagged and never repaired, and the prompt
version was bumped for the wording change.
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

sys.path.insert(0, str(_hub_env.fixture_dir("engine")))
import engine_cases as ec  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.prompts import PROMPT_VERSION, builder, catalog, units  # noqa: E402
from hub.prompts import encode as en  # noqa: E402
from hub.prompts import modes as md  # noqa: E402
from hub.spans import parse  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402


def encoded_for(english: str, terms: tuple[str, ...]) -> en.Encoded:
    """The top unit of *english* encoded in the default (tag) mode with project terms *terms*."""
    unit = units.plan(parse(english, "generic", dnt_terms=terms), "de").unit
    return en.encode(unit.items, md.ModeConfig())


def user_text(encoded: en.Encoded, locale: str) -> str:
    """The default adapter's user message for *encoded*."""
    msgs = builder.DefaultAdapter().messages(builder.PromptInput(encoded, locale, {}, "", "plain", ()))
    return msgs[-1]["content"]


class NamedElementLineTests(unittest.TestCase):
    """The element line carries the term's name next to its marker."""

    def test_arabic_and_french_prompts_name_the_term(self):
        """Arabic and French targets: the marker is followed by the product name, not 'a product name'."""
        for locale in ("ar", "fr"):
            with self.subTest(locale=locale):
                text = user_text(encoded_for("Open Saropa now", ("Saropa",)), locale)
                self.assertIn('<x1/> (1 time, the product name "Saropa": keep it exactly)', text)
                self.assertNotIn("a product name", text)

    def test_rtl_term_is_named_without_bidi_controls(self):
        """A right-to-left term keeps its letters; embedded bidi marks are dropped so the quotes cannot reorder."""
        term = "ساروبا"
        encoded = encoded_for(f"Open {term} now", (term,))
        self.assertEqual(encoded.text, "Open <x1/> now")
        self.assertIn(f'the product name "{term}": keep it exactly', user_text(encoded, "ar"))
        self.assertEqual(catalog.quote_term("\u202bسا\u200fروبا\u202c"), term)

    def test_two_terms_each_named_at_its_own_marker(self):
        """Each term is named at its own marker, in first-seen order."""
        text = user_text(encoded_for("Saropa uses Ollama", ("Saropa", "Ollama")), "fr")
        self.assertIn('<x1/> (1 time, the product name "Saropa": keep it exactly), '
                      '<x2/> (1 time, the product name "Ollama": keep it exactly)', text)

    def test_term_text_is_escaped(self):
        """A quote, backslash, newline or very long term cannot break out of the quoted name."""
        self.assertEqual(catalog.quote_term('A"B\\C\nD'), 'A\\"B\\\\C D')
        self.assertEqual(len(catalog.quote_term("x" * 500)), catalog.MAX_TERM_CHARS)
        text = user_text(encoded_for('Use A"B now', ('A"B',)), "fr")
        self.assertIn('the product name "A\\"B": keep it exactly', text)

    def test_chinese_adapter_names_the_term(self):
        """The Chinese adapter's constraint line names the term too, from the same catalog."""
        encoded = encoded_for("Open Saropa now", ("Saropa",))
        adapter = next(c for c in vars(builder).values()
                       if isinstance(c, type) and c is not builder.DefaultAdapter
                       and hasattr(c, "HARD_MARK") and hasattr(c, "GENRE"))
        msgs = adapter().messages(builder.PromptInput(encoded, "zh-CN", {}, "", "plain", ()))
        self.assertIn(catalog.named_term_zh("Saropa"), msgs[-1]["content"])

    def test_non_brand_elements_unchanged(self):
        """Other elements keep their plain descriptions."""
        unit = units.plan(parse("Visit https://example.com/x", "generic"), "de").unit
        text = user_text(en.encode(unit.items, md.ModeConfig()), "fr")
        self.assertIn("<x1/> (1 time, a web address)", text)


class RestoreAndPostCheckTests(unittest.TestCase):
    """The post-check is unchanged: restore is exact, a lost marker is flagged and never repaired."""

    def test_restore_replaces_marker_with_the_real_brand(self):
        """decode puts the exact brand bytes back, next to Arabic and French text."""
        encoded = encoded_for("Open Saropa now", ("Saropa",))
        for answer, want in (("افتح <x1/> الآن", "افتح Saropa الآن"), ("Ouvrir d'<x1/> maintenant", "Ouvrir d'Saropa maintenant")):
            with self.subTest(answer=answer):
                decoded = en.decode(answer, encoded)
                self.assertEqual((decoded.text, decoded.leftovers), (want, ()))

    def test_dropped_marker_is_flagged_never_appended(self):
        """An answer without the marker: the retry line names the count change and decode adds no brand."""
        encoded = encoded_for("Open Saropa now", ("Saropa",))
        self.assertIn("Your answer had <x1/> 0 times; the English has it 1 time.",
                      builder.defect_lines(encoded, "Ouvrir maintenant", []))
        self.assertEqual(en.decode("Ouvrir maintenant", encoded).text, "Ouvrir maintenant")

    def test_mangled_marker_is_left_over(self):
        """An invented marker is reported as a leftover, not removed."""
        encoded = encoded_for("Open Saropa now", ("Saropa",))
        decoded = en.decode("Ouvrir <x2/> maintenant", encoded)
        self.assertEqual(decoded.leftovers, ("<x2/>",))

    def test_ladder_parks_a_text_that_keeps_losing_the_marker(self):
        """Fake engine drops the marker every time: parked with a finding, no value, no brand appended."""
        backend = FakeBackend(["drop"])
        result = LadderEngine(backend).translate(ec.request("Open Flutter now"))
        self.assertEqual((result.status, result.value), (eb.PARKED, None))
        # A lost brand marker shows as a dnt.count or parity.count finding, never as silence.
        self.assertTrue({f.check_id for f in result.findings} & {"dnt.count", "parity.count"}, result.findings)
        # The first prompt already names the term (the version 13 wording).
        self.assertIn('the product name "Flutter": keep it exactly', backend.calls[0].messages[-1]["content"])


class VersionTests(unittest.TestCase):
    """The wording change bumped the prompt version."""

    def test_prompt_version_bumped(self):
        """Version 13 or later carries the named-term wording; 12 did not."""
        self.assertGreaterEqual(int(PROMPT_VERSION), 13)


if __name__ == "__main__":
    unittest.main()
