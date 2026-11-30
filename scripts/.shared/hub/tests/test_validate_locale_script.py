"""Locale-specific character and phrase checks (hub/validate/script.py and invented.py).

Why: ``script.wrong`` only asks whether the letters are Chinese or Arabic
script, so Simplified Chinese passed in Traditional locales and Sindhi or
Arabic letters passed in Urdu; the NLLB-invented sentences were caught only
by the ported i18n detector. These tests pin the three hard ids and, since
precision matters more than recall, what each one must leave alone.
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

from hub.validate import HARD_IDS, VALIDATOR_VERSION, ValidateContext, validate  # noqa: E402

NEW_IDS = ("script.variant", "script.foreign_letters", "invented.phrase")


def new_ids(english, value, locale, profile="generic"):
    """The ids of this file's checks found on one value; other checks are ignored."""
    found = validate(english, value, ValidateContext(locale, profile))
    return [f.check_id for f in found if f.check_id in NEW_IDS]


class RegistryTests(unittest.TestCase):
    """The new ids block a write and the version says the rules changed."""

    def test_ids_are_hard_and_version_bumped(self):
        """All three are hard ids; stored verdicts from version 2 must be rescanned."""
        for check in NEW_IDS:
            self.assertIn(check, HARD_IDS)
        self.assertGreaterEqual(int(VALIDATOR_VERSION), 3)


class TraditionalChineseTests(unittest.TestCase):
    """script.variant."""

    def test_simplified_rejected_in_every_traditional_tag(self):
        """Region and script tags, in any case and with either separator."""
        for locale in ("zh-TW", "zh-tw", "ZH_TW", "zh-HK", "zh-MO", "zh-Hant", "zh-hant-CN", "zh_HANT"):
            with self.subTest(locale=locale):
                self.assertEqual(new_ids("Copy Plan", "复制计划", locale), ["script.variant"])

    def test_bug_report_values_rejected(self):
        """Mixed values from the drift advisor report: one Simplified character is enough."""
        for value in ("复制的欄位名稱", "复制 JSON", "删除", "复制到剪貼簿"):
            with self.subTest(value=value):
                self.assertEqual(new_ids("Copy", value, "zh-TW"), ["script.variant"])

    def test_other_locales_not_judged(self):
        """Simplified locales, an explicit Hans tag and Japanese keep these characters."""
        for locale in ("zh", "zh-CN", "zh-SG", "zh-Hans", "zh-Hans-HK", "ja"):
            with self.subTest(locale=locale):
                self.assertEqual(new_ids("Copy Plan", "复制计划", locale), [])

    def test_traditional_text_accepted(self):
        """Ordinary Taiwan and Hong Kong text, including shared and variant forms."""
        for value in ("複製計畫", "刪除資料庫連線設定", "檔案後台裡的群組只有幾個", "台灣面板系統制度",
                      "沿着裏面的峰值查看", "温度與户口內容", "復原並覆寫", "這麽說"):
            with self.subTest(value=value):
                self.assertEqual(new_ids("Copy Plan", value, "zh-HK"), [])

    def test_hong_kong_forms_and_cheque_numeral_accepted(self):
        """Big5 lacks these, but they are Hong Kong standard forms or the cheque numeral three."""
        for value in ("卧室", "煙囱", "葱油", "港幣叁佰元"):
            with self.subTest(value=value):
                self.assertEqual(new_ids("Copy Plan", value, "zh-HK"), [])

    def test_character_from_english_excused(self):
        """A language picker may show the Simplified autonym that English itself shows."""
        self.assertEqual(new_ids("Language: 简体中文", "語言：简体中文", "zh-TW"), [])

    def test_icu_branch_checked(self):
        """Text inside plural branches is translatable text too."""
        english = "{n, plural, one{1 file} other{# files}}"
        value = "{n, plural, one{1 个檔案} other{# 个檔案}}"
        self.assertEqual(new_ids(english, value, "zh-TW", "arb"), ["script.variant"])


class UrduLetterTests(unittest.TestCase):
    """script.foreign_letters (ported from i18n/bad_translations.py)."""

    def test_sindhi_and_arabic_letters_rejected(self):
        """U+067B is Sindhi; U+064A and U+0643 are Arabic forms Urdu does not write."""
        for value in ("\u067b\u0627\u062a", "\u0643\u062a\u0627\u0628", "\u0639\u0644\u064a"):
            with self.subTest(value=value):
                self.assertEqual(new_ids("Remove", value, "ur-PK"), ["script.foreign_letters"])

    def test_urdu_and_other_locales_accepted(self):
        """Urdu letters pass; Arabic itself is not judged by the Urdu rule."""
        self.assertEqual(new_ids("Remove", "ہٹائیں", "ur"), [])
        self.assertEqual(new_ids("Remove", "\u0643\u062a\u0627\u0628", "ar"), [])

    def test_excused_letter_does_not_hide_a_later_one(self):
        """English carries U+064A only, so the U+0643 after it is still reported."""
        self.assertEqual(new_ids("Letter \u064a", "حرف \u064a", "ur"), [])
        self.assertEqual(new_ids("Letter \u064a", "حرف \u064a \u0643", "ur"), ["script.foreign_letters"])

    def test_same_letters_as_the_i18n_detector(self):
        """The two copies of the letter sets must not drift apart."""
        # The i18n modules are imported flat from their own folder.
        sys.path.append(str(_SHARED / "i18n"))
        import bad_translations  # noqa: PLC0415 - i18n module, only this parity test needs it

        from hub.validate import script  # noqa: PLC0415 - private sets are compared here only

        self.assertEqual(script._SINDHI_ONLY.pattern, bad_translations._SINDHI_ONLY_RE.pattern)
        self.assertEqual(script._ARABIC_IN_UR.pattern, bad_translations._ARABIC_IN_UR_RE.pattern)


class InventedPhraseTests(unittest.TestCase):
    """invented.phrase (ported from i18n/bad_translations.py)."""

    def test_rejected(self):
        """A known NLLB invention, matched without case, on the language subtag."""
        for locale in ("es", "es-MX", "es_419"):
            with self.subTest(locale=locale):
                self.assertEqual(new_ids("Refresh", "ES EL NOMBRE DE LA PERSONA QUE TIENE", locale),
                                 ["invented.phrase"])

    def test_excused_by_english(self):
        """English that really speaks of a name or person may say it."""
        self.assertEqual(new_ids("Name of the owner", "Es el nombre de la persona que tiene", "es"), [])

    def test_empty_excuse_never_excuses(self):
        """An entry without en_excuse is rejected whatever English says."""
        self.assertEqual(new_ids("Thai politeness ครับ", "ตกลงครับ", "th"), ["invented.phrase"])

    def test_other_locale_and_clean_value_accepted(self):
        """Phrases belong to one language; ordinary copy passes."""
        self.assertEqual(new_ids("Refresh", "es el nombre de la persona que tiene", "de"), [])
        self.assertEqual(new_ids("Refresh", "Actualizar", "es"), [])


if __name__ == "__main__":
    unittest.main()
