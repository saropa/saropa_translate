"""Translation memory settings and validation (WS12 task 8, owner guidance R32, D20, D21).

Why these tests: the database location, the export repository and
cross-project reuse are user settings with stated defaults, edited through
the C15 settings library. These tests pin the defaults and their order
(setting, ``storage.tm``, ``storage.cache``, hub folder), the shape checks,
the reuse mode per project and locale, and the plan 7.6 rule: a changed
location never leads to an empty database where one is expected. All on
temp hub folders; no database is created by any of it.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import datetime  # noqa: E402
import json  # noqa: E402
import sqlite3  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import settings  # noqa: E402
from hub.memory import tm_settings as ts  # noqa: E402

SEEDED = _hub_env.fixture_dir("audit") / "seeded"
NOW = datetime.datetime(2026, 12, 1, 10, 0, 0, tzinfo=datetime.timezone.utc)


class _Hub(unittest.TestCase):
    """A temp hub folder with one approved and one unapproved project, plus a data folder."""

    def setUp(self):
        """Hub folder and a separate folder for databases."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_tm_settings_test_")
        self.root = Path(self._tmp.name) / "hub"
        self.data = Path(self._tmp.name) / "data"
        self.root.mkdir()
        self.data.mkdir()
        registry = {"schema": "registry.v1", "projects": {
            "seeded_app": {"path": str(SEEDED), "migration_approved": True},
            "locked_app": {"path": str(SEEDED)}}}
        (self.root / "registry.json").write_text(json.dumps(registry), encoding="utf-8")

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def change(self, path: str, value, scope: str = "shared") -> settings.ChangeResult:
        """Apply one change request."""
        return settings.apply_change({"scope": scope, "path": path, "value": value, "reason": "test"},
                                     self.root, actor="test", now=NOW)

    def database(self, path: Path) -> Path:
        """A real SQLite file at *path*."""
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path)
        conn.execute("PRAGMA user_version = 1")
        conn.execute("CREATE TABLE t (x)")
        conn.commit()
        conn.close()
        return path

    def manifest(self, database: Path) -> None:
        """The manifest the service writes after it opened *database*."""
        ts.manifest_file(self.root).write_text(json.dumps({
            "schema": ts.MANIFEST_SCHEMA, "database": str(database), "rows": {"translations": 10},
            "user_version": 1}), encoding="utf-8")

    def files(self) -> list[str]:
        """Every file under the temp folder (proves what was written)."""
        base = Path(self._tmp.name)
        return sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())


class DefaultTests(_Hub):
    """Defaults in the view and in resolution."""

    def test_view_defaults(self):
        """shared.tm has both paths null; every project shares exact hits."""
        view = settings.view(self.root)
        self.assertEqual(view["shared"]["tm"], {"database": None, "export_repo": None})
        for project in view["projects"]:
            self.assertEqual(project["settings"]["tm"], {"share": "exact", "locales": {}})

    def test_resolve_order(self):
        """Setting, then storage.tm, then storage.cache, then the hub folder."""
        base = ts.resolve(self.root, {})
        self.assertEqual(base.database, self.root / "tm.sqlite")
        self.assertEqual(base.database_source, ts.SOURCE_HUB_FOLDER)
        cache = ts.resolve(self.root, {"storage": {"cache": str(self.data / "cache")}})
        self.assertEqual(cache.database, self.data / "cache" / "tm.sqlite")
        self.assertEqual(cache.database_source, ts.SOURCE_STORAGE_CACHE)
        role = ts.resolve(self.root, {"storage": {"cache": str(self.data / "cache"), "tm": str(self.data / "tm")}})
        self.assertEqual(role.database, self.data / "tm" / "tm.sqlite")
        explicit = ts.resolve(self.root, {"storage": {"tm": str(self.data / "tm")},
                                          "tm": {"database": str(self.data / "mine.sqlite")}})
        self.assertEqual(explicit.database, self.data / "mine.sqlite")
        self.assertEqual(explicit.database_source, ts.SOURCE_SETTING)

    def test_export_default_next_to_hub_repo(self):
        """D20 default: saropa_translate_data beside the hub repository."""
        paths = ts.resolve(self.root, {})
        self.assertEqual(paths.export_repo, ts.HUB_REPO.parent / "saropa_translate_data")
        self.assertEqual(paths.export_source, ts.SOURCE_NEXT_TO_HUB)

    def test_hub_folder_default_is_localappdata(self):
        """The hub folder is %LOCALAPPDATA%\\saropa-translate, so the default is tm.sqlite there."""
        from hub.settings import paths  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415
        with mock.patch.dict("os.environ", {"LOCALAPPDATA": str(self.data), paths.SETTINGS_ENV: ""}):
            self.assertEqual(ts.resolve(paths.hub_root(), {}).database,
                             self.data / "saropa-translate" / "tm.sqlite")

    def test_describe_reads_only(self):
        """describe reports a new location on a fresh machine and writes nothing."""
        before = self.files()
        found = ts.describe(self.root, {})
        self.assertEqual(found["location"]["state"], ts.NEW)
        self.assertEqual(self.files(), before)


class ShapeTests(_Hub):
    """Shape checks through the settings library (nothing written when invalid)."""

    def assert_invalid(self, path: str, value, scope: str = "shared"):
        """The change is invalid and the folder is unchanged."""
        before = self.files()
        result = self.change(path, value, scope)
        self.assertEqual(result.status, settings.INVALID, result.problems)
        self.assertEqual(self.files(), before)
        return result

    def test_shared_shapes(self):
        """Relative paths, unknown keys, non-text, paths inside the hub repository."""
        self.assert_invalid("shared.tm.database", "tm.sqlite")
        self.assert_invalid("shared.tm.export_repo", "data")
        self.assert_invalid("shared.tm", {"databse": str(self.data / "x.sqlite")})
        self.assert_invalid("shared.tm.database", 5)
        self.assert_invalid("shared.tm.export_repo", str(ts.HUB_REPO / "export"))
        self.assert_invalid("shared.tm.database", str(ts.HUB_REPO / "tm.sqlite"))

    def test_windows_paths_accepted_as_absolute(self):
        """D:\\ and UNC paths are absolute; only the shape is checked here."""
        self.assertEqual(ts.check_shared({"export_repo": "D:\\src\\saropa_translate_data"}, "shared.tm"), [])
        self.assertEqual(ts.check_shared({"export_repo": "\\\\nas\\share\\tm_data"}, "shared.tm"), [])
        self.assertTrue(ts.check_shared({"export_repo": "src\\data"}, "shared.tm"))

    def test_project_shapes(self):
        """Unknown modes, bad tags, US English, duplicate tags, unknown keys."""
        scope = "project:seeded_app"
        self.assert_invalid("settings.tm.share", "fuzzy", scope)
        self.assert_invalid("settings.tm.locales", {"de!": "off"}, scope)
        self.assert_invalid("settings.tm.locales", {"en": "off"}, scope)
        self.assert_invalid("settings.tm.locales", {"de": "off", "DE": "exact"}, scope)
        self.assert_invalid("settings.tm.locales", {"de": True}, scope)
        self.assert_invalid("settings.tm", {"share": "exact", "shared": True}, scope)


class ReuseSettingTests(_Hub):
    """Cross-project reuse per project and locale (D21)."""

    def test_approved_project_change_applies(self):
        """An approved project gets its locale override written and shown."""
        result = self.change("settings.tm.locales", {"ja": "off"}, "project:seeded_app")
        self.assertEqual(result.status, settings.APPLIED, result.problems)
        tm = {p["name"]: p for p in settings.view(self.root)["projects"]}["seeded_app"]["settings"]["tm"]
        self.assertEqual(tm, {"share": "exact", "locales": {"ja": "off"}})
        self.assertEqual(ts.reuse_mode(tm, "JA"), "off")
        self.assertEqual(ts.reuse_mode(tm, "de"), "exact")

    def test_unapproved_project_gets_change_set(self):
        """A project without migration approval is not written (ruling D30)."""
        result = self.change("settings.tm.share", "off", "project:locked_app")
        self.assertEqual(result.status, settings.CHANGE_SET)

    def test_reuse_mode_fallbacks(self):
        """Missing or damaged sections fall back to exact; share off applies to every locale."""
        self.assertEqual(ts.reuse_mode(None, "de"), "exact")
        self.assertEqual(ts.reuse_mode({"share": "off"}, "de"), "off")
        self.assertEqual(ts.reuse_mode({"share": "off", "locales": {"de": "exact"}}, "de"), "exact")


class LocationGuardTests(_Hub):
    """Plan 7.6: a changed location never creates an empty database over an expected one."""

    def test_fresh_machine_allows_new_location(self):
        """No manifest: nothing is expected, so a new path is allowed (the service may create it)."""
        target = self.data / "new" / "tm.sqlite"
        result = self.change("shared.tm.database", str(target))
        self.assertEqual(result.status, settings.APPLIED, result.problems)
        self.assertFalse(target.exists())
        self.assertEqual(ts.check_location(self.root, target).state, ts.NEW)

    def test_move_without_copy_is_refused(self):
        """A database is expected: pointing at an empty place is refused and nothing is written."""
        old = self.database(self.root / "tm.sqlite")
        self.manifest(old)
        before = self.files()
        result = self.change("shared.tm.database", str(self.data / "tm.sqlite"))
        self.assertEqual(result.status, settings.INVALID)
        self.assertIn("copy or move", result.problems[0])
        self.assertEqual(self.files(), before)

    def test_move_after_copy_is_allowed(self):
        """Once the file is at the new place, the change applies."""
        old = self.database(self.root / "tm.sqlite")
        self.manifest(old)
        new = self.database(self.data / "tm.sqlite")
        result = self.change("shared.tm.database", str(new))
        self.assertEqual(result.status, settings.APPLIED, result.problems)
        self.assertEqual(ts.describe(self.root, settings.view(self.root)["shared"])["location"]["state"], ts.READY)

    def test_storage_cache_change_is_guarded_too(self):
        """Applying the drive profile's cache folder moves the default database: the same rule holds."""
        self.manifest(self.database(self.root / "tm.sqlite"))
        result = self.change("shared.storage.cache", str(self.data / "cache"))
        self.assertEqual(result.status, settings.INVALID)
        self.assertTrue(result.problems[0].startswith("shared.tm.database:"))

    def test_storage_change_that_keeps_location_is_free(self):
        """A storage change that does not move the database (explicit setting) is not checked."""
        db = self.database(self.data / "tm.sqlite")
        self.manifest(db)
        self.assertEqual(self.change("shared.tm.database", str(db)).status, settings.APPLIED)
        self.assertEqual(self.change("shared.storage.cache", str(self.data / "cache")).status, settings.APPLIED)

    def test_expected_database_missing_everywhere(self):
        """The manifest's database is gone and the new place is empty: refused, restore first."""
        self.manifest(self.root / "tm.sqlite")
        result = self.change("shared.tm.database", str(self.data / "tm.sqlite"))
        self.assertEqual(result.status, settings.INVALID)
        self.assertIn("restore", result.problems[0])

    def test_non_sqlite_file_is_refused(self):
        """A file that is not a database is never taken over."""
        target = self.data / "notes.sqlite"
        target.write_text("notes", encoding="utf-8")
        result = self.change("shared.tm.database", str(target))
        self.assertEqual(result.status, settings.INVALID)
        self.assertEqual(target.read_text(encoding="utf-8"), "notes")

    def test_folder_is_refused(self):
        """The setting names a file, not a folder."""
        self.assertEqual(self.change("shared.tm.database", str(self.data)).status, settings.INVALID)

    def test_damaged_manifest_refuses(self):
        """A damaged manifest stops the change instead of being read as 'nothing expected'."""
        ts.manifest_file(self.root).write_text("{broken", encoding="utf-8")
        result = self.change("shared.tm.database", str(self.data / "tm.sqlite"))
        self.assertEqual(result.status, settings.INVALID)
        with self.assertRaises(ts.TmSettingsError):
            ts.read_manifest(self.root)
        ts.manifest_file(self.root).write_text(json.dumps({"schema": "x", "database": "y"}), encoding="utf-8")
        with self.assertRaises(ts.TmSettingsError):
            ts.read_manifest(self.root)

    def test_reset_to_default_is_guarded(self):
        """Null (back to the default) is a move too, and is checked the same way."""
        db = self.database(self.data / "tm.sqlite")
        self.manifest(db)
        self.assertEqual(self.change("shared.tm.database", str(db)).status, settings.APPLIED)
        result = self.change("shared.tm.database", None)
        self.assertEqual(result.status, settings.INVALID)


if __name__ == "__main__":
    unittest.main()
