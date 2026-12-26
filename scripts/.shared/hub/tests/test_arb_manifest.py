"""``manifest``: the ARB manifest is rebuilt locally from the files; nothing is uploaded."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

from hub.cli import manifest as cli  # noqa: E402
from hub.cli import restore as restore_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.write import arb_manifest as am  # noqa: E402


def dates(_path):
    """A fixed date, so no test starts git."""
    return "2026-11-29"


class ManifestTests(unittest.TestCase):
    """A temp project laid out like contacts."""

    def setUp(self):
        """A 4-key template, a 3-key de, a sparse en_GB, an empty xx and a stale manifest."""
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "app"
        self.assets = self.root / "assets" / "l10n"
        self.assets.mkdir(parents=True)
        (self.root / "lib" / "l10n").mkdir(parents=True)
        self.put(self.root / "lib" / "l10n" / "app_en.arb", {"@@locale": "en", "a": "A", "b": "B", "c": "C", "d": "D"})
        self.put(self.assets / "app_de.arb", {"@@locale": "de", "a": "x", "@a": {}, "b": "y", "c": "z"})
        self.put(self.assets / "app_en_GB.arb", {"a": "A"})
        self.put(self.assets / "app_xx.arb", {"@@locale": "xx"})
        self.out = self.assets / "manifest.json"
        self.out.write_bytes(b'{"schemaVersion": 1, "generatedAt": "old", "templateKeys": 1, "locales": []}\n')
        # The real date lookup runs git, which hub tests forbid.
        self._real, am.updated_date = am.updated_date, dates
        # A write needs a registered, approved project named by its name (hub.write.approval).
        from hub.settings import register  # noqa: PLC0415

        self.hub = self.root.parent / "hub"
        self.hub.mkdir()
        register.add(self.hub, self.root, "app", hub_config=True)
        register.set_approval(self.hub, "app", True)
        self.arg = "app"
        # Every write keeps a backup now (plan 6b); tests keep it in the temp folder, never the real one.
        self.backups = self.root.parent / "backups"

    def tearDown(self):
        """Restore the date lookup and remove the temp folder."""
        am.updated_date = self._real
        self._tmp.cleanup()

    def put(self, path, data):
        """Write one ARB."""
        path.write_text(json.dumps(data), encoding="utf-8")

    def cli(self, *args):
        """Run ``manifest``; returns (exit code, stdout and stderr)."""
        code, out, err = wp.run_cli(cli, ["--settings-dir", str(self.hub), self.arg, "--backup-root", str(self.backups), *args])
        return code, out + err

    def write_json(self):
        """A write with --json: (exit code, the manifest-check.v1 document)."""
        code, out, err = wp.run_cli(cli, ["--settings-dir", str(self.hub), self.arg, "--backup-root", str(self.backups), "--json"])
        self.assertEqual(code, cli.EXIT_OK, err)
        return json.loads(out)

    def restore(self, run, *args):
        """Run ``restore --run RUN --json`` (plus *args*); returns (exit code, restore.v1 document)."""
        code, out, err = wp.run_cli(restore_cli, ["--settings-dir", str(self.hub), self.arg, "--run", run,
                                                  "--backup-root", str(self.backups), "--json", *args])
        return code, (json.loads(out) if out.strip() else {"stderr": err})

    def test_write_keeps_a_backup_and_undo_puts_the_old_list_back(self):
        """Plan 6b: Update Flutter Text List runs without a confirm, so its backup and Undo must work."""
        before = self.out.read_bytes()
        data = self.write_json()
        self.assertTrue(data["written"])
        run = data["backup_run"]
        self.assertTrue(run.startswith("manifest-"))
        self.assertNotEqual(self.out.read_bytes(), before)
        # The preview writes nothing and names the file.
        code, doc = self.restore(run)
        self.assertEqual((code, doc["kind"], doc["files"], doc["refused_reason"]), (0, "files", ["assets/l10n/manifest.json"], None))
        self.assertNotEqual(self.out.read_bytes(), before)
        code, doc = self.restore(run, "--apply")
        self.assertEqual((code, doc["restored"], doc["refused_reason"]), (0, 1, None), doc)
        self.assertEqual(self.out.read_bytes(), before)
        # A second Undo refuses: it would write the old list over whatever came after the first.
        code, doc = self.restore(run, "--apply")
        self.assertEqual((code, doc["refused_reason"]), (1, "already"))
        self.assertIn("already undone", doc["summary"])

    def test_undo_never_overwrites_a_later_change(self):
        """A list changed after the write belongs to that change: Undo refuses and writes nothing."""
        run = self.write_json()["backup_run"]
        self.out.write_text("{}", encoding="utf-8")
        code, doc = self.restore(run, "--apply")
        self.assertEqual((code, doc["refused_reason"], doc["changed"]), (1, "changed", ["assets/l10n/manifest.json"]))
        self.assertIn("run the action again", doc["summary"])
        self.assertEqual(self.out.read_text(encoding="utf-8"), "{}")

    def test_undo_of_a_created_list_removes_it(self):
        """A list that did not exist before the write is removed again by Undo."""
        self.out.unlink()
        run = self.write_json()["backup_run"]
        self.assertTrue(self.out.is_file())
        code, doc = self.restore(run, "--apply")
        self.assertEqual(code, 0, doc)
        self.assertFalse(self.out.exists())

    def test_no_backup_means_no_write(self):
        """A backup that cannot be made stops the write (invariant 4): the old list stays."""
        before = self.out.read_bytes()
        # A file where the backup folder should be: the copy cannot be made.
        self.backups.write_text("not a folder", encoding="utf-8")
        code, out = self.cli()
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertIn("no backup of the old manifest could be kept", out)
        self.assertEqual(self.out.read_bytes(), before)

    def test_current_list_writes_no_backup(self):
        """Nothing to write: no backup run and nothing to undo."""
        self.cli()
        data = self.write_json()
        self.assertEqual((data["written"], data["backup_run"]), (False, None))

    def test_json_with_dry_run_is_refused(self):
        """--json reports a check or a write; with --dry-run it is a usage error."""
        code, out = self.cli("--dry-run", "--json")
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertIn("--dry-run", out)

    def test_schema_matches_the_consumer_generator(self):
        """Counts, floor percent, 100 for en_ variants, hash prefix; empty files left out."""
        self.assertEqual(self.cli()[0], cli.EXIT_OK)
        raw = self.out.read_bytes()
        data = json.loads(raw)
        self.assertEqual(list(data), ["schemaVersion", "generatedAt", "templateKeys", "locales"])
        self.assertEqual((data["schemaVersion"], data["templateKeys"]), (1, 4))
        sha = hashlib.sha256((self.assets / "app_de.arb").read_bytes()).hexdigest()[:16]
        self.assertEqual(data["locales"][0], {"code": "de", "file": "app_de.arb", "keys": 3, "percent": 75,
                                              "updated": "2026-11-29", "hash": sha})
        self.assertEqual([(r["code"], r["percent"]) for r in data["locales"]], [("de", 75), ("en_GB", 100)])
        self.assertNotIn(b"\r", raw)
        self.assertTrue(raw.endswith(b"}\n"))

    def test_check_and_dry_run_write_nothing(self):
        """--check exits 1 on a stale manifest and 0 once regenerated; --dry-run only reports."""
        before = self.out.read_bytes()
        self.assertEqual(self.cli("--check")[0], cli.EXIT_STALE)
        self.assertEqual(self.cli("--dry-run")[0], cli.EXIT_OK)
        self.assertEqual(self.out.read_bytes(), before)
        self.cli()
        self.assertEqual(self.cli("--check")[0], cli.EXIT_OK)

    def test_current_manifest_is_not_rewritten(self):
        """Only generatedAt would differ, so the file stays as it is."""
        self.cli()
        data = json.loads(self.out.read_bytes())
        data["generatedAt"] = "2000-01-01T00:00:00+00:00"
        self.out.write_text(json.dumps(data), encoding="utf-8")
        before = self.out.read_bytes()
        self.assertEqual(self.cli()[0], cli.EXIT_OK)
        self.assertEqual(self.out.read_bytes(), before)

    def test_unapproved_or_folder_never_written(self):
        """Fix: the manifest was written into any folder; unapproved or named by folder, only --check runs."""
        from hub.settings import register  # noqa: PLC0415

        before = self.out.read_bytes()
        # By folder: checked as before, never written (a path carries no approval).
        self.arg = str(self.root)
        self.assertEqual(self.cli("--check")[0], cli.EXIT_STALE)
        code, out = self.cli()
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertIn("named by its folder", out)
        # By name, but not approved.
        self.arg = "app"
        register.set_approval(self.hub, "app", False)
        code, out = self.cli()
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertIn("not approved yet", out)
        self.assertEqual(self.out.read_bytes(), before)

    def test_unreadable_arb_stops(self):
        """A damaged ARB is an error, never a locale silently dropped from the manifest."""
        (self.assets / "app_de.arb").write_text("{broken", encoding="utf-8")
        before = self.out.read_bytes()
        code, out = self.cli()
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertIn("app_de.arb", out)
        self.assertEqual(self.out.read_bytes(), before)

    def test_duplicate_key_is_refused_in_every_mode(self):
        """catalog_check and import refuse a repeated key; check, dry run and a real run do too."""
        before = self.out.read_bytes()
        # Written as text: a dict cannot hold the same key twice.
        (self.assets / "app_de.arb").write_text('{"a": "x", "a": "y"}', encoding="utf-8")
        for args in (("--check",), ("--dry-run",), ()):
            with self.subTest(args=args):
                code, out = self.cli(*args)
                self.assertEqual(code, cli.EXIT_USAGE)
                self.assertIn("app_de.arb", out)
                self.assertIn("duplicate key", out)
                self.assertEqual(self.out.read_bytes(), before)

    def test_protected_project_is_refused(self):
        """saropa_lints is never written."""
        with self.assertRaises(am.ManifestError):
            am.require_writable(self.root.parent / "saropa_lints" / "manifest.json")

    def test_contacts_layout_keeps_assets_although_l10n_yaml_names_lib(self):
        """contacts names lib/l10n in l10n.yaml but keeps its packs in assets/l10n: that folder stays."""
        (self.root / "l10n.yaml").write_text("arb-dir: lib/l10n\ntemplate-arb-file: app_en.arb\n", encoding="utf-8")
        folder, template = am.layout(self.root)
        self.assertEqual((folder, template), (self.assets, self.root / "lib" / "l10n" / "app_en.arb"))


class FlutterLayoutTests(unittest.TestCase):
    """A plain Flutter app: ARB files only where l10n.yaml says, no assets/l10n."""

    def setUp(self):
        """lib/l10n with an English template and German, named by l10n.yaml."""
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "app"
        self.arbs = self.root / "lib" / "l10n"
        self.arbs.mkdir(parents=True)
        (self.root / "l10n.yaml").write_text("arb-dir: lib/l10n\ntemplate-arb-file: app_en.arb\n", encoding="utf-8")
        (self.arbs / "app_en.arb").write_text(json.dumps({"a": "A", "b": "B"}), encoding="utf-8")
        (self.arbs / "app_de.arb").write_text(json.dumps({"a": "x"}), encoding="utf-8")
        self._real, am.updated_date = am.updated_date, dates

    def tearDown(self):
        """Restore the date lookup and remove the temp folder."""
        am.updated_date = self._real
        self._tmp.cleanup()

    def test_folder_and_template_come_from_l10n_yaml(self):
        """Fix: the check failed with "no app_*.arb files with strings in l10n" for this layout."""
        self.assertEqual(am.layout(self.root), (self.arbs, self.arbs / "app_en.arb"))
        hub = self.root.parent / "hub"
        hub.mkdir()
        code, out, err = wp.run_cli(cli, ["--settings-dir", str(hub), str(self.root), "--check", "--json"])
        # The list file does not exist yet, so it is out of date; the check itself works.
        self.assertEqual(code, cli.EXIT_STALE, err)
        data = json.loads(out)
        self.assertEqual((data["schema"], data["locales"], data["differences"]), ("manifest-check.v1", 2, ["manifest"]))

    def test_options_still_win(self):
        """--arb-dir and --template given by hand override l10n.yaml."""
        self.assertEqual(am.layout(self.root, "other", "x/app_en.arb"), (self.root / "other", self.root / "x" / "app_en.arb"))

    def test_no_l10n_yaml_keeps_the_old_defaults(self):
        """Without l10n.yaml the defaults are the contacts layout, as before."""
        (self.root / "l10n.yaml").unlink()
        self.assertEqual(am.layout(self.root), (self.root / am.DEFAULT_DIR, self.root / am.DEFAULT_TEMPLATE))


class NoTextListTests(unittest.TestCase):
    """A pure Dart package (saropa_lints) has no text list; a set-up app that lost its English file does."""

    def setUp(self):
        """A folder with only a pubspec.yaml, and a tool data folder."""
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "package"
        self.root.mkdir()
        (self.root / "pubspec.yaml").write_text("name: pkg\n", encoding="utf-8")
        self.hub = Path(self._tmp.name) / "hub"
        self.hub.mkdir()

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def check(self, *args):
        """``manifest <folder> --check --json``: (exit code, document, stderr)."""
        code, out, err = wp.run_cli(cli, ["--settings-dir", str(self.hub), str(self.root), "--check", "--json", *args])
        return code, json.loads(out), err

    def test_a_dart_package_has_no_list(self):
        """Fix: it was warned that lib/l10n/app_en.arb was missing."""
        self.assertFalse(am.has_text_list(self.root))
        code, doc, err = self.check()
        self.assertEqual((code, doc["applies"], doc["differences"]), (cli.EXIT_OK, False, []), err)

    def test_a_set_up_app_without_its_english_file_names_it(self):
        """l10n.yaml says the file is expected, so its absence is reported with its path."""
        (self.root / "l10n.yaml").write_text("arb-dir: lib/l10n\n", encoding="utf-8")
        code, doc, _err = self.check()
        self.assertEqual((code, doc["missing_template"]), (cli.EXIT_USAGE, "lib/l10n/app_en.arb"))

    def test_translations_without_english_or_a_chosen_file_still_count(self):
        """Other languages on disk, or a file named by hand, mean the list is expected."""
        (self.root / "lib" / "l10n").mkdir(parents=True)
        (self.root / "lib" / "l10n" / "app_de.arb").write_text("{}", encoding="utf-8")
        self.assertTrue(am.has_text_list(self.root))
        (self.root / "lib" / "l10n" / "app_de.arb").unlink()
        code, doc, _err = self.check("--template", "x/app_en.arb")
        self.assertEqual((code, doc["missing_template"]), (cli.EXIT_USAGE, "x/app_en.arb"))


if __name__ == "__main__":
    unittest.main()
