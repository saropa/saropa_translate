"""Tests for hub/l10n/hardcoded.py: no UI text outside the catalogs (WS21 task 4, ruling R29).

Why: contributor rule 4.7 and R29 put every user-facing string in a
catalog. Fixture files with raw text in Python, HTML and TypeScript must
fail the check at exactly the places a person sees text, and leave
catalog calls, punctuation, machine output marked ``l10n-ignore`` and
catalog-filled HTML alone. The real tree (``hub/``, ``dashboard/``,
``extension/``) must have no findings beyond the recorded baseline, so new
raw text fails the suite.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from collections import Counter  # noqa: E402

from hub.l10n import hardcoded  # noqa: E402

FIXTURES = _hub_env.fixture_dir("l10n") / "hardcoded"
# The repository root: tests/ -> hub -> .shared -> scripts -> root.
REPO = Path(__file__).resolve().parents[4]


def _texts(findings) -> list[str]:
    """The flagged texts in order."""
    return [f.text for f in findings]


class PythonTests(unittest.TestCase):
    """Raw text at Python sinks."""

    def setUp(self):
        """Scan the fixture module once."""
        self.found = hardcoded.scan_python((FIXTURES / "raw_cli.py").read_text(encoding="utf-8"), "raw_cli.py")

    def test_raw_text_flagged(self):
        """Help text, print, f-string, stderr and SystemExit with words are findings."""
        self.assertEqual(_texts(self.found), ["Measure the folders", "where the report goes",
                                              "Scan finished for", "Found {} problems",
                                              "could not read the file\n", "stopped by the user"])

    def test_sinks_named(self):
        """Each finding names the call that shows it."""
        self.assertEqual({f.sink for f in self.found},
                         {"ArgumentParser", "add_argument", "print", "stderr.write", "SystemExit"})

    def test_catalog_and_non_text_pass(self):
        """t() calls, punctuation, pure placeholders and marked machine output are not flagged."""
        for text in ('{"schema": "x"}', "-", "{}: {}", "{}"):
            self.assertNotIn(text, _texts(self.found))


class HtmlTests(unittest.TestCase):
    """Raw text in pages."""

    def test_page(self):
        """Text nodes and attributes are flagged unless the catalog fills them."""
        found = hardcoded.scan_html((FIXTURES / "page.html").read_text(encoding="utf-8"), "page.html")
        self.assertEqual([(f.sink, f.text) for f in found],
                         [("html", "Translation report"), ("html@placeholder", "Search keys")])


class ScriptTests(unittest.TestCase):
    """Raw text in extension and page scripts."""

    def test_extension(self):
        """Literal messages and textContent are flagged; l10n.t, values and comments are not."""
        found = hardcoded.scan_script((FIXTURES / "ext.ts").read_text(encoding="utf-8"), "ext.ts")
        self.assertEqual(_texts(found), ["Audit finished", "Found {} problems", "Loading data"])


class TreeTests(unittest.TestCase):
    """The check over a tree, with the baseline."""

    def setUp(self):
        """A temp repository with the three fixtures under the three scanned roots."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_l10n_hardcoded_test_")
        self.repo = Path(self._tmp.name)
        for name, root in (("raw_cli.py", "scripts/.shared/hub/cli"), ("page.html", "dashboard"),
                           ("ext.ts", "extension/src")):
            (self.repo / root).mkdir(parents=True)
            shutil.copy(FIXTURES / name, self.repo / root / name)
        # A tests folder is never scanned, even with raw text in it.
        (self.repo / "scripts/.shared/hub/tests").mkdir()
        shutil.copy(FIXTURES / "raw_cli.py", self.repo / "scripts/.shared/hub/tests/test_x.py")

    def tearDown(self):
        """Remove the temp repository."""
        self._tmp.cleanup()

    def test_fixture_tree_fails(self):
        """Every fixture file contributes findings; the tests folder does not."""
        new, stale = hardcoded.check(self.repo, baseline=Counter())
        self.assertEqual({f.path for f in new}, {"scripts/.shared/hub/cli/raw_cli.py", "dashboard/page.html",
                                                 "extension/src/ext.ts"})
        self.assertEqual(stale, [])

    def test_baseline_accepts_and_reports_stale(self):
        """Baselined text passes; a baseline entry the tree no longer has is stale."""
        found = hardcoded.scan_tree(self.repo)
        doc = hardcoded.baseline_document(found)
        doc["entries"].append({"path": "dashboard/page.html", "sink": "html", "text": "Old heading"})
        accepted = Counter((e["path"], e["sink"], e["text"]) for e in doc["entries"])
        new, stale = hardcoded.check(self.repo, baseline=accepted)
        self.assertEqual(new, [])
        self.assertEqual(stale, [("dashboard/page.html", "html", "Old heading")])

    def test_do_not_translate_terms_alone_pass(self):
        """A page title that is only the product name is not text to translate."""
        page = self.repo / "dashboard" / "title.html"
        page.write_text("<title>Saropa Translate</title><h1>Saropa Translate status</h1>", encoding="utf-8")
        found = [f.text for f in hardcoded.scan_tree(self.repo, ["dashboard"], terms=["Saropa", "Saropa Translate"])
                 if f.path == "dashboard/title.html"]
        self.assertEqual(found, ["Saropa Translate status"])

    def test_missing_roots_are_skipped(self):
        """dashboard/ and extension/ may not exist yet."""
        shutil.rmtree(self.repo / "dashboard")
        shutil.rmtree(self.repo / "extension")
        new, _ = hardcoded.check(self.repo, baseline=Counter())
        self.assertEqual({f.path for f in new}, {"scripts/.shared/hub/cli/raw_cli.py"})


class RepositoryTests(unittest.TestCase):
    """The real hub, dashboard and extension sources (read only)."""

    def test_no_new_hard_coded_text(self):
        """New UI text must go through t() and an area file (or l10n.t / the page catalog)."""
        new, _ = hardcoded.check(REPO)
        listing = "\n".join(f"{f.path}:{f.line}: {f.sink}: {f.text!r}" for f in new)
        self.assertEqual(new, [], "UI text outside the catalog:\n" + listing)

    def test_baseline_file_valid(self):
        """The committed baseline loads with its schema and holds no debt (WS17 and WS18 paid it)."""
        # Empty on purpose: a new raw string must move to a catalog, not into this file.
        self.assertTrue(hardcoded.BASELINE.is_file())
        self.assertEqual(sum(hardcoded.load_baseline().values()), 0)


if __name__ == "__main__":
    unittest.main()
