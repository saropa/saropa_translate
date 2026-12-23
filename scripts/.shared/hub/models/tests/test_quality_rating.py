"""The rating metric in the quality store: formula, minimum-sample rule, null value and note lines.

Records are validated in memory; no store file is touched.
"""
import _isolation  # noqa: F401  (must be first: temp settings, no network, hub env)

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from hub.models import model_quality, models_cli


def record(**overrides) -> dict:
    """One valid rating record (47 of 50 passed, 9.4); tests override the field under test."""
    base = {"schema": "quality.v1", "test_id": "t-rating", "test_date": "2026-12-20", "domain": "fixture strings",
            "model_id": "qwen3.5", "locale": "de", "metric": "rating_out_of_10", "judge": "automatic checks",
            "source": "measured", "numerator": 47, "denominator": 50, "value": 9.4}
    base.update(overrides)
    return base


class RatingRecordTests(unittest.TestCase):
    """validate_record on rating records."""

    def test_valid_record(self):
        """A rating equal to the formula is accepted."""
        self.assertEqual(model_quality.validate_record(record()), [])

    def test_value_must_follow_the_formula(self):
        """A value the counts do not give is refused."""
        self.assertTrue(model_quality.validate_record(record(value=9.9)))

    def test_under_minimum_value_must_be_null(self):
        """Below 40 tested strings the value is null: a number is refused, null is accepted."""
        self.assertEqual(model_quality.validate_record(record(numerator=9, denominator=10, value=None)), [])
        self.assertTrue(model_quality.validate_record(record(numerator=9, denominator=10, value=9.0)))

    def test_value_required_from_the_minimum(self):
        """At 40 tested strings a null value is refused."""
        self.assertTrue(model_quality.validate_record(record(numerator=40, denominator=40, value=None)))

    def test_no_sample_is_refused(self):
        """A measured rating without a sample size is not a measured record."""
        self.assertTrue(model_quality.validate_record(record(denominator=0, numerator=0, value=None)))

    def test_passed_cannot_exceed_tested(self):
        """Numerator above denominator is refused."""
        self.assertTrue(model_quality.validate_record(record(numerator=51)))

    def test_note_lines_shape(self):
        """note_lines is a list of {key, params, text}; anything else is refused."""
        good = [{"key": "bench.rating.scope", "params": {}, "text": "The score measures structure."}]
        self.assertEqual(model_quality.validate_record(record(note_lines=good)), [])
        self.assertTrue(model_quality.validate_record(record(note_lines=["text"])))
        self.assertTrue(model_quality.validate_record(record(note_lines=[{"key": "k", "text": "t"}])))

    def test_vendor_record_cannot_carry_the_rating(self):
        """A vendor figure never counts as measured: vendor records have no counts, so a counted rating is refused."""
        problems = model_quality.validate_record(record(source="vendor", source_ref="card", value=9.4))
        self.assertTrue(problems)


SCOPE = {"key": "bench.rating.scope", "params": {}, "text": "The score measures structure, not wording."}
HEBREW = {"key": "bench.rating.plural_missing", "params": {"category": "two"},
          "text": "Hebrew: the \"two\" plural form is missing in 3 of 50 strings."}


class StoreRoundTripTests(unittest.TestCase):
    """Importing ratings, reading their notes back and taking the import back (the Undo of the Compare Models button).

    Every store lives in a temporary folder; the tracked store is never opened for writing.
    """

    def setUp(self):
        """A temp folder with a store path, and the two records one import carries."""
        tmp = tempfile.TemporaryDirectory(prefix="quality_rating_")
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name) / "q.json"
        self.records = [record(locale="*", note_lines=[HEBREW, SCOPE]),
                        record(locale="de", numerator=9, denominator=10, value=None, note_lines=[SCOPE])]

    def test_summary_carries_the_note_lines(self):
        """A figure's note lines reach the summary, so a screen can show the (i) note and the per-language lines."""
        model_quality.import_records(self.records, self.store)
        summary = model_quality.quality_summary("qwen3.5", store=model_quality.load_store(self.store))
        figure = summary["measured"][0]["metrics"]["*"]["rating_out_of_10"]
        self.assertEqual([line["key"] for line in figure["note_lines"]], ["bench.rating.plural_missing", "bench.rating.scope"])
        # A language under the minimum keeps its null value: not tested, never 0.
        self.assertIsNone(summary["measured"][0]["metrics"]["de"]["rating_out_of_10"]["value"])

    def test_undo_removes_exactly_the_import(self):
        """Taking an import back removes its records and leaves the others; doing it twice removes nothing more."""
        other = record(test_id="other-test")
        model_quality.import_records([other], self.store)
        model_quality.import_records(self.records, self.store)
        first = model_quality.remove_records(self.records, self.store)
        self.assertEqual((first["removed"], first["missing"], first["changed"], first["total"]), (2, 0, 0, 1))
        self.assertEqual([r["test_id"] for r in model_quality.load_store(self.store)], ["other-test"])
        again = model_quality.remove_records(self.records, self.store)
        self.assertEqual((again["removed"], again["missing"]), (0, 2))

    def test_undo_keeps_a_figure_that_was_replaced(self):
        """A stored figure that no longer equals the file's is left alone and counted as changed."""
        model_quality.import_records(self.records, self.store)
        stored = model_quality.load_store(self.store)
        for item in stored:
            if item["locale"] == "*":
                item["note_lines"] = [SCOPE]
        model_quality._write_store(self.store, stored)
        result = model_quality.remove_records(self.records, self.store)
        self.assertEqual((result["removed"], result["changed"]), (1, 1))
        self.assertEqual([r["locale"] for r in model_quality.load_store(self.store)], ["*"])

    def test_undo_preview_writes_nothing(self):
        """A dry run counts what would go and leaves the store as it is."""
        model_quality.import_records(self.records, self.store)
        before = self.store.read_bytes()
        self.assertEqual(model_quality.remove_records(self.records, self.store, dry_run=True)["removed"], 2)
        self.assertEqual(self.store.read_bytes(), before)


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Run the models command in-process and capture its output."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = models_cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class CliJsonTests(unittest.TestCase):
    """quality-import --json and quality-undo --json, the two documents the Compare Models button reads."""

    def setUp(self):
        """A temp folder, a registry that knows the model, a rating file and a store path."""
        tmp = tempfile.TemporaryDirectory(prefix="quality_rating_cli_")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.store, self.source, registry = root / "q.json", root / "rating.v1.json", root / "registry.json"
        self.source.write_text(json.dumps([record(note_lines=[SCOPE])]), encoding="utf-8")
        registry.write_text(json.dumps({"schema": 1, "models": [{"id": "qwen3.5", "versions": [{"tag": "qwen3.5:9b"}]}]}),
                            encoding="utf-8")
        self.common = ["--registry", str(registry), "--quality", str(self.store), "--settings-dir", str(root / "s")]

    def test_preview_then_apply_then_undo(self):
        """The preview counts and writes nothing, the apply writes, the undo removes, a second undo is refused."""
        code, out, _ = run_cli("quality-import", str(self.source), "--dry-run", "--json", *self.common)
        doc = json.loads(out)
        self.assertEqual((code, doc["ok"], doc["dry_run"], doc["added"]), (0, True, True, 1))
        self.assertFalse(self.store.exists())
        code, out, _ = run_cli("quality-import", str(self.source), "--json", *self.common)
        self.assertEqual((code, json.loads(out)["added"]), (0, 1))
        self.assertTrue(self.store.exists())
        code, out, _ = run_cli("quality-undo", str(self.source), "--json", *self.common)
        self.assertEqual((code, json.loads(out)["ok"], json.loads(out)["removed"]), (0, True, 1))
        code, out, _ = run_cli("quality-undo", str(self.source), "--json", *self.common)
        doc = json.loads(out)
        self.assertEqual((code, doc["ok"], doc["refused_reason"]), (1, False, "already"))
        self.assertTrue(doc["reason"])

    def two_files(self, second):
        """A scores file beside the rating file, holding *second*."""
        scores = self.source.with_name("quality.v1.json")
        scores.write_text(second if isinstance(second, str) else json.dumps(second), encoding="utf-8")
        return str(scores)

    def test_two_files_are_one_import_and_one_undo(self):
        """Both files are stored by one call, and the Undo of the added file removes both."""
        scores = self.two_files([record(metric="good_rate", numerator=1, denominator=2, value=0.5)])
        added = self.source.with_name("added.json")
        code, out, _ = run_cli("quality-import", str(self.source), scores, "--added", str(added), "--json", *self.common)
        self.assertEqual((code, json.loads(out)["added"]), (0, 2))
        code, out, _ = run_cli("quality-undo", str(added), "--json", *self.common)
        self.assertEqual((code, json.loads(out)["removed"]), (0, 2))
        self.assertEqual(model_quality.load_store(self.store), [])

    def test_a_bad_second_file_stores_nothing_of_the_first(self):
        """The first file is fine and the second is not JSON: the store is untouched."""
        code, out, _ = run_cli("quality-import", str(self.source), self.two_files("not json"), "--json", *self.common)
        self.assertEqual((code, json.loads(out)["ok"]), (1, False))
        self.assertFalse(self.store.exists())

    def test_undo_keeps_what_was_stored_before(self):
        """A record stored by an earlier import is not in the added file, so Undo leaves it."""
        scores = self.two_files([record(metric="good_rate", numerator=1, denominator=2, value=0.5)])
        run_cli("quality-import", scores, "--json", *self.common)
        before = self.store.read_bytes()
        added = self.source.with_name("added.json")
        run_cli("quality-import", str(self.source), scores, "--added", str(added), "--json", *self.common)
        run_cli("quality-undo", str(added), "--json", *self.common)
        self.assertEqual(self.store.read_bytes(), before)

    def test_refusal_is_a_plain_sentence_in_json(self):
        """A file the importer refuses answers ok false with a sentence and the problems, and writes nothing."""
        self.source.write_text(json.dumps([record(value=9.9)]), encoding="utf-8")
        code, out, _ = run_cli("quality-import", str(self.source), "--json", *self.common)
        doc = json.loads(out)
        self.assertEqual((code, doc["ok"]), (1, False))
        self.assertIn("Import refused", doc["summary"])
        self.assertTrue(doc["problems"])
        self.assertFalse(self.store.exists())


if __name__ == "__main__":
    unittest.main()
