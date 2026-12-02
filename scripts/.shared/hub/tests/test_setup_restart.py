"""Restart Ollama (RESTART_OLLAMA): offered only when safe, confirmed, exact names only, never over a job.

Every test uses a fake process controller and a fake command runner: no real process is listed,
ended or started, and no Ollama is contacted. The cache is isolated first (repo rule).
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

import tempfile  # noqa: E402
import os
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from hub.l10n import Localizer  # noqa: E402
from hub.setup import FIXABLE, INSTRUCTIONS, SetupContext, apply, check_all, find_item, read_log  # noqa: E402
from hub.setup import restart  # noqa: E402
from hub.setup.items import RESTART_OLLAMA, SET_USER_ENV  # noqa: E402
from test_setup_store_conflict import FakeWriter, conflict_profile  # noqa: E402

STORE = "ollama.store_conflict"
ENV = "env.ollama_models"
# Programs that must never be ended: names that merely contain or resemble the exact ones.
DECOYS = [(901, "ollama-helper.exe"), (902, "notollama.exe"), (903, "ollama.exe.bak"),
          (904, "code.exe"), (905, "OLLAMA_runner.exe"), (906, "ollama app.exe.tmp")]


class FakeController:
    """Process list that shrinks as ids are ended; records every id it was asked to end."""

    def __init__(self, extra=None, fail_on=None, stubborn=False):
        """*extra*: more rows; *fail_on*: pid whose end raises; *stubborn*: ended ids stay listed."""
        self.rows = [(100, "ollama app.exe"), (101, "Ollama.exe"), (102, "ollama.exe")] + DECOYS + list(extra or [])
        self.ended: list[int] = []
        self.fail_on = fail_on
        self.stubborn = stubborn

    def list_processes(self):
        """The current rows."""
        return list(self.rows)

    def terminate(self, pid):
        """Record the id; drop its row unless stubborn; raise for *fail_on*."""
        if pid == self.fail_on:
            raise OSError("access denied")
        self.ended.append(pid)
        if not self.stubborn:
            self.rows = [r for r in self.rows if r[0] != pid]


class FakeRunner:
    """Command runner that records starts and starts nothing."""

    def __init__(self):
        """Empty record."""
        self.spawned: list[list[str]] = []

    def run(self, argv):
        """Not used by this fix."""
        raise AssertionError("run must not be called")

    def spawn(self, argv):
        """Record the start command."""
        self.spawned.append(list(argv))


class RestartBase(unittest.TestCase):
    """A temp log, fakes and a context builder."""

    def setUp(self):
        """Temp root and fakes."""
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.log = self.root / "logs" / "setup_fixes.jsonl"
        self.settings = {"paths": {"root": str(self.root)}, "model": {"tag": "fake-model:7b"}}
        self.controller = FakeController()
        self.runner = FakeRunner()
        self.writer = FakeWriter()
        self.busy = False

    def tearDown(self):
        """Remove the temp root."""
        self._tmp.cleanup()

    def ctx(self, controller="default", platform="windows", runner="default") -> SetupContext:
        """A context with the fakes; pass None to leave one out."""
        return SetupContext(localizer=Localizer(locale="en", read_os=False), platform_name=platform,
                            env_writer=self.writer, log_path=self.log,
                            process_controller=self.controller if controller == "default" else controller,
                            command_runner=self.runner if runner == "default" else runner,
                            job_running=lambda: self.busy)

    def profile(self, **kw):
        """The conflict profile whose user variable already names the folder (only the restart is left)."""
        profile = conflict_profile(user_value=r"S:\store", **kw)
        # The start command comes from the probed executable (no tray app file in a fixture).
        profile["ollama"]["executable"] = r"C:\Ollama\ollama.exe"
        return profile

    def item(self, profile=None, item_id=STORE, **kw):
        """One item of the check."""
        return find_item(check_all(profile or self.profile(), self.settings, self.ctx(**kw)), item_id)


class OfferTests(RestartBase):
    """When the button is offered, and when the tray-icon sentence stays."""

    def test_offered_when_only_the_restart_is_left(self):
        """Variable already set + Windows + controller + start command: a fixable restart item."""
        item = self.item()
        self.assertEqual(item.state, FIXABLE)
        self.assertEqual(item.fix_kind, RESTART_OLLAMA)
        self.assertEqual(item.fix_args["images"], ["ollama app.exe", "ollama.exe"])
        # The tray-icon sentence is gone from the card; the plain "why" line replaces it.
        text = " ".join([*item.preview, *item.instructions])
        self.assertNotIn("tray icon", text)
        # The confirmation says plainly that work in progress stops.
        self.assertIn("translation or model download", " ".join(item.preview))

    def test_not_offered_without_controller_or_on_macos(self):
        """No controller, no runner or another platform: instructions with the tray-icon sentence."""
        for kw in ({"controller": None}, {"runner": None}, {"platform": "macos"}):
            item = self.item(**kw)
            self.assertEqual(item.state, INSTRUCTIONS, kw)
            self.assertIsNone(item.fix_kind)
            self.assertIn("icon", item.instructions[-1])

    def test_not_offered_without_a_start_command(self):
        """No known way to start Ollama again: no button, because quitting it could not be undone."""
        profile = self.profile()
        profile["ollama"].pop("executable")
        self.assertEqual(self.item(profile).state, INSTRUCTIONS)

    def test_env_item_offers_it_after_the_write(self):
        """env.ollama_models: user value set, process value stale: the button replaces the instruction."""
        profile = self.profile()
        profile["environment"]["process"]["OLLAMA_MODELS"] = r"U:\old-store"
        item = self.item(profile, ENV)
        self.assertEqual(item.fix_kind, RESTART_OLLAMA)

    def test_set_model_folder_preview_drops_tray_sentence_only_with_the_button(self):
        """The write's preview names no tray icon when the button follows, and keeps it when not."""
        profile = conflict_profile()
        profile["ollama"]["executable"] = r"C:\Ollama\ollama.exe"
        with_button = self.item(profile)
        self.assertEqual(with_button.fix_kind, SET_USER_ENV)
        self.assertNotIn("tray icon", " ".join(with_button.preview))
        without = self.item(profile, controller=None)
        self.assertIn("tray icon", " ".join(without.preview))


class ApplyTests(RestartBase):
    """Confirmation, exact names, job refusal and failures."""

    def apply(self, by="click"):
        """Apply the restart on the store card."""
        return apply(STORE, by, profile=self.profile(), settings=self.settings, context=self.ctx())

    def test_confirmation_required(self):
        """No click, no quit and no start."""
        result = self.apply(by="agent")
        self.assertFalse(result.applied)
        self.assertEqual(self.controller.ended, [])
        self.assertEqual(self.runner.spawned, [])

    def test_only_exact_names_are_ended_then_ollama_starts(self):
        """The tray app, then the server processes; no decoy; the start command runs last."""
        result = self.apply()
        self.assertTrue(result.applied)
        self.assertEqual(result.reason, "setup.fix.restarted")
        # Tray app first, then both server rows (the name match ignores case).
        self.assertEqual(self.controller.ended, [100, 101, 102])
        for pid, _name in DECOYS:
            self.assertNotIn(pid, self.controller.ended)
        self.assertEqual(self.runner.spawned, [[r"C:\Ollama\ollama.exe", "serve"]])
        records = read_log(self.log)
        # The click is logged as the go-ahead before it acts, then the applied record names the exact images.
        self.assertEqual([r["event"] for r in records], ["go_ahead", "fix"])
        self.assertEqual(records[-1]["args"]["images"], ["ollama app.exe", "ollama.exe"])

    def test_matching_is_whole_name(self):
        """The matcher itself: equality, not substring."""
        self.assertEqual(restart.matching(DECOYS + [(1, "OLLAMA.EXE")], "ollama.exe"), [1])

    def test_refused_while_a_job_runs(self):
        """A running job: nothing is ended or started, the plain sentence is the outcome, and it is logged."""
        self.busy = True
        result = self.apply()
        self.assertFalse(result.applied)
        self.assertEqual(result.reason, "setup.fix.restart_job_running")
        self.assertEqual(self.controller.ended, [])
        self.assertEqual(self.runner.spawned, [])
        self.assertEqual(read_log(self.log)[-1]["result"], "refused")
        self.assertIn("translation job is running", Localizer(locale="en", read_os=False).t(result.reason))

    def test_a_program_that_cannot_be_ended_stops_the_restart(self):
        """An end that fails refuses with a sentence and starts no second Ollama."""
        self.controller = FakeController(fail_on=100)
        result = self.apply()
        self.assertFalse(result.applied)
        self.assertEqual(result.reason, "setup.fix.restart_cannot_quit")
        self.assertEqual(self.runner.spawned, [])

    def test_still_running_after_the_wait_stops_the_restart(self):
        """Programs that stay listed refuse the start (the old server would keep the port)."""
        self.controller = FakeController(stubborn=True)
        with mock.patch.object(restart, "EXIT_WAIT_SECONDS", 0.0), mock.patch.object(restart, "EXIT_POLL_SECONDS", 0.0):
            result = self.apply()
        self.assertFalse(result.applied)
        self.assertEqual(result.reason, "setup.fix.restart_still_running")
        self.assertEqual(self.runner.spawned, [])

    def test_nothing_running_just_starts(self):
        """Ollama not running at click time: nothing to end, it is started."""
        self.controller.rows = list(DECOYS)
        result = self.apply()
        self.assertTrue(result.applied)
        self.assertEqual(self.controller.ended, [])
        self.assertEqual(len(self.runner.spawned), 1)


class AfterRestartTests(RestartBase):
    """Re-check after an applied restart, and the environment the new Ollama inherits."""

    def stale_profile(self):
        """User variable names the folder; the stored process scope still holds the old one."""
        profile = self.profile()
        profile["environment"]["process"]["OLLAMA_MODELS"] = r"U:\old-store"
        return profile

    def test_button_gone_after_an_applied_restart(self):
        """Fix: the stale process scope no longer re-offers the button once the log shows the restart."""
        profile = self.stale_profile()
        self.assertEqual(find_item(check_all(profile, self.settings, self.ctx()), ENV).fix_kind, RESTART_OLLAMA)
        result = apply(ENV, "click", profile=profile, settings=self.settings, context=self.ctx())
        self.assertTrue(result.applied)
        items = check_all(profile, self.settings, self.ctx())
        self.assertIsNone(find_item(items, ENV))
        # The store card does not repeat the button either.
        self.assertTrue(all(i.fix_kind != RESTART_OLLAMA for i in items))

    def test_a_later_write_reopens_the_restart(self):
        """A write after the restart means the new value needs another restart."""
        profile = self.stale_profile()
        apply(ENV, "click", profile=profile, settings=self.settings, context=self.ctx())
        with self.log.open("a", encoding="utf-8") as fh:
            fh.write('{"event": "fix", "result": "applied", "fix_kind": "set_user_env", '
                     '"args": {"name": "OLLAMA_MODELS", "value": "S:/store"}}\n')
        self.assertEqual(find_item(check_all(profile, self.settings, self.ctx()), ENV).fix_kind, RESTART_OLLAMA)

    def test_one_restart_button_when_both_cards_apply(self):
        """env.ollama_models owns the restart; the store card is instructions only."""
        items = check_all(self.stale_profile(), self.settings, self.ctx())
        self.assertEqual([i.item_id for i in items if i.fix_kind == RESTART_OLLAMA], [ENV])

    def test_new_ollama_inherits_the_live_user_variable(self):
        """The old value in this program's environment must not reach the started Ollama."""
        seen = {}
        self.runner.spawn = lambda argv: seen.update(value=os.environ.get("OLLAMA_MODELS"))
        ctx = self.ctx()
        ctx.live_user_env = lambda: {"OLLAMA_MODELS": r"S:\store", "PATH": "ignored"}
        with mock.patch.dict(os.environ, {"OLLAMA_MODELS": r"U:\old-store"}):
            restart.restart(ctx, {"argv": ["x"]})
            self.assertNotEqual(os.environ.get("PATH"), "ignored")
        self.assertEqual(seen["value"], r"S:\store")


if __name__ == "__main__":
    unittest.main()
