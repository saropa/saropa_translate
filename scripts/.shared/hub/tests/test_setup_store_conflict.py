"""The merged "model folder" warning (ollama.store_conflict) offers Set Model Folder.

The fix writes the user-scope OLLAMA_MODELS variable to the folder the server last started
with (else the active store), through the shared SET_USER_ENV fixer. Every test uses a
recording fake for the writer: nothing here touches the real registry or the real cache.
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
from hub.setup import FIXABLE, INSTRUCTIONS, SetupContext, apply, check_all, find_item, read_log  # noqa: E402
from hub.setup.items import SET_USER_ENV  # noqa: E402

FIX = _hub_env.fixture_dir("setup")
ITEM = "ollama.store_conflict"


class FakeWriter:
    """Stands in for the registry writer; records each write and touches nothing."""

    def __init__(self, fail: bool = False):
        """*fail*: raise like a registry that refuses the write."""
        self.calls: list[tuple] = []
        self.fail = fail

    def set_user(self, name, value):
        """Record the write (or fail it when asked to)."""
        if self.fail:
            raise OSError("registry refused")
        self.calls.append((name, value))


def conflict_profile(user_value: str | None = None, server: str | None = None) -> dict:
    """The OK fixture with an app Model location that differs from the active store (the conflict).

    *user_value*: the user OLLAMA_MODELS (None removes it). *server*: the folder the server's log
    names, or None for no record.
    """
    profile = json.loads((FIX / "profile_ok.json").read_text(encoding="utf-8"))
    profile["ollama_settings"]["app"]["models"] = r"F:\Ollama"
    if user_value is None:
        profile["environment"]["user"].pop("OLLAMA_MODELS", None)
    else:
        profile["environment"]["user"]["OLLAMA_MODELS"] = user_value
    if server:
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = server
    return profile


class StoreConflictFixTests(unittest.TestCase):
    """State, preview, apply and log of the Set Model Folder fix."""

    def setUp(self):
        """Temp root for the fix log; a recording writer."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.log = self.root / "logs" / "setup_fixes.jsonl"
        self.settings = {"paths": {"root": str(self.root)}, "model": {"tag": "fake-model:7b"}}
        self.writer = FakeWriter()

    def tearDown(self):
        """Remove the temp root."""
        self._tmp.cleanup()

    def ctx(self, writer="default", platform="windows") -> SetupContext:
        """A context with the fake writer (or none) on the given platform."""
        return SetupContext(localizer=Localizer(locale="en", read_os=False), platform_name=platform,
                            env_writer=self.writer if writer == "default" else writer,
                            log_path=self.log)

    def item(self, profile, **kw):
        """The store-conflict item for *profile*."""
        return find_item(check_all(profile, self.settings, self.ctx(**kw)), ITEM)

    def test_fixable_with_preview_and_restart(self):
        """A writer on Windows makes it fixable; the preview names the write and the tray restart."""
        item = self.item(conflict_profile())
        self.assertEqual(item.state, FIXABLE)
        self.assertEqual(item.fix_kind, SET_USER_ENV)
        self.assertEqual(item.fix_args["name"], "OLLAMA_MODELS")
        self.assertIn("OLLAMA_MODELS", item.preview[0])
        self.assertIn("tray icon", item.preview[-1])
        # The advice and the pasteable folder stay for the app's own Model location.
        self.assertTrue(any(s.copy_text == item.fix_args["value"] for s in item.instructions))

    def test_server_folder_wins_over_active_store(self):
        """The folder the server last started with is the one written."""
        item = self.item(conflict_profile(server=r"E:\Server"))
        self.assertEqual(item.fix_args["value"], r"E:\Server")

    def test_apply_writes_once_and_logs(self):
        """A click writes the variable exactly once, never anything else, and logs it."""
        profile = conflict_profile()
        want = self.item(profile).fix_args["value"]
        result = apply(ITEM, "click", profile=profile, settings=self.settings, context=self.ctx())
        self.assertTrue(result.applied)
        self.assertEqual(self.writer.calls, [("OLLAMA_MODELS", want)])
        records = read_log(self.log)
        self.assertEqual(records[-1]["result"], "applied")
        self.assertIn("tray icon", " ".join(result.changes))

    def test_unconfirmed_apply_changes_nothing(self):
        """No click, no write (the confirm gate every fix passes)."""
        result = apply(ITEM, "agent", profile=conflict_profile(), settings=self.settings,
                       context=self.ctx())
        self.assertFalse(result.applied)
        self.assertEqual(self.writer.calls, [])

    def test_failed_write_is_an_outcome(self):
        """A refused registry write comes back as a failure with a log record, not an exception."""
        self.writer = FakeWriter(fail=True)
        result = apply(ITEM, "click", profile=conflict_profile(), settings=self.settings,
                       context=self.ctx())
        self.assertFalse(result.applied)
        self.assertEqual(result.reason, "setup.fix.failed")
        self.assertEqual(read_log(self.log)[-1]["result"], "failed")

    def test_no_writer_is_instructions_only(self):
        """Without a writer the item is the sentence and the folder to paste, with no fix kind."""
        item = self.item(conflict_profile(), writer=None)
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertIsNone(item.fix_kind)

    def test_other_platform_is_instructions_only(self):
        """The hub writes user variables on Windows only; macOS shows the sentence."""
        item = self.item(conflict_profile(), platform="macos")
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertEqual(self.writer.calls, [])

    def test_variable_already_set_only_asks_for_restart(self):
        """When the user variable already names the folder, no write is offered; the restart step is."""
        profile = conflict_profile(user_value=r"S:\store")
        item = self.item(profile)
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertIn("tray icon", item.instructions[-1])

    def test_env_item_owns_the_write_when_both_apply(self):
        """Fix (one owner): with a differing user variable both items used to carry a button for the
        same variable; now env.ollama_models owns it and the conflict card is instructions only."""
        profile = conflict_profile(user_value=r"U:\old-store", server=r"E:\Server")
        items = check_all(profile, self.settings, self.ctx())
        env_item = find_item(items, "env.ollama_models")
        conflict = find_item(items, ITEM)
        self.assertEqual(env_item.state, FIXABLE)
        self.assertEqual(conflict.state, INSTRUCTIONS)
        self.assertIsNone(conflict.fix_kind)
        # Exactly one fixable item writes OLLAMA_MODELS.
        writers = [i for i in items if i.fix_kind == SET_USER_ENV
                   and i.fix_args.get("name") == "OLLAMA_MODELS"]
        self.assertEqual([i.item_id for i in writers], ["env.ollama_models"])
        # The advice and the pasteable folder stay on the conflict card (its plain-sentence fix).
        self.assertTrue(any(s.copy_text == r"E:\Server" for s in conflict.instructions))

    def test_env_item_after_write_offers_only_restart(self):
        """Fix (re-check): once the user variable names the target, only the process scope is stale,
        so the env item drops the button and keeps the restart step."""
        profile = conflict_profile(user_value=r"S:\store")
        # The server still runs the old store (its log says so) while the saved variable and the app name the
        # new one: the only open step is the restart. A stale process copy no longer stands for that.
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = r"U:\old-store"
        profile["ollama_settings"]["app"]["models"] = r"S:\store"
        item = find_item(check_all(profile, self.settings, self.ctx()), "env.ollama_models")
        self.assertEqual(item.state, INSTRUCTIONS)
        self.assertIsNone(item.fix_kind)
        self.assertEqual(len(item.instructions), 1)
        self.assertIn("tray icon", item.instructions[0])


class OwnerChosenStoreTests(unittest.TestCase):
    """Regression: the owner's F:\\Ollama must never be replaced by a stale D:\\Ollama\\models target."""

    def profile(self) -> dict:
        """User variable and app setting name F:; the stale process copy and active_path say D:."""
        profile = conflict_profile(user_value=r"F:\Ollama")
        profile["environment"]["process"]["OLLAMA_MODELS"] = r"D:\Ollama\models"
        profile["model_store"]["active_path"] = r"D:\Ollama\models"
        return profile

    def test_authoritative_order(self):
        """Server log > user variable > process > app setting > machine; no default folder."""
        from hub.pc_profile.gaps import authoritative_store
        profile = self.profile()
        self.assertEqual(authoritative_store(profile), r"F:\Ollama")
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = r"E:\Server"
        # Server on another folder than the saved variable the app also names: the owner's choice wins
        # (the server only needs a restart).
        self.assertEqual(authoritative_store(profile), r"F:\Ollama")
        saved_app = profile["ollama_settings"]["app"].pop("models")
        self.assertEqual(authoritative_store(profile), r"E:\Server")
        profile["ollama_settings"]["app"]["models"] = saved_app
        profile["ollama_settings"]["server"].pop("OLLAMA_MODELS")
        profile["environment"]["user"].pop("OLLAMA_MODELS")
        self.assertEqual(authoritative_store(profile), r"D:\Ollama\models")  # process, user unset
        profile["environment"]["process"].pop("OLLAMA_MODELS")
        self.assertEqual(authoritative_store(profile), r"F:\Ollama")  # app setting
        profile["ollama_settings"]["app"].pop("models")
        self.assertIsNone(authoritative_store(profile))

    def test_fix_targets_the_owner_store_not_d(self):
        """A machine-scope D: value is aligned to F:; no row names D: as the target."""
        profile = self.profile()
        profile["environment"]["machine"]["OLLAMA_MODELS"] = r"D:\Ollama\models"
        ctx = SetupContext(localizer=Localizer(locale="en", read_os=False), platform_name="windows",
                           env_writer=FakeWriter(), log_path=Path(tempfile.gettempdir()) / "x.jsonl")
        items = check_all(profile, {"model": {"tag": "fake-model:7b"}}, ctx)
        env_item = find_item(items, "env.ollama_models")
        texts = " ".join(str(s) + " " + (s.copy_text or "") for s in env_item.instructions)
        self.assertIn(r"F:\Ollama", texts)
        for item in items:
            if item.fix_args:
                self.assertEqual(item.fix_args.get("value"), r"F:\Ollama")

    def test_user_scope_fix_writes_f(self):
        """With the user variable still D: and the app on F:, the one button writes F:."""
        profile = self.profile()
        profile["environment"]["user"]["OLLAMA_MODELS"] = r"D:\Ollama\models"
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = r"F:\Ollama"
        ctx = SetupContext(localizer=Localizer(locale="en", read_os=False), platform_name="windows",
                           env_writer=FakeWriter(), log_path=Path(tempfile.gettempdir()) / "x.jsonl")
        items = check_all(profile, {"model": {"tag": "fake-model:7b"}}, ctx)
        writes = [i for i in items if i.fix_kind == SET_USER_ENV]
        self.assertEqual([i.fix_args["value"] for i in writes], [r"F:\Ollama"])

    def test_no_contradictory_active_store_sentence(self):
        """The mismatch sentence never names a store different from the one the server uses."""
        from hub.pc_profile.gaps import find_gaps
        profile = self.profile()
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = r"F:\Ollama"
        for gap in find_gaps(profile):
            self.assertNotIn(r"active store D:\Ollama\models", gap["detail"])


class LiveUserEnvOverlayTests(unittest.TestCase):
    """The check refreshes the User scope from the registry, so a fresh write is seen at once."""

    class FakeReg:
        """Registry stand-in returning fixed HKCU values."""

        def __init__(self, values):
            """*values*: what HKCU Environment holds."""
            self.values_ = values

        def values(self, hive, path):
            """Only the user hive is asked for."""
            assert (hive, path) == ("HKCU", "Environment")
            return dict(self.values_)

    def test_new_value_replaces_stale_snapshot_and_clears_the_item(self):
        """The stored profile says the old folder; the registry now says the new one: nothing differs but the process."""
        from hub.pc_profile.probes_windows import overlay_live_user_env
        profile = conflict_profile(user_value=r"U:\old-store")
        fresh = overlay_live_user_env(profile, self.FakeReg({"OLLAMA_MODELS": r"S:\store"}))
        self.assertEqual(fresh["environment"]["user"]["OLLAMA_MODELS"], r"S:\store")
        # The input is not mutated (the stored snapshot stays what the probe wrote).
        self.assertEqual(profile["environment"]["user"]["OLLAMA_MODELS"], r"U:\old-store")
        # Process and machine scopes are untouched.
        self.assertEqual(fresh["environment"]["process"], profile["environment"]["process"])

    def test_removed_variable_disappears(self):
        """A variable deleted from the registry is gone from the refreshed scope."""
        from hub.pc_profile.probes_windows import overlay_live_user_env
        fresh = overlay_live_user_env(conflict_profile(), self.FakeReg({}))
        self.assertNotIn("OLLAMA_MODELS", fresh["environment"]["user"])

    def test_failed_environment_probe_is_left_alone(self):
        """No environment section (probe failed): nothing is invented."""
        from hub.pc_profile.probes_windows import overlay_live_user_env
        profile = {"environment": {"error": "boom"}}
        self.assertIs(overlay_live_user_env(profile, self.FakeReg({"A": "b"})), profile)


if __name__ == "__main__":
    unittest.main()
