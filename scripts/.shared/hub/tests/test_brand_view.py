"""The brand list as layers and the edits a screen needs: list, switch-off, switch-on and forget (plan Phase 7).

Why these tests: the brand words screen reads ``brands list --json`` and sends accept, reject, switch-off, switch-on
and forget; each must change only the hub's decision file, report which words really changed (an Undo may touch
only those) and never touch the project. They run on temp folders only (own hub folder, own project).
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub import cli  # noqa: E402
from hub.spans import brand_list, brand_view  # noqa: E402

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402


class BrandViewTests(unittest.TestCase):
    """The layered view, the edits and the JSON documents, on a temp project and a temp hub folder."""

    def setUp(self):
        """A project with its own term (DiceBear) and an empty hub folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_brand_view_test_")
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.hub.mkdir()
        english = {f"k{i}": f"Open AcmeKit {i}" for i in range(4)}
        self.ref = wp.make_project(base, english, {"de": {k: "x" for k in english}}, name="my_app",
                                   dnt_terms=("DiceBear",))
        self.root = self.ref.root

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """``(exit code, stdout, stderr)`` of one brands command line, in English."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "brands", *argv])
            except SystemExit as exc:  # argparse exits on usage errors
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def doc(self, *argv: str) -> dict:
        """The JSON document a command printed (the command must have succeeded)."""
        code, out, err = self.cli(*argv)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_list_layers_and_read_only(self):
        """Every layer is named, the project's own term is in the answer, and nothing is written."""
        doc = self.doc("list", str(self.root), "--json")
        self.assertEqual(doc["schema"], brand_view.VIEW_SCHEMA)
        self.assertEqual(doc["project_terms"], ["DiceBear"])
        self.assertIn("DiceBear", doc["effective"])
        self.assertIn("GitHub", doc["effective"])
        # A word several scopes share is one row, and none is off yet.
        terms = [row["term"] for row in doc["shipped"]]
        self.assertEqual(len(terms), len(set(terms)))
        self.assertTrue(all(row["off"] is None for row in doc["shipped"]))
        self.assertFalse((self.hub / "settings" / brand_list.STATE_FILE).exists())

    def test_accept_json_reports_which_words_changed(self):
        """A repeat reports changed false, so a screen offers no Undo for a word it did not change."""
        first = self.doc("accept", str(self.root), "AcmeKit", "--json")
        self.assertEqual(first["schema"], "brand-change.v1")
        self.assertEqual(first["results"], [{"term": "AcmeKit", "changed": True}])
        again = self.doc("accept", str(self.root), "AcmeKit", "--json")
        self.assertEqual(again["results"], [{"term": "AcmeKit", "changed": False}])
        self.assertIn("AcmeKit", self.doc("list", str(self.root), "--json")["accepted"])

    def test_switch_off_is_per_project_and_reversible(self):
        """Switching a built-in word off removes it from this project's answer only; switch-on restores it."""
        self.doc("switch-off", str(self.root), "GitHub", "--json")
        listed = self.doc("list", str(self.root), "--json")
        self.assertNotIn("GitHub", listed["effective"])
        self.assertEqual([r["off"] for r in listed["shipped"] if r["term"] == "GitHub"], ["project"])
        # Another project (the tool-wide answer) still keeps it.
        self.assertIn("GitHub", brand_list.effective(brand_list.SCOPE_PARSER, root=self.hub))
        self.doc("switch-on", str(self.root), "GitHub", "--json")
        self.assertIn("GitHub", self.doc("list", str(self.root), "--json")["effective"])
        self.assertEqual(brand_list.state(self.hub)["switched_off"], {})

    def test_forget_undoes_accept_and_reject(self):
        """Forget returns an accepted or a refused word to undecided, so it is suggested again."""
        self.cli("accept", str(self.root), "AcmeKit")
        self.cli("reject", str(self.root), "Other")
        forgot = self.doc("forget", str(self.root), "AcmeKit", "Other", "Never", "--json")
        self.assertEqual([r["changed"] for r in forgot["results"]], [True, True, False])
        stored = brand_list.state(self.hub)
        self.assertEqual((stored["accepted"], stored["rejected"]), ({}, {}))

    def test_text_output_and_bad_word(self):
        """Plain output names the change; a control character is refused with exit 2 and no JSON."""
        code, out, _ = self.cli("switch-off", str(self.root), "GitHub")
        self.assertEqual(code, 0)
        self.assertIn("switched off", out)
        code, out, _ = self.cli("list", str(self.root))
        self.assertIn("kept as written", out)
        self.assertIn("GitHub", out)
        code, _, err = self.cli("forget", str(self.root), "bad\x01term", "--json")
        self.assertEqual(code, 2)
        self.assertTrue(err)


if __name__ == "__main__":
    unittest.main()
