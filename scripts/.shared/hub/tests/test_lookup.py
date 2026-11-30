"""``lookup`` (hover in code): the reply lines, the problems, rereading and read-only use.

Every project is built in a temporary folder; no real project, registry or
network is touched.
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
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli, lookup  # noqa: E402
from hub.lookup import kinds  # noqa: E402
from hub.health import kinds as health_kinds  # noqa: E402
from hub.validate import CHECKS  # noqa: E402

ENGLISH = """{
  "@@locale": "en",
  "buttonSave": "Save",
  "appTitleCount": "{count} contacts",
  "brandLine": "Made by Saropa"
}
"""
FIXTURES = _hub_env.REPO / "extension" / "test" / "fixtures" / "screens"


class _Project(unittest.TestCase):
    """A small Flutter project and an empty hub folder, both temporary."""

    def setUp(self):
        """German is broken in one text, Spanish lacks one text, French has no file."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_lookup_test_")
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.root = base / "app"
        self.hub = base / "hub"
        self.hub.mkdir()
        self.write("lib/l10n/app_en.arb", ENGLISH)
        self.arb("de", {"buttonSave": "Speichern", "appTitleCount": "{anzahl} Kontakte"})
        self.arb("es", {"buttonSave": "Guardar"})
        self.config(locales=["de", "es", "fr"])
        self.warnings: list[str] = []

    def write(self, relative: str, text: str) -> Path:
        """Write one project file; the time moves forward so a rewrite is always noticed."""
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.stat().st_mtime_ns if path.exists() else None
        path.write_text(text, encoding="utf-8", newline="\n")
        # Two writes within one file system tick would otherwise share a time.
        if old is not None:
            os.utime(path, ns=(old + 10_000_000, old + 10_000_000))
        return path

    def arb(self, tag: str, values: dict) -> None:
        """One language file."""
        self.write(f"lib/l10n/app_{tag}.arb", json.dumps({"@@locale": tag, **values}, ensure_ascii=False))

    def config(self, **extra) -> None:
        """The project's own config file."""
        data = {"schema": "project-config.v1", "name": "app", "resources": [
            {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
             "pattern": "lib/l10n/app_{file_tag}.arb"}], **extra}
        self.write(".saropa-translate/config.json", json.dumps(data))

    def index(self, **kwargs) -> "lookup.ProjectIndex":
        """An index over the project that records warnings."""
        return lookup.ProjectIndex(self.root, self.hub, warn=self.warnings.append, **kwargs)

    def ask(self, index, key="buttonSave", ident=1) -> dict:
        """One request line and its reply."""
        return lookup.answer(index, json.dumps({"id": ident, "op": "key", "key": key}), self.warnings.append)

    def rows(self, reply: dict) -> dict:
        """Reply values by language tag."""
        return {row["locale"]: row for row in reply["values"]}


class AnswerTests(_Project):
    """The reply of one lookup."""

    def test_every_language_in_project_order_with_the_defining_line(self):
        """English, one row per language, and where the English entry is."""
        reply = self.ask(self.index())
        self.assertEqual((reply["id"], reply["ok"], reply["key"], reply["english"]), (1, True, "buttonSave", "Save"))
        self.assertEqual([r["locale"] for r in reply["values"]], ["de", "es", "fr"])
        self.assertEqual([r["name"] for r in reply["values"]], ["German", "Spanish", "French"])
        self.assertEqual(reply["defined_in"], {"file": "lib/l10n/app_en.arb", "line": 3})
        self.assertEqual(self.rows(reply)["de"], {"locale": "de", "name": "German", "value": "Speichern",
                                                  "problems": []})

    def test_a_missing_language_file_is_missing_text(self):
        """French has no file: null with the single missing problem."""
        row = self.rows(self.ask(self.index()))["fr"]
        self.assertIsNone(row["value"])
        self.assertEqual([p["kind"] for p in row["problems"]], ["missing"])
        self.assertEqual(row["problems"][0]["id"],
                         kinds.problem_id("lib/l10n/app_fr.arb", "buttonSave", "fr", "missing"))

    def test_a_changed_placeholder_is_a_broken_problem(self):
        """The German count placeholder was renamed."""
        rows = self.rows(self.ask(self.index(), "appTitleCount"))
        problem = rows["de"]["problems"][0]
        self.assertEqual((problem["kind"], problem["severity"]), ("placeholder_changed", "broken"))
        self.assertEqual(problem["id"],
                         kinds.problem_id("lib/l10n/app_de.arb", "appTitleCount", "de", "placeholder_changed"))
        self.assertEqual([p["kind"] for p in rows["es"]["problems"]], ["missing"])

    def test_unknown_key(self):
        """The contract's refusal, with the catalog line."""
        reply = self.ask(self.index(), "noSuchText", 3)
        expected = json.loads((FIXTURES / "lookup.unknown.json").read_text(encoding="utf-8"))
        self.assertEqual(reply, expected)

    def test_a_metadata_entry_is_not_a_text(self):
        """``@@locale`` is not a key a hover can find."""
        self.assertEqual(self.ask(self.index(), "@@locale")["error"]["reason_key"], "lookup.error.unknown_key")

    def test_an_unreadable_language_file_is_not_called_missing(self):
        """Half a file: no value, no problem, and a note."""
        self.write("lib/l10n/app_es.arb", '{"buttonSave": ')
        row = self.rows(self.ask(self.index()))["es"]
        self.assertEqual((row["value"], row["problems"], row["note"]), (None, [], "unreadable"))
        self.assertTrue(self.warnings)

    def test_text_that_stays_english_is_not_missing(self):
        """``english_only`` in the config."""
        self.config(locales=["de", "es", "fr"], english_only=[{"key": "brandLine"}])
        row = self.rows(self.ask(self.index(), "brandLine"))["de"]
        self.assertEqual((row["value"], row["problems"], row["note"]), (None, [], "english_only"))

    def test_the_first_resource_with_the_key_answers(self):
        """Two resources hold the key; config order decides."""
        self.write("other/en.json", '{"buttonSave": "Keep"}')
        self.write("other/de.json", '{"buttonSave": "Behalten"}')
        self.write(".saropa-translate/config.json", json.dumps({
            "schema": "project-config.v1", "name": "app", "locales": ["de"], "resources": [
                {"name": "web", "adapter": "web_json", "source": "other/en.json", "pattern": "other/{file_tag}.json"},
                {"name": "app", "adapter": "arb", "source": "lib/l10n/app_en.arb",
                 "pattern": "lib/l10n/app_{file_tag}.arb"}]}))
        reply = self.ask(self.index())
        self.assertEqual((reply["english"], reply["values"][0]["value"]), ("Keep", "Behalten"))
        self.assertEqual(reply["defined_in"], {"file": "other/en.json", "line": 1})

    def test_without_a_config_the_files_are_detected(self):
        """An unconfigured project answers, and nothing is saved into it or the hub."""
        (self.root / ".saropa-translate" / "config.json").unlink()
        (self.root / ".saropa-translate").rmdir()
        before = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*"))
        reply = self.ask(self.index())
        self.assertEqual([r["locale"] for r in reply["values"]], ["de", "es"])
        self.assertEqual(sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*")), before)
        self.assertEqual(list(self.hub.iterdir()), [])

    def test_no_translation_files(self):
        """An empty folder says no files, not unknown text."""
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        reply = self.ask(lookup.ProjectIndex(empty, self.hub, warn=self.warnings.append))
        self.assertEqual(reply["error"]["reason_key"], "lookup.error.no_files")

    def test_an_unreadable_english_file_is_no_files(self):
        """Nothing could be searched, so the key is not reported unknown."""
        self.write("lib/l10n/app_en.arb", "{")
        self.assertEqual(self.ask(self.index())["error"]["reason_key"], "lookup.error.no_files")


class RereadTests(_Project):
    """Files that changed on disk are reread."""

    def test_a_changed_value_and_a_new_file(self):
        """The second answer shows the edit and the new French file."""
        index = self.index()
        self.ask(index)
        self.arb("de", {"buttonSave": "Sichern"})
        self.arb("fr", {"buttonSave": "Enregistrer"})
        rows = self.rows(self.ask(index))
        self.assertEqual((rows["de"]["value"], rows["fr"]["value"]), ("Sichern", "Enregistrer"))

    def test_a_new_english_key_and_a_changed_config(self):
        """Both the English file and the config are watched."""
        index = self.index()
        self.assertFalse(self.ask(index, "later")["ok"])
        self.write("lib/l10n/app_en.arb", ENGLISH.replace('"buttonSave": "Save",', '"later": "Later",'))
        self.assertEqual(self.ask(index, "later")["english"], "Later")
        self.config(locales=["de"])
        self.assertEqual([r["locale"] for r in self.ask(index, "later")["values"]], ["de"])

    def test_unchanged_files_are_not_parsed_again(self):
        """A second hover uses the cache."""
        index = self.index()
        self.ask(index)
        with mock.patch("hub.adapters.arb.ADAPTER.load", side_effect=AssertionError("parsed again")):
            # The adapter module's read is bound to ADAPTER, so a reparse would reach load.
            self.assertTrue(self.ask(index, "appTitleCount")["ok"])

    def test_files_added_later_are_found_after_a_pause(self):
        """A project with no files is looked at again, but not on every request."""
        empty = Path(self._tmp.name) / "later"
        (empty / "lib").mkdir(parents=True)
        clock = [0.0]
        index = lookup.ProjectIndex(empty, self.hub, clock=lambda: clock[0], warn=self.warnings.append)
        self.assertFalse(self.ask(index, "a")["ok"])
        (empty / "lib" / "app_en.arb").write_text('{"a": "A"}', encoding="utf-8")
        (empty / "lib" / "app_de.arb").write_text('{"a": "B"}', encoding="utf-8")
        clock[0] = 60.0
        self.assertEqual(self.ask(index, "a")["english"], "A")


class ProtocolTests(_Project):
    """Request lines in, reply lines out."""

    def test_one_reply_per_line_in_order(self):
        """Bad lines are answered too, and the loop goes on."""
        requests = io.StringIO('not json\n{"id": 7, "op": "other", "key": "x"}\n'
                               '{"id": true, "op": "key", "key": "x"}\n{"id": "a", "op": "key", "key": "buttonSave"}\n')
        out = io.StringIO()
        lookup.serve(self.index(), requests, out, self.warnings.append)
        replies = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r["id"] for r in replies], [None, 7, None, "a"])
        self.assertEqual([r["ok"] for r in replies], [False, False, False, True])
        self.assertEqual(replies[0]["key"], "")
        self.assertTrue(all(r["error"]["reason_key"] == "lookup.error.bad_request" for r in replies[:3]))

    def test_reply_lines_are_ascii(self):
        """Non-ASCII text is escaped and decodes to the same value."""
        self.arb("de", {"buttonSave": "Später x"})
        out = io.StringIO()
        lookup.serve(self.index(), io.StringIO('{"id":1,"op":"key","key":"buttonSave"}\n'), out, self.warnings.append)
        self.assertTrue(out.getvalue().isascii())
        self.assertEqual(self.rows(json.loads(out.getvalue()))["de"]["value"], "Später x")

    def run_cli(self, folder: str, stdin: str = "") -> tuple[int, str]:
        """The command through the dispatcher."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(stdin)), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub),
                             "lookup", "--serve", "--project", folder])
        return code, out.getvalue()

    def test_command_exit_codes(self):
        """0 at end of input; 2 and nothing on stdout when the project is not a folder."""
        code, out = self.run_cli(str(self.root), '{"id":1,"op":"key","key":"buttonSave"}\n')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["english"], "Save")
        self.assertEqual(self.run_cli(str(self.root / "nope")), (2, ""))


class KindTests(unittest.TestCase):
    """The check-id table and the id recipe."""

    def test_every_check_has_a_kind(self):
        """No validator check falls outside the contract's table."""
        for check in CHECKS:
            with self.subTest(check=check):
                self.assertIn(kinds.kind_of(check, None), kinds.KINDS)
                if check != "parity.count":
                    # The owner module (hub/health/kinds) maps it on purpose, not by the fallback.
                    self.assertIn(check, health_kinds.mapped_checks())

    def test_parity_count_splits_by_span(self):
        """Placeholders, markup and project terms are different kinds."""
        self.assertEqual(kinds.kind_of("parity.count", "brace"), "placeholder_changed")
        self.assertEqual(kinds.kind_of("parity.count", "url"), "markup_broken")
        self.assertEqual(kinds.kind_of("parity.count", "dnt"), "brand_changed")

    def test_the_id_matches_the_contract_fixture(self):
        """The same recipe as the project check, so the link finds the row."""
        reply = json.loads((FIXTURES / "lookup.problems.json").read_text(encoding="utf-8"))
        problem = reply["values"][0]["problems"][0]
        ids = {kinds.problem_id(r, "appTitleCount", "de", problem["kind"])
               for r in ("lib/l10n/app_de.arb", "l10n/app_de.arb")}
        self.assertIn(problem["id"], ids)


if __name__ == "__main__":
    unittest.main()
