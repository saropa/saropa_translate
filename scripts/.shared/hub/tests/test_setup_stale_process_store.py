"""A stale process copy of OLLAMA_MODELS and a leftover store raise no warning (owner's PC case).

Owner PC: the User variable, the Ollama app's Model location and the running server all name the
fast drive; this program's own process copy still names the old drive (processes inherit their
environment at start, so it can never change), and the old folder still holds models. The setup
check showed two warnings for that, one asking for a restart that could not clear it and one
calling the old folder "named by a variable". These tests rebuild that layout from the fixture and
check the screen's items. No real registry, process, cache or Ollama is touched.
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
from hub.pc_profile.gaps import authoritative_store, configured_stores, find_gaps  # noqa: E402
from hub.setup import OK, SetupContext, check_all, find_item  # noqa: E402
from hub.setup.tools import start_command  # noqa: E402

FIX = _hub_env.fixture_dir("setup")
CHOSEN = r"F:\Ollama"
OLD = r"D:\Ollama\models"
GB = 10 ** 9


def owner_profile() -> dict:
    """Variable, app and server on CHOSEN; the process copy and a second store on OLD."""
    profile = json.loads((FIX / "profile_ok.json").read_text(encoding="utf-8"))
    profile["environment"]["user"]["OLLAMA_MODELS"] = CHOSEN
    profile["environment"]["process"]["OLLAMA_MODELS"] = OLD
    profile["ollama_settings"]["app"]["models"] = CHOSEN
    profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = CHOSEN
    model = {"name": "fake-model:7b", "weight_blobs_present": True}
    profile["model_store"] = {"active_path": CHOSEN, "stores": [
        {"path": CHOSEN, "active": True, "exists": True, "models": [model], "blob_bytes": 5 * GB},
        {"path": OLD, "active": False, "exists": True, "models": [model], "blob_bytes": 24 * GB}]}
    return profile


class StaleProcessCopyTests(unittest.TestCase):
    """The process copy and the leftover store, judged by the setup check and the profile gaps."""

    def setUp(self):
        """A context without writers or process control: nothing can be changed."""
        self._tmp = tempfile.TemporaryDirectory()
        self.ctx = SetupContext(localizer=Localizer(locale="en", read_os=False), platform_name="windows",
                                log_path=Path(self._tmp.name) / "log.jsonl")
        self.settings = {"model": {"tag": "fake-model:7b"}}

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def items(self, profile):
        """Every setup item for *profile*."""
        return check_all(profile, self.settings, self.ctx)

    def test_process_copy_raises_no_variable_warning(self):
        """Row A: the process copy differing from the saved variable and the server is not a value."""
        items = self.items(owner_profile())
        self.assertIsNone(find_item(items, "env.ollama_models"))
        self.assertNotIn("env.ollama_models_machine_project", {g["gap_id"] for g in find_gaps(owner_profile())})

    def test_leftover_store_is_neutral_info_with_size(self):
        """Row B: nothing names the old folder, so it is an ok line with its size, never a warning."""
        items = self.items(owner_profile())
        self.assertIsNone(find_item(items, "ollama.store_conflict"))
        item = find_item(items, "store.leftover")
        self.assertEqual(item.state, OK)
        self.assertEqual(item.params["path"], OLD)
        self.assertEqual(item.params["size"], "24.0 GB")
        # Nothing on the screen is fixable or asks for anything.
        self.assertTrue(all(i.state == OK or i.item_id not in {"env.ollama_models", "ollama.store_conflict"}
                            for i in items))

    def test_process_copy_does_not_name_the_old_folder(self):
        """Only saved settings and the app count as naming a store."""
        self.assertEqual([str(p).lower() for p in configured_stores(owner_profile())], [CHOSEN.lower()])

    def test_gap_is_info_not_warning(self):
        """The profile gap has the same level as the setup item."""
        gap = next(g for g in find_gaps(owner_profile()) if g["gap_id"] == "store.multiple")
        self.assertEqual(gap["severity"], "info")

    def test_a_saved_scope_naming_the_old_folder_is_still_a_warning(self):
        """A Machine value naming the old folder is real (it can start Ollama): warning with its fix."""
        profile = owner_profile()
        profile["environment"]["machine"]["OLLAMA_MODELS"] = OLD
        items = self.items(profile)
        self.assertIsNone(find_item(items, "store.leftover"))
        env_item = find_item(items, "env.ollama_models")
        self.assertIsNotNone(env_item)
        self.assertTrue(env_item.needs_admin)
        self.assertTrue(env_item.instructions)

    def test_server_on_old_store_after_saving_the_new_one_offers_only_the_restart(self):
        """Saved variable and app on the new folder, server still on the old one: target is the new one."""
        profile = owner_profile()
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = OLD
        profile["ollama"]["executable"] = r"C:\Ollama\ollama.exe"
        item = find_item(self.items(profile), "env.ollama_models")
        self.assertIsNotNone(item)
        # Never a write of the old folder back into the variable.
        self.assertNotEqual(item.fix_args.get("value"), OLD)
        self.assertIsNone(item.fix_kind)

    def _no_server(self, profile):
        """Drop the server log so the variable scopes decide the store."""
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = None
        return profile

    def test_user_unset_machine_set_stale_process_copy_does_not_win(self):
        """Regression: a stale process copy must not beat the Machine value or the app location."""
        profile = self._no_server(owner_profile())
        profile["environment"]["user"]["OLLAMA_MODELS"] = None
        profile["environment"]["machine"]["OLLAMA_MODELS"] = CHOSEN
        # App names the same folder as Machine: that value is returned, never the old process copy.
        self.assertEqual(authoritative_store(profile), CHOSEN)
        # App unset: the Machine value is returned.
        profile["ollama_settings"]["app"]["models"] = None
        self.assertEqual(authoritative_store(profile), CHOSEN)
        # App names a different folder: the app's Model location outranks Machine, still not the process copy.
        profile["ollama_settings"]["app"]["models"] = r"G:\AppStore"
        self.assertEqual(authoritative_store(profile), r"G:\AppStore")

    def test_process_copy_alone_still_wins(self):
        """User and Machine both unset: the process copy (a launcher's export) is the single value."""
        profile = self._no_server(owner_profile())
        profile["environment"]["user"]["OLLAMA_MODELS"] = None
        profile["environment"]["machine"]["OLLAMA_MODELS"] = None
        profile["ollama_settings"]["app"]["models"] = None
        self.assertEqual(authoritative_store(profile), OLD)

    def test_user_value_beats_stale_process_copy(self):
        """User set plus a stale process copy: the User value."""
        profile = self._no_server(owner_profile())
        self.assertEqual(authoritative_store(profile), CHOSEN)

    def test_restart_command_comes_from_the_install_folder_not_the_model_folder(self):
        """The server is started from the registered install, wherever the models live."""
        with tempfile.TemporaryDirectory() as install:
            app = Path(install) / "ollama app.exe"
            app.write_bytes(b"x")
            exe = str(Path(install) / "ollama.exe")
            # Executable known: the server itself is started so its output can go to the tool's log folder,
            # even with the tray app beside it. The old assertion expected the tray app first; start_command
            # no longer does that because the tray app writes multi-gigabyte logs to the system drive.
            self.assertEqual(start_command("windows", {"install_dir": install, "executable": exe}),
                             [exe, "serve"])
            # No executable known: the tray app in the install folder is the fallback.
            self.assertEqual(start_command("windows", {"install_dir": install}), [str(app)])
        # Neither known: nothing to start, never a model-folder guess.
        self.assertIsNone(start_command("windows", {"install_dir": "Z:\\none"}))


if __name__ == "__main__":
    unittest.main()
