"""The old Ollama app's settings.json: named in the warning, protected like the other sources, fixed on click.

Why: on the owner's PC the User variable, the app's Model location and the server all used F:, yet
Setup kept warning that D:\\Ollama\\models was "named by an OLLAMA_MODELS variable or by Ollama
Settings > Model location". Only the old app's settings.json (modelLocation) named D:, and nothing
on the card changed that file, so the warning could not be cleared. These tests check that the
warning names the file, that delete protection agrees with it, and that Update Old Ollama Settings
backs the file up and changes only that one entry. Every file is a temp file: the real settings
file, the real registry and the real cache are never touched.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hub.l10n import Localizer  # noqa: E402
from hub.pc_profile import active_store, legacy_settings  # noqa: E402
from hub.pc_profile.gaps import configured_stores, find_gaps  # noqa: E402
from hub.setup import FIXABLE, SetupContext, apply, check_all, find_item, read_log  # noqa: E402
from hub.setup.items import OK, UPDATE_LEGACY_SETTINGS  # noqa: E402

FIX = _hub_env.fixture_dir("setup")
ITEM = "ollama.store_conflict"


class _Temp(unittest.TestCase):
    """A temp folder with two model folders and an old settings file naming the unused one."""

    def setUp(self):
        """In use: <tmp>/F; left over: <tmp>/D; settings.json names D (the owner's layout)."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.used = self.root / "F"
        self.old = self.root / "D"
        for folder in (self.used, self.old):
            folder.mkdir()
        self.file = self.root / "Roaming" / "Ollama" / "settings.json"
        self.file.parent.mkdir(parents=True)
        # The real file's shape: one key, Windows line endings, no final newline.
        self.file.write_bytes(json.dumps({"modelLocation": str(self.old)}, indent=2)
                              .replace("\n", "\r\n").encode("utf-8"))

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def profile(self) -> dict:
        """The OK fixture as the owner's PC reads: every setting on F, only the old file on D."""
        profile = json.loads((FIX / "profile_ok.json").read_text(encoding="utf-8"))
        used, old = str(self.used), str(self.old)
        profile["environment"]["user"]["OLLAMA_MODELS"] = used
        # A stale process copy naming D (VS Code's environment); it must not count as a source.
        profile["environment"]["process"]["OLLAMA_MODELS"] = old
        profile["ollama_settings"]["app"]["models"] = used
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = used
        profile["ollama_settings"]["legacy_path"] = str(self.file)
        profile["ollama_settings"]["legacy_model_location"] = legacy_settings.read_location(self.file)
        profile["model_store"]["active_path"] = used
        profile["model_store"]["stores"] = [
            {"path": used, "active": True, "exists": True,
             "models": [{"name": "fake-model:7b", "weight_blobs_present": True}]},
            {"path": old, "active": False, "exists": True,
             "models": [{"name": "old-model:7b", "weight_blobs_present": True}]}]
        return profile


class LegacyFileTests(_Temp):
    """Reading, backing up and writing the file."""

    def test_read_location(self):
        """The folder the file names; None for no file or a damaged one."""
        self.assertEqual(legacy_settings.read_location(self.file), str(self.old))
        self.assertIsNone(legacy_settings.read_location(self.root / "none.json"))
        bad = self.root / "bad.json"
        bad.write_text("{", encoding="utf-8")
        self.assertIsNone(legacy_settings.read_location(bad))

    def test_write_keeps_other_keys_line_endings_and_backup(self):
        """One value changes; other keys, CRLF and the missing final newline stay; the backup is the old bytes."""
        self.file.write_bytes(b'{\r\n  "modelLocation": "X",\r\n  "other": 1\r\n}')
        before = self.file.read_bytes()
        backup = legacy_settings.write_location(self.file, str(self.used))
        self.assertEqual(backup.name, "settings.json.bak")
        self.assertEqual(backup.read_bytes(), before)
        after = self.file.read_bytes()
        self.assertIn(b"\r\n", after)
        self.assertFalse(after.endswith(b"\n"))
        self.assertEqual(json.loads(after), {"modelLocation": str(self.used), "other": 1})

    def test_backup_never_overwritten(self):
        """An existing .bak stays; the next free numbered name is used, and a taken promised name is refused."""
        (self.file.parent / "settings.json.bak").write_text("earlier", encoding="utf-8")
        self.assertEqual(legacy_settings.backup_path(self.file).name, "settings.json.bak2")
        with self.assertRaises(FileExistsError):
            legacy_settings.write_location(self.file, "Y", backup=self.file.parent / "settings.json.bak")
        self.assertEqual((self.file.parent / "settings.json.bak").read_text(encoding="utf-8"), "earlier")

    def test_non_object_refused(self):
        """A file that is not a JSON object is left alone (rewriting it would lose what it holds)."""
        self.file.write_text("[1]", encoding="utf-8")
        with self.assertRaises(ValueError):
            legacy_settings.write_location(self.file, "Y")
        self.assertEqual(self.file.read_text(encoding="utf-8"), "[1]")


class WarningAndProtectionTests(_Temp):
    """The warning names the file, and Delete protects exactly what the warning protects."""

    def test_warning_names_the_old_file_not_the_variables(self):
        """The advice names the settings file with its path; no variable or app setting is blamed."""
        gap = next(g for g in find_gaps(self.profile(), translate=Localizer(locale="en", read_os=False).t)
                   if g["gap_id"] == "store.multiple")
        self.assertEqual(gap["severity"], "warning")
        self.assertIn(str(self.file), gap["fix"])
        self.assertIn("modelLocation", gap["fix"])
        self.assertNotIn("OLLAMA_MODELS variable", gap["fix"])
        self.assertNotIn("Model location", gap["fix"].replace("modelLocation", ""))

    def test_protection_agrees_with_the_warning(self):
        """all_named (Delete's protection) and configured_stores (the warning) both name D through the file."""
        env = {"OLLAMA_MODELS": str(self.old)}
        files = (self.root / "none.db", self.root / "none.log")
        scopes = {"user": {"OLLAMA_MODELS": str(self.used)}, "machine": {}}
        named = active_store.all_named(env=env, files=files, scopes=scopes, legacy=self.file)
        self.assertIn(str(self.old), named)
        self.assertIn(str(self.old), configured_stores(self.profile()))
        # Without the file neither names D: the stale process copy does not count for either.
        self.assertNotIn(str(self.old), active_store.all_named(env=env, files=files, scopes=scopes))


class FixTests(_Temp):
    """Update Old Ollama Settings on the store-conflict card."""

    def ctx(self) -> SetupContext:
        """No variable writer is needed: the User variable already names the store in use."""
        return SetupContext(localizer=Localizer(locale="en", read_os=False), platform_name="windows",
                            log_path=self.root / "logs" / "setup_fixes.jsonl")

    def settings(self) -> dict:
        """Hub folders in the temp root."""
        return {"paths": {"root": str(self.root)}, "model": {"tag": "fake-model:7b"}}

    def test_card_offers_the_file_update_with_backup_preview(self):
        """The card's fix is the file update; the preview names the file, both folders and the backup."""
        item = find_item(check_all(self.profile(), self.settings(), self.ctx()), ITEM)
        self.assertEqual(item.state, FIXABLE)
        self.assertEqual(item.fix_kind, UPDATE_LEGACY_SETTINGS)
        text = " ".join(item.preview)
        for part in (str(self.file), str(self.old), str(self.used), "settings.json.bak"):
            self.assertIn(part, text)

    def test_apply_updates_the_file_and_clears_the_warning(self):
        """A click backs up, writes F, logs it; the next check shows the leftover as information, no warning."""
        profile = self.profile()
        result = apply(ITEM, "click", profile=profile, settings=self.settings(), context=self.ctx())
        self.assertTrue(result.applied, result.reason)
        self.assertEqual(legacy_settings.read_location(self.file), str(self.used))
        self.assertTrue((self.file.parent / "settings.json.bak").is_file())
        self.assertEqual(read_log(self.root / "logs" / "setup_fixes.jsonl")[-1]["fix_kind"], UPDATE_LEGACY_SETTINGS)
        # The next profile reads the updated file.
        profile["ollama_settings"]["legacy_model_location"] = legacy_settings.read_location(self.file)
        items = check_all(profile, self.settings(), self.ctx())
        self.assertIsNone(find_item(items, ITEM))
        self.assertEqual(find_item(items, "store.leftover").state, OK)

    def test_unconfirmed_click_changes_nothing(self):
        """No confirmation, no change: the file keeps D."""
        apply(ITEM, "agent", profile=self.profile(), settings=self.settings(), context=self.ctx())
        self.assertEqual(legacy_settings.read_location(self.file), str(self.old))

    def test_not_offered_off_windows(self):
        """Only the Windows app wrote the file; another platform never gets this button."""
        ctx = self.ctx()
        ctx.platform_name = "macos"
        item = find_item(check_all(self.profile(), self.settings(), ctx), ITEM)
        self.assertNotEqual(getattr(item, "fix_kind", None), UPDATE_LEGACY_SETTINGS)


if __name__ == "__main__":
    unittest.main()
