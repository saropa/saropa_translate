"""Tests for previews and fix on click (WS22 tasks 2 and 3), with fake writers and a fake client.

Why: R30 says nothing runs before the click and every applied fix is
logged. These tests pin the English preview lines (snapshot), check that
``apply`` refuses without confirmation and changes nothing then, and that a
model download starts only after confirmation, with the go-ahead record
already in the log when the client is called.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment (WS01).
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub.engines import startguard  # noqa: E402
from hub.l10n import Localizer  # noqa: E402
from hub.setup import (  # noqa: E402
    FIXABLE,
    OK,
    SetupContext,
    WindowsEnvWriter,
    apply,
    check_all,
    find_item,
    preview,
    read_log,
)
from hub.setup import fixes  # noqa: E402
from hub.setup.items import START_OLLAMA, FixRefused  # noqa: E402

FIX = _hub_env.fixture_dir("setup")
REGISTRY = json.loads((FIX / "registry.json").read_text(encoding="utf-8"))["models"]
STAMP = "2026-01-01T10:00:00+00:00"


def load(name: str) -> dict:
    """A fixture profile by stem."""
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


class FakePull:
    """Download client: records each pull and the log as it stood when the pull began."""

    def __init__(self, log_path: Path, fail: bool = False):
        """Watch *log_path*; *fail* makes the pull raise."""
        self.log_path = log_path
        self.fail = fail
        self.pulled: list[str] = []
        self.log_at_pull: list[dict] = []

    def pull(self, tag: str) -> None:
        """Record; raise when asked to fail."""
        self.pulled.append(tag)
        self.log_at_pull = read_log(self.log_path)
        # A failing download (network, disk) must become a failed result.
        if self.fail:
            raise ConnectionError("fake pull failed")


class FakeEnv:
    """User-scope variable writer that records instead of touching the registry."""

    def __init__(self):
        """Nothing set yet."""
        self.set: list[tuple[str, str]] = []

    def set_user(self, name: str, value: str) -> None:
        """Record the change."""
        self.set.append((name, value))


class FixBase(unittest.TestCase):
    """A temp hub root, fake writers and a context that logs into the root."""

    def setUp(self):
        """Folders present except backups; fakes recording every call."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for name in ("settings", "logs", "cache"):
            (self.root / name).mkdir()
        self.log = self.root / "logs" / "setup_fixes.jsonl"
        self.pull = FakePull(self.log)
        self.env = FakeEnv()
        self.writes: list[tuple[str, object]] = []
        self.settings = {"paths": {"root": str(self.root)}, "model": {"tag": "fake-new:9b"}}
        self.profile = load("profile_fixable")

    def tearDown(self):
        """Remove the temp root."""
        self._tmp.cleanup()

    def ctx(self, **kw) -> SetupContext:
        """English context with every fake writer, logging to the temp root."""
        base = {"localizer": Localizer(locale="en", read_os=False), "registry": REGISTRY,
                "pull_client": self.pull, "env_writer": self.env,
                "settings_writer": lambda k, v: self.writes.append((k, v)),
                "log_path": self.log, "clock": lambda: STAMP}
        base.update(kw)
        return SetupContext(**base)

    def apply(self, item_id: str, confirmed_by="click", **kw):
        """apply with this test's profile and settings."""
        return apply(item_id, confirmed_by, profile=self.profile, settings=self.settings,
                     context=self.ctx(**kw))


class StartGuardTests(FixBase):
    """The setup fix's start takes the same lock as ``engines ollama start``."""

    def test_a_start_under_way_is_not_repeated(self):
        """While another start holds the lock nothing is spawned; afterwards the same fix spawns once."""
        spawned: list[list[str]] = []
        runner = type("Runner", (), {"spawn": lambda _self, argv: spawned.append(argv)})()
        lock = self.root / "start.lock"
        with mock.patch.object(startguard, "lock_path", lambda: lock):
            ctx = self.ctx(command_runner=runner)
            with startguard.starting():
                with self.assertRaises(FixRefused):
                    fixes._run(START_OLLAMA, {"argv": ["ollama", "serve"]}, ctx)
            self.assertEqual(spawned, [])
            fixes._run(START_OLLAMA, {"argv": ["ollama", "serve"]}, ctx)
        self.assertEqual(spawned, [["ollama", "serve"]])

    def test_the_lock_is_held_until_the_server_answers(self):
        """A second start during the wait is refused; the wait reports checks made of the limit."""
        held: list[bool] = []
        ticks: list[tuple[int, int]] = []
        answers = iter([False, False, True])
        runner = type("Runner", (), {"spawn": lambda _self, argv: None})()

        def up():
            with startguard.starting() as owned:
                held.append(not owned)
            return next(answers)

        lock = self.root / "start.lock"
        with mock.patch.object(startguard, "lock_path", lambda: lock), mock.patch.object(fixes, "_sleep", lambda _s: None):
            fixes._run(START_OLLAMA, {"argv": ["x"]}, self.ctx(command_runner=runner, ollama_up=up,
                                                               start_progress=lambda d, n: ticks.append((d, n))))
            with startguard.starting() as free:
                self.assertTrue(free, "released once it answered")
        self.assertEqual(held, [True, True, True])
        self.assertEqual(ticks, [(1, 31), (2, 31)])

    def test_a_server_that_never_answers_is_said(self):
        """After the limit the fix is refused with the reason, and the lock is free again."""
        runner = type("Runner", (), {"spawn": lambda _self, argv: None})()
        lock = self.root / "start.lock"
        with mock.patch.object(startguard, "lock_path", lambda: lock), mock.patch.object(fixes, "_sleep", lambda _s: None):
            with self.assertRaises(FixRefused) as caught:
                fixes._run(START_OLLAMA, {"argv": ["x"]}, self.ctx(command_runner=runner, ollama_up=lambda: False))
            with startguard.starting() as free:
                self.assertTrue(free)
        self.assertEqual(caught.exception.reason, "setup.fix.start_no_answer")


class PreviewTests(FixBase):
    """Task 2: every fixable item lists its changes; snapshots of the English lines."""

    def test_snapshots(self):
        """English preview lines per fix kind."""
        backups = str(self.root / "backups")
        expected = {
            "folders.backups": [f"Create folder {backups}."],
            "models.missing:fake-new:9b": [
                "Download fake-new:9b with ollama pull (5.0 GB).",
                "Store it in the active model folder S:\\store.",
                "Record this click as the go-ahead for this one download."],
            "store.blob_missing:fake-other:4b": [
                "Download fake-other:4b with ollama pull (about 2.5 GB (estimate)).",
                "Store it in the active model folder S:\\store.",
                "Record this click as the go-ahead for this one download."],
            "env.ollama_models": [
                "Set the user variable OLLAMA_MODELS to S:\\store (now: U:\\old-store).",
                "Quit Ollama from its tray icon, then start it again so it reads the change."],
        }
        for item_id, lines in expected.items():
            got = preview(item_id, profile=self.profile, settings=self.settings, context=self.ctx())
            self.assertEqual(got, lines, item_id)

    def test_setting_snapshot(self):
        """A hub setting change shows the old and new value."""
        target = self.root / "fast"
        target.mkdir()
        self.settings["storage_recommendation"] = {"cache": {"folder": str(target)}}
        got = preview("storage.cache", profile=self.profile, settings=self.settings,
                      context=self.ctx())
        self.assertEqual(got, [
            f"Change the hub setting paths.cache from {self.root / 'cache'} to {target}.",
            "The cache starts empty in the new folder; the old folder is left as it is."])

    def test_every_fixable_item_has_a_preview(self):
        """No fixable item without preview lines, in any fixture."""
        for name in ("profile_ok", "profile_fixable", "profile_admin", "profile_unknown"):
            for item in check_all(load(name), self.settings, self.ctx()):
                # The preview is what the click agrees to.
                if item.state == FIXABLE:
                    self.assertTrue(item.preview, (name, item.item_id))

    def test_preview_none_for_non_fixable(self):
        """Instructions and ok items have no preview."""
        self.assertIsNone(preview("python.version", profile=self.profile,
                                  settings=self.settings, context=self.ctx()))
        self.assertIsNone(preview("no.such.item", profile=self.profile,
                                  settings=self.settings, context=self.ctx()))

    def test_download_size_before_click(self):
        """The download size is on the item before anything runs."""
        item = find_item(check_all(self.profile, self.settings, self.ctx()),
                         "models.missing:fake-new:9b")
        self.assertEqual(item.download_bytes, 5_000_000_000)
        self.assertEqual(self.pull.pulled, [])


class ConfirmationTests(FixBase):
    """Task 2: apply refuses without confirmation and then changes nothing."""

    def test_refuses_without_confirmation(self):
        """Any confirmation other than click or cli is refused, for every fixable item."""
        items = [i for i in check_all(self.profile, self.settings, self.ctx())
                 if i.state == FIXABLE]
        self.assertTrue(items)
        for bad in ("", None, "agent", "auto", "CLICK", "yes"):
            for item in items:
                result = self.apply(item.item_id, bad)
                self.assertFalse(result.applied)
                self.assertEqual(result.reason, "setup.fix.refused_unconfirmed")
        self.assertEqual(self.pull.pulled, [])
        self.assertEqual(self.env.set, [])
        self.assertEqual(self.writes, [])
        self.assertFalse((self.root / "backups").exists())
        self.assertEqual(read_log(self.log), [])

    def test_refuses_without_log(self):
        """No log path: nothing is applied."""
        result = self.apply("folders.backups", log_path=None)
        self.assertEqual(result.reason, "setup.fix.no_log")
        self.assertFalse((self.root / "backups").exists())

    def test_refuses_unknown_and_non_fixable(self):
        """An unknown id and an ok item are refused."""
        self.assertEqual(self.apply("no.such.item").reason, "setup.fix.unknown_item")
        self.assertEqual(self.apply("folders.logs").reason, "setup.fix.not_fixable")


class FixerTests(FixBase):
    """Task 3: each fixer acts after confirmation and logs what changed."""

    def test_create_folder(self):
        """The folder is created, logged, and the item is ok afterwards."""
        result = self.apply("folders.backups")
        self.assertTrue(result.applied, result)
        self.assertTrue((self.root / "backups").is_dir())
        log = read_log(self.log)
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["event"], "fix")
        self.assertEqual(log[0]["result"], "applied")
        self.assertEqual(log[0]["confirmed_by"], "click")
        self.assertEqual(log[0]["time"], STAMP)
        self.assertEqual(log[0]["changes"], result.changes)
        item = find_item(check_all(self.profile, self.settings, self.ctx()), "folders.backups")
        self.assertEqual(item.state, OK)
        # A second click finds nothing to fix (the check is re-run first).
        self.assertEqual(self.apply("folders.backups").reason, "setup.fix.not_fixable")

    def test_write_setting(self):
        """The cache recommendation goes through the C15 writer."""
        target = self.root / "fast"
        target.mkdir()
        self.settings["storage_recommendation"] = {"cache": {"folder": str(target)}}
        result = self.apply("storage.cache", "cli")
        self.assertTrue(result.applied)
        self.assertEqual(self.writes, [("paths.cache", str(target))])
        self.assertEqual(read_log(self.log)[0]["confirmed_by"], "cli")

    def test_set_user_env(self):
        """The user variable goes through the env writer, never the Machine scope."""
        result = self.apply("env.ollama_models")
        self.assertTrue(result.applied)
        self.assertEqual(self.env.set, [("OLLAMA_MODELS", "S:\\store")])

    def test_download_only_after_confirmation_with_go_ahead(self):
        """Fake client: no pull before apply; the go-ahead record is logged before the pull."""
        check_all(self.profile, self.settings, self.ctx())
        preview("models.missing:fake-new:9b", profile=self.profile, settings=self.settings,
                context=self.ctx())
        self.assertEqual(self.pull.pulled, [])
        result = self.apply("models.missing:fake-new:9b")
        self.assertTrue(result.applied, result)
        self.assertEqual(self.pull.pulled, ["fake-new:9b"])
        # When the client started, the log already held the go-ahead and nothing else.
        self.assertEqual(len(self.pull.log_at_pull), 1)
        go = self.pull.log_at_pull[0]
        self.assertEqual(go["event"], "go_ahead")
        self.assertEqual(go["tag"], "fake-new:9b")
        self.assertEqual(go["download_bytes"], 5_000_000_000)
        self.assertEqual(go["confirmed_by"], "click")
        events = [r["event"] for r in read_log(self.log)]
        self.assertEqual(events, ["go_ahead", "fix"])

    def test_download_failure_logged(self):
        """A failing download is a failed result, logged, never an exception."""
        self.pull.fail = True
        result = self.apply("models.missing:fake-new:9b")
        self.assertFalse(result.applied)
        self.assertEqual(result.reason, "setup.fix.failed")
        self.assertEqual(result.params["error"], "ConnectionError")
        log = read_log(self.log)
        self.assertEqual([r["event"] for r in log], ["go_ahead", "fix"])
        self.assertEqual(log[1]["result"], "failed")

    def test_writer_failure_logged(self):
        """A writer raising (registry access denied) is a failed result, logged."""
        class DeniedEnv:
            """Env writer whose registry write is refused."""

            def set_user(self, name, value):
                """Fail like a denied registry write."""
                raise PermissionError("denied")

        result = self.apply("env.ollama_models", env_writer=DeniedEnv())
        self.assertFalse(result.applied)
        self.assertEqual(result.params["error"], "PermissionError")
        self.assertEqual(read_log(self.log)[0]["result"], "failed")

    def test_windows_env_writer_refuses_elsewhere(self):
        """The real writer only runs on Windows (LOCAL-VERIFY there)."""
        # On Windows the writer is real; this test covers the guard on other systems.
        if sys.platform == "win32":
            self.skipTest("writes the real registry on Windows")
        with self.assertRaises(OSError):
            WindowsEnvWriter().set_user("SAROPA_TEST_VAR", "x")


if __name__ == "__main__":
    unittest.main()
