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
        # The server still runs the old store (its log says so) while the saved variable and the app name the
        # new one: the only open step is the restart. A stale process copy no longer stands for that.
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = r"U:\old-store"
        profile["ollama_settings"]["app"]["models"] = r"S:\store"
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
        # The server still runs the old store (its log says so) while the saved variable and the app name the
        # new one: the only open step is the restart. A stale process copy no longer stands for that.
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = r"U:\old-store"
        profile["ollama_settings"]["app"]["models"] = r"S:\store"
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


class FakeServerLog:
    """Stands in for Ollama's server log: shows the old start, then (after the restart) the given one."""

    def __init__(self, old=("old-line", r"U:\old-store"), new=None):
        """*old*: the start before the restart; *new*: the start after it, or None for no new line."""
        self.old, self.new, self.started = old, new, False

    def read(self):
        """The newest start as ``(marker, folder)``; the new one once the fake runner has started Ollama."""
        return (self.new if (self.started and self.new) else self.old)


class FolderProofTests(RestartBase):
    """After the restart: which model folder the new server printed (match, mismatch, nothing yet)."""

    def proof_ctx(self, log: FakeServerLog, expected=r"S:\store"):
        """A context whose runner flips the fake log to its new start, with a fake clock (no real waiting)."""
        ctx = self.ctx()
        self.runner.spawn = lambda argv: setattr(log, "started", True)
        ctx.server_start = log.read
        ctx.live_user_env = lambda: {"OLLAMA_MODELS": expected} if expected else {}
        now = [0.0]
        ctx.verify_wait = (lambda s: now.__setitem__(0, now[0] + s), lambda: now[0])
        return ctx

    def run_restart(self, ctx):
        """Apply the restart through the shared fix path."""
        return apply(STORE, "click", profile=self.profile(), settings=self.settings, context=ctx)

    def test_match_says_which_folder_ollama_uses(self):
        """The new start printed the folder just written: a plain success line naming it."""
        result = self.run_restart(self.proof_ctx(FakeServerLog(new=("new-line", "s:\\STORE\\"))))
        self.assertEqual(result.follow_up["state"], restart.STATE_MATCH)
        level, text = restart.follow_up_line(self.ctx(), result.follow_up)
        self.assertEqual(level, "ok")
        self.assertIn("now uses", text)
        self.assertEqual(read_log(self.log)[-1]["verified"], "match")

    def test_mismatch_is_a_warning_with_its_fix_and_reopens_the_button(self):
        """Another folder: attention, the sentence says where to fix it, and the card offers Restart Ollama again."""
        profile = self.profile()
        # The server still runs the old store (its log says so) while the saved variable and the app name the
        # new one: the only open step is the restart. A stale process copy no longer stands for that.
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = r"U:\old-store"
        profile["ollama_settings"]["app"]["models"] = r"S:\store"
        ctx = self.proof_ctx(FakeServerLog(new=("new-line", r"F:\Other")))
        result = apply(ENV, "click", profile=profile, settings=self.settings, context=ctx)
        self.assertEqual(result.follow_up["state"], restart.STATE_MISMATCH)
        level, text = restart.follow_up_line(ctx, result.follow_up)
        self.assertEqual(level, "attention")
        # The sentence names both folders and the manual fix (where to look and what to set).
        self.assertIn(r"F:\Other", text)
        self.assertIn(r"S:\store", text)
        self.assertIn("Model location", text)
        # The mismatch is not settled: the button comes back in the same card.
        self.assertFalse(restart.restarted_after_env_write(self.log))
        self.assertEqual(find_item(check_all(profile, self.settings, self.ctx()), ENV).fix_kind, RESTART_OLLAMA)

    def test_a_later_good_restart_settles_after_a_mismatch(self):
        """Mismatch first, then a restart that matches: the card is settled again."""
        profile = self.profile()
        # The server still runs the old store (its log says so) while the saved variable and the app name the
        # new one: the only open step is the restart. A stale process copy no longer stands for that.
        profile["ollama_settings"]["server"]["OLLAMA_MODELS"] = r"U:\old-store"
        profile["ollama_settings"]["app"]["models"] = r"S:\store"
        apply(ENV, "click", profile=profile, settings=self.settings,
              context=self.proof_ctx(FakeServerLog(new=("n1", r"F:\Other"))))
        apply(ENV, "click", profile=profile, settings=self.settings,
              context=self.proof_ctx(FakeServerLog(new=("n2", r"S:\store"))))
        self.assertTrue(restart.restarted_after_env_write(self.log))

    def test_no_new_start_line_is_neutral_not_a_warning(self):
        """No new line within the wait: unconfirmed, neutral, and the restart still counts as applied."""
        ctx = self.proof_ctx(FakeServerLog(new=None))
        result = self.run_restart(ctx)
        self.assertTrue(result.applied)
        self.assertEqual(result.follow_up["state"], restart.STATE_UNCONFIRMED)
        self.assertEqual(restart.follow_up_line(ctx, result.follow_up)[0], "neutral")
        self.assertTrue(restart.restarted_after_env_write(self.log))

    def test_the_old_start_is_never_taken_for_the_new_one(self):
        """The log still ends with the pre-restart line: not a match, even when it names the expected folder."""
        result = self.run_restart(self.proof_ctx(FakeServerLog(old=("same-line", r"S:\store"), new=None)))
        self.assertEqual(result.follow_up["state"], restart.STATE_UNCONFIRMED)

    def test_without_an_expected_folder_it_only_names_the_folder(self):
        """No live variable to compare with: the line says what Ollama uses and never calls it wrong."""
        result = self.run_restart(self.proof_ctx(FakeServerLog(new=("n", r"F:\Any")), expected=None))
        self.assertEqual(result.follow_up["state"], restart.STATE_USES)

    def test_no_log_reader_leaves_the_plain_done_line(self):
        """A context without the reader: no follow-up, the old outcome sentence."""
        result = self.run_restart(self.ctx())
        self.assertIsNone(result.follow_up)
        self.assertEqual(result.reason, "setup.fix.restarted")

    def test_an_unreadable_log_is_unconfirmed_not_a_failure(self):
        """A reader that raises OSError (locked log) leaves the restart applied and unconfirmed."""
        ctx = self.proof_ctx(FakeServerLog())
        ctx.server_start = mock.Mock(side_effect=OSError("locked"))
        result = self.run_restart(ctx)
        self.assertTrue(result.applied)
        self.assertEqual(result.follow_up["state"], restart.STATE_UNCONFIRMED)

    def test_recheck_reads_once_and_finds_the_new_start(self):
        """The Re-check: no waiting; a start that is not the old one gives the real answer."""
        ctx = self.ctx()
        ctx.server_start = lambda: ("new-line", r"S:\store")
        done = restart.verify_now(ctx, r"S:\store", restart.fingerprint("old-line"))
        self.assertEqual(done["state"], restart.STATE_MATCH)
        ctx.server_start = lambda: ("old-line", r"U:\old-store")
        self.assertEqual(restart.verify_now(ctx, r"S:\store", restart.fingerprint("old-line"))["state"],
                         restart.STATE_UNCONFIRMED)

    def test_the_real_log_reader_takes_the_newest_start(self):
        """Ollama's own log format: the newest ``server config`` line wins, empty OLLAMA_MODELS means the default."""
        from hub.pc_profile import active_store
        log = self.root / "server.log"
        old = 'time=2026-01-01T10:00:00 level=INFO source=routes.go:1 msg="server config" env="map[OLLAMA_HOST:x OLLAMA_MODELS:U:\\\\old]"\n'
        new = 'time=2026-01-01T11:00:00 level=INFO source=routes.go:1 msg="server config" env="map[OLLAMA_HOST:x OLLAMA_MODELS:S:\\\\store]"\n'
        files = (self.root / "none.sqlite", log)
        self.assertEqual(active_store.server_start(files=files, home=self.root), (None, None))
        log.write_text(old + new, encoding="utf-8")
        marker, folder = active_store.server_start(files=files, home=self.root)
        self.assertEqual(folder, "S:\\store")
        self.assertIn("11:00:00", marker)
        log.write_text(new.replace("OLLAMA_MODELS:S:\\\\store", "OLLAMA_MODELS:"), encoding="utf-8")
        self.assertEqual(active_store.server_start(files=files, home=self.root)[1],
                         str(self.root / ".ollama" / "models"))

    def test_the_log_reader_keeps_a_folder_with_a_space_whole(self):
        """A folder with a space is read whole (cutting at the space read as a false mismatch)."""
        from hub.pc_profile import probes_common
        log = self.root / "server.log"
        line = ('time=2026-01-01T11:00:00 level=INFO msg="server config" '
                'env="map[OLLAMA_HOST:x OLLAMA_MODELS:C:\\\\Users\\\\Jo Smith\\\\models OLLAMA_NUM_PARALLEL:1]"\n')
        log.write_text(line, encoding="utf-8")
        _marker, values = probes_common.read_last_server_start(log)
        self.assertEqual(values["OLLAMA_MODELS"], "C:\\Users\\Jo Smith\\models")

    def test_the_log_reader_reads_only_the_tail_of_a_large_log(self):
        """Past the size cap the newest start still wins, and the cut first line is not mistaken for a start."""
        from hub.pc_profile import probes_common
        log = self.root / "server.log"
        old = 'time=2026-01-01T10:00:00 msg="server config" env="map[OLLAMA_MODELS:U:\\\\old]"\n'
        new = 'time=2026-01-01T11:00:00 msg="server config" env="map[OLLAMA_MODELS:S:\\\\store]"\n'
        filler = "x" * 80 + "\n"
        pad = filler * (probes_common.SERVER_LOG_MAX_BYTES // len(filler) + 10)
        log.write_text(old + pad + new + filler * 5, encoding="utf-8")
        marker, values = probes_common.read_last_server_start(log)
        self.assertEqual(values["OLLAMA_MODELS"], "S:\\store")
        self.assertTrue(marker.startswith("time=2026-01-01T11"))
        # Only an old start, pushed out of the tail by later lines: no start is reported (never a stale one).
        log.write_text(old + pad, encoding="utf-8")
        self.assertEqual(probes_common.read_last_server_start(log), (None, {}))

    def test_cli_prints_one_line_and_a_json_line_for_a_click(self):
        """``setup verify --json``: the sentence, then the JSON the screens read (level, text, values)."""
        import io, json
        from hub.cli import setup as cli
        ctx = self.ctx()
        ctx.server_start = lambda: ("new-line", r"F:\Other")
        out = io.StringIO()
        cli.main(["verify", "--folder", r"S:\store", "--json"], stdout=out, context=ctx)
        lines = out.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 2)
        data = json.loads(lines[-1])["follow_up"]
        self.assertEqual((data["state"], data["level"], data["text"]), ("mismatch", "attention", lines[0]))


if __name__ == "__main__":
    unittest.main()
