"""script.wrong for Greek, Bulgarian and Tamil (hub/validate/script.py ``_NATIVE``).

Why: el, bg and ta had no native script entry, so ``wrong_script`` judged them as Latin-script locales and flagged
every correct value ("76 of 76 letters not Latin for el"): about 20,000 false findings that flooded the editor's
Problems window. These tests pin that a value in the language's own script passes and a wrong script still fails.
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

from hub.validate import script as _script  # noqa: E402

EN = "Open the file listed below and change the line it names."
GREEK = "Ανοίξτε το αρχείο που αναφέρεται παρακάτω και αλλάξτε τη γραμμή που ονομάζει."
BULGARIAN = "Отворете файла, посочен по-долу, и променете реда, който назовава."
TAMIL = "கீழே பட்டியலிடப்பட்ட கோப்பைத் திறந்து அது குறிப்பிடும் வரியை மாற்றவும்."


def wrong(value: str, locale: str) -> list[str]:
    """The ids script.wrong gives for one value."""
    return [f.check_id for f in _script.wrong_script(value, locale, EN, None, EN, value)]


class NativeScriptTests(unittest.TestCase):
    """Greek, Bulgarian and Tamil are judged by their own script."""

    def test_correct_script_is_clean(self):
        """The false positive: a right-script value must not be flagged."""
        for locale, value in (("el", GREEK), ("bg", BULGARIAN), ("ta", TAMIL), ("el", GREEK)):
            with self.subTest(locale=locale):
                self.assertEqual(wrong(value, locale), [])

    def test_wrong_script_still_flagged(self):
        """Recall kept: Latin text left in Greek, or Cyrillic in a Greek file, is still wrong script."""
        self.assertEqual(wrong("Open the file listed below", "el"), ["script.wrong"])
        self.assertEqual(wrong(BULGARIAN, "el"), ["script.wrong"])
        self.assertEqual(wrong(GREEK, "bg"), ["script.wrong"])


if __name__ == "__main__":
    unittest.main()
