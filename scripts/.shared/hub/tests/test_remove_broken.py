"""Always remove broken translations, and the removal ledger (contract C12 points 1-2, owner ruling 2026-12-13).

Why these tests: by default only the owner's click removes a failed value; the shared setting
``always_remove_broken`` (default off) removes values failing a hard check on detection. Every removal,
by click or by the setting, must be counted per text and language so a repeat can be seen. The tests pin:
the setting off writes nothing; on, it removes only translated or failed values (never approved or
protected ones), keeps the bad text in history, needs changes allowed; and the ledger counts clicks and
setting removals, ignores undone ones and marks repeats.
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
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub import cli, project_config  # noqa: E402
from hub.audit import levels as lvl  # noqa: E402
from hub.memory import LevelStore, ProtectedStore, StringId  # noqa: E402
from hub.memory import levels as lv  # noqa: E402
from hub.memory import removals as rm  # noqa: E402
from hub.settings import catalog, fields  # noqa: E402

SEEDED = _hub_env.fixture_dir("audit") / "seeded"
DE = "lib/l10n/app_de.arb"
FR = "lib/l10n/app_fr.arb"


class _Project(unittest.TestCase):
    """A writable copy of the seeded fixture (greeting/de and title/fr fail a hard check)."""

    approved = True

    def setUp(self):
        """Copy the fixture and register it in a temp hub folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_remove_broken_")
        self.hub = Path(self._tmp.name) / "hub"
        self.hub.mkdir()
        self.root = Path(self._tmp.name) / "seeded"
        shutil.copytree(SEEDED, self.root)
        (self.hub / "registry.json").write_text(json.dumps({"schema": "registry.v1", "projects": {
            "seeded_app": {"path": str(self.root), "migration_approved": self.approved}}}), encoding="utf-8")

    def tearDown(self):
        """Remove the temp folders."""
        self._tmp.cleanup()

    def setting(self, value) -> None:
        """Save the shared setting as *value* (any JSON value, to test the fail-closed read)."""
        folder = self.hub / "settings"
        folder.mkdir(exist_ok=True)
        (folder / "shared.json").write_text(json.dumps({"schema": "settings.v1", "shared": {rm.SETTING: value}}),
                                            encoding="utf-8")

    def cli(self, *argv: str) -> tuple[int, str, str]:
        """``levels ...`` against the copy, in English."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["--ui-locale", "en", "--settings-dir", str(self.hub), "levels", *argv])
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def file(self, path: str) -> dict:
        """One language file of the copy."""
        return json.loads((self.root / path).read_text(encoding="utf-8"))

    def records(self) -> list[dict]:
        """The level history of the copy."""
        return LevelStore.for_project(self.root).records()


class SettingTests(_Project):
    """The setting: off by default, read fail-closed, in the C15 fields and the catalog."""

    def test_default_off_and_fail_closed(self):
        """No file, a string "true" or 1 is off; only boolean true is on."""
        self.assertFalse(rm.enabled(self.hub))
        for value in ("true", 1, None):
            with self.subTest(value=value):
                self.setting(value)
                self.assertFalse(rm.enabled(self.hub))
        self.setting(True)
        self.assertTrue(rm.enabled(self.hub))

    def test_catalog_row_and_field(self):
        """B62 is a shared toggle in its own Settings group, default off, confirming before it turns on."""
        self.assertEqual(fields.default(fields.SHARED, rm.SETTING), False)
        row = next(r for r in catalog.rows() if r.id == "B62")
        self.assertEqual((row.store, row.path, row.control, row.default, row.confirm, row.group),
                         (catalog.STORE_SHARED, rm.SETTING, catalog.CONTROL_TOGGLE, False, "always_remove_broken",
                          "broken_texts"))
        self.assertEqual(row.set_path, f"shared.{rm.SETTING}")
        self.assertIn("broken_texts", [g.id for g in catalog.GROUPS])


class RemoveBrokenTests(_Project):
    """``levels remove-broken``."""

    def test_off_writes_nothing(self):
        """With the setting off the command says so and leaves files and history alone."""
        before = self.file(DE)
        code, out, _ = self.cli("remove-broken", "seeded_app", "--apply", "--json")
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertEqual((doc["enabled"], doc["removed"], doc["applied"]), (False, 0, False))
        self.assertEqual(self.file(DE), before)
        self.assertEqual(self.records(), [])

    def test_dry_run_counts_only(self):
        """Without --apply the broken values are counted, nothing is written."""
        self.setting(True)
        code, out, _ = self.cli("remove-broken", "seeded_app", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["found"], 2)
        self.assertEqual(self.records(), [])

    def test_on_removes_broken_values(self):
        """Each broken value leaves its file; fail then remove_failed, bad text kept, one setting action id."""
        self.setting(True)
        bad = self.file(DE)["greeting"]
        code, out, err = self.cli("remove-broken", "seeded_app", "--apply", "--json",
                                  "--backup-root", str(self.hub / "backups"))
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual((doc["removed"], doc["refused"]), (2, []))
        self.assertNotIn("greeting", self.file(DE))
        self.assertNotIn("title", self.file(FR))
        recs = [r for r in self.records() if (r["key"], r["locale"]) == ("greeting", "de")]
        self.assertEqual([r["action"] for r in recs], [lv.FAIL, lv.REMOVE_FAILED])
        self.assertEqual(recs[0]["finding_id"], "parity.count")
        self.assertEqual(recs[1]["value_before"], bad)
        self.assertTrue(all(rm.by_setting(r) for r in self.records()))
        # The app shows US English there now: the level list reads it as failed with no value (removed).
        row = next(r for r in lvl.collect(self.root, project_config.load(self.root))
                   if (r.key, r.locale) == ("greeting", "de"))
        self.assertIsNone(row.value)

    def test_protected_and_approved_are_left(self):
        """A protected value is never removed by the setting; the JSON says why it was left."""
        self.setting(True)
        sid = StringId(DE, "greeting", "de")
        ProtectedStore.for_project(self.root).protect(sid, self.file(DE)["greeting"], "manual", "owner")
        code, out, err = self.cli("remove-broken", "seeded_app", "--apply", "--json",
                                  "--backup-root", str(self.hub / "backups"))
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertEqual(doc["removed"], 1)
        self.assertEqual([(i["key"], i["code"]) for i in doc["left"]], [("greeting", "left")])
        self.assertIn("greeting", self.file(DE))

    def test_needs_changes_allowed(self):
        """A project whose changes are not allowed is refused, nothing is written."""
        self.setting(True)
        (self.hub / "registry.json").write_text(json.dumps({"schema": "registry.v1", "projects": {
            "seeded_app": {"path": str(self.root), "migration_approved": False}}}), encoding="utf-8")
        before = self.file(DE)
        code, out, _ = self.cli("remove-broken", "seeded_app", "--apply", "--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["removed"], 0)
        self.assertEqual(self.file(DE), before)
        self.assertEqual(self.records(), [])


class LedgerTests(_Project):
    """The removal ledger: clicks and the setting, per text and language, repeats, undo."""

    def test_click_and_setting_are_counted(self):
        """A click's clear and two setting removals of one text: count 3, two by the setting, a repeat."""
        sid = StringId(FR, "title", "fr")
        store = LevelStore.for_project(self.root)
        click = store.transition(sid, lv.CLEAR, "owner", "owner", reason="r", value_before="x", initial="translated")
        for n in range(2):
            store.transition(sid, lv.WRITE, "engine", "e", value_before=None, value_after=f"v{n}")
            store.transition(sid, lv.FAIL, "validator", "v", reason="r", finding_id="residue.qmark,parity.count",
                             action_id=rm.SETTING_ACTION_PREFIX + str(n))
            store.transition(sid, lv.REMOVE_FAILED, "owner", "owner", reason="r", finding_id="residue.qmark",
                             value_before=f"v{n}", keep_text=True, action_id=rm.SETTING_ACTION_PREFIX + str(n))
        (entry,) = rm.of_project(self.root)
        self.assertEqual((entry.count, entry.by_setting, entry.repeat, entry.last_value), (3, 2, True, "v1"))
        self.assertEqual(entry.checks, ("residue.qmark",))
        self.assertEqual(entry.as_dict()["help"], list(rm.HELP))
        self.assertIsNotNone(click["id"])

    def test_reject_is_counted(self):
        """A rejected meaning (C12 point 3) is a removal of its own kind in the ledger."""
        sid = StringId(FR, "title", "fr")
        store = LevelStore.for_project(self.root)
        store.transition(sid, lv.REJECT, "owner", "owner", reason="wrong meaning", value_before="x",
                         initial="translated")
        (entry,) = rm.of_project(self.root)
        self.assertEqual((entry.count, entry.rejected, entry.by_setting), (1, 1, 0))

    def test_undone_removal_is_not_counted(self):
        """A removal the owner undid is no removal."""
        sid = StringId(FR, "title", "fr")
        store = LevelStore.for_project(self.root)
        rec = store.transition(sid, lv.CLEAR, "owner", "owner", reason="r", value_before="x", initial="translated")
        store.undo(rec["id"], "owner", "undo")
        self.assertEqual(rm.of_project(self.root), [])

    def test_removals_command(self):
        """``levels removals`` lists the ledger as JSON; --repeats keeps only repeats."""
        self.setting(True)
        self.assertEqual(self.cli("remove-broken", "seeded_app", "--apply",
                                  "--backup-root", str(self.hub / "backups"))[0], 0)
        code, out, _ = self.cli("removals", "seeded_app", "--format", "json")
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertEqual(sorted((r["key"], r["locale"], r["count"], r["by_setting"]) for r in doc["removals"]),
                         [("greeting", "de", 1, 1), ("title", "fr", 1, 1)])
        code, out, _ = self.cli("removals", "seeded_app", "--repeats", "--format", "json")
        self.assertEqual(json.loads(out)["removals"], [])


class ProjectCheckTests(_Project):
    """The project check carries the ledger (project-check.v1 ``removals``) and each row's ``removed``."""

    def check(self) -> dict:
        """One project check of the copy, as the screens read it."""
        from hub import health  # noqa: PLC0415

        return health.run(self.root, self.hub, generated_at="2026-12-13T00:00:00Z").doc

    def test_block_and_rows(self):
        """Nothing removed: an empty block; after a removal and a new break, the row says it was removed."""
        doc = self.check()
        self.assertEqual((doc["removals"]["texts"], doc["removals"]["always_remove"], doc["removals"]["auto_ready"]),
                         (0, False, False))
        self.assertTrue(all(p.get("removed") is None for p in doc["problems"]))
        self.setting(True)
        self.assertEqual(self.cli("remove-broken", "seeded_app", "--apply",
                                  "--backup-root", str(self.hub / "backups"))[0], 0)
        doc = self.check()
        block = doc["removals"]
        self.assertEqual((block["texts"], block["removals"], block["by_setting"], block["always_remove"]), (2, 2, 2, True))
        self.assertEqual(sorted((r["key"], r["locale"]) for r in block["rows"]), [("greeting", "de"), ("title", "fr")])
        # The removed texts are missing rows now, each saying it was removed once.
        removed = [p for p in doc["problems"] if p["removed"]]
        self.assertEqual(sorted((p["key"], p["locale"], p["severity"], p["removed"]["count"]) for p in removed),
                         [("greeting", "de", "missing", 1), ("title", "fr", "missing", 1)])

    def test_auto_ready_needs_changes_allowed(self):
        """auto_ready: the setting on and changes allowed; with changes not allowed it stays false."""
        self.setting(True)
        self.check()  # the check registers the folder under its name
        ready = self.check()["removals"]["auto_ready"]
        (self.hub / "registry.json").write_text(json.dumps({"schema": "registry.v1", "projects": {
            "seeded_app": {"path": str(self.root), "migration_approved": False}}}), encoding="utf-8")
        self.assertFalse(self.check()["removals"]["auto_ready"])
        self.assertTrue(ready)


if __name__ == "__main__":
    unittest.main()
