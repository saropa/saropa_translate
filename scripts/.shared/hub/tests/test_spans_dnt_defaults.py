"""The shared do-not-translate list holds the platform names a translation must keep."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub.spans.profiles import DEFAULT_DNT  # noqa: E402
from hub.validate import ValidateContext, validate  # noqa: E402


class SharedDntTests(unittest.TestCase):
    """Names reported as unprotected in saropa-log-capture."""

    def test_platform_names_are_listed_once_and_enforced(self):
        """Each name is on the shared list, and a value that drops it gets a dnt.count finding."""
        ctx = ValidateContext(locale="de", profile="generic", dnt_terms=(), parity_exception=False,
                              known_bad_values=frozenset())
        for term in ("Drift", "VS Code", "Flutter", "Dart", "Logcat"):
            with self.subTest(term=term):
                self.assertEqual(DEFAULT_DNT.count(term), 1)
                found = validate(f"Open {term} now", "Jetzt das Programm starten", ctx)
                self.assertIn("dnt.count", [f.check_id for f in found])

    def test_marketplace_is_protected_only_when_a_project_asks(self):
        """"Marketplace" is an ordinary word: translatable unless the project lists it in dnt_terms."""
        self.assertNotIn("Marketplace", DEFAULT_DNT)
        for terms, expected in (((), False), (("Marketplace",), True)):
            with self.subTest(terms=terms):
                ctx = ValidateContext(locale="de", profile="generic", dnt_terms=terms)
                found = validate("Open the Marketplace now", "Jetzt den Marktplatz oeffnen", ctx)
                self.assertEqual("dnt.count" in [f.check_id for f in found], expected)


if __name__ == "__main__":
    unittest.main()
