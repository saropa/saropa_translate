"""``translate.py health``: the unified project check (contract ``project-check.v1``).

Why these tests: every screen of the Audit section reads this one document,
so its counting rules must hold on real files, not only in the fixtures.
They prove that: the five parts of a language add up to its total; problem
ids follow the recipe; unused texts name their English file and texts built
from an ID are never counted; the change note compares with the last check;
``--incremental`` rereads only changed files; an unchanged result writes no
repeat audit file; progress lines arrive in the documented step order while
stdout stays one JSON document; and, above all, nothing is ever written into
the project.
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
import hashlib  # noqa: E402
import io  # noqa: E402
import itertools  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub import cli  # noqa: E402
from hub.health import document, kinds, store  # noqa: E402
from hub.keyscan import KeyScanError  # noqa: E402
from hub.progress import history  # noqa: E402
from hub.validate import CHECKS, VALIDATOR_VERSION  # noqa: E402

PREFIX = "saropa-progress: "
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
FRENCH = {"@@locale": "fr", "hello": "Bonjour {name}", "bye": "Au revoir",
          "items": "{count, plural, one{# élément} other{# éléments}}", "oldBanner": "Ancienne bannière"}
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
    """Every file under *folder* with its bytes (to prove nothing was written)."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class _Base(unittest.TestCase):
    """A temp tool data folder and a temp project folder."""

    def setUp(self):
        """Empty folders; each test writes the project it needs."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_health_test_")
        base = Path(self._tmp.name)
        self.hub = base / "hub"
        self.hub.mkdir()
        self.project = base / "my_app"
        self.project.mkdir()

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def flutter(self, german: dict | None = None) -> None:
        """A Flutter project with English, German and French and a Dart file using three texts."""
        (self.project / "pubspec.yaml").write_text("name: my_app\n", encoding="utf-8")
        write_json(self.project / "lib" / "l10n" / "app_en.arb", ENGLISH)
        write_json(self.project / "lib" / "l10n" / "app_de.arb", german or GERMAN)
        write_json(self.project / "lib" / "l10n" / "app_fr.arb", FRENCH)
        (self.project / "lib" / "main.dart").write_text(DART, encoding="utf-8")

    def cli(self, *argv: str, env: dict | None = None) -> tuple[int, str, str]:
        """``(exit code, stdout, stderr)`` of one health command line, in English."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "health", *argv])
            except SystemExit as exc:  # argparse exits on usage errors
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def check(self, *flags: str) -> dict:
        """The JSON document of one check (exit 0 expected)."""
        code, out, err = self.cli(str(self.project), "--json", *flags)
        self.assertEqual(code, 0, err)
        return json.loads(out)


class StateTests(_Base):
    """The four states and the usage error."""

    def test_not_a_folder(self):
        """Exit 2 and nothing on stdout, so no caller reads a result."""
        code, out, err = self.cli(str(self.project / "nope"), "--json")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("This is not a folder.", err)

    def test_no_files(self):
        """An empty folder: no_files, exit 0, every list empty, nothing registered."""
        doc = self.check()
        self.assertEqual(doc["state"], "no_files")
        self.assertFalse(doc["project"]["registered"])
        self.assertEqual((doc["languages"], doc["problems"], doc["release"]["ready"]), ([], [], False))
        self.assertFalse((self.hub / "registry.yaml").exists())

    def test_only_english(self):
        """English file only: the source is filled, no languages."""
        write_json(self.project / "lib" / "l10n" / "app_en.arb", ENGLISH)
        doc = self.check()
        self.assertEqual(doc["state"], "only_english")
        self.assertEqual(doc["source"]["files"], [{"resource": "lib/l10n/app_en.arb", "texts": 4}])
        self.assertEqual((doc["totals"]["texts"], doc["languages"]), (4, []))

    def test_unreadable_settings_fail_with_the_document(self):
        """Broken settings: state failed, exit 1, the document still printed with its reason."""
        self.flutter()
        (self.project / ".saropa/translate").mkdir(parents=True)
        (self.project / ".saropa/translate" / "config.json").write_text("{not json", encoding="utf-8")
        code, out, err = self.cli(str(self.project), "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["state"]), (1, "failed"))
        self.assertEqual(doc["error"], {"reason_key": "health.error.config",
                                        "line": "The translation settings of the project cannot be read."})
        self.assertEqual((doc["languages"], doc["totals"]["broken"], doc["audit_file"]), ([], 0, None))
        self.assertIn("cannot be read", err)

    def test_unreadable_file_fails(self):
        """A language file that is not JSON is listed in ``broken_files``, never read as clean or missing; the check goes on."""
        self.flutter()
        (self.project / "lib" / "l10n" / "app_de.arb").write_text("{broken", encoding="utf-8")
        code, out, _err = self.cli(str(self.project), "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["state"], doc["error"]), (0, "ok", None))
        self.assertEqual([(b["path"], b["kind"]) for b in doc["broken_files"]], [("lib/l10n/app_de.arb", "invalid_json")])
        self.assertNotIn("de", [lang["locale"] for lang in doc["languages"]])
        self.assertFalse(doc["release"]["ready"])


class OkTests(_Base):
    """A project with problems in German."""

    def setUp(self):
        """The Flutter project and one check of it."""
        super().setUp()
        self.flutter()
        self.before = tree(self.project)
        self.doc = self.check()

    def test_nothing_written_into_the_project(self):
        """Registration, cache, audit file and history all live in the tool's data folder."""
        self.assertEqual(tree(self.project), self.before)

    def test_project_registered_silently(self):
        """Registered under the folder name, with the detected settings kept in the data folder."""
        self.assertEqual(self.doc["project"], {"name": "my_app", "folder": str(self.project.resolve()),
                                               "kind": "flutter", "registered": True})
        registry = json.loads((self.hub / "registry.yaml").read_text(encoding="utf-8"))
        self.assertIn("my_app", registry["projects"])
        self.assertTrue((self.hub / "project_configs" / "my_app.json").is_file())

    def test_languages_add_up(self):
        """German: 1 broken, 1 missing, 2 clean; French all clean; parts sum to total."""
        langs = {row["locale"]: row for row in self.doc["languages"]}
        self.assertEqual(list(langs), ["de", "fr"])
        de = langs["de"]
        self.assertEqual((de["name"], de["total"], de["clean"], de["broken"], de["missing"], de["clean_pct"]),
                         ("German", 4, 2, 1, 1, "50.0"))
        for row in langs.values():
            parts = row["clean"] + row["warnings"] + row["broken"] + row["missing"] + row["english_fallback"]
            self.assertEqual(parts, row["total"])
        self.assertEqual((self.doc["totals"]["broken"], self.doc["totals"]["missing"]), (1, 1))
        self.assertEqual(self.doc["source"]["files"], [{"resource": "lib/l10n/app_en.arb", "texts": 4}])

    def test_languages_say_why(self):
        """Each language names its reasons; missing texts are not a reason of their own."""
        langs = {row["locale"]: row for row in self.doc["languages"]}
        self.assertEqual(langs["de"]["reasons"], [{"kind": "placeholder_changed", "severity": "broken", "count": 1}])
        self.assertEqual(langs["fr"]["reasons"], [])

    def test_rows_of_one_language(self):
        """--rows-locale lists only that language; the counts of every language stay."""
        doc = self.check("--rows-locale", "fr")
        self.assertEqual((doc["problems"], doc["problems_truncated"]), ([], False))
        self.assertEqual(doc["totals"]["broken"], 1)
        german = self.check("--rows-locale", "de")["problems"]
        self.assertEqual({r["locale"] for r in german}, {"de"})

    def test_one_language_is_cut_per_reason(self):
        """A large reason never pushes another one out of a language's own list."""
        rows = [{"severity": "broken", "kind": kind, "locale": "de", "resource": "r", "key": f"{kind}{i}"}
                for kind in ("placeholder_changed", "markup_broken") for i in range(document.ROW_LIMIT + 1)]
        kept, truncated = document._sort_and_cut(rows, "de")
        self.assertTrue(truncated)
        self.assertEqual(len(kept), 2 * document.ROW_LIMIT)

    def test_problem_rows(self):
        """The placeholder row and the missing row, with recipe ids and where code uses the text."""
        rows = {(r["kind"], r["key"]): r for r in self.doc["problems"]}
        broken = rows[("placeholder_changed", "hello")]
        self.assertEqual((broken["severity"], broken["checks"], broken["resource"], broken["value"]),
                         ("broken", ["parity.count"], "lib/l10n/app_de.arb", "Hallo"))
        self.assertEqual(broken["where"], [{"file": "lib/main.dart", "line": 3}])
        recipe = "\x1f".join(("lib/l10n/app_de.arb", "hello", "de", "placeholder_changed"))
        self.assertEqual(broken["id"], "p-" + hashlib.sha256(recipe.encode("utf-8")).hexdigest()[:16])
        # The key's line in the German file, from the adapter that read it.
        self.assertEqual((broken["file"], broken["line"]), ("lib/l10n/app_de.arb", 3))
        missing = rows[("missing", "oldBanner")]
        self.assertEqual((missing["severity"], missing["value"], missing["checks"], missing["where"]),
                         ("missing", None, [], []))
        # Absent from the file: no line, never a guess.
        self.assertEqual((missing["file"], missing["line"]), ("lib/l10n/app_de.arb", None))
        # Order: broken rows before missing rows.
        self.assertEqual([r["severity"] for r in self.doc["problems"]], ["broken", "missing"])

    def test_unused_and_release(self):
        """oldBanner is unused and names the English file; release is blocked by kind."""
        self.assertEqual(self.doc["unused"], [{"key": "oldBanner", "resource": "lib/l10n/app_en.arb",
                                               "dynamic": False, "reason": "", "where": [],
                                               "file": "lib/l10n/app_en.arb", "line": 20}])
        self.assertEqual(self.doc["totals"]["unused"], 1)
        self.assertEqual(self.doc["release"], {"ready": False, "blockers": [
            {"kind": "placeholder_changed", "count": 1}, {"kind": "missing", "count": 1},
            {"kind": "unused", "count": 1}]})
        self.assertEqual([(g["kind"], g["severity"], g["count"]) for g in self.doc["groups"]],
                         [("placeholder_changed", "broken", 1), ("missing", "missing", 1), ("unused", "unused", 1)])

    def test_audit_file_and_history_point(self):
        """A valid audit file in the data folder and one history point under the settings' name."""
        audit = Path(self.doc["audit_file"])
        self.assertEqual(audit.parent, self.hub / "audits")
        data = json.loads(audit.read_text(encoding="utf-8"))
        self.assertEqual(data["projects"][0]["locales"][0]["findings_by_check"], {"parity.count": 1})
        self.assertIn("key_scan", data["projects"][0])
        points = history.read_history(self.hub, "my_app")
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0]["locales"]["de"]["missing"], 1)

    def test_first_check_has_no_change_note(self):
        """since_last is null on the first check; settings notes are empty without --doctor."""
        self.assertIsNone(self.doc["since_last"])
        self.assertEqual(self.doc["settings_notes"], [])
        self.assertEqual(self.doc["incremental"], {"reread": 3, "reused": 0})

    def test_first_check_names_the_checker_with_nothing_to_compare(self):
        """The first check has no earlier checker: last_version is null, so no "checker updated" note."""
        self.assertEqual(self.doc["checker"], {"version": VALIDATOR_VERSION, "last_version": None})


class UncertainTests(_Base):
    """A text code may still read is listed apart from unused, with why and where, and not counted."""

    def setUp(self):
        """The Flutter project plus a file that names oldBanner without reading it through an accessor."""
        super().setUp()
        self.flutter()
        (self.project / "lib" / "keys.dart").write_text("const shown = ['oldBanner'];\n", encoding="utf-8")

    def test_listed_uncertain_not_counted(self):
        """oldBanner is uncertain (name_in_source at lib/keys.dart:1), unused is 0 and does not block release."""
        doc = self.check()
        self.assertEqual(doc["unused"], [{"key": "oldBanner", "resource": "lib/l10n/app_en.arb", "dynamic": True,
                                          "reason": "name_in_source",
                                          # The name found in code is what blocks the proof (c259797 added the field).
                                          "pattern": "oldBanner",
                                          "where": [{"file": "lib/keys.dart", "line": 1}],
                                          "file": "lib/l10n/app_en.arb", "line": 20}])
        self.assertEqual(doc["totals"]["unused"], 0)
        self.assertNotIn("unused", [b["kind"] for b in doc["release"]["blockers"]])
        self.assertNotIn("unused", [g["kind"] for g in doc["groups"]])

    def test_text_output_says_what_to_do(self):
        """The text summary names the uncertain count and the next step."""
        code, out, err = self.cli(str(self.project))
        self.assertEqual(code, 0, err)
        self.assertIn("unused 0.", out)
        self.assertIn("Maybe still used, not counted as unused: 1 texts.", out)


class EnglishOnlyUnusedTests(_Base):
    """A project with only English still gets its unused texts, the uncertain ones apart, and writes nothing.

    Why: the unused scan used to run only once a second language existed, so
    an English-only project never heard about texts no code uses.
    """

    def setUp(self):
        """English and the Dart file only: oldBanner is unused, as in the full project."""
        super().setUp()
        (self.project / "pubspec.yaml").write_text("name: my_app\n", encoding="utf-8")
        write_json(self.project / "lib" / "l10n" / "app_en.arb", ENGLISH)
        (self.project / "lib" / "main.dart").write_text(DART, encoding="utf-8")

    def test_unused_listed_and_counted(self):
        """oldBanner is unused with its English file and line; the unused group is there; release stays not ready."""
        doc = self.check()
        self.assertEqual(doc["state"], "only_english")
        self.assertEqual(doc["unused"], [{"key": "oldBanner", "resource": "lib/l10n/app_en.arb",
                                          "dynamic": False, "reason": "", "where": [],
                                          "file": "lib/l10n/app_en.arb", "line": 20}])
        self.assertEqual(doc["totals"]["unused"], 1)
        self.assertEqual([(g["kind"], g["count"]) for g in doc["groups"]], [("unused", 1)])
        self.assertFalse(doc["release"]["ready"])

    def test_uncertain_kept_apart(self):
        """A name still in code makes oldBanner uncertain: listed with why and where, never counted."""
        (self.project / "lib" / "keys.dart").write_text("const shown = ['oldBanner'];\n", encoding="utf-8")
        doc = self.check()
        self.assertEqual([(u["key"], u["dynamic"], u["reason"]) for u in doc["unused"]],
                         [("oldBanner", True, "name_in_source")])
        self.assertEqual(doc["totals"]["unused"], 0)
        self.assertEqual(doc["groups"], [])

    def test_writes_nothing(self):
        """No registration, cache, audit file or history, and the project is untouched."""
        before = tree(self.project)
        doc = self.check()
        self.assertEqual((doc["project"]["registered"], doc["audit_file"]), (False, None))
        self.assertEqual(list(self.hub.iterdir()), [])
        self.assertEqual(tree(self.project), before)

    def test_unreadable_code_is_not_counted(self):
        """A scan that cannot read the code gives a null count ("not counted"), never zero."""
        with mock.patch("hub.health.unused.scan_resources", side_effect=KeyScanError("boom")):
            doc = self.check()
        self.assertEqual((doc["state"], doc["totals"]["unused"], doc["unused"]), ("only_english", None, []))

    def test_progress_has_the_unused_step(self):
        """detect, then unused: the slow step is shown while it runs."""
        code, out, err = self.cli(str(self.project), "--json", env={"SAROPA_PROGRESS": "json"})
        self.assertEqual(code, 0, err)
        steps = [json.loads(line[len(PREFIX):])["step"] for line in err.splitlines() if line.startswith(PREFIX)]
        # The unused scan reports once per resource and at its end (health timeouts: a stall must name where it is), so
        # consecutive lines of the one step are folded here; the step order is what this test pins.
        self.assertEqual([k for k, _ in itertools.groupby(steps)], ["detect", "unused"])
        # Every unused line after the first announcement carries a count the screen can show.
        counted = [json.loads(line[len(PREFIX):]) for line in err.splitlines() if line.startswith(PREFIX)]
        self.assertTrue(any(r["step"] == "unused" and r.get("total") for r in counted))

    def test_text_output_lists_and_says_what_to_do(self):
        """The text summary names the count, each text with its place, and the hand edit as next step."""
        code, out, err = self.cli(str(self.project))
        self.assertEqual(code, 0, err)
        self.assertIn("Unused: 1 English texts no code uses.", out)
        self.assertIn("oldBanner (lib/l10n/app_en.arb:20)", out)
        self.assertIn("Next: remove each unused text from its English file by hand", out)

    def test_removal_writes_nothing(self):
        """keyscan remove on the English-only folder is refused with a reason and changes no file.

        With no second language there are no settings and no registration, so
        the removal command has no project to write; the English file is only
        ever edited by hand (C6 never writes English).
        """
        before = tree(self.project)
        out, err = io.StringIO(), io.StringIO()
        # No confirm signal is needed: the command must stop before it ever asks.
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "keyscan", "remove",
                                 "--resource", "app", "--", str(self.project), "oldBanner"])
            except SystemExit as exc:  # argparse exits on usage errors
                code = int(exc.code or 0)
        self.assertNotEqual(code, 0)
        self.assertTrue(err.getvalue().strip())
        self.assertEqual(tree(self.project), before)
        self.assertEqual(list(self.hub.iterdir()), [])


class RepeatTests(_Base):
    """Second checks: the change note, incremental reading and the repeat audit file."""

    def setUp(self):
        """The Flutter project, checked once."""
        super().setUp()
        self.flutter()
        self.first = self.check()

    def test_repeat_check_records_the_same_checker(self):
        """A repeat check by the same checker reports equal versions (the note stays off)."""
        second = self.check("--incremental")
        self.assertEqual(second["checker"], {"version": VALIDATOR_VERSION, "last_version": VALIDATOR_VERSION})

    def test_older_checker_in_the_last_record_is_reported(self):
        """A last record made by another checker shows as last_version, and the next check clears it."""
        record = store.project_folder(self.hub, self.project) / store.LAST
        data = json.loads(record.read_text(encoding="utf-8"))
        data["validator_version"] = "0"
        record.write_text(json.dumps(data), encoding="utf-8")
        second = self.check("--incremental")
        self.assertEqual(second["checker"], {"version": VALIDATOR_VERSION, "last_version": "0"})
        # The re-check wrote the current version: the note's cause is gone.
        self.assertEqual(self.check("--incremental")["checker"]["last_version"], VALIDATOR_VERSION)

    def test_failed_cache_write_still_records_the_checker(self):
        """A cache write that fails must not leave the old checker version: the note would never clear."""
        record = store.project_folder(self.hub, self.project) / store.LAST
        data = json.loads(record.read_text(encoding="utf-8"))
        data["validator_version"] = "0"
        record.write_text(json.dumps(data), encoding="utf-8")
        with mock.patch("hub.health.store.save_files", side_effect=OSError("disk full")):
            self.assertEqual(self.check()["checker"]["last_version"], "0")
        # The failed cache write did not block the version record: the next check sees equal versions.
        self.assertEqual(self.check("--incremental")["checker"]["last_version"], VALIDATOR_VERSION)

    def test_record_without_the_field_counts_as_an_older_checker(self):
        """A record from before the field existed gives last_version "" (judged by an older checker)."""
        record = store.project_folder(self.hub, self.project) / store.LAST
        data = json.loads(record.read_text(encoding="utf-8"))
        del data["validator_version"]
        record.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.check("--incremental")["checker"]["last_version"], "")

    def test_unchanged_project(self):
        """Nothing changed: an empty change note, the same audit file, no second history point."""
        second = self.check("--incremental")
        self.assertEqual(second["since_last"], {"at": self.first["generated_at"], "changes": []})
        self.assertEqual(second["audit_file"], self.first["audit_file"])
        self.assertEqual(second["incremental"], {"reread": 0, "reused": 3})
        self.assertEqual(len(history.read_history(self.hub, "my_app")), 1)

    def test_fixed_text(self):
        """Fixing German: only the German file is reread and the note says one placeholder fewer."""
        # Time moves on so the change is seen by size and time alike.
        time.sleep(0.02)
        write_json(self.project / "lib" / "l10n" / "app_de.arb", dict(GERMAN, hello="Hallo {name}"))
        second = self.check("--incremental")
        self.assertEqual(second["incremental"], {"reread": 1, "reused": 2})
        self.assertEqual(second["since_last"]["changes"], [{"locale": "de", "kind": "placeholder_changed",
                                                            "delta": -1}])
        self.assertEqual(second["totals"]["broken"], 0)

    def test_without_incremental_everything_is_read(self):
        """No --incremental: every file is read and reused stays 0."""
        second = self.check()
        self.assertEqual(second["incremental"], {"reread": 3, "reused": 0})

    def test_damaged_cache_is_only_slower(self):
        """A damaged cache file means a full reread, never a failed check."""
        cache = store.project_folder(self.hub, self.project) / store.FILES
        cache.write_text("{oops", encoding="utf-8")
        second = self.check("--incremental")
        self.assertEqual(second["incremental"], {"reread": 3, "reused": 0})
        self.assertEqual(second["problems"], self.first["problems"])


class OldCheckTests(_Base):
    """verify_locales, the garbage scan, saved translations and ``fix`` inside the one check."""

    def test_old_findings_are_warnings_and_not_counted_twice(self):
        """A wrong-looking short label and an extra key show up; a validator's row is not repeated."""
        self.flutter(german=dict(GERMAN, bye="Tschüs.", gone="Weg",
                                 oldBanner="Alt 漢字"))
        doc = self.check()
        rows = {(r["locale"], r["key"], r["kind"]): r for r in doc["problems"]}
        self.assertEqual(len(rows), len(doc["problems"]))
        label = rows[("de", "bye", "short_label")]
        self.assertEqual((label["severity"], label["checks"], label["found_by"], label["known"]),
                         ("warning", ["label.suspicious"], ["verify_locales"], False))
        # Wrong script: one row, the validators' own when they report it.
        self.assertIn(("de", "oldBanner", "script_wrong"), rows)
        self.assertEqual(doc["extra_keys"], {"count": 1, "items": [
            {"resource": "lib/l10n/app_de.arb", "locale": "de", "key": "gone", "file": "lib/l10n/app_de.arb",
             "line": 6}]})
        for lang in doc["languages"]:
            parts = ("clean", "warnings", "broken", "missing", "english_fallback")
            self.assertEqual(sum(lang[p] for p in parts), lang["total"])
        # A repeat that reads nothing says the same.
        again = self.check("--incremental")
        self.assertEqual((again["problems"], again["extra_keys"]), (doc["problems"], doc["extra_keys"]))

    def test_fix_matches_repair_preview(self):
        """``fix`` names exactly the repairs ``repair --preview`` offers."""
        self.flutter(german=dict(GERMAN, hello="Hallo {nom}"))
        doc = self.check()
        row = next(r for r in doc["problems"] if r["key"] == "hello")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["--settings-dir", str(self.hub), "repair", "my_app", "--preview", "--json"])
        self.assertEqual(code, 0)
        offered = {r["problem_id"]: r["id"] for r in json.loads(out.getvalue())["repairs"]}
        self.assertEqual(row["fix"], {"available": True, "id": offered[row["id"]]})
        self.assertTrue(all(r["fix"]["available"] == (r["id"] in offered) for r in doc["problems"]))

    def test_fix_with_one_language_file_for_several_english_files(self):
        """html_tm: one TM serves every catalog, so a broken text of any catalog still gets its Fix."""
        data = self.project / "i18n_data"
        # "shared" is in both catalogs (two rows, one id); "first" only in the catalog read first,
        # which is the one the (language file, language) lookup used to lose.
        write_json(data / "catalogs" / "a.en.json", {"first": "Hello {name}", "shared": "Open {file}"})
        write_json(data / "catalogs" / "b.en.json", {"last": "Bye {name}", "shared": "Open {file}"})
        write_json(data / "tm" / "de.json", {"first": "Hallo {nom}", "shared": "{datei} öffnen",
                                             "last": "Tschüss {nom}"})
        write_json(self.project / ".saropa/translate" / "config.json", {
            "schema": "project-config.v1", "name": "my_app", "locales": ["de"],
            "resources": [{"name": "site", "adapter": "html_tm", "catalogs": "i18n_data/catalogs/*.en.json",
                           "pattern": "i18n_data/tm/{file_tag}.json"}]})
        code, out, err = self.cli(str(self.project), "--json")
        self.assertEqual(code, 0, err)
        # The note that said the repairs could not be worked out.
        self.assertNotIn("repairs:", err)
        rows = [r for r in json.loads(out)["problems"] if r["severity"] == "broken"]
        self.assertEqual(sorted(r["key"] for r in rows), ["first", "last", "shared", "shared"])
        preview = io.StringIO()
        with contextlib.redirect_stdout(preview):
            code = cli.main(["--settings-dir", str(self.hub), "repair", "my_app", "--preview", "--json"])
        self.assertEqual(code, 0)
        offered = {r["problem_id"]: r["id"] for r in json.loads(preview.getvalue())["repairs"]}
        # All three texts are repairable, and every row (both "shared" ones) names its repair.
        self.assertEqual(len(offered), 3)
        for row in rows:
            self.assertEqual(row["fix"], {"available": True, "id": offered[row["id"]]}, row["key"])

    def test_saved_translations(self):
        """No cache: zero. A bad saved translation of a project text is counted, and nothing is written to it."""
        import mt_fallback  # noqa: PLC0415 - only this test needs the cache module
        import target_paths  # noqa: PLC0415

        self.flutter()
        self.assertEqual(self.check()["saved_translations"], {"checked": 0, "found": 0})
        cache = Path(target_paths.CACHE_DIR) / "mt_strings.json"
        # The isolation helper points the cache at a temp folder; refuse to write anywhere else.
        self.assertTrue(str(cache).startswith(tempfile.gettempdir()), str(cache))
        write_json(cache, {mt_fallback._cache_key("de", "Goodbye", "qwen"): "ZZ0ZZ"})
        self.addCleanup(cache.unlink)
        before = cache.read_bytes()
        self.assertEqual(self.check()["saved_translations"], {"checked": 1, "found": 1})
        self.assertEqual(self.check("--incremental")["saved_translations"], {"checked": 1, "found": 1})
        self.assertEqual(cache.read_bytes(), before)


class ProgressTests(_Base):
    """Progress lines (contract C-A) for health."""

    def test_steps_in_order_and_stdout_is_json(self):
        """detect, read_source, read_locale per language, unused, save; stdout parses as one document."""
        self.flutter()
        code, out, err = self.cli(str(self.project), "--json", env={"SAROPA_PROGRESS": "json"})
        self.assertEqual(code, 0)
        json.loads(out)
        records = [json.loads(line[len(PREFIX):]) for line in err.splitlines() if line.startswith(PREFIX)]
        steps = [r["step"] for r in records]
        # The unused scan's per-resource lines are folded into its one step (see the English-only test).
        self.assertEqual([k for k, _ in itertools.groupby(steps)],
                         ["detect", "read_source", "read_locale", "unused", "save"])
        self.assertEqual(records[2]["label"], "Reading German")
        self.assertEqual((records[3]["done"], records[3]["total"], records[3]["item"]), (2, 2, "fr"))
        self.assertNotIn("total", records[4])

    def test_doctor_adds_the_settings_step(self):
        """--doctor runs the settings check between the language and unused steps, read only."""
        self.flutter()
        before = tree(self.project)
        code, out, err = self.cli(str(self.project), "--json", "--doctor", env={"SAROPA_PROGRESS": "json"})
        self.assertEqual(code, 0)
        self.assertIsInstance(json.loads(out)["settings_notes"], list)
        steps = [json.loads(line[len(PREFIX):])["step"] for line in err.splitlines() if line.startswith(PREFIX)]
        self.assertEqual(steps.index("settings"), steps.index("unused") - 1)
        self.assertEqual(tree(self.project), before)

    def test_text_summary(self):
        """Without --json a person gets plain lines, not JSON."""
        self.flutter()
        code, out, _err = self.cli(str(self.project))
        self.assertEqual(code, 0)
        self.assertIn("my_app: 2 languages, 4 texts.", out)
        self.assertIn("Not ready to release.", out)


RESX = """<?xml version="1.0" encoding="utf-8"?>
<root>
  <data name="Title" xml:space="preserve"><value>Welcome</value></data>
  <data name="Empty" xml:space="preserve"><value></value></data>
</root>
"""
# Flutter gen-l10n settings without untranslated-messages-file: arb.untranslated_messages_unset.
L10N_YAML = "arb-dir: lib/l10n\ntemplate-arb-file: app_en.arb\n"


def _rule(rule_id: str, check):
    """A test rule that always applies, with *check* as its body (a finding maker or a crash)."""
    from hub.configcheck import runner  # noqa: PLC0415 - only these tests build rules

    return runner.Rule(rule_id=rule_id, severity="medium", summary=rule_id, applies=lambda root: True, check=check)


class SettingsInEveryStateTests(_Base):
    """--doctor reports the settings notes even when the check stops before reading translations.

    Why: 8 of 13 projects got no settings notes because the check returned
    first (only English, unsupported .resx, nothing found, a file that does
    not load). Each state is proved here, plus that a crashing rule hides
    no other note and that these states still write nothing.
    """

    def rule_ids(self, doc: dict) -> set[str]:
        """The rule ids of the document's settings notes."""
        return {n["rule_id"] for n in doc["settings_notes"]}

    def assert_nothing_written(self) -> None:
        """No registry, cache, audit file or history in the tool's data folder; the project unchanged."""
        self.assertEqual(sorted(p.name for p in self.hub.iterdir()), [])

    def test_only_english(self):
        """Only English: state only_english, and the Flutter settings notes are there."""
        write_json(self.project / "lib" / "l10n" / "app_en.arb", ENGLISH)
        (self.project / "l10n.yaml").write_text(L10N_YAML, encoding="utf-8")
        before = tree(self.project)
        doc = self.check("--doctor")
        self.assertEqual(doc["state"], "only_english")
        self.assertIn("arb.untranslated_messages_unset", self.rule_ids(doc))
        self.assertEqual(tree(self.project), before)
        self.assert_nothing_written()

    def test_unsupported_format(self):
        """.resx only (no adapter): state no_files, and the .resx settings note is there."""
        resources = self.project / "Site" / "App_GlobalResources"
        resources.mkdir(parents=True)
        (resources / "Pages.resx").write_text(RESX, encoding="utf-8")
        doc = self.check("--doctor")
        self.assertEqual(doc["state"], "no_files")
        self.assertIn("resx.default_empty_value", self.rule_ids(doc))
        self.assert_nothing_written()

    def test_no_files(self):
        """Nothing recognized: no_files, and the settings check still ran (a test rule finds something)."""
        from hub.configcheck.runner import finding  # noqa: PLC0415 - the finding maker of the contract
        rule = _rule("test.always", lambda root: [finding(rule, "README.md", "seen")])
        with mock.patch("hub.configcheck.runner.all_rules", return_value=[rule]):
            doc = self.check("--doctor")
        self.assertEqual(doc["state"], "no_files")
        # Every note also carries its fix and its group title (a rule with no sentence gets the generic one).
        note = doc["settings_notes"][0]
        self.assertEqual({k: note[k] for k in ("rule_id", "severity", "detail", "evidence")},
                         {"rule_id": "test.always", "severity": "medium", "detail": "seen", "evidence": "README.md"})
        self.assertTrue(note["fix"])
        self.assertEqual(note["title"], "test.always")
        # A bare-path note gets its file and a null line (findings surfacing item 4), evidence unchanged.
        self.assertEqual((note["file"], note["line"]), ("README.md", None))
        self.assertEqual(len(doc["settings_notes"]), 1)
        self.assert_nothing_written()

    def make_hub_copy(self, folder: Path) -> None:
        """Put the hub marker file into *folder*, as any renamed folder or second clone of the hub has it."""
        from hub.health import check  # noqa: PLC0415 - the module that names the marker
        marker = folder / check.HUB_MARKER
        marker.parent.mkdir(parents=True)
        marker.write_text("# marker copy\n", encoding="utf-8")

    def doctor_with_rule(self) -> dict:
        """A --doctor check with one always-finding rule, so a skipped check is told from an empty one."""
        from hub.configcheck.runner import finding  # noqa: PLC0415 - the finding maker of the contract
        rule = _rule("test.always", lambda root: [finding(rule, "README.md", "seen")])
        with mock.patch("hub.configcheck.runner.all_rules", return_value=[rule]):
            return self.check("--doctor")

    def test_hub_copy_no_files_is_not_checked(self):
        """A renamed or copied hub folder (marker present, no files): notes are null, not a list.

        Why: opening the hub folder as the project showed 18 notes about the tool's own engine files,
        which the user cannot act on. The folder is told by its marker file, not by its location.
        """
        self.make_hub_copy(self.project)
        doc = self.doctor_with_rule()
        self.assertEqual(doc["state"], "no_files")
        self.assertIsNone(doc["settings_notes"])

    def test_hub_copy_sets_hub_repo_and_normal_project_does_not(self):
        """The hub copy says so in ``hub_repo`` (the screen's reason line); a normal project never sets it.

        Why: null notes alone also mean "hidden", so the screen needs an explicit field to explain the
        missing notes card instead of guessing.
        """
        self.flutter()
        normal = self.doctor_with_rule()
        self.assertFalse(normal.get("hub_repo", False))
        # Without --doctor nothing is decided: no field, even in a hub copy.
        self.make_hub_copy(self.project)
        self.assertFalse(self.check().get("hub_repo", False))
        hub = self.doctor_with_rule()
        self.assertIs(hub["hub_repo"], True)

    def test_hub_copy_only_english_is_not_checked(self):
        """A hub copy with only English files: null notes."""
        self.make_hub_copy(self.project)
        write_json(self.project / "lib" / "l10n" / "app_en.arb", ENGLISH)
        doc = self.doctor_with_rule()
        self.assertEqual(doc["state"], "only_english")
        self.assertIsNone(doc["settings_notes"])

    def test_hub_copy_failed_is_not_checked(self):
        """A hub copy whose file fails to load: failed with its error, and null notes beside it."""
        self.make_hub_copy(self.project)
        (self.project / "lib" / "l10n").mkdir(parents=True)
        (self.project / "lib" / "l10n" / "app_en.arb").write_text(
            '{"@@locale": "en", "a": "x", "a": "y"}', encoding="utf-8")
        code, out, _err = self.cli(str(self.project), "--json", "--doctor")
        doc = json.loads(out)
        self.assertEqual((code, doc["state"]), (1, "failed"))
        self.assertIsNone(doc["settings_notes"])

    def test_hub_copy_full_check_is_not_checked(self):
        """A hub copy that is a full project (ok state): null notes."""
        self.flutter()
        self.make_hub_copy(self.project)
        doc = self.doctor_with_rule()
        self.assertEqual(doc["state"], "ok")
        self.assertIsNone(doc["settings_notes"])

    def test_hub_symlink_is_not_checked(self):
        """A symlink to a hub copy is judged by the tree it points at (skipped where links are not allowed)."""
        real = self.project.parent / "real_hub"
        real.mkdir()
        self.make_hub_copy(real)
        link = self.project.parent / "linked_hub"
        try:
            link.symlink_to(real, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("this platform or account cannot create symlinks")
        from hub.health import check  # noqa: PLC0415
        self.assertTrue(check._is_hub_repo(link))

    def test_normal_project_is_still_checked(self):
        """A project without the marker keeps its settings notes: the skip never hides a user project."""
        doc = self.doctor_with_rule()
        self.assertEqual([n["rule_id"] for n in doc["settings_notes"]], ["test.always"])

    def test_hub_skip_without_doctor_is_not_decided(self):
        """Without --doctor the hub copy keeps the normal empty list: null only means 'asked, not checked'."""
        self.make_hub_copy(self.project)
        self.assertEqual(self.check()["settings_notes"], [])

    def test_load_failure_keeps_its_error(self):
        """A duplicate key in the only (English) file: failed with its error, and the notes beside it."""
        (self.project / "lib" / "l10n").mkdir(parents=True)
        (self.project / "lib" / "l10n" / "app_en.arb").write_text(
            '{"@@locale": "en", "conveyor": "Belt", "conveyor": "Belt again"}', encoding="utf-8")
        (self.project / "l10n.yaml").write_text(L10N_YAML, encoding="utf-8")
        code, out, err = self.cli(str(self.project), "--json", "--doctor")
        doc = json.loads(out)
        self.assertEqual((code, doc["state"], doc["error"]["reason_key"]), (1, "failed", "health.error.unreadable"))
        self.assertIn("conveyor", err)
        self.assertIn("arb.untranslated_messages_unset", self.rule_ids(doc))
        self.assert_nothing_written()

    def test_language_file_failure_keeps_its_error(self):
        """A language file listing one text twice does not load in a full project: failed, its error, and the notes."""
        self.flutter()
        (self.project / "l10n.yaml").write_text(L10N_YAML, encoding="utf-8")
        (self.project / "lib" / "l10n" / "app_de.arb").write_text('{"@@locale": "de", "a": "x", "a": "y"}', encoding="utf-8")
        code, out, _err = self.cli(str(self.project), "--json", "--doctor")
        doc = json.loads(out)
        self.assertEqual((code, doc["state"], doc["error"]["reason_key"]), (1, "failed", "health.error.unreadable"))
        self.assertIn("arb.untranslated_messages_unset", self.rule_ids(doc))

    def test_unreadable_settings_keep_their_error(self):
        """Broken tool settings: failed with the settings error, and the notes beside it."""
        self.flutter()
        (self.project / "l10n.yaml").write_text(L10N_YAML, encoding="utf-8")
        (self.project / ".saropa/translate").mkdir(parents=True)
        (self.project / ".saropa/translate" / "config.json").write_text("{not json", encoding="utf-8")
        code, out, _err = self.cli(str(self.project), "--json", "--doctor")
        doc = json.loads(out)
        self.assertEqual((code, doc["error"]["reason_key"]), (1, "health.error.config"))
        self.assertIn("arb.untranslated_messages_unset", self.rule_ids(doc))

    def test_without_doctor_no_notes(self):
        """Without --doctor the early states stay as before: no settings step, no notes."""
        write_json(self.project / "lib" / "l10n" / "app_en.arb", ENGLISH)
        (self.project / "l10n.yaml").write_text(L10N_YAML, encoding="utf-8")
        self.assertEqual(self.check()["settings_notes"], [])

    def test_crashing_rule_hides_no_other(self):
        """One rule that raises is one red note; the other rule's finding is still reported."""
        from hub.configcheck.runner import finding  # noqa: PLC0415

        def crash(root):
            """A rule body with a bug."""
            raise ValueError("bad rule")

        good = _rule("test.good", lambda root: [finding(good, "a.txt", "found")])
        rules = [_rule("test.crash", crash), good]
        with mock.patch("hub.configcheck.runner.all_rules", return_value=rules):
            doc = self.check("--doctor")
        by_id = {n["rule_id"]: n for n in doc["settings_notes"]}
        self.assertEqual(by_id["test.good"]["detail"], "found")
        failed = by_id["settings.check_failed"]
        self.assertEqual((failed["severity"], failed["evidence"]), ("high", "test.crash"))
        # A failed-check note's evidence names a rule, not a file, so it opens nothing.
        self.assertEqual((failed["file"], failed["line"]), (None, None))
        self.assertIn("ValueError: bad rule", failed["detail"])

    def test_crashing_rule_is_not_listed_as_checked(self):
        """In a full check the crashed rule stays out of config_checks, so it never reads as clean."""
        from hub.configcheck.runner import finding  # noqa: PLC0415

        def crash(root):
            """A rule body with a bug."""
            raise ValueError("bad rule")

        good = _rule("test.good", lambda root: [finding(good, "a.txt", "found")])
        self.flutter()
        with mock.patch("hub.configcheck.runner.all_rules", return_value=[_rule("test.crash", crash), good]):
            doc = self.check("--doctor")
        self.assertEqual(doc["state"], "ok")
        audit = json.loads(Path(doc["audit_file"]).read_text(encoding="utf-8"))
        block = audit["projects"][0]
        self.assertEqual(block["config_checks"], ["test.good"])
        self.assertEqual([f["rule_id"] for f in block["config_findings"]], ["test.good"])

    def test_text_summary_shows_notes_and_next_step(self):
        """Without --json the notes are plain lines, worst first, with what to do next."""
        write_json(self.project / "lib" / "l10n" / "app_en.arb", ENGLISH)
        (self.project / "l10n.yaml").write_text(L10N_YAML, encoding="utf-8")
        code, out, _err = self.cli(str(self.project), "--doctor")
        self.assertEqual(code, 0)
        self.assertIn("4 English texts, no other language yet.", out)
        self.assertIn("Project settings:", out)
        self.assertIn("Next: fix the critical and high notes first", out)

    def test_text_summary_names_a_file_that_cannot_be_read(self):
        """The text summary names the unreadable file, its place and what to do, instead of counting it clean."""
        self.flutter()
        (self.project / "lib" / "l10n" / "app_de.arb").write_text("{broken", encoding="utf-8")
        code, out, _err = self.cli(str(self.project), "--doctor")
        self.assertEqual(code, 0)
        self.assertIn("de cannot be read: lib/l10n/app_de.arb", out)
        self.assertIn("There is no automatic fix", out)
        self.assertIn("Not ready to release.", out)
        self.assertIn("Project settings:", out)


class SharedWalkTests(_Base):
    """The settings check walks the tree once per run and skips build output."""

    def test_session_lists_the_same_files_and_skips_build_copies(self):
        """Inside a session the walk is the disk walk; out-* folders are never listed."""
        from hub.configcheck import files  # noqa: PLC0415 - only this test needs it

        self.flutter()
        write_json(self.project / "extension" / "out-test" / "en.json", {"a": "b"})
        plain = list(files.walk(self.project))
        with files.session():
            first = list(files.walk(self.project))
            # A file added inside the session is not seen: one walk per run, by design.
            (self.project / "late.py").write_text("x = 1\n", encoding="utf-8")
            again = list(files.walk(self.project, frozenset({".dart"})))
        self.assertEqual(first, plain)
        self.assertEqual(again, [p for p in plain if p.suffix == ".dart"])
        self.assertFalse(any("out-test" in p.as_posix() for p in plain))
        self.assertIn(self.project / "late.py", list(files.walk(self.project)))


class KindTests(unittest.TestCase):
    """The check-to-kind map and the row limit."""

    def test_every_check_is_mapped_on_purpose(self):
        """A new validator check fails here until someone decides its kind."""
        self.assertEqual(set(CHECKS) - kinds.mapped_checks(), set())

    def test_parity_count_follows_the_span(self):
        """Brand, markup and placeholder spans land in their own kinds."""
        cases = {"dnt": "brand_changed", "html_open": "markup_broken", "url": "markup_broken",
                 "md_bold": "markup_broken", "brace": "placeholder_changed", None: "placeholder_changed"}
        for span, kind in cases.items():
            with self.subTest(span=span):
                self.assertEqual(kinds.kind_of("parity.count", span), kind)
        self.assertEqual((kinds.severity_of("length.ratio"), kinds.severity_of("empty")), ("warning", "broken"))

    def test_row_limit_per_severity(self):
        """501 missing rows are cut to 500 while a broken row stays."""
        rows = [{"severity": "missing", "kind": "missing", "locale": "de", "resource": "a", "key": f"k{i:04}"}
                for i in range(501)]
        rows.append({"severity": "broken", "kind": "garbage", "locale": "de", "resource": "a", "key": "z"})
        kept, cut = document._sort_and_cut(rows)
        self.assertTrue(cut)
        self.assertEqual((len(kept), kept[0]["severity"]), (501, "broken"))


if __name__ == "__main__":
    unittest.main()
