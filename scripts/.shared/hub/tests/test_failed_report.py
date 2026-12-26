"""``translate.py failed_report``: failed translations as a saved report for an AI or a person (``failed-translations.v1``).

Why these tests: the owner hands this report to an AI or a translator and imports
the answers back, so each item must carry the US English, the failed value, why it
failed, the placeholders and plural blocks to keep and the import's ``from_value``.
The report is made after every check, so it must write nothing into the project,
add no file when nothing changed, and keep the saved list short.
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
import importlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli  # noqa: E402
from hub import failed_report as fr  # noqa: E402
from hub.failed_report import store as frs  # noqa: E402
from hub.memory import removals  # noqa: E402
from hub.translate import holding_store  # noqa: E402

# The module, not the package's ``build`` function of the same name.
frb = importlib.import_module("hub.failed_report.build")

ENGLISH = {
    "@@locale": "en",
    "hello": "Hello {name}",
    "@hello": {"placeholders": {"name": {"type": "String"}}},
    "bye": "Goodbye",
    "items": "{count, plural, one{# item} other{# items}}",
    "@items": {"placeholders": {"count": {"type": "int"}}},
    "banner": "New banner",
}
# German: "hello" lost its placeholder (broken), "banner" is missing.
GERMAN = {"@@locale": "de", "hello": "Hallo", "bye": "Auf Wiedersehen",
          "items": "{count, plural, one{# Element} other{# Elemente}}"}
# French: the plural lost its "one" form (broken); "banner" is translated well.
FRENCH = {"@@locale": "fr", "hello": "Bonjour {name}", "bye": "Au revoir",
          "items": "{count, plural, other{# éléments}}", "banner": "Nouvelle bannière"}
DE_FILE = "lib/l10n/app_de.arb"


def write_json(path: Path, data: dict) -> None:
    """One catalog file, UTF-8."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def tree(folder: Path) -> dict[str, bytes]:
    """Every file under *folder* with its bytes (to prove nothing was written there)."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def held_row(key: str, locale: str, value: str, resource: str = DE_FILE) -> holding_store.Row:
    """One held answer as the holding store returns it."""
    return holding_store.Row(
        id=1, run_id="run-1", writer="run", owner_pid=1, owner_start=None, resource=resource, resource_name="app",
        key=key, locale=locale, english="New banner", english_hash="h", previous=None, value=value, commit_extra={},
        provenance={}, model="qwen", model_digest=None, prompt_version="1", attempts=2, state=holding_store.HELD,
        validator_version="1", hard=[{"check_id": "garble.loop", "detail": "the answer repeats itself"}], soft=[],
        reason="garble.loop", way_out=None, suggestion=None, created_at="2026-12-13T10:00:00Z",
        audited_at="2026-12-13T10:00:01Z", migrated_at=None)


def fake_store(rows: list[holding_store.Row]):
    """A holding store whose file exists and holds *rows* as held answers (no SQLite file in the test)."""
    store = mock.MagicMock()
    store.path.exists.return_value = True
    store.held.return_value = rows
    return mock.patch.object(holding_store.HoldingStore, "at", return_value=store)


class _Base(unittest.TestCase):
    """A temp tool data folder and a temp Flutter project with failures in German and French."""

    def setUp(self):
        """The project files; each test runs what it needs."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_failed_report_test_")
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.hub.mkdir()
        self.project = base / "my_app"
        (self.project / "lib").mkdir(parents=True)
        (self.project / "pubspec.yaml").write_text("name: my_app\n", encoding="utf-8")
        write_json(self.project / "lib" / "l10n" / "app_en.arb", ENGLISH)
        write_json(self.project / "lib" / "l10n" / "app_de.arb", GERMAN)
        write_json(self.project / "lib" / "l10n" / "app_fr.arb", FRENCH)

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """``(exit code, stdout, stderr)`` of one ``failed_report`` command line, in English."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "failed_report", *argv])
            except SystemExit as exc:  # argparse exits on usage errors
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def result(self, *flags: str) -> dict:
        """The ``--json`` result of one run (exit 0 expected)."""
        code, out, err = self.cli(str(self.project), "--json", *flags)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def doc(self) -> dict:
        """The report document, built without saving."""
        snap = fr.snapshot(self.hub, self.project)
        return fr.build(snap, generated_at="2026-12-13T18:00:00Z", hub=self.hub)


class ItemTests(_Base):
    """What one item holds."""

    def test_broken_texts_with_english_value_reason_and_placeholders(self):
        """Each broken text is one item with its English, failed value, why, placeholders and from_value."""
        doc = self.doc()
        self.assertEqual(doc["schema"], "failed-translations.v1")
        found = {(i["locale"], i["key"]): i for i in doc["items"]}
        # Only the two broken texts: a missing text that never failed is work for a run, not a failure.
        self.assertEqual(sorted(found), [("de", "hello"), ("fr", "items")])
        hello = found[("de", "hello")]
        self.assertEqual((hello["english"], hello["failed_value"], hello["current"]), ("Hello {name}", "Hallo", "Hallo"))
        self.assertEqual(hello["placeholders"], ["{name}"])
        self.assertEqual(hello["file"], DE_FILE)
        self.assertEqual([r["source"] for r in hello["reasons"]], ["check"])
        self.assertTrue(hello["reasons"][0]["why"].startswith("The translation in the file fails a check"))
        self.assertTrue(hello["checks"])
        items = found[("fr", "items")]
        self.assertEqual(items["plural_blocks"], [{"argument": "count", "type": "plural", "forms": ["one", "other"]}])
        self.assertEqual(doc["counts"]["items"], 2)
        self.assertEqual(doc["counts"]["languages"], 2)
        self.assertEqual(doc["overrides"], [])
        self.assertEqual(len(doc["instructions"]), len(frb.INSTRUCTION_KEYS))

    def test_held_answer_of_a_missing_text_is_an_item(self):
        """A run's held answer for a text the file still lacks is listed, with the answer as the failed value."""
        with fake_store([held_row("banner", "de", "Neu Neu Neu")]):
            snap = fr.snapshot(self.hub, self.project)
        doc = fr.build(snap, generated_at="2026-12-13T18:00:00Z", hub=self.hub)
        banner = next(i for i in doc["items"] if i["key"] == "banner")
        self.assertEqual((banner["locale"], banner["current"], banner["failed_value"]), ("de", None, "Neu Neu Neu"))
        self.assertEqual([r["source"] for r in banner["reasons"]], ["held"])
        self.assertIn("the answer repeats itself", banner["reasons"][0]["why"])
        self.assertEqual(doc["counts"]["held"], 1)

    def test_held_answer_of_a_good_text_is_left_out(self):
        """A held answer for a text translated well since then has nothing left to fix."""
        row = held_row("banner", "fr", "Bannière bannière", resource="lib/l10n/app_fr.arb")
        with fake_store([row]):
            snap = fr.snapshot(self.hub, self.project)
        doc = fr.build(snap, generated_at="2026-12-13T18:00:00Z", hub=self.hub)
        self.assertNotIn(("fr", "banner"), {(i["locale"], i["key"]) for i in doc["items"]})

    def test_removed_text_that_keeps_failing(self):
        """A text whose failed value was removed twice is listed as a repeat, with the removed value."""
        removal = removals.Removal(DE_FILE, "banner", "de", 2, 0, 0, "2026-12-13T09:00:00Z", ("garble.loop",), "Bannner")
        with mock.patch.object(removals, "of_project", return_value=[removal]):
            doc = self.doc()
        banner = next(i for i in doc["items"] if i["key"] == "banner")
        self.assertTrue(banner["repeat"])
        self.assertEqual(banner["failed_value"], "Bannner")
        self.assertIn("keeps failing", banner["reasons"][0]["why"])
        self.assertEqual(doc["counts"]["repeats"], 1)

    def test_unreadable_ledger_is_said(self):
        """A damaged removal record is named in the report, never read as "nothing removed"."""
        with mock.patch.object(removals, "of_project", side_effect=OSError("locked")):
            doc = self.doc()
        self.assertEqual(doc["unread"], ["removed"])
        self.assertIn("could not be read", fr.render(doc))


class PlaceholderTests(unittest.TestCase):
    """The placeholder list itself."""

    def test_layout_left_out_and_repeats_once(self):
        """Edge spaces and line breaks are not listed; a placeholder used twice is listed once."""
        kept = fr.placeholders(" {a} and {a}\n<b>x</b> ", "generic")
        self.assertEqual(kept["placeholders"], ["{a}", "<b>", "</b>"])

    def test_broken_icu_gives_nothing(self):
        """English that does not parse lists nothing rather than a guess."""
        self.assertEqual(fr.placeholders("{count, plural, one{", "arb")["placeholders"], [])


class SaveTests(_Base):
    """Saving: the data folder only, once per change, a short list."""

    def test_saved_in_the_data_folder_and_project_untouched(self):
        """The command saves JSON, Markdown and an index under the hub folder; the project is byte for byte the same."""
        before = tree(self.project)
        res = self.result()
        self.assertEqual(tree(self.project), before)
        self.assertEqual(res["schema"], "failed-report-result.v1")
        self.assertTrue(res["saved"])
        self.assertEqual(res["counts"]["items"], 2)
        report = res["reports"][0]
        self.assertTrue(report["json"].startswith(str(self.hub)))
        page = Path(report["md"]).read_text(encoding="utf-8")
        self.assertIn("Failed translations: my_app", page)
        self.assertIn("`Hello {name}`", page)
        self.assertIn('"from_value": "Hallo"', page)
        # The report file holds no absolute path of the project.
        self.assertNotIn(str(self.project), Path(report["json"]).read_text(encoding="utf-8"))
        self.assertEqual(len(res["preview"]), 2)

    def test_same_failures_add_no_file(self):
        """A second run that finds the same failures saves nothing; a change saves a new report first."""
        first = self.result()
        again = self.result()
        self.assertFalse(again["saved"])
        self.assertEqual(len(again["reports"]), 1)
        write_json(self.project / "lib" / "l10n" / "app_fr.arb", {**FRENCH, "bye": "Au {revoir}"})
        changed = self.result()
        self.assertTrue(changed["saved"])
        self.assertEqual(len(changed["reports"]), 2)
        self.assertEqual(changed["reports"][1]["json"], first["reports"][0]["json"])

    def test_nothing_failed_saves_nothing(self):
        """A project with no failure saves no empty report."""
        write_json(self.project / "lib" / "l10n" / "app_de.arb", {**GERMAN, "hello": "Hallo {name}"})
        write_json(self.project / "lib" / "l10n" / "app_fr.arb", {**FRENCH, "items": "{count, plural, one{# élément} other{# éléments}}"})
        res = self.result()
        self.assertEqual((res["counts"]["items"], res["saved"], res["reports"]), (0, False, []))

    def test_no_save_writes_nothing(self):
        """``--no-save`` prints the result and writes no file anywhere."""
        res = self.result("--no-save")
        self.assertFalse(res["saved"])
        self.assertFalse((self.hub / frs.FOLDER).exists())

    def test_keeps_the_newest_reports_only(self):
        """Past the limit, the oldest report and its page are removed."""
        doc = self.doc()
        with mock.patch.object(frs, "KEEP", 2):
            paths = []
            for n in range(3):
                doc = {**doc, "generated_at": f"2026-12-13T18:00:0{n}Z", "fingerprint": f"sha256:{n}"}
                new, rows = fr.save(self.hub, "my_app", doc)
                paths.append(new)
        self.assertEqual([r.stamp for r in rows], [paths[2].stamp, paths[1].stamp])
        self.assertFalse(Path(paths[0].json).exists())
        self.assertFalse(Path(paths[0].md).exists())

    def test_unknown_project_is_usage(self):
        """A name that is neither registered nor a folder exits 2."""
        code, _out, _err = self.cli("no_such_project_here")
        self.assertEqual(code, 2)


class LeftTests(_Base):
    """``--left``: the two pages Finish hands over."""

    def test_left_lists_missing_texts_and_writes_both_pages_outside_the_project(self):
        """Every text left is listed, the plain missing one too; the pages are saved under the hub folder."""
        before = tree(self.project)
        res = self.result("--left")
        self.assertEqual(tree(self.project), before)
        self.assertEqual((res["schema"], res["items"], res["languages"]), ("finish-left.v1", 3, 2))
        self.assertTrue(res["ai"].startswith(str(self.hub)))
        person = Path(res["report"]).read_text(encoding="utf-8")
        self.assertIn("(de): 2", person)
        self.assertIn("Not translated yet.", person)
        self.assertIn('"key": "banner"', Path(res["ai"]).read_text(encoding="utf-8"))

    def test_left_for_one_language_lists_that_language_only(self):
        """Finish for one language: its two pages hand over that language's texts and no other."""
        res = self.result("--left", "--locale", "de")
        self.assertEqual((res["items"], res["languages"]), (2, 1))
        self.assertNotIn("(fr)", Path(res["report"]).read_text(encoding="utf-8"))

    def test_nothing_left_removes_the_old_pages(self):
        """Once nothing is left, an earlier page no longer hands over done texts."""
        first = self.result("--left")
        write_json(self.project / "lib" / "l10n" / "app_de.arb", {**GERMAN, "hello": "Hallo {name}", "banner": "Neues Banner"})
        write_json(self.project / "lib" / "l10n" / "app_fr.arb", {**FRENCH, "items": "{count, plural, one{# élément} other{# éléments}}"})
        res = self.result("--left")
        self.assertEqual((res["items"], res["ai"], res["report"]), (0, None, None))
        self.assertFalse(Path(first["ai"]).exists())


if __name__ == "__main__":
    unittest.main()
