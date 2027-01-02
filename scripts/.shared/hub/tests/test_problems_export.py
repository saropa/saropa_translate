"""``translate.py problems_export``: the Problems list as one file for an AI (``problems-export.v1``).

Why these tests: the owner hands this file to an AI and imports the answers
back, so it must hold every problem (no 500-row cut), agree with the
Problems chips, give each broken text a fix or a reason, carry the
instructions, glossary and register, hold no absolute path, and give the
same list for the same filters. It must also stay read only: no check is
saved, nothing is registered and no translation file changes.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli  # noqa: E402
from hub import problems_export as pe  # noqa: E402
from hub.cli import _common  # noqa: E402
from hub.audit import c5  # noqa: E402
from hub.health import catalogs, document, kinds, project  # noqa: E402

ENGLISH = {
    "@@locale": "en",
    "hello": "Hello {name}",
    "@hello": {"placeholders": {"name": {"type": "String"}}},
    "bye": "Goodbye",
    "items": "{count, plural, one{# item} other{# items}}",
    "@items": {"placeholders": {"count": {"type": "int"}}},
    "oldBanner": "Old banner",
}
# German: "hello" lost its placeholder (broken), "oldBanner" is missing.
GERMAN = {"@@locale": "de", "hello": "Hallo", "bye": "Auf Wiedersehen",
          "items": "{count, plural, one{# Element} other{# Elemente}}"}
# French: the plural lost its "one" form (broken), and the text has accents (UTF-8 check).
FRENCH = {"@@locale": "fr", "hello": "Bonjour {name}", "bye": "Au revoir",
          "items": "{count, plural, other{# éléments}}", "oldBanner": "Ancienne bannière"}
# Code reads three of the four texts; oldBanner is unused.
DART = """import 'package:flutter/widgets.dart';

String a(BuildContext context) => AppLocalizations.of(context)!.hello('x');
String b(BuildContext context) => AppLocalizations.of(context)!.bye;
String c(dynamic l10n) => l10n.items(2);
"""


def write_json(path: Path, data: dict) -> None:
    """One catalog file, UTF-8."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def tree(folder: Path) -> dict[str, bytes]:
    """Every file under *folder* with its bytes (to prove nothing else was written)."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class _Base(unittest.TestCase):
    """A temp tool data folder and a temp Flutter project with problems in German and French."""

    def setUp(self):
        """The project files; each test runs the command it needs."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_problems_export_test_")
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.hub.mkdir()
        self.project = base / "my_app"
        (self.project / "lib").mkdir(parents=True)
        (self.project / "pubspec.yaml").write_text("name: my_app\n", encoding="utf-8")
        write_json(self.project / "lib" / "l10n" / "app_en.arb", ENGLISH)
        write_json(self.project / "lib" / "l10n" / "app_de.arb", GERMAN)
        write_json(self.project / "lib" / "l10n" / "app_fr.arb", FRENCH)
        (self.project / "lib" / "main.dart").write_text(DART, encoding="utf-8")
        self.out = base / "out" / "export.json"

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def cli(self, command: str, *argv: str) -> tuple[int, str, str]:
        """``(exit code, stdout, stderr)`` of one command line, in English."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), command, *argv])
            except SystemExit as exc:  # argparse exits on usage errors
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def export(self, *flags: str, out: Path | None = None) -> dict:
        """The written file of one export (exit 0 expected)."""
        target = out or self.out
        code, _out, err = self.cli("problems_export", str(self.project), "--out", str(target), *flags)
        self.assertEqual(code, 0, err)
        return json.loads(target.read_bytes().decode("utf-8"))


class FileTests(_Base):
    """What the file holds."""

    def test_fields_instructions_and_no_absolute_path(self):
        """Every field of the contract, the instructions, and no path outside the project."""
        doc = self.export()
        for name in ("schema", "generated_at", "tool_version", "validator_version", "project", "scope", "filters",
                     "counts", "instructions", "glossary", "register", "problems", "unused", "overrides"):
            self.assertIn(name, doc)
        self.assertEqual((doc["schema"], doc["scope"], doc["overrides"]), ("problems-export.v1", "all", []))
        self.assertTrue(any("=1 together with one" in line for line in doc["instructions"]))
        fields = ["id", "language", "locale", "key", "file", "line", "kind", "severity", "checks", "detail",
                  "english", "current", "suggested", "needs_review", "skip_reason", "known", "next"]
        for row in doc["problems"]:
            self.assertEqual(list(row), fields)
        raw = self.out.read_bytes().decode("utf-8")
        # No absolute path: neither the project folder nor the tool's data folder is named.
        self.assertNotIn(str(self.project), raw)
        self.assertNotIn(str(self.project).replace("\\", "\\\\"), raw)
        self.assertNotIn(self._tmp.name.replace("\\", "\\\\"), raw)
        # UTF-8 with the accents as they are, not escaped.
        self.assertIn("éléments", raw)

    def test_every_broken_row_has_a_fix_or_a_reason(self):
        """A broken row gets a suggestion or a plain reason, never both and never neither."""
        doc = self.export()
        broken = [r for r in doc["problems"] if r["severity"] == "broken"]
        self.assertTrue(broken)
        for row in broken:
            self.assertNotEqual(row["suggested"] is None, row["skip_reason"] is None, row)
        # Rows that are not broken are never repaired and need no reason.
        for row in doc["problems"]:
            if row["severity"] != "broken":
                self.assertEqual((row["suggested"], row["skip_reason"]), (None, None))
        missing = [r for r in doc["problems"] if r["severity"] == "missing"]
        self.assertEqual([(r["key"], r["current"]) for r in missing], [("oldBanner", None)])

    def test_counts_equal_the_check(self):
        """With no filter the text counts are the check's totals (the Problems chips)."""
        doc = self.export()
        code, out, err = self.cli("health", str(self.project), "--json")
        self.assertEqual(code, 0, err)
        totals = json.loads(out)["totals"]
        counts = doc["counts"]
        self.assertEqual((counts["broken"]["texts"], counts["warning"]["texts"], counts["missing"]["texts"],
                          counts["unused"]["texts"]),
                         (totals["broken"], totals["warnings"], totals["missing"], totals["unused"]))
        self.assertEqual([u["key"] for u in doc["unused"]], ["oldBanner"])
        self.assertEqual(counts["broken"]["rows"], sum(1 for r in doc["problems"] if r["severity"] == "broken"))

    def test_no_row_limit(self):
        """More rows than the screen's limit are all written."""
        whole = self.export()
        with mock.patch.object(document, "ROW_LIMIT", 1):
            cut = self.export(out=self.out.with_name("cut.json"))
        self.assertGreater(len(whole["problems"]), 1)
        self.assertEqual(len(cut["problems"]), len(whole["problems"]))


class FilterTests(_Base):
    """Filters, selection and the same list for the same filters."""

    def test_locale_and_severity(self):
        """Only the asked language and severity; the scope says the list is a part."""
        doc = self.export("--locale", "fr", "--severity", "broken")
        self.assertEqual(doc["scope"], "shown")
        self.assertTrue(doc["problems"])
        self.assertEqual({(r["locale"], r["severity"]) for r in doc["problems"]}, {("fr", "broken")})
        # Unused texts are English, so a French-only export leaves them out.
        self.assertEqual((doc["unused"], doc["counts"]["unused"]["texts"]), ([], 0))
        self.assertEqual(doc["counts"]["broken"]["texts"], 1)

    def test_search(self):
        """Search matches the ID, English, translation or detail, case ignored."""
        doc = self.export("--search", "HELLO")
        self.assertTrue(doc["problems"])
        self.assertEqual({r["key"] for r in doc["problems"]}, {"hello"})

    def test_select_overrides_filters(self):
        """A selection writes exactly those rows, whatever else is asked."""
        whole = self.export()
        wanted = whole["problems"][0]["id"]
        select = self.out.with_name("select.json")
        select.write_text(json.dumps([wanted]), encoding="utf-8")
        doc = self.export("--select", str(select), "--locale", "xx", out=self.out.with_name("sel.json"))
        self.assertEqual(([r["id"] for r in doc["problems"]], doc["scope"]), ([wanted], "selected"))

    def test_same_filters_same_bytes(self):
        """Two exports with the same filters differ only in generated_at."""
        one = self.export("--locale", "de")
        two = self.export("--locale", "de", out=self.out.with_name("two.json"))
        one.pop("generated_at")
        two.pop("generated_at")
        self.assertEqual(json.dumps(one, sort_keys=False), json.dumps(two, sort_keys=False))

    def test_known_rows_left_out_by_default(self):
        """A row on the known-problems list is left out unless asked for, as on the screen."""
        snap = pe.Snapshot(found=project.Found(self.project, "x"), judged=None,
                           rows=[_row("p-1", known=True), _row("p-2", known=False)], unused=[], names={})
        plain = pe.build(snap, pe.Filters(), generated_at="t", hub=self.hub)
        known = pe.build(snap, pe.Filters(include_known=True), generated_at="t", hub=self.hub)
        self.assertEqual([r["id"] for r in plain["problems"]], ["p-2"])
        self.assertEqual([r["id"] for r in known["problems"]], ["p-1", "p-2"])


def _row(row_id: str, *, known: bool) -> dict:
    """A warning row as ``document.all_rows`` makes it."""
    return {"id": row_id, "kind": "garbage", "severity": "warning", "checks": [], "resource": "a.arb", "key": row_id,
            "locale": "de", "english": "E", "value": "V", "detail": "", "known": known, "found_by": [], "where": [],
            "file": "a.arb", "line": 1}


class ReadOnlyTests(_Base):
    """Nothing but the export file is written."""

    def test_writes_only_the_export(self):
        """The project and the tool's data folder are unchanged; no check is saved, nothing registered."""
        before_project, before_hub = tree(self.project), tree(self.hub)
        self.export()
        self.assertEqual(tree(self.project), before_project)
        self.assertEqual(tree(self.hub), before_hub)

    def test_default_file_goes_to_the_reports_folder(self):
        """Without --out the file is a new stamped file in the project's reports folder."""
        code, out, err = self.cli("problems_export", str(self.project), "--json")
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        target = Path(result["file"])
        self.assertEqual(target.parent, (self.project / "reports").resolve())
        self.assertTrue(target.name.startswith("problems-for-ai-"))
        self.assertEqual(result["problems"], len(json.loads(target.read_text(encoding="utf-8"))["problems"]))

    def test_two_exports_in_one_second_keep_both_files(self):
        """Fix: a second export in the same second overwrote the first default file."""
        from hub.cli import problems_export as cli_pe  # noqa: PLC0415

        stamp = "2026-12-04T10:00:00Z"
        first = cli_pe._target(None, self.project, stamp)
        first.parent.mkdir(parents=True, exist_ok=True)
        first.write_text("{}", encoding="utf-8")
        second = cli_pe._target(None, self.project, stamp)
        self.assertNotEqual(first, second)
        self.assertEqual(second.name, first.stem + "-2.json")

    def test_unknown_project_is_a_usage_error(self):
        """Neither a registered name nor a folder: exit 2 and no file."""
        code, out, err = self.cli("problems_export", "no_such_project", "--out", str(self.out))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("Cannot find this project", err)
        self.assertFalse(self.out.exists())


class ReportMatchesScreenTests(unittest.TestCase):
    """Work item 27 (R-P12): the audit block carries what the Problems chips count, and names what a report leaves out."""

    def judged(self) -> catalogs.Catalogs:
        """One German file: a validator warning, an old-check-only warning, an old warning on the same text and kind, a missing text."""
        result = {"texts": 5, "missing": [["gone", "Gone"]], "english_only": 0, "fallback": [], "identical": 0,
                  "file_missing": False, "extra": [], "base_covered": 0,
                  "findings": [{"key": "a", "check_id": "english.leftover", "severity": "soft", "english": "Save",
                                "value": "Save it", "detail": "d", "span_kind": None, "profile": "arb"}],
                  "old_findings": [
                      {"key": "b", "kind": "garbage", "found_by": "garbage_scan", "english": "Open", "value": "??",
                       "detail": "d"},
                      # Same text and kind as the validator row of "a": part of that row, not a warning of its own.
                      {"key": "a", "kind": "english_left", "found_by": "verify_locales", "english": "Save",
                       "value": "Save it", "detail": "d"}]}
        return catalogs.Catalogs(sources=[{"resource": "app_en.arb", "texts": 5}],
                                 pairs=[catalogs.PairResult("app", "app_de.arb", "de", result)])

    def test_block_carries_old_warnings_and_missing_ids(self):
        """old_findings lists only the screen's own old-check rows; missing_texts names each missing text."""
        block = document.c5_block("my_app", self.judged(), ["de"])
        self.assertEqual([(f["key"], f["kind"]) for f in block["old_findings"]], [("b", "garbage")])
        self.assertEqual(block["missing_texts"],
                         [{"resource": "app_de.arb", "key": "gone", "locale": "de", "english": "Gone"}])
        doc = {"schema": "audit.v1", "generated_at": "2026-12-04T10:00:00Z", "hub_version": "x",
               "validator_version": "1", "projects": [block]}
        self.assertEqual(c5.check(doc), [])

    def test_every_report_format_carries_what_the_chips_count(self):
        """Work item 27 finished: the report files list the old-check-only warning and the missing text,
        so the check names nothing as left out (the screen counts 2 warning texts: "a" and "b")."""
        self.assertEqual(document.text_counts(self.judged())[kinds.WARNING], 2)
        self.assertEqual(document.report_left_out(), [])
        doc = {"schema": "audit.v1", "generated_at": "2026-12-04T10:00:00Z", "hub_version": "x",
               "validator_version": "1", "projects": [document.c5_block("my_app", self.judged(), ["de"])]}
        # Imported here: only this test renders reports.
        from hub import l10n, report
        l10n.configure(locale="en")
        markdown = report.text_out.markdown(doc)
        other = report.text_out.other_csv(doc)
        bundle = report.bundle.build(doc)["views"]["findings"]["other"]
        # "a" is a validator finding (in the findings list); "b" only the old checks found; "gone" is missing.
        for text in (markdown, other):
            self.assertIn("garbage_scan", text)
            self.assertIn("gone", text)
        self.assertEqual(bundle["counts"]["more_warnings"], 1)
        self.assertEqual(bundle["counts"]["missing_texts"], 1)
        # No key scan in this block: the unused lists are named as not recorded, never shown as none.
        self.assertEqual([g["list"] for g in bundle["not_listed"]], ["unused_texts", "not_in_catalog"])

    def test_check_document_has_the_field(self):
        """Every check document carries report_left_out, empty when nothing is left out."""
        doc = document.base_document(generated_at="t", project={}, state=document.NO_FILES)
        self.assertEqual(doc["report_left_out"], [])


class PrintJsonTests(unittest.TestCase):
    """``print_json`` switches stdout to UTF-8 for every JSON command."""

    def test_reconfigures_stdout(self):
        """A console stdout is switched to UTF-8 before the JSON is written."""
        fake = mock.Mock()
        with mock.patch.object(sys, "stdout", fake):
            _common.print_json({"text": "é"})
        fake.reconfigure.assert_called_once_with(encoding="utf-8")
        fake.write.assert_called_once()


if __name__ == "__main__":
    unittest.main()
