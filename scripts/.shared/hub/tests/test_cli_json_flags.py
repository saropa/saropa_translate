"""The ``--json`` flags and progress lines the screens read (W2-15, docs/contracts/).

Why: a screen parses stdout as exactly one JSON document, with the fields of
its contract, and the same exit code as the text form. The shapes are
compared with the screen fixtures, so a command and its fixture cannot drift
apart. Everything runs on temp folders; no model and no network.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
sys.path.insert(0, str(_SHARED / "commands"))
import write_project as wp  # noqa: E402

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

import cmd_daemon  # noqa: E402
import cmd_keys  # noqa: E402

from daemon import locks, service  # noqa: E402
from hub import storage  # noqa: E402
from hub.cli import _common, run as run_cli  # noqa: E402
from hub.cli import audit as audit_cli  # noqa: E402
from hub.cli import catalog_check, manifest, projects, settings, variants  # noqa: E402
from hub.keystore.protector import FakeProtector  # noqa: E402
from hub.keystore.store import KeyStore  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.settings import register  # noqa: E402

FIXTURES = _hub_env.REPO / "extension" / "test" / "fixtures" / "screens"


def fixture(name: str):
    """One screen fixture."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def progress_records(stderr: str) -> list[dict]:
    """The progress lines of a captured stderr, parsed."""
    prefix = _common.PROGRESS_PREFIX
    return [json.loads(line[len(prefix):]) for line in stderr.splitlines() if line.startswith(prefix)]


def capture(call) -> tuple[int, str, str]:
    """Run *call* with stdout and stderr captured; returns (exit code, out, err)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = call()
    return code, out.getvalue(), err.getvalue()


class _Temp(unittest.TestCase):
    """A temp folder with an empty hub root, in English."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The temp folder and the hub root inside it."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_json_flags_")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.hub = self.tmp / "hub"
        self.hub.mkdir()

    def cli(self, module, *argv: str) -> tuple[int, str, str]:
        """One hub subcommand against the temp hub."""
        return wp.run_cli(module, ["--settings-dir", str(self.hub), *argv])


class SettingsAndProjectsTests(_Temp):
    """``settings show|history --json`` and ``projects list --json``."""

    def test_settings_json_flag_accepted(self):
        """The flag is accepted and the output is the same document."""
        code, out, _ = self.cli(settings, "show", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["schema"], "settings.v1")
        self.assertEqual(out, self.cli(settings, "show")[1])
        code, out, _ = self.cli(settings, "history", "--json")
        self.assertEqual((code, json.loads(out)), (0, []))

    def test_projects_list_json(self):
        """An empty registry is an empty list; a project has the fixture's fields."""
        code, out, _ = self.cli(projects, "list", "--json")
        self.assertEqual((code, json.loads(out)), (0, fixture("projects-list.empty.json")))
        project = wp.make_project(self.tmp, {"a": "Save"}, {"de": {}})
        register.add(self.hub, project.root, "app")
        doc = json.loads(self.cli(projects, "list", "--json")[1])
        row = doc["projects"][0]
        self.assertEqual(set(row), set(fixture("projects-list.ok.json")["projects"][0]))
        self.assertEqual((row["name"], row["migration_approved"]), ("app", False))
        self.assertTrue(Path(row["path"]).is_absolute())
        # An ordinary project can be allowed, so Setup > Settings offers Allow Changes for it.
        self.assertIs(row["protected"], False)

    def test_projects_list_marks_protected(self):
        """A project under a protected folder says so, so the screen offers no Allow Changes that cannot work."""
        project = wp.make_project(self.tmp, {"a": "Save"}, {"de": {}})
        register.add(self.hub, project.root, "app")
        # Protection added after registering (Folders > protected folders, or the PC variable) still counts.
        with mock.patch.dict(os.environ, {"SAROPA_TRANSLATE_PROTECTED": str(project.root)}):
            doc = json.loads(self.cli(projects, "list", "--json")[1])
        self.assertIs(doc["projects"][0]["protected"], True)


class KeysTests(_Temp):
    """``keys list --json``: names and flags, never a value."""

    def keys(self, *argv, store=None) -> tuple[int, str, str]:
        """Run ``keys`` on a temp store with the fake protector."""
        store = store or KeyStore(self.tmp / "keys.dpapi", FakeProtector())

        def no_prompt(_text):
            """A refused command must never reach the hidden prompt."""
            raise AssertionError("prompted")

        out = io.StringIO()
        code, _, err = capture(lambda: cmd_keys.main(list(argv), store=store, prompt=no_prompt, out=out))
        return code, out.getvalue(), err

    def test_empty(self):
        """No stored key and no engine needing one: an empty list."""
        code, out, _ = self.keys("list", "--json")
        self.assertEqual((code, json.loads(out)), (0, []))

    def test_stored_and_needed(self):
        """Stored engines and engines needing a key, sorted, with no value anywhere."""
        store = KeyStore(self.tmp / "keys.dpapi", FakeProtector())
        store.set("deepl", "abcdefgh-1234-secret")
        with mock.patch.object(cmd_keys, "_keyed_engines", return_value={"google", "deepl"}):
            code, out, err = self.keys("list", "--json", store=store)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), fixture("keys-list.ok.json"))
        self.assertNotIn("secret", out + err)

    def test_json_refused_on_other_actions(self):
        """``set`` and ``delete`` refuse --json before any prompt."""
        for action in ("set", "delete"):
            code, out, _ = self.keys(action, "deepl", "--json")
            self.assertEqual((code, out), (cmd_keys.USAGE, ""))

    def test_no_key_store_on_this_system(self):
        """Off Windows there is no default store: exit 1, nothing on stdout."""
        with mock.patch.object(cmd_keys, "default_path", side_effect=cmd_keys.KeyStoreError("not here")):
            code, out, err = capture(lambda: cmd_keys.main(["list", "--json"]))
        self.assertEqual((code, out), (cmd_keys.FAILED, ""))
        self.assertIn("not here", err)


class DaemonStatusTests(_Temp):
    """``daemon status --json`` reads the lock and status files only."""

    def status(self) -> tuple[int, str, str]:
        """Run it against the temp hub."""
        return capture(lambda: cmd_daemon.main(["--settings-dir", str(self.hub), "status", "--json"]))

    def test_stopped_without_files(self):
        """Never run: a normal result."""
        code, out, _ = self.status()
        self.assertEqual((code, json.loads(out)), (0, fixture("daemon-status.stopped.json")))

    def test_running_and_stale_lock(self):
        """This process as the holder is running; a wrong start time is not."""
        folder = service.daemon_folder(self.hub)
        folder.mkdir(parents=True)
        (folder / service.STATUS).write_text(json.dumps({"schema": "jobs.v1"}), encoding="utf-8")
        lock = folder / locks.LOCK_FILE
        lock.write_text(json.dumps({"pid": os.getpid(), "start": locks.process_start_time(os.getpid())}),
                        encoding="utf-8")
        doc = json.loads(self.status()[1])
        self.assertEqual((doc["running"], doc["status"]), (True, {"schema": "jobs.v1"}))
        lock.write_text(json.dumps({"pid": os.getpid(), "start": "0"}), encoding="utf-8")
        self.assertFalse(json.loads(self.status()[1])["running"])

    def test_damaged_status_file(self):
        """A damaged file is exit 1 with nothing on stdout."""
        folder = service.daemon_folder(self.hub)
        folder.mkdir(parents=True)
        (folder / service.STATUS).write_text("{", encoding="utf-8")
        code, out, _ = self.status()
        self.assertEqual((code, out), (cmd_daemon.FAILED, ""))


class CatalogCheckTests(_Temp):
    """``catalog_check --format json``: same verdict and exit codes as the text form."""

    def project(self, de: dict):
        """A two-text project with German."""
        return wp.make_project(self.tmp, {"a": "Open {0}", "b": "Save"}, {"de": de})

    def check(self, project, *argv) -> tuple[int, str, str]:
        """Run the gate in JSON form."""
        return self.cli(catalog_check, str(project.root), "--format", "json", *argv)

    def test_failing_and_missing(self):
        """A broken value and an absent key: exit 1, document with the fixture's fields."""
        code, out, _ = self.check(self.project({"a": "Öffnen"}), "--fail-on-missing")
        doc = json.loads(out)
        want = fixture("catalog-check.failed.json")
        self.assertEqual(code, 1)
        self.assertEqual(set(doc), set(want))
        self.assertEqual(set(doc["failing"][0]), set(want["failing"][0]))
        self.assertEqual(set(doc["missing"][0]), set(want["missing"][0]))
        self.assertEqual((doc["ok"], doc["checked"], doc["counts"]["failing"], doc["counts"]["missing"]),
                         (False, 1, 1, 1))

    def test_init_then_shrink(self):
        """--init-baseline reports what is now on file; stdout is the document only."""
        project = self.project({"a": "Öffnen", "b": "Speichern"})
        # Writing the known-problems list needs an approved project named by its name (hub.write.approval).
        name = wp.approve(self.hub, project)
        # The init backup goes to the temp folder, never the real %LOCALAPPDATA% backup root.
        code, out, _ = self.cli(catalog_check, name, "--format", "json", "--init-baseline",
                                "--backup-root", str(self.tmp / "bk"))
        doc = json.loads(out)
        # init names its Undo run (plan 9.8, catalog-check.v1 contract); the id is generated, so only its form.
        run_id = doc["action"].pop("backup_run")
        self.assertTrue(isinstance(run_id, str) and run_id.startswith("known-problems-"), run_id)
        self.assertEqual((code, doc["ok"], doc["action"]), (0, True, {"type": "init", "count": 1}))
        self.assertEqual(doc["baseline"], {"exists": True, "entries": 1})
        doc = json.loads(self.cli(catalog_check, name, "--format", "json", "--shrink-baseline")[1])
        self.assertEqual(doc["action"], {"type": "shrink", "count": 0})

    def test_cannot_judge_prints_nothing(self):
        """An unknown project is exit 2 with an empty stdout."""
        code, out, _ = self.cli(catalog_check, "no_such_project", "--format", "json")
        self.assertEqual((code, out), (2, ""))


class ManifestTests(_Temp):
    """``manifest --check --json``."""

    def setUp(self):
        """A project with an English and a German ARB file."""
        super().setUp()
        # The manifest's dates come from git, which hub tests may not start.
        dates = mock.patch.object(manifest.arb_manifest, "updated_date", return_value="2026-11-29")
        dates.start()
        self.addCleanup(dates.stop)
        self.project = self.tmp / "app"
        folder = self.project / manifest.arb_manifest.DEFAULT_DIR
        folder.mkdir(parents=True)
        template = self.project / manifest.arb_manifest.DEFAULT_TEMPLATE
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_text(json.dumps({"hello": "Hello"}), encoding="utf-8")
        (folder / "app_de.arb").write_text(json.dumps({"hello": "Hallo"}), encoding="utf-8")

    def test_stale_then_current(self):
        """Stale is exit 1 and writes nothing; after a write it is current, exit 0."""
        code, out, _ = self.cli(manifest, str(self.project), "--check", "--json")
        doc = json.loads(out)
        self.assertEqual(set(doc), set(fixture("manifest-check.stale.json")))
        self.assertEqual((code, doc["stale"], doc["differences"]), (1, True, ["manifest"]))
        # The write needs an approved project named by its name; --check reads the folder as before.
        register.add(self.hub, self.project, "app", hub_config=True)
        register.set_approval(self.hub, "app", True)
        # A write keeps a backup (plan 6b): tests keep it in the temp folder, never the real backup root.
        self.assertEqual(self.cli(manifest, "app", "--backup-root", str(self.project.parent / "backups"))[0], 0)
        code, out, _ = self.cli(manifest, str(self.project), "--check", "--json")
        self.assertEqual((code, json.loads(out)["differences"]), (0, []))

    def test_json_needs_check(self):
        """--json on a write of a folder named by path is refused (no approval) and writes no manifest."""
        code, out, _ = self.cli(manifest, str(self.project), "--json")
        self.assertEqual((code, out), (2, ""))
        self.assertFalse((self.project / manifest.arb_manifest.DEFAULT_DIR / "manifest.json").exists())


class VariantsTests(_Temp):
    """``variants --dry-run --json`` and its progress lines."""

    def setUp(self):
        """US English with one word that British English spells differently."""
        super().setUp()
        self.project = wp.make_project(self.tmp, {"a": "Color", "b": "Save"}, {"en-GB": {}})

    def test_dry_run_document(self):
        """The preview matches the contract and writes nothing."""
        before = (self.project.root / wp.ref("en-GB").path).read_bytes()
        code, out, _ = self.cli(variants, str(self.project.root), "--dry-run", "--json")
        doc = json.loads(out)
        want = fixture("variants-dry.ok.json")
        self.assertEqual(code, 0)
        self.assertEqual(set(doc), set(want))
        self.assertEqual(set(doc["changes"][0]), set(want["changes"][0]))
        # The British spelling is taken from the fixture, which describes the same word.
        self.assertEqual((doc["writes"], doc["changes"][0]["value"], doc["changes_truncated"]),
                         (1, want["changes"][0]["value"], False))
        self.assertEqual((self.project.root / wp.ref("en-GB").path).read_bytes(), before)

    def test_json_real_run_refused_by_gate_still_documents(self):
        """Plan 9.8: a real run with --json prints variants-run.v1; a folder (no approval) writes nothing."""
        code, out, _ = self.cli(variants, str(self.project.root), "--json")
        doc = json.loads(out)
        self.assertEqual((code, doc["schema"], doc["backup_run"], doc["written"]), (2, "variants-run.v1", None, 0))

    def test_write_progress(self):
        """A real run reports plan, then done of total."""
        # A real run writes, so it needs an approved project named by its name (hub.write.approval).
        name = wp.approve(self.hub, self.project)
        with mock.patch.dict(os.environ, {_common.PROGRESS_ENV: _common.PROGRESS_MODE}):
            code, _, err = self.cli(variants, name, "--backup-root", str(self.tmp / "bk"))
        self.assertEqual(code, 0, err)
        records = progress_records(err)
        self.assertEqual([r["step"] for r in records], ["plan", "write", "write"])
        self.assertEqual([(r.get("done"), r.get("total")) for r in records[1:]], [(0, 1), (1, 1)])


class ProgressTests(_Temp):
    """Progress lines of ``audit`` and the translate step of ``run`` (no model)."""

    def test_audit_reads(self):
        """One indeterminate read_locale line; stdout stays the JSON document."""
        project = wp.make_project(self.tmp, {"a": "Save"}, {"de": {}})
        with mock.patch.dict(os.environ, {_common.PROGRESS_ENV: _common.PROGRESS_MODE}):
            code, out, err = self.cli(audit_cli, str(project.root), "--stdout")
        self.assertEqual(code, 0, err)
        json.loads(out)
        records = progress_records(err)
        self.assertEqual([r["step"] for r in records], ["read_locale"])
        self.assertNotIn("total", records[0])

    def test_item_reporter_counts_one_run(self):
        """Starts at 0 of total and counts every finished string, naming its language."""
        item = mock.Mock(key="a", locale="de")
        with mock.patch.dict(os.environ, {_common.PROGRESS_ENV: _common.PROGRESS_MODE}):
            def go():
                """Drive the reporter as run_models does."""
                report = run_cli._item_reporter(2)
                report(None)
                report(item, "written")
                report(item, "parked")
                return 0

            _, _, err = capture(go)
        records = progress_records(err)
        self.assertEqual([(r["step"], r["done"], r["total"]) for r in records],
                         [("translate", 0, 2), ("translate", 1, 2), ("translate", 2, 2)])
        self.assertEqual(records[-1]["item"], "de")

    def test_item_reporter_names_text_and_run(self):
        """W7: each line names the finished text's ID and the backup run; a preview (no run id) names no run."""
        item = mock.Mock(key="appTitle", locale="de")
        with mock.patch.dict(os.environ, {_common.PROGRESS_ENV: _common.PROGRESS_MODE}):
            def go():
                """One run with a backup id, then one without (a preview)."""
                report = run_cli._item_reporter(1, {"de": 1}, "run-20261204T000000Z-abc")
                report(None)
                report(item, "written")
                run_cli._item_reporter(1)(item, "written")
                return 0

            _, _, err = capture(go)
        records = progress_records(err)
        # The starting line has no text yet; every line of the real run names its backup run.
        self.assertNotIn("key", records[0])
        self.assertEqual([r.get("run") for r in records[:2]], ["run-20261204T000000Z-abc"] * 2)
        self.assertEqual(records[1]["key"], "appTitle")
        self.assertNotIn("run", records[2])

    def test_silent_without_the_variable(self):
        """A person at a console sees no machine lines."""
        project = wp.make_project(self.tmp, {"a": "Save"}, {"de": {}})
        with mock.patch.dict(os.environ, {_common.PROGRESS_ENV: ""}):
            err = self.cli(audit_cli, str(project.root), "--stdout")[2]
        self.assertEqual(progress_records(err), [])


class ProfileStorageTests(_Temp):
    """``profile_storage --json`` on a temp folder with the smallest test."""

    def test_report_on_stdout(self):
        """The saved report plus saved_to, and nothing else on stdout."""
        folder, out_file = self.tmp / "probe", self.tmp / "report.json"
        folder.mkdir()
        argv = [str(folder), "--json", "--size-mib", "1", "--random-reads", "4", "--fsync-writes", "2",
                "--out", str(out_file)]
        # Fix: platform.platform() asks Windows Management Instrumentation and, when that is
        # busy (many test files at once), runs "ver", which _hub_env blocks; the test then
        # failed depending on machine load. The platform text is not under test here.
        with mock.patch.object(storage, "_platform_text", return_value="TestOS-1.0"):
            code, out, err = capture(lambda: storage.main(argv))
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        saved_to = doc.pop("saved_to")
        self.assertEqual(Path(saved_to), out_file.resolve())
        self.assertEqual(doc, json.loads(out_file.read_text(encoding="utf-8")))
        self.assertEqual(storage.validate_report(doc), [])

    def test_json_needs_folders(self):
        """No folders or a drive list: exit 2 and an empty stdout."""
        for argv in (["--json"], ["--json", "--list"], ["--json", "--dry-run"]):
            code, out, _ = capture(lambda argv=argv: storage.main(argv))
            self.assertEqual((code, out), (2, ""), argv)

    def test_dry_run_document_writes_nothing(self):
        """``--dry-run --json`` names each folder and the size, and creates no file."""
        folder, missing, out_file = self.tmp / "probe", self.tmp / "gone", self.tmp / "report.json"
        folder.mkdir()
        argv = [str(folder), str(missing), "--dry-run", "--json", "--size-mib", "1", "--out", str(out_file)]
        code, out, err = capture(lambda: storage.main(argv))
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        preview = fixture("profile-storage.preview.json")
        self.assertEqual(set(doc), set(preview))
        self.assertEqual(set(doc["settings"]), set(preview["settings"]))
        self.assertTrue(doc["dry_run"])
        self.assertEqual(doc["settings"]["size_mib"], 1)
        self.assertEqual(["skipped" in c for c in doc["candidates"]], [False, True])
        self.assertEqual(list(folder.iterdir()), [])
        self.assertFalse(out_file.exists())
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
