"""The dashboard's string catalog is the main file plus per-area fragments (contract C-E).

Why these tests: the screens are built by separate work packages, each with its
own ``dashboard/strings/<area>.en.json``. A loader that skipped them would show
raw keys on a screen, and two fragments could silently overwrite each other's
text.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.report import html_out  # noqa: E402


def write(root: Path, name: str, data: dict) -> None:
    """One catalog file under a temporary dashboard folder."""
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class MergeTests(unittest.TestCase):
    """load_strings over a made-up dashboard folder (the real one is not touched)."""

    def setUp(self):
        """A dashboard with only the main English catalog."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        write(self.root, "strings.en.json", {"app.title": "Title", "app.more": "More"})

    def test_without_the_folder_only_the_main_file(self):
        self.assertEqual(html_out.load_strings(None, self.root),
                         ("en", {"app.title": "Title", "app.more": "More"}))

    def test_english_fragments_are_added(self):
        write(self.root, "strings/kit.en.json", {"kit.stop": "Stop"})
        write(self.root, "strings/overview.en.json", {"overview.title": "Overview"})
        used, strings = html_out.load_strings("en", self.root)
        self.assertEqual(used, "en")
        self.assertEqual(strings["kit.stop"], "Stop")
        self.assertEqual(strings["overview.title"], "Overview")
        self.assertEqual(strings["app.title"], "Title")

    def test_another_locale_falls_back_to_english_key_by_key(self):
        write(self.root, "strings/kit.en.json", {"kit.stop": "Stop", "kit.log": "Open Log"})
        write(self.root, "strings.fr.json", {"app.title": "Titre"})
        write(self.root, "strings/kit.fr.json", {"kit.stop": "Arreter"})
        used, strings = html_out.load_strings("fr", self.root)
        self.assertEqual(used, "fr")
        self.assertEqual(strings, {"app.title": "Titre", "app.more": "More", "kit.stop": "Arreter",
                                   "kit.log": "Open Log"})

    def test_a_locale_with_only_a_fragment_is_used(self):
        write(self.root, "strings/kit.en.json", {"kit.stop": "Stop"})
        write(self.root, "strings/kit.de.json", {"kit.stop": "Anhalten"})
        used, strings = html_out.load_strings("de", self.root)
        self.assertEqual((used, strings["kit.stop"], strings["app.title"]), ("de", "Anhalten", "Title"))

    def test_unknown_or_odd_locale_is_english(self):
        write(self.root, "strings/kit.en.json", {"kit.stop": "Stop"})
        for locale in ("ja", "../../x", ""):
            with self.subTest(locale=locale):
                used, strings = html_out.load_strings(locale, self.root)
                self.assertEqual((used, strings["kit.stop"]), ("en", "Stop"))

    def test_only_area_dot_tag_files_count(self):
        # A backup or a deeper name must not become part of the English catalog.
        write(self.root, "strings/kit.old.en.json", {"kit.stale": "Old"})
        self.assertNotIn("kit.stale", html_out.load_strings(None, self.root)[1])


class RepositoryFragmentTests(unittest.TestCase):
    """The real fragments. Passes with none present (they come from other work packages)."""

    FILES = sorted((html_out.DASHBOARD / html_out.FRAGMENTS_DIR).glob("*.en.json"))

    def test_keys_carry_their_area_and_never_repeat(self):
        main = json.loads((html_out.DASHBOARD / "strings.en.json").read_text(encoding="utf-8"))
        seen = {key: "strings.en.json" for key in main}
        for path in self.FILES:
            area = path.name.split(".")[0]
            for key, value in json.loads(path.read_text(encoding="utf-8")).items():
                with self.subTest(file=path.name, key=key):
                    self.assertTrue(key.startswith(area + "."), f"key must start with {area}.")
                    self.assertIsInstance(value, str)
                    self.assertNotIn(key, seen, f"also in {seen.get(key)}")
                    seen[key] = path.name


if __name__ == "__main__":
    unittest.main()
