"""Brand-word suggestions: shapes that qualify, labels that do not, exclusions, accept/reject and the CLI.

Why these tests: the suggestion source must offer identifier-like names (JSON, llama.cpp, OLLAMA_MODELS) and stay
quiet on ordinary capitalized labels, must never re-offer a listed or rejected term, and must be read only. They
run on temp folders only (own hub folder, own project), never the developer's real settings.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

from hub import cli  # noqa: E402
from hub.health import brand_suggest  # noqa: E402
from hub.spans import brand_list  # noqa: E402

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402


def _rows(*texts: str) -> list[tuple[str, str, str]]:
    """Rows as the scan yields them: one file, a numbered key per text."""
    return [("en.json", f"k{i}", text) for i, text in enumerate(texts)]


def _terms(rows, **kw) -> list[str]:
    """The suggested terms in rank order for the given texts."""
    kw.setdefault("listed", [])
    kw.setdefault("rejected", set())
    return [s["term"] for s in brand_suggest.rank(rows, **kw)]


class ShapeTests(unittest.TestCase):
    """Which tokens count as identifier-like."""

    def test_each_identifier_shape_is_found(self):
        """CamelCase, ALLCAPS, dotted, underscore, digit and slash names all qualify at three uses."""
        texts = []
        for name in ("SQLite", "JSON", "llama.cpp", "OLLAMA_MODELS", "l10n", "config/app.yaml"):
            texts += [f"Open {name} now", f"Read the {name} file", f"About {name} here"]
        self.assertEqual(set(_terms(_rows(*texts))),
                         {"SQLite", "JSON", "llama.cpp", "OLLAMA_MODELS", "l10n", "config/app.yaml"})

    def test_ordinary_words_and_slash_pairs_are_not_found(self):
        """Lower-case words, 'and/or', 'e.g.' and single letters never qualify."""
        texts = ["Use this and/or that, e.g. here"] * 5
        self.assertEqual(_terms(_rows(*texts)), [])

    def test_below_the_count_nothing_is_offered(self):
        """Two uses are under the default threshold of three; the threshold is a parameter."""
        rows = _rows("Open JSON now", "Read JSON file")
        self.assertEqual(_terms(rows), [])
        self.assertEqual(_terms(rows, min_count=2), ["JSON"])

    def test_placeholders_links_and_trailing_dot(self):
        """{count}, <b> tags and links are not words; a name at a sentence end loses its dot."""
        rows = _rows("See {count} files in <b>JSON</b>.", "Edit translate.py.", "Run translate.py.",
                     "Use translate.py.", "https://example.com/JSON", "Read JSON", "Parse JSON now")
        self.assertEqual(_terms(rows), ["JSON", "translate.py"])

    def test_shouted_text_proves_nothing(self):
        """A text written fully in capitals does not make its words ALLCAPS candidates."""
        self.assertEqual(_terms(_rows(*["UPDATE NOW"] * 4)), [])

    def test_a_count_is_strings_not_repeats(self):
        """Three uses in one string is one string."""
        self.assertEqual(_terms(_rows("JSON JSON JSON")), [])


class CapitalizedTests(unittest.TestCase):
    """Plain capitalized words need the shape filter."""

    def test_labels_and_sentence_starts_are_not_offered(self):
        """Title Case labels, first words and words after a sentence end are grammar, not names."""
        rows = _rows("Translate Again", "Translate Again now", "Setup Again", "Please wait. Translate it",
                     "Translate", "Translate this")
        self.assertEqual(_terms(rows), [])

    def test_mid_sentence_word_never_lower_case_is_offered(self):
        """A prose word capitalized mid-sentence and never lower case anywhere passes the filter."""
        rows = _rows(*[f"Install the Homebrew tool {i}" for i in range(3)])
        suggestions = brand_suggest.rank(rows, listed=[], rejected=set())
        self.assertEqual([(s["term"], s["kind"]) for s in suggestions], [("Homebrew", "capitalized")])

    def test_word_also_seen_in_lower_case_is_ordinary(self):
        """'Explorer' mid-sentence three times, but 'explorer' exists in lower case: an ordinary word."""
        rows = _rows(*[f"Open the Explorer panel {i}" for i in range(3)], "the explorer view")
        self.assertEqual(_terms(rows), [])

    def test_identifier_class_ranks_first(self):
        """Identifier-like names come before capitalized words whatever their counts."""
        rows = _rows(*[f"Install the Homebrew tool {i}" for i in range(6)], *["Open JSON a"] * 3)
        self.assertEqual(_terms(rows), ["JSON", "Homebrew"])


class ExclusionTests(unittest.TestCase):
    """Listed and rejected terms, and words inside listed terms."""

    def test_listed_and_rejected_terms_are_dropped(self):
        """A term on the effective list or rejected is not offered."""
        rows = _rows(*["Open JSON and NLLB and CUDA now"] * 3)
        self.assertEqual(sorted(_terms(rows)), ["CUDA", "JSON", "NLLB"])
        self.assertEqual(sorted(_terms(rows, listed=["JSON"], rejected={"NLLB"})), ["CUDA"])

    def test_word_inside_a_listed_phrase_is_not_counted(self):
        """'Code' of the listed 'VS Code' does not come back as its own candidate."""
        rows = _rows(*[f"Open the VS Code editor {i}" for i in range(4)])
        self.assertEqual(_terms(rows, listed=["VS Code"]), [])

    def test_result_fields(self):
        """Count, examples and file keys are filled and capped."""
        rows = _rows(*[f"Open JSON {i}" for i in range(10)])
        item = brand_suggest.rank(rows, listed=[], rejected=set())[0]
        self.assertEqual((item["count"], len(item["examples"]), len(item["keys"])), (10, 3, 5))
        self.assertEqual(item["keys"][0], "en.json:k0")
        self.assertEqual(item["shape"], "allcaps")


class ProjectTests(unittest.TestCase):
    """The whole path on a temp project and a temp hub folder."""

    def setUp(self):
        """A project whose English repeats AcmeKit, acme_helper.py and a listed term; its own hub folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_brand_suggest_test_")
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.hub.mkdir()
        # Invented tokens on no shipped "kept" scope: real names such as JSON or NLLB are on the shipped list
        # (commit 7daa08e4), so the suggester correctly skips them and cannot serve as candidates here.
        english = {f"k{i}": text for i, text in enumerate(
            [f"Open AcmeKit {i}" for i in range(4)] + [f"Run acme_helper.py {i}" for i in range(3)]
            + [f"Use DiceBear {i}" for i in range(3)] + ["Plain text"])}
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

    def test_json_lists_candidates_without_project_terms(self):
        """AcmeKit and acme_helper.py are offered with counts; the project's own DiceBear is not; nothing is written."""
        before = sorted(p.name for p in self.root.rglob("*") if p.is_file())
        code, out, err = self.cli("suggest", str(self.root), "--json")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(doc["schema"], "brand-suggestions.v1")
        self.assertEqual([(s["term"], s["count"]) for s in doc["suggestions"]], [("AcmeKit", 4), ("acme_helper.py", 3)])
        # Read only: the project has the same files and the hub folder holds no decision file.
        self.assertEqual(before, sorted(p.name for p in self.root.rglob("*") if p.is_file()))
        self.assertFalse((self.hub / "settings" / brand_list.STATE_FILE).exists())

    def test_accept_and_reject_remove_the_word_from_later_suggestions(self):
        """Accept AcmeKit and reject acme_helper.py: both leave the list; the stored file records each decision."""
        code, out, err = self.cli("accept", str(self.root), "AcmeKit")
        self.assertEqual(code, 0, err)
        self.assertIn("Kept in English", out)
        code, out, err = self.cli("reject", str(self.root), "acme_helper.py")
        self.assertEqual(code, 0, err)
        code, out, _ = self.cli("suggest", str(self.root), "--json")
        self.assertEqual(json.loads(out)["suggestions"], [])
        stored = brand_list.state(self.hub)
        self.assertEqual((stored["accepted"], stored["rejected"]),
                         ({"my_app": ["AcmeKit"]}, {"my_app": ["acme_helper.py"]}))
        # A repeat is reported as already recorded, not as a change.
        code, out, _ = self.cli("accept", str(self.root), "AcmeKit")
        self.assertIn("Already recorded", out)

    def test_text_output_and_bad_term(self):
        """The plain list names the word, its uses and a next step; a control character is refused with exit 2."""
        code, out, _ = self.cli("suggest", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("AcmeKit: 4 texts", out)
        self.assertIn("brands accept", out)
        code, _, err = self.cli("accept", str(self.root), "bad\x01term")
        self.assertEqual(code, 2)
        self.assertIn("cannot be recorded", err)

    def test_unknown_project_exits_2(self):
        """A name that is no project and no folder is a usage error."""
        code, _, err = self.cli("suggest", str(Path(self._tmp.name) / "nope"))
        self.assertEqual(code, 2)
        self.assertTrue(err)


if __name__ == "__main__":
    unittest.main()
