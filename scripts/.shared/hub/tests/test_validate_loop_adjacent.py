"""``loop.adjacent``: a word said twice in a row that the English does not say twice (validator version 18).

Owner ruling: a repeat is a defect only when the translation has it and the English does not.
It is hard at any share of the text, also across a real line break, and is held and asked
again through the existing repeated-words path. No-space scripts keep their old handling.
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

from hub.translate import parking  # noqa: E402
from hub.validate import HARD_CHECK_VERSIONS, HARD_IDS, ValidateContext, finding, is_hard_clean, validate  # noqa: E402


def ids(english, value, locale="de"):
    """The loop finding ids of one value, each with its severity."""
    found = validate(english, value, ValidateContext(locale, "generic"))
    return sorted((f.check_id, f.severity) for f in found if f.check_id.startswith("loop."))


class AdjacentTests(unittest.TestCase):
    """Repeats the translation adds are refused; repeats the English has are accepted."""

    def test_registered_hard_and_held(self):
        """The id is hard, versioned, and held like the other repeated-word checks."""
        self.assertIn("loop.adjacent", HARD_IDS)
        self.assertIn("loop.adjacent", HARD_CHECK_VERSIONS)
        self.assertIn("loop.adjacent", parking.LOOP_IDS)
        # A hold needs a hard-only repeat finding.
        self.assertEqual(parking.hold_of([finding("loop.adjacent", "x")]), parking.HOLD_REPEAT)

    def test_repeat_in_translation_only_is_rejected(self):
        """A short doubled word inside a longer sentence is hard now (it was a soft note)."""
        cases = (("Add a new contact now", "Neuen Kontakt Kontakt jetzt hinzufügen", "de"),
                 ("Open the settings page for this account", "Abrir la página página de ajustes de esta cuenta", "es"))
        for english, value, locale in cases:
            with self.subTest(value=value):
                self.assertEqual(ids(english, value, locale), [("loop.adjacent", "hard")])
                self.assertFalse(is_hard_clean(validate(english, value, ValidateContext(locale, "generic"))))

    def test_repeat_across_line_break_is_rejected(self):
        """The nb report: the same word at the end of one line and the start of the next."""
        self.assertEqual(ids("Sports Day\nHealth Day", "Helse- og idrettsdag\nIdrettsdag", "nb"),
                         [("loop.adjacent", "hard")])

    def test_repeat_in_source_and_translation_is_accepted(self):
        """English that repeats a word ("bye bye", "Pago Pago", "had had") may be translated with it."""
        cases = (("Bye bye for now", "Adiós adiós por ahora", "es"),
                 ("Visit Pago Pago today", "Visita Pago Pago hoy", "es"),
                 ("He had had enough", "Er hatte hatte genug", "de"))
        for english, value, locale in cases:
            with self.subTest(value=value):
                self.assertEqual(ids(english, value, locale), [])

    def test_not_a_repeat(self):
        """A comma list, a placeholder between two copies and a short particle are no repeat."""
        self.assertEqual(ids("Copy the text, then paste it", "Text kopieren, kopieren und einfügen"), [])
        self.assertEqual(ids("Hi {name}", "Hallo {name} {name}"), [])
        self.assertEqual(ids("Go to the store now", "Ve la la tienda ahora", "es"), [])

    def test_run_of_three_stays_one_finding(self):
        """Three copies are the existing loop.run; this check adds no second finding."""
        self.assertEqual(ids("Open the line", "Linea Linea Linea öffnen"), [("loop.run", "hard")])

    def test_no_space_scripts_unchanged(self):
        """Chinese, Japanese and Thai neighbors mean nothing: no loop.adjacent, old results kept."""
        for locale, value in (("zh", "保存 保存 文件"), ("ja", "保存 保存 ファイル"), ("th", "บันทึก บันทึก ไฟล์")):
            with self.subTest(locale=locale):
                self.assertNotIn("loop.adjacent", [i[0] for i in ids("Save the file", value, locale)])
        # The soft CJK character loop is still the soft loop.repeat.
        self.assertEqual(ids("Version", "版本版本版本", "zh"), [("loop.repeat", "soft")])


if __name__ == "__main__":
    unittest.main()
