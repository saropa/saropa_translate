"""Tests for expected quality (contract C11), the table's quality and key columns,
and the seed import of tests Q1 and Q0 (WS17 tasks 1, 2, 3 and 10).

Every store, registry and key file lives in a temporary folder; the tracked
``model_quality.json`` is only read. No network, no Ollama, no model.
"""
import _isolation  # noqa: F401  (must be first: temp settings, no network, hub env)

import contextlib
import copy
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

import model_quality
import model_registry
import models_cli
from hub.keystore import FakeProtector, KeyStore
from hub.keystore import store as keystore

HERE = Path(__file__).resolve().parent
MODELS = HERE.parent
SEED = MODELS / "seed"
SNAPSHOTS = HERE / "snapshots"
REPO = MODELS.parents[3]
MEASURED_DOC = REPO / "docs" / "MEASURED_QUALITY.md"
SEED_FILES = ("q1_qwen_comparison_2026-11-29.json", "q0_wrong_only_2026-11-19.json",
              "vendor_index_translate_card.json")
Q1 = "q1-qwen-comparison-2026-11-29"
Q0 = "q0-wrong-only-2026-11-19"
# A fake key: long enough for the store's value rule, never a real key.
FAKE_KEY = "fake-test-key-0123456789"


def measured(**overrides) -> dict:
    """One valid measured record; tests override the field under test."""
    record = {"schema": "quality.v1", "test_id": "t1", "test_date": "2026-11-29", "domain": "fixture strings",
              "model_id": "alpha", "model_tag": "alpha:1b", "locale": "*", "metric": "good_rate",
              "numerator": 30, "denominator": 40, "value": 0.75, "judge": "fixture judge",
              "source": "measured"}
    record.update(overrides)
    return record


def vendor(**overrides) -> dict:
    """One valid vendor record."""
    record = {"schema": "quality.v1", "test_id": "v1", "test_date": "2026-11-29", "domain": "vendor set",
              "model_id": "alpha", "locale": "*", "metric": "flores_comet22", "value": 0.88,
              "judge": "vendor-reported", "source": "vendor", "source_ref": "fixture model card"}
    record.update(overrides)
    return record


# A small registry: two local models and two engines that need a key.
FIXTURE_REGISTRY = {"schema": 1, "models": [
    {"id": "alpha", "name": "Alpha", "vendor": None, "kind": "fixture", "engine": "ollama", "needs_key": False,
     "plan_id": None, "plan_rank": 1, "locales": None, "fits_gpu": None, "owner_ruling": None,
     "license": {"name": "Apache 2.0", "id": "Apache-2.0", "commercial_use": "yes", "territory_excluded": [],
                 "output_restrictions": "none", "source_url": None, "date_checked": None,
                 "verification": "unverified", "notes": ""},
     "versions": [{"tag": "alpha:1b", "tag_verified": True, "quant": "Q4_K_M", "size": "1 GB", "status": ""},
                  {"tag": "alpha:2b", "tag_verified": True, "quant": "Q4_K_M", "size": "2 GB", "status": ""}]},
    {"id": "beta", "name": "Beta", "vendor": None, "kind": "fixture", "engine": "ollama", "needs_key": False,
     "plan_id": None, "plan_rank": 2, "locales": None, "fits_gpu": None, "owner_ruling": None,
     "license": {"name": "Apache 2.0", "id": "Apache-2.0", "commercial_use": "yes", "territory_excluded": [],
                 "output_restrictions": "none", "source_url": None, "date_checked": None,
                 "verification": "unverified", "notes": ""},
     "versions": [{"tag": "beta:7b", "tag_verified": True, "quant": "Q4_K_M", "size": "5 GB", "status": ""}]},
    {"id": "cloudy", "name": "Cloudy", "vendor": None, "kind": "fixture cloud API", "engine": "cloudy",
     "needs_key": True, "plan_id": None, "plan_rank": 3, "locales": None, "fits_gpu": None, "owner_ruling": None,
     "license": {"name": "Apache 2.0", "id": "Apache-2.0", "commercial_use": "yes", "territory_excluded": [],
                 "output_restrictions": "none", "source_url": None, "date_checked": None,
                 "verification": "unverified", "notes": ""},
     "versions": [{"tag": "cloudy-v1", "tag_verified": True, "quant": None, "size": None, "status": ""}]},
    {"id": "stormy", "name": "Stormy", "vendor": None, "kind": "fixture cloud API", "engine": "stormy",
     "needs_key": True, "key_engine": "stormy-api", "plan_id": None, "plan_rank": 4, "locales": None,
     "fits_gpu": None, "owner_ruling": None,
     "license": {"name": "Apache 2.0", "id": "Apache-2.0", "commercial_use": "yes", "territory_excluded": [],
                 "output_restrictions": "none", "source_url": None, "date_checked": None,
                 "verification": "unverified", "notes": ""},
     "versions": [{"tag": "stormy-v1", "tag_verified": True, "quant": None, "size": None, "status": ""}]},
]}

# Store for the snapshot: alpha:1b has two measured tests and a vendor
# score, alpha:2b only the untagged vendor score, beta a wrong-only test.
FIXTURE_STORE = [
    measured(),
    measured(metric="wrong_rate", numerator=4, value=0.1),
    measured(test_id="t0", test_date="2026-11-01", metric="wrong_rate", numerator=10, denominator=40,
             value=0.25),
    vendor(),
    measured(model_id="beta", model_tag="beta:7b", metric="wrong_rate", numerator=60, denominator=120,
             value=0.5, approximate=True),
]


def run_cli(*argv: str) -> tuple[int, str, str]:
    """Run the CLI in-process and capture stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = models_cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class TempCase(unittest.TestCase):
    """A fresh temporary folder per test."""

    def setUp(self):
        """Create the folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="models_quality_test_")
        self.root = Path(self._tmp.name)

    def tearDown(self):
        """Remove the folder and any key store a test configured."""
        keystore.configure(None)
        self._tmp.cleanup()


class ValidateTests(TempCase):
    """Task 1: schema validation of quality.v1 records."""

    def test_valid_records_pass(self):
        """The two fixture shapes are valid."""
        self.assertEqual(model_quality.validate_record(measured()), [])
        self.assertEqual(model_quality.validate_record(vendor()), [])

    def test_measured_without_sample_size_refused(self):
        """No numerator or denominator, or a zero denominator: refused (task 1 acceptance)."""
        for change in ({"numerator": None}, {"denominator": None}, {"denominator": 0}):
            record = measured(**change)
            # None means the field is left out, as a writer that forgot it would.
            record = {k: v for k, v in record.items() if v is not None}
            with self.subTest(change=change):
                self.assertTrue(any("sample size" in p for p in model_quality.validate_record(record)))

    def test_required_fields(self):
        """Each required field missing is reported by name."""
        for field in model_quality.REQUIRED:
            record = measured()
            del record[field]
            with self.subTest(field=field):
                self.assertTrue(any(p.startswith(field) for p in model_quality.validate_record(record)))

    def test_value_must_match_counts(self):
        """A rate whose value disagrees with its counts is refused."""
        self.assertIn("value does not equal numerator / denominator",
                      model_quality.validate_record(measured(value=0.5)))

    def test_bad_date_locale_and_unknown_field(self):
        """Placeholder dates, odd locales and misspelled fields are refused."""
        problems = model_quality.validate_record(measured(test_date="2026-12-xx", locale="de/../x", extra=1))
        self.assertEqual(len(problems), 3, problems)

    def test_vendor_records_carry_no_counts(self):
        """A vendor score with a sample size would look measured; refused."""
        self.assertTrue(model_quality.validate_record(vendor(numerator=1, denominator=2)))
        self.assertTrue(model_quality.validate_record(vendor(source_ref=None)))

    def test_registry_check(self):
        """Unknown model ids and tags are refused when a registry is given."""
        known = model_quality.known_models(FIXTURE_REGISTRY["models"])
        self.assertTrue(model_quality.validate_record(measured(model_id="gamma"), known))
        self.assertTrue(model_quality.validate_record(measured(model_tag="alpha:9b"), known))
        self.assertEqual(model_quality.validate_record(measured(), known), [])


class ImportTests(TempCase):
    """Task 1: all-or-nothing import into the store."""

    def test_import_all_or_nothing(self):
        """One bad record stores nothing."""
        store = self.root / "q.json"
        with self.assertRaises(model_quality.QualityError) as caught:
            model_quality.import_records([measured(), measured(test_id="t2", denominator=None)], store)
        self.assertEqual(len(caught.exception.problems), 1)
        self.assertFalse(store.exists())

    def test_reimport_is_unchanged_and_conflict_refused(self):
        """The same file twice adds nothing; changed numbers under one identity are refused."""
        store = self.root / "q.json"
        self.assertEqual(model_quality.import_records([measured()], store)["added"], 1)
        self.assertEqual(model_quality.import_records([measured()], store),
                         {"added": 0, "unchanged": 1, "total": 1})
        with self.assertRaises(model_quality.QualityError):
            model_quality.import_records([measured(numerator=31, value=0.775)], store)

    def test_duplicate_in_one_input_refused(self):
        """A writer that emits one figure twice is refused."""
        with self.assertRaises(model_quality.QualityError):
            model_quality.import_records([measured(), measured()], self.root / "q.json")

    def test_dry_run_writes_nothing(self):
        """--dry-run validates and counts only."""
        store = self.root / "q.json"
        self.assertEqual(model_quality.import_records([measured()], store, dry_run=True)["added"], 1)
        self.assertFalse(store.exists())

    def test_cli_import_refusal_lists_problems(self):
        """The CLI exits 1 and lists each problem; nothing is written."""
        source = self.root / "in.json"
        source.write_text(json.dumps([measured(denominator=None)]), encoding="utf-8")
        store = self.root / "q.json"
        code, _, err = run_cli("quality-import", str(source), "--quality", str(store))
        self.assertEqual(code, 1)
        self.assertIn("record 1", err)
        self.assertFalse(store.exists())


class ApiTests(TempCase):
    """Task 1: quality_for and quality_summary."""

    def test_empty_means_not_tested(self):
        """No record: [] and status "not tested"."""
        self.assertEqual(model_quality.quality_for("alpha", store=[]), [])
        self.assertEqual(model_quality.quality_summary("alpha", store=[])["status"], "not tested")

    def test_vendor_never_counted_as_measured(self):
        """Vendor records alone give "vendor-only" and no headline."""
        summary = model_quality.quality_summary("alpha", store=[vendor()])
        self.assertEqual(summary["status"], "vendor-only")
        self.assertIsNone(summary["headline"])
        self.assertEqual(summary["measured"], [])

    def test_tests_listed_separately(self):
        """Two test ids give two entries, newest first; the headline uses the newest."""
        summary = model_quality.quality_summary("alpha", store=FIXTURE_STORE)
        self.assertEqual(summary["status"], "measured")
        self.assertEqual([e["test_id"] for e in summary["measured"]], ["t1", "t0"])
        self.assertEqual(summary["headline"]["test_id"], "t1")
        self.assertEqual(summary["headline"]["other_tests"], 1)

    def test_locale_matches_exactly(self):
        """A per-locale query never returns the all-locales record."""
        self.assertEqual(model_quality.quality_for("alpha", "de", store=FIXTURE_STORE), [])
        self.assertEqual(len(model_quality.quality_for("alpha", "*", store=FIXTURE_STORE)), 4)

    def test_untagged_record_applies_to_every_version(self):
        """A record without model_tag describes the whole model."""
        self.assertEqual(model_quality.quality_summary("alpha", tag="alpha:2b", store=FIXTURE_STORE)["status"],
                         "vendor-only")


class SeedTests(TempCase):
    """Task 2: tests Q1 and Q0 transcribed from docs/MEASURED_QUALITY.md."""

    @classmethod
    def setUpClass(cls):
        """Load the seed files once."""
        cls.seed = {name: json.loads((SEED / name).read_text(encoding="utf-8")) for name in SEED_FILES}
        cls.records = [r for name in SEED_FILES for r in cls.seed[name]]

    def test_seed_valid_against_real_registry(self):
        """Every seed record passes validation against the tracked registry."""
        known = model_quality.known_models(model_registry.load_registry())
        for record in self.records:
            self.assertEqual(model_quality.validate_record(record, known), [], record)

    def test_tracked_store_equals_seed_import(self):
        """model_quality.json is the import of the three seed files plus the imported check ratings, nothing else.

        Fix: the round-1 rating import (metric rating_out_of_10, test bench-round1-...) is a later, separate import;
        comparing the whole store to the seed import alone made this test fail for data it is not about.
        """
        store = self.root / "q.json"
        for name in SEED_FILES:
            model_quality.import_records(self.seed[name], store, model_registry.load_registry())
        tracked = model_quality.load_store()
        ratings = [r for r in tracked if r["metric"] == "rating_out_of_10"]
        self.assertTrue(all(r["test_id"].startswith("bench-round1-") for r in ratings))
        self.assertEqual([r for r in tracked if r["metric"] != "rating_out_of_10"], model_quality.load_store(store))

    def test_q1_shape(self):
        """Q1: three models, overall sample 160, per-locale sample 40, four locales."""
        q1 = [r for r in self.records if r["test_id"] == Q1]
        self.assertEqual({r["model_tag"] for r in q1}, {"qwen3.5:9b", "qwen3.5:4b", "qwen3:8b"})
        self.assertEqual({r["denominator"] for r in q1 if r["locale"] == "*"}, {160})
        self.assertEqual({r["denominator"] for r in q1 if r["locale"] != "*"}, {40})
        self.assertEqual({r["locale"] for r in q1}, {"*", "de", "ar", "ja", "zh"})
        self.assertTrue(all(r["judge"] == "Claude Opus 5.5, not blind, not native" for r in q1))

    def test_q1_locales_add_up_to_overall(self):
        """Per model and metric, the four per-locale numerators sum to the overall one."""
        q1 = [r for r in self.records if r["test_id"] == Q1]
        for tag in {r["model_tag"] for r in q1}:
            for metric in ("good_rate", "awkward_rate", "wrong_rate"):
                rows = [r for r in q1 if r["model_tag"] == tag and r["metric"] == metric]
                overall = [r["numerator"] for r in rows if r["locale"] == "*"]
                parts = sum(r["numerator"] for r in rows if r["locale"] != "*")
                self.assertEqual(overall, [parts], (tag, metric))

    def test_q1_matches_the_document(self):
        """Every Q1 percentage in docs/MEASURED_QUALITY.md matches the seed counts (to its 0.1 rounding)."""
        text = MEASURED_DOC.read_text(encoding="utf-8")
        # Read the Q1 section only: other tests in the document have tables of
        # the same row shape (B1 has per-locale rows in counts, not percent).
        section = re.search(r"^## Test Q1:.*?(?=^## |\Z)", text, re.M | re.S)
        self.assertIsNotNone(section)
        text = section.group(0)
        q1 = {(r["model_tag"], r["locale"], r["metric"]): r for r in self.records if r["test_id"] == Q1}
        metrics = ("good_rate", "awkward_rate", "wrong_rate")
        overall = re.findall(r"^\| (qwen[\d.]+:\d+b) \| ([\d.]+) \| ([\d.]+) \| ([\d.]+) \| 160 \|", text, re.M)
        self.assertEqual(len(overall), 3)
        for tag, *pcts in overall:
            for metric, pct in zip(metrics, pcts):
                record = q1[(tag, "*", metric)]
                self.assertLessEqual(abs(record["numerator"] / 160 * 100 - float(pct)), 0.05 + 1e-9,
                                     (tag, metric))
        header = re.search(r"^\| Locale \| (.+) \|$", text, re.M).group(1).split(" | ")
        cells = re.findall(r"^\| (de|ar|ja|zh) \| (.+) \|$", text, re.M)
        self.assertEqual(len(cells), 4)
        for locale, row in cells:
            for tag, cell in zip(header, row.split(" | ")):
                for metric, pct in zip(metrics, cell.split(" / ")):
                    self.assertEqual(q1[(tag, locale, metric)]["numerator"], round(float(pct) * 40 / 100),
                                     (tag, locale, metric))

    def test_q0_shape_and_document(self):
        """Q0: two models, sample 120, wrong rate only; counts as in the document."""
        q0 = [r for r in self.records if r["test_id"] == Q0]
        self.assertEqual({r["model_id"] for r in q0}, {"qwen3", "nllb-200"})
        self.assertEqual({r["denominator"] for r in q0}, {120})
        self.assertEqual({r["metric"] for r in q0}, {"wrong_rate"})
        text = MEASURED_DOC.read_text(encoding="utf-8")
        self.assertIn("qwen3:8b: 25 of 120 wrong", text)
        self.assertIn("NLLB-200-3.3B: about 71 of 120 wrong", text)
        counts = {r["model_id"]: (r["numerator"], bool(r.get("approximate"))) for r in q0}
        self.assertEqual(counts, {"qwen3": (25, False), "nllb-200": (71, True)})

    def test_q0_and_q1_never_combined(self):
        """qwen3 has both tests: the summary lists them as two entries with their own samples."""
        store = model_quality.load_store()
        summary = model_quality.quality_summary("qwen3", store=store)
        self.assertEqual([e["test_id"] for e in summary["measured"]], [Q1, Q0])
        self.assertEqual(summary["measured"][1]["metrics"]["*"]["wrong_rate"]["denominator"], 120)
        self.assertEqual(summary["measured"][0]["metrics"]["*"]["wrong_rate"]["denominator"], 160)
        self.assertEqual(summary["headline"]["denominator"], 160)

    def test_vendor_scores_are_vendor(self):
        """The hub plan 5.3 vendor table imports as vendor only, four models by four metrics."""
        vendor_rows = [r for r in self.records if r["source"] == "vendor"]
        self.assertEqual(len(vendor_rows), 16)
        store = model_quality.load_store()
        # index-translate-9b also has a measured check rating since round 1, so it reads measured; its vendor
        # records stay in the store. hy-mt2-7b has vendor figures only.
        self.assertEqual(model_quality.quality_summary("index-translate-9b", store=store)["status"], "measured")
        self.assertEqual(model_quality.quality_summary("hy-mt2-7b", store=store)["status"], "vendor-only")

    def test_unlisted_models_not_tested(self):
        """Models no test covers show "not tested"."""
        store = model_quality.load_store()
        for model_id in ("qingqiu-mt-9b", "qwen2.5", "gemma4"):
            self.assertEqual(model_quality.quality_summary(model_id, store=store)["status"], "not tested")


class TableTests(TempCase):
    """Tasks 3 and 10: quality and key columns of the table, as a snapshot."""

    def _fixture_args(self) -> list[str]:
        """Registry, quality store and settings in the temp folder."""
        registry = self.root / "registry.json"
        registry.write_text(json.dumps(FIXTURE_REGISTRY), encoding="utf-8")
        store = self.root / "quality.json"
        model_quality.import_records(copy.deepcopy(FIXTURE_STORE), store)
        return ["--registry", str(registry), "--quality", str(store), "--settings-dir", str(self.root / "s")]

    def _key_store(self) -> KeyStore:
        """A fake-protector key store with a key for cloudy only."""
        keys = KeyStore(self.root / "keys.json", FakeProtector())
        keys.set("cloudy", FAKE_KEY)
        keystore.configure(keys)
        return keys

    def test_table_snapshot(self):
        """Quality and key columns match the stored snapshot (header line with temp path skipped)."""
        self._key_store()
        code, out, err = run_cli("table", *self._fixture_args())
        self.assertEqual(code, 0, err)
        body = "\n".join(out.splitlines()[1:]) + "\n"
        expected = (SNAPSHOTS / "table_quality.txt").read_text(encoding="utf-8")
        self.assertEqual(body, expected)
        self.assertNotIn(FAKE_KEY, out)

    def test_json_carries_summaries_and_key_view(self):
        """--json: per-model and per-version summaries; key status and actions, never the value."""
        self._key_store()
        code, out, _ = run_cli("table", "--json", *self._fixture_args())
        self.assertEqual(code, 0)
        self.assertNotIn(FAKE_KEY, out)
        models = {m["id"]: m for m in json.loads(out)["models"]}
        self.assertEqual(models["cloudy"]["key"], {"engine": "cloudy", "status": "present",
                                                   "actions": ["replace", "delete"]})
        self.assertEqual(models["stormy"]["key"]["engine"], "stormy-api")
        self.assertEqual(models["stormy"]["key"]["status"], "absent")
        self.assertIsNone(models["alpha"]["key"])
        self.assertEqual(models["alpha"]["versions"][1]["quality"]["status"], "vendor-only")

    def test_unreadable_key_store_is_unknown(self):
        """A store this platform cannot open shows "unknown" instead of failing the table."""
        broken = self.root / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        keystore.configure(KeyStore(broken, FakeProtector()))
        code, out, _ = run_cli("table", "--json", *self._fixture_args())
        self.assertEqual(code, 0)
        models = {m["id"]: m for m in json.loads(out)["models"]}
        self.assertEqual(models["cloudy"]["key"]["status"], "unknown")

    def test_real_registry_needs_no_key(self):
        """Every tracked engine is local, so needs_key is false for all of them."""
        self.assertTrue(all(m["needs_key"] is False for m in model_registry.load_registry()))

    def test_quality_command(self):
        """translate.py models quality prints each record with its test; not tested when none."""
        args = self._fixture_args()
        code, out, _ = run_cli("quality", "beta", *args)
        self.assertEqual(code, 0)
        self.assertIn("wrong_rate 60/120 ~", out)
        code, out, _ = run_cli("quality", "cloudy", *args)
        self.assertIn("not tested", out)


if __name__ == "__main__":
    unittest.main()
