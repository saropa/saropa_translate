"""Bulk "keep as is" for a whole rule code (``findings accept --kind``): scope, Undo, changed text, short labels.

Why these tests: the Problems tab offers Keep All for english_left_untranslated, unreadable_text and
short_label_suspicious. They prove the action records the same "It's Fine" records as the per-row button, only for
the chosen kind and language, that Undo (``unaccept --check ID --select FILE``) brings every row back, that a changed
text warns again, and that the repair engine still offers no rewrite for a short label.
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
import types  # noqa: E402
import unittest  # noqa: E402

from hub import cli  # noqa: E402
from hub.repair import engine, fixes, kinds  # noqa: E402

ENGLISH = {"@@locale": "en", "ok": "OK", "go": "Go",
           "pick": "Please choose the folder before you continue now",
           "wait": "Please wait while the files are copied over"}
# Two languages, so a per-language scope can be told from "all languages".
GERMAN = {"@@locale": "de", "ok": "Gut.", "go": "Los!",
          "pick": "Bitte choose the folder before you continue now",
          "wait": "Bitte wait while the files are copied over"}
FRENCH = {"@@locale": "fr", "ok": "Bien.", "go": "Allez!",
          "pick": "Veuillez choose the folder before you continue now",
          "wait": "Veuillez wait while the files are copied over"}
DART = "String a(dynamic l10n) => l10n.ok + l10n.go + l10n.pick + l10n.wait;\n"


def write_json(path: Path, data: dict) -> None:
    """One catalog file, UTF-8."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class KeepAllKindTests(unittest.TestCase):
    """A throwaway Flutter project and a throwaway tool data folder (never the real cache or a real project)."""

    def setUp(self):
        """Write the project with a German and a French file."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_keepall_test_")
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.project = base / "my_app"
        self.project.mkdir(parents=True)
        (self.project / "pubspec.yaml").write_text("name: my_app\nflutter:\n  generate: true\n", encoding="utf-8")
        (self.project / "l10n.yaml").write_text("arb-dir: lib/l10n\ntemplate-arb-file: app_en.arb\n", encoding="utf-8")
        write_json(self.project / "lib/l10n/app_en.arb", ENGLISH)
        write_json(self.project / "lib/l10n/app_de.arb", GERMAN)
        write_json(self.project / "lib/l10n/app_fr.arb", FRENCH)
        (self.project / "lib/main.dart").write_text(DART, encoding="utf-8")
        self.arg = str(self.project)

    def approve(self) -> None:
        """Approve the project the check registered and name it from now on (hub.write.approval)."""
        from hub.settings import register  # noqa: PLC0415

        register.set_approval(self.hub, "my_app", True)
        self.arg = "my_app"

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def run_cli(self, *argv: str) -> dict:
        """Run one command in English and read its JSON document."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), *argv])
        self.assertEqual(code, 0, out.getvalue() + err.getvalue())
        return json.loads(out.getvalue())

    def rows(self, kind: str) -> list[tuple[str, str]]:
        """(locale, key) of the project check's rows of one kind."""
        doc = self.run_cli("health", str(self.project), "--json", "--incremental")
        return sorted((r["locale"], r["key"]) for r in doc["problems"] if r["kind"] == kind)

    def keep(self, action: str, kind: str, *extra: str) -> dict:
        """``findings accept|unaccept --kind KIND`` for the whole project, or narrowed by *extra*."""
        reason = ["--reason", "fine"] if action == "accept" else []
        return self.run_cli("findings", action, self.arg, "--all", "--kind", kind, *reason, *extra, "--format", "json")

    def test_english_left_scope_undo_and_changed_text(self):
        """Keep one language, then all; Undo by each item's check; a changed text warns again."""
        before = self.rows("english_left")
        # Setup guard: both languages carry the English words, so the scope below is meaningful.
        self.assertEqual({loc for loc, _ in before}, {"de", "fr"}, before)
        self.approve()
        one = self.keep("accept", "english_left", "--locale", "de")
        self.assertTrue(one["count"] > 0)
        self.assertEqual({i["locale"] for i in one["items"]}, {"de"})
        # Per-language: the French rows stay, the German rows are gone.
        self.assertEqual({loc for loc, _ in self.rows("english_left")}, {"fr"})
        # The protected records are the project's own file, the same one "It's Fine" writes.
        self.assertTrue((self.project / ".saropa/translate/protected.jsonl").is_file())
        # All languages: only what is still open is recorded again.
        rest = self.keep("accept", "english_left")
        self.assertEqual({i["locale"] for i in rest["items"]}, {"fr"})
        self.assertEqual(self.rows("english_left"), [])
        # Another kind is untouched by this one.
        self.assertTrue(self.rows("short_label"))
        # Undo exactly as the screen does it: one unaccept run per check id, over the items the accept returned.
        for check in sorted({i["check"] for i in rest["items"]}):
            select = Path(self._tmp.name) / "select.json"
            write_json(select, [{k: i[k] for k in ("resource", "key", "locale")} for i in rest["items"] if i["check"] == check])
            undone = self.run_cli("findings", "unaccept", self.arg, "--select", str(select), "--check", check,
                                  "--format", "json")
            self.assertTrue(undone["count"] > 0)
        self.assertEqual({loc for loc, _ in self.rows("english_left")}, {"fr"})
        # A changed translation is a different text: the keep does not follow it.
        self.keep("accept", "english_left")
        write_json(self.project / "lib/l10n/app_de.arb", dict(GERMAN, pick="Bitte choose the folder before you continue right now"))
        self.assertEqual([k for k in self.rows("english_left") if k[0] == "de"], [("de", "pick")])

    def test_keep_all_takes_a_file_backup_and_restore_undoes_it(self):
        """Keep All copies protected.jsonl first (the whole-file backup other reversible writes use); the run id the
        screen can hand to ``restore --run`` puts the file back, here removing it because it did not exist before."""
        self.assertTrue(self.rows("english_left"))
        self.approve()
        store = self.project / ".saropa/translate/protected.jsonl"
        self.assertFalse(store.exists())
        done = self.keep("accept", "english_left")
        self.assertTrue(done["count"] > 0)
        self.assertTrue(store.is_file())
        run_id = done["backup_run"]
        self.assertTrue(run_id and run_id.startswith("keep-all"), run_id)
        # The backup lives in the isolated data folder (never the real one); restore reads it by run id.
        undone = self.run_cli("restore", self.arg, "--run", run_id, "--apply", "--json")
        self.assertFalse(store.exists(), undone)
        self.assertEqual({loc for loc, _ in self.rows("english_left")}, {"de", "fr"})
        # A second Keep All after the Undo makes its own run and works again.
        again = self.keep("accept", "english_left")
        self.assertNotEqual(again["backup_run"], run_id)

    def test_keep_all_with_nothing_to_keep_takes_no_backup(self):
        """Nothing chosen means nothing written, so no backup run is made and the document says null."""
        self.rows("garbage")
        self.approve()
        done = self.keep("accept", "garbage")
        self.assertIsNone(done["backup_run"])

    def test_short_label_kind_equals_the_old_default(self):
        """``--kind short_label`` dismisses the same warnings the old ``--check label.suspicious`` did, with Undo."""
        self.assertTrue(self.rows("short_label"))
        self.approve()
        done = self.keep("accept", "short_label", "--locale", "de")
        self.assertEqual({i["locale"] for i in done["items"]}, {"de"})
        self.assertEqual({loc for loc, _ in self.rows("short_label")}, {"fr"})
        self.assertEqual(done["items"][0]["check"], "label.suspicious")
        back = self.keep("unaccept", "short_label")
        self.assertEqual(back["count"], len(done["items"]))
        self.assertEqual({loc for loc, _ in self.rows("short_label")}, {"de", "fr"})

    def test_garbage_kind_with_nothing_to_keep_records_nothing(self):
        """A kind with no row is a clean no-op: count 0, no record file written for it."""
        # The check registers the project, which approve() needs.
        self.rows("garbage")
        self.approve()
        done = self.keep("accept", "garbage")
        self.assertEqual((done["count"], done["items"]), (0, []))

    def test_short_label_has_no_rule_repair(self):
        """The repair engine never rewrites a short label: its candidate raises NoFix (bulk keep is the only action)."""
        entry = types.SimpleNamespace(english="OK", value="Gut.")
        row = types.SimpleNamespace(entry=entry, kind="short_label", checks=frozenset({"label.suspicious"}))
        with self.assertRaises(fixes.NoFix) as caught:
            engine.candidate(row)
        self.assertEqual(str(caught.exception.args[0]) if caught.exception.args else fixes.NO_SAFE_FIX, fixes.NO_SAFE_FIX)
        self.assertEqual(kinds.GARBAGE, "garbage")


if __name__ == "__main__":
    unittest.main()
