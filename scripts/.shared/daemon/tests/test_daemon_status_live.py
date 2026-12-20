"""status.json is rewritten while a job runs, and ``daemon status`` tells the truth about its age (audit item 3).

Why: the file was rewritten only when a tick ended, and a tick that runs a job lasts the whole job, so
``daemon status`` printed an hours-old "idle" while the helper translated. Now a beat thread rewrites the file
every 30 s during a run (a short interval here), and the command asks the live helper first and otherwise
says how old the file is and why. Everything runs on fakes and a temp hub folder: the owner's real helper and
its data folder are never contacted.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests"), str(_SHARED / "commands")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import time  # noqa: E402
import unittest  # noqa: E402
from datetime import timedelta  # noqa: E402

import cmd_daemon  # noqa: E402
from daemon import locks, service, worker  # noqa: E402
from daemon import scheduler as sch  # noqa: E402
from daemon import settings as cfg  # noqa: E402
from daemon import signals as sg  # noqa: E402
from daemon import status as st  # noqa: E402
from test_daemon_gpu_holder import FakeMutex, items  # noqa: E402


class BeatTests(unittest.TestCase):
    """The status file says "translating" while a job runs, before its tick ends."""

    def test_the_file_is_rewritten_during_the_run(self):
        root = env.temp_dir(self)
        clock = env.fake_clock()
        signals = sg.FakeSignals(clock)
        logging.getLogger("saropa").setLevel(logging.CRITICAL)
        self.addCleanup(logging.getLogger("saropa").setLevel, logging.NOTSET)
        seen: list = []
        path = service.daemon_folder(root) / service.STATUS

        def translate(job, item):
            # The tick has not ended, so only the beat thread can have written the file by now.
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not seen:
                try:
                    doc = json.loads(path.read_text(encoding="utf-8"))
                    if doc["daemon"]["state"] == st.TRANSLATING:
                        seen.append(doc)
                except (OSError, ValueError):
                    pass
                time.sleep(0.02)
            return worker.Outcome(worker.OUT_OK, value="v")

        parts = service.RunParts(translate, lambda job, loc, vals: {}, lambda job: items(1))
        svc = service.Service(root, clock=clock, signals=signals, parts=parts, settings_loader=lambda: cfg.resolve({}),
                              keep_awake=sch.FakeKeepAwake(), gpu_lock=locks.GpuLock(FakeMutex(), service.daemon_folder(root)),
                              nightly=env.temp_dir(self))
        svc.status_seconds = 0.05
        svc.queue.add(env.job(clock.now(), window="now"))
        end = clock.now() + timedelta(minutes=6)
        while clock.now() < end:
            svc.history.add(signals.read())
            clock.advance(2)
        svc.tick()
        self.assertTrue(seen, "status.json was not rewritten while the job ran")
        self.assertEqual(st.check_status(seen[0]), [])
        # The beat is stopped with the run: no thread keeps writing after the tick.
        self.assertFalse([t for t in __import__("threading").enumerate() if t.name == "daemon-status"])


class FakeClient:
    """Stands in for the helper's API: a live document or no answer."""

    def __init__(self, doc=None):
        self.doc = doc
        self.asked = 0

    def status(self):
        self.asked += 1
        return self.doc


class StatusCommandTests(unittest.TestCase):
    """``daemon status`` output in each situation."""

    def setUp(self):
        self.root = env.temp_dir(self)
        self.folder = service.daemon_folder(self.root)
        self.folder.mkdir(parents=True)

    def run_status(self, client=None, now=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cmd_daemon._status(self.root, client=client, now=now)
        return code, out.getvalue(), err.getvalue()

    def write_status(self, stamp):
        (self.folder / service.STATUS).write_text(json.dumps({"schema": "jobs.v2", "generated_at": stamp,
                                                              "daemon": {"state": "idle"}}), encoding="utf-8")

    def write_lock(self):
        """A lock file naming this process, so the helper counts as running."""
        pid = os.getpid()
        (self.folder / locks.LOCK_FILE).write_text(json.dumps({"pid": pid, "start": locks.process_start_time(pid)}),
                                                   encoding="utf-8")
        return pid

    def test_a_running_helper_is_asked_first(self):
        pid = self.write_lock()
        self.write_status("2026-12-20T13:00:00+00:00")
        client = FakeClient({"schema": "jobs.v2", "daemon": {"state": "translating"}})
        code, out, _ = self.run_status(client)
        self.assertEqual(code, 0)
        self.assertEqual(client.asked, 1)
        self.assertIn(f"process {pid}", out.splitlines()[0])
        self.assertIn("live status", out.splitlines()[0])
        self.assertEqual(json.loads("\n".join(out.splitlines()[1:]))["daemon"]["state"], "translating")

    def test_a_helper_that_does_not_answer_gets_the_file_with_its_age(self):
        pid = self.write_lock()
        self.write_status("2026-12-20T13:00:00+00:00")
        from datetime import datetime, timezone
        now = datetime(2026, 12, 20, 14, 12, 0, tzinfo=timezone.utc)
        code, out, _ = self.run_status(FakeClient(None), now)
        first = out.splitlines()[0]
        self.assertEqual(code, 0)
        self.assertIn("Status is 1 h 12 min old", first)
        self.assertIn(f"process {pid}) is running but did not answer", first)
        self.assertIn("stop the helper and start it again", first)
        self.assertIn('"state": "idle"', out)

    def test_no_helper_says_so_and_how_old_the_file_is(self):
        self.write_status("2026-12-20T13:00:00+00:00")
        from datetime import datetime, timezone
        now = datetime(2026, 12, 20, 13, 3, 0, tzinfo=timezone.utc)
        client = FakeClient({"never": "asked"})
        code, out, _ = self.run_status(client, now)
        self.assertEqual(client.asked, 0)
        self.assertIn("Status is 3 min 0 s old: no background helper is running", out.splitlines()[0])

    def test_no_file_keeps_the_old_message(self):
        code, out, err = self.run_status(FakeClient(None))
        self.assertEqual((code, out), (cmd_daemon.FAILED, ""))
        self.assertIn("No status file yet", err)


if __name__ == "__main__":
    unittest.main()
