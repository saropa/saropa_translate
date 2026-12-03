"""One Traditional Chinese rule and one tag folding, shared by prompts, validator and import."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub import locale_tags  # noqa: E402
from hub.prompts import languages  # noqa: E402
from hub.validate import script  # noqa: E402


class LocaleTagTests(unittest.TestCase):
    """The prompt name and the script check must judge a tag the same way."""

    def test_prompts_and_validator_agree(self):
        """Script subtag first, then region, in any case or separator."""
        cases = {"zh-TW": True, "zh_hk": True, "ZH-MO": True, "zh-Hant": True, "zh-Hant-CN": True,
                 "zh": False, "zh-CN": False, "zh-Hans-TW": False, "zh-Latn-TW": False}
        for tag, expected in cases.items():
            with self.subTest(tag=tag):
                self.assertEqual(locale_tags.is_traditional_chinese(tag), expected)
                # Region rows (WS27) add the region to the name, so the script is read from its start.
                self.assertEqual(languages.name(tag).startswith("Traditional Chinese"), expected)
                # U+8FD9 is a Simplified-only character: reported exactly for Traditional locales.
                self.assertEqual(bool(script.simplified_in_traditional("Save", "\u8fd9", tag)), expected)
        self.assertFalse(locale_tags.is_traditional_chinese("de-TW"))

    def test_language_and_region(self):
        """WS27: one reduction for every check; regions are two letters or three digits."""
        cases = {"pt_BR": ("pt", "BR"), "es-419": ("es", "419"), "zh-Hant-TW": ("zh", "TW"),
                 "zh-Hant": ("zh", None), "FR": ("fr", None), "fil": ("fil", None), "fr-ca": ("fr", "CA")}
        for tag, (language, region) in cases.items():
            with self.subTest(tag=tag):
                self.assertEqual(locale_tags.language_of(tag), language)
                self.assertEqual(locale_tags.region_of(tag), region)

    def test_region_variety(self):
        """Listed language-region tags are varieties in any spelling; others and bare tags are not."""
        for tag in ("pt-PT", "pt_br", "es-419", "fr-CA", "zh-hk", "zh-CN"):
            self.assertTrue(locale_tags.is_region_variety(tag), tag)
        for tag in ("pt", "de-AT", "zh-Hant", "es-AR"):
            self.assertFalse(locale_tags.is_region_variety(tag), tag)

    def test_hong_kong_is_traditional(self):
        """WS27 Design 11: zh-HK is judged Traditional by the script check and named so in prompts."""
        self.assertTrue(locale_tags.is_traditional_chinese("zh-HK"))
        self.assertTrue(bool(script.simplified_in_traditional("Save", "这", "zh-HK")))

    def test_fold(self):
        """Case and separator do not distinguish tags."""
        self.assertEqual(locale_tags.fold("pt_BR"), locale_tags.fold("PT-br"))


if __name__ == "__main__":
    unittest.main()
