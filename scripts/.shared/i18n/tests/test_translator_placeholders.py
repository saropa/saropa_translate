"""A translation that loses a ``{token}`` is rejected, never repaired (WS14 task 3).

Hazard H8, finding T5: the ported ``translator.py`` appended each missing
placeholder to the end of the value, which made a damaged translation pass the
placeholder check. These tests pin the replacement behavior: the value is
rejected and the English source is kept. The machine-translation call is
mocked, so no engine, cache file or network is used.
"""

from __future__ import annotations

# Process-wide cache isolation; must precede every pipeline import.
import _isolation  # noqa: F401

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import translator as tr  # noqa: E402 - path injected above

_SOURCE = "Found {x} issues"


class TestCheckedPlaceholders(unittest.TestCase):
    def test_missing_token_is_rejected_not_appended(self) -> None:
        self.assertIsNone(tr.checked_placeholders(_SOURCE, "Problemas encontrados"))

    def test_renamed_token_is_rejected(self) -> None:
        self.assertIsNone(tr.checked_placeholders(_SOURCE, "{y} Probleme gefunden"))

    def test_reordered_tokens_are_accepted(self) -> None:
        # Word order differs across languages; the token SET is what matters.
        src = "{a} of {b}"
        self.assertEqual(tr.checked_placeholders(src, "{b}中的{a}"), "{b}中的{a}")


class TestHybridTranslatorRejects(unittest.TestCase):
    def _translate(self, mt_value: str) -> str:
        # Empty curated table so the MT path is taken; MT returns mt_value.
        with mock.patch.dict(tr.TRANSLATIONS, {"es": {}}), \
                mock.patch.object(tr, "machine_translate", return_value=mt_value):
            return tr.HybridTranslator("es", {}).translate_text(_SOURCE)

    def test_mt_value_missing_token_keeps_english(self) -> None:
        out = self._translate("Problemas encontrados")
        self.assertEqual(out, _SOURCE)
        # The old repair produced exactly this string; it must never appear.
        self.assertNotEqual(out, "Problemas encontrados {x}")

    def test_mt_value_with_token_is_used(self) -> None:
        self.assertEqual(self._translate("Se encontraron {x} problemas"),
                         "Se encontraron {x} problemas")


class TestDictionaryTranslatorRejects(unittest.TestCase):
    def test_curated_entry_missing_token_keeps_english(self) -> None:
        with mock.patch.dict(tr.TRANSLATIONS, {"de": {_SOURCE: "Probleme gefunden"}}):
            out = tr.DictionaryTranslator("de").translate_text(_SOURCE)
        self.assertEqual(out, _SOURCE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
