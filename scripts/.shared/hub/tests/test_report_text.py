"""Report fixtures, number rules and the Markdown and CSV renderers (WS08 tasks 1 and 2).

Why these tests: a report is how the owner judges a project's state, so
its numbers must equal the audit exactly and must never read 100% while
any key is missing or flagged (hub plan 4.4). The fixtures are hand-written
C5 documents (populated, empty, unreadable) checked against WS07's C5
contract test, and the outputs are pinned byte for byte as snapshots.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import csv  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import l10n, report  # noqa: E402
from hub.audit import c5  # noqa: E402
from hub.pc_profile import schema as profile_schema  # noqa: E402
from hub.project_config._io import JsonFileError  # noqa: E402
from hub.report import numbers  # noqa: E402

FIX = _hub_env.fixture_dir("report")


def load(name: str):
    """One JSON fixture."""
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def snapshot(name: str) -> str:
    """A snapshot, line endings normalized (a Windows checkout may use CRLF)."""
    return (FIX / name).read_bytes().decode("utf-8").replace("\r\n", "\n")


class FixtureTests(unittest.TestCase):
    """Task 1: every fixture is valid for its contract; the unreadable one fails loudly."""

    def test_populated_and_empty_pass_c5(self):
        for name in ("audit_populated.json", "audit_empty.json"):
            with self.subTest(name=name):
                self.assertEqual(c5.check(load(name)), [])

    def test_unreadable_audit_is_refused(self):
        with self.assertRaises((c5.C5Error, JsonFileError)):
            c5.read(FIX / "audit_unreadable.json")

    def test_side_fixtures_are_valid(self):
        self.assertEqual(report.levels.check(load("levels.json")), [])
        self.assertEqual(report.ops_views.check_jobs(load("jobs.json")), [])
        self.assertEqual(profile_schema.validate(load("profile.json")), [])
        self.assertNotEqual(profile_schema.validate(load("profile_invalid.json")), [])

    def test_levels_fixture_holds_every_level(self):
        found = {s["level"] for s in load("levels.json")["strings"]}
        self.assertEqual(found, set(report.levels.LEVELS))


class NumberRuleTests(unittest.TestCase):
    """Plan 4.4: shares are floored and 100% means present and clean."""

    def test_floor_never_rounds_up(self):
        self.assertEqual(numbers.floor_share(2426, 2427), "99.9")
        self.assertEqual(numbers.floor_share(19999, 20000), "99.9")
        self.assertEqual(numbers.floor_share(1, 3), "33.3")
        self.assertEqual(numbers.floor_share(2, 3), "66.6")
        self.assertEqual(numbers.floor_share(5, 5), "100.0")

    def test_empty_total_has_no_share(self):
        self.assertIsNone(numbers.floor_share(0, 0))

    def test_damaged_count_is_clamped(self):
        self.assertEqual(numbers.floor_share(9, 5), "100.0")
        self.assertEqual(numbers.floor_share(-1, 5), "0.0")

    def test_no_row_reads_100_unless_present_and_clean(self):
        rows = report.c5_views.locale_rows(load("audit_populated.json"))
        for row in rows:
            with self.subTest(project=row["project"], locale=row["locale"]):
                full = row["clean_pct"] == "100.0"
                self.assertEqual(full, row["present"] == row["total"] and row["flagged"] == 0)
                self.assertEqual(full, row["is_clean"])

    def test_counts_equal_the_fixture(self):
        doc = load("audit_populated.json")
        rows = {(r["project"], r["locale"]): r for r in report.c5_views.locale_rows(doc)}
        for project in doc["projects"]:
            for loc in project["locales"]:
                row = rows[(project["name"], loc["locale"])]
                for key in ("total", "present", "missing", "identical_allowed"):
                    self.assertEqual(row[key], loc[key])
                self.assertEqual(row["hard"] + row["soft"], sum(loc["findings_by_check"].values()))
        # fr: 2427 present, two keys flagged (one with two findings) -> 2425 clean, floored 99.9.
        self.assertEqual(rows[("app_one", "fr")]["clean"], 2425)
        self.assertEqual(rows[("app_one", "fr")]["clean_pct"], "99.9")

    def test_totals_are_shares_of_sums(self):
        view = report.c5_views.overview(load("audit_populated.json"))
        totals = view["totals"]
        self.assertEqual(totals["total"], 2427 * 3 + 3)
        self.assertEqual(totals["clean_pct"], numbers.floor_share(totals["clean"], totals["total"]))
        self.assertFalse(totals["is_clean"])


class RendererTests(unittest.TestCase):
    """Task 2: Markdown and CSV snapshots, and numbers that equal the fixture."""

    @classmethod
    def setUpClass(cls):
        l10n.configure(locale="en")

    def test_markdown_snapshot(self):
        text = report.text_out.markdown(load("audit_populated.json"), levels_doc=load("levels.json"))
        self.assertEqual(text, snapshot("expected_report.md"))

    def test_markdown_empty_and_error_states(self):
        self.assertEqual(report.text_out.markdown(load("audit_empty.json")), snapshot("expected_empty.md"))
        error = report.text_out.markdown(None, error="broken file")
        self.assertIn("broken file", error)
        self.assertNotIn("|", error)

    def test_csv_snapshots(self):
        doc = load("audit_populated.json")
        self.assertEqual(report.text_out.locales_csv(doc), snapshot("expected_locales.csv"))
        self.assertEqual(report.text_out.findings_csv(doc), snapshot("expected_findings.csv"))

    def test_csv_rows_match_c5(self):
        doc = load("audit_populated.json")
        rows = list(csv.DictReader(io.StringIO(report.text_out.locales_csv(doc))))
        self.assertEqual(len(rows), sum(len(p["locales"]) for p in doc["projects"]))
        findings = list(csv.DictReader(io.StringIO(report.text_out.findings_csv(doc))))
        self.assertEqual(len(findings), sum(len(p["findings"]) for p in doc["projects"]))
        # A value with a line break and markup survives the CSV round trip unchanged.
        values = {f["value"] for f in findings}
        self.assertIn(doc["projects"][1]["findings"][0]["value"], values)

    def test_no_100_in_markdown_for_unclean_rows(self):
        text = snapshot("expected_report.md")
        full = [line for line in text.splitlines() if re.search(r"\b100(?:\.0)?%", line) and line.startswith("|")]
        # Only app_one ja is present and clean in the fixture.
        self.assertEqual(len(full), 1)
        self.assertTrue(full[0].startswith("| ja |"))


class OtherProblemsTests(unittest.TestCase):
    """Work item 27 (R-P12): every report format lists or names what the Problems screen counts beyond the findings.

    Why: the owner compares a report with the Problems chips. A report that
    silently held fewer warnings, no missing text IDs and no unused texts
    looked cleaner than the project was.
    """

    @classmethod
    def setUpClass(cls):
        l10n.configure(locale="en")

    def test_check_fixture_is_valid(self):
        self.assertEqual(c5.check(load("audit_check.json")), [])

    def test_view_lists_every_kind_in_order(self):
        view = report.c5_views.other_problems(load("audit_check.json"))
        self.assertEqual(view["counts"], {"more_warnings": 2, "missing_texts": 2, "unused_texts": 1,
                                          "not_in_catalog": 1})
        self.assertEqual(view["not_listed"], [])
        # Lists in their fixed order, then language within a list.
        self.assertEqual([(r["list"], r["locale"], r["key"]) for r in view["rows"]],
                         [("more_warnings", "de", "ok"), ("more_warnings", "fr", "open"),
                          ("missing_texts", "de", "close"), ("missing_texts", "fr", "close"),
                          ("unused_texts", "", "legacy"), ("not_in_catalog", "", "help")])
        self.assertEqual(view["rows"][-1]["detail"], "lib/main.dart:7")

    def test_unrecorded_lists_are_named_not_shown_as_none(self):
        # app_one has no old_findings, missing_texts or key scan; web_two has a key scan only.
        view = report.c5_views.other_problems(load("audit_populated.json"))
        self.assertEqual([(g["project"], g["list"]) for g in view["not_listed"]],
                         [("app_one", "more_warnings"), ("app_one", "missing_texts"), ("app_one", "unused_texts"),
                          ("app_one", "not_in_catalog"), ("web_two", "more_warnings"), ("web_two", "missing_texts")])
        self.assertEqual(view["counts"]["unused_texts"], 2)

    def test_markdown_lists_and_names(self):
        text = report.text_out.markdown(load("audit_check.json"))
        for needle in ("## Also on the [Problems screen](vscode://saropa.saropa-translate/openScreen/problems)", "garbage_scan", "short_labels", "| app_check | fr | "
                       "lib/l10n/app_fr.arb | close | Close |", "| app_check | lib/l10n/app_en.arb | legacy |",
                       "lib/main.dart:7"):
            self.assertIn(needle, text)
        self.assertNotIn("Not listed for", text)
        named = report.text_out.markdown(load("audit_populated.json"))
        self.assertIn("Not listed for app_one", named)

    def test_csv_rows_and_unrecorded_lists(self):
        rows = list(csv.DictReader(io.StringIO(report.text_out.other_csv(load("audit_check.json")))))
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(r["listed"] == "true" for r in rows))
        self.assertEqual(tuple(rows[0]), report.text_out.OTHER_CSV_COLUMNS)
        named = list(csv.DictReader(io.StringIO(report.text_out.other_csv(load("audit_populated.json")))))
        gaps = [(r["project"], r["list"]) for r in named if r["listed"] == "false"]
        self.assertIn(("app_one", "more_warnings"), gaps)
        self.assertEqual(sum(1 for r in named if r["listed"] == "true"), 3)

    def test_json_and_html_carry_the_view(self):
        doc = load("audit_check.json")
        data = report.bundle.build(doc)
        self.assertEqual(data["views"]["findings"]["other"], report.c5_views.other_problems(doc))
        page = report.html_out.page(data)
        self.assertIn("garbage_scan", page)

    def test_language_filter_narrows_the_lists(self):
        doc = report.c5_views.select(load("audit_check.json"), [], ["fr"])
        self.assertEqual(c5.check(doc), [])
        view = report.c5_views.other_problems(doc)
        self.assertEqual({r["locale"] for r in view["rows"] if r["list"] in ("more_warnings", "missing_texts")},
                         {"fr"})


class RenderFilesTests(unittest.TestCase):
    """``render`` writes the named files and refuses what it cannot represent."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ws08-render-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_each_format_writes_its_files(self):
        doc = load("audit_populated.json")
        for fmt in report.FORMATS:
            with self.subTest(fmt=fmt):
                paths = report.render(doc, fmt, self.tmp / fmt)
                self.assertEqual([p.name for p in paths], list(report.FILES[fmt]))
                self.assertTrue(all(p.is_file() for p in paths))

    def test_invalid_audit_is_refused(self):
        doc = load("audit_populated.json")
        doc["projects"][0]["locales"][0]["present"] = 1
        with self.assertRaises(c5.C5Error):
            report.render(doc, "md", self.tmp)

    def test_csv_of_error_state_is_refused(self):
        with self.assertRaises(report.RenderError):
            report.render(None, "csv", self.tmp, audit_error="broken")
        self.assertFalse(any(self.tmp.iterdir()))

    def test_select_narrows_and_stays_valid(self):
        doc = report.c5_views.select(load("audit_populated.json"), ["app_one"], ["fr"])
        self.assertEqual(c5.check(doc), [])
        self.assertEqual([p["name"] for p in doc["projects"]], ["app_one"])
        self.assertEqual([r["locale"] for r in doc["projects"][0]["locales"]], ["fr"])


if __name__ == "__main__":
    unittest.main()
