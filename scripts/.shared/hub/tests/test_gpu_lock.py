"""The machine-wide GPU lock shared with the Saropa Workspace extension (``hub.translate.gpu_lock``).

Only temp files and stand-in process checks: no model, server or real foreign process is touched.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub import causes  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.translate import gpu_lock, runner  # noqa: E402

MODEL = "fake-model:9b"
ENGLISH = {"a": "Open {0}", "b": "Save"}


class LockFileTests(unittest.TestCase):
    """The record follows the extension's convention and the held rules of Contacts' implementation."""

    def setUp(self):
        """A throwaway lock folder, named by the environment variable the tests use."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        env = mock.patch.dict(os.environ, {gpu_lock.DIR_ENV: self._tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.path = gpu_lock.lock_path("nllb-gpu")

    def write(self, **record):
        """Put a record from another job in place."""
        self.path.write_text(json.dumps(record), encoding="utf-8")

    def test_name_is_sanitized_and_defaults(self):
        """Characters outside the extension's set become dashes; no name means the shared default."""
        self.assertEqual(gpu_lock.lock_name({}), "nllb-gpu")
        self.assertEqual(gpu_lock.lock_name({"SAROPA_GPU_LOCK_NAME": "my gpu/lock"}), "my-gpu-lock")

    def test_record_has_the_extension_fields(self):
        """pid, host, startedAt (milliseconds) and label, in one JSON object, removed again on release."""
        with gpu_lock.holding("nllb-gpu"):
            record = json.loads(self.path.read_text(encoding="utf-8"))
            self.assertEqual(record["pid"], os.getpid())
            self.assertEqual(record["host"], socket.gethostname())
            self.assertEqual(record["label"], gpu_lock.LABEL)
            self.assertGreater(record["startedAt"], 10**12)
        self.assertFalse(self.path.exists())

    def test_live_foreign_holder_refuses(self):
        """A running process of another job holds the lock; its label is reported."""
        self.write(pid=424242, host=socket.gethostname(), startedAt=1, label="workspace-pin")
        with mock.patch.object(gpu_lock, "_process_stamp", return_value=0):
            with self.assertRaises(gpu_lock.GpuLockHeld) as caught:
                with gpu_lock.holding("nllb-gpu"):
                    self.fail("the block must not run")
        self.assertEqual(caught.exception.holder.label, "workspace-pin")
        # The other job's record is untouched by the refusal.
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["pid"], 424242)

    def test_dead_process_record_is_replaced(self):
        """A record of a process that no longer runs on this PC is stale and taken over."""
        self.write(pid=424242, host=socket.gethostname(), startedAt=1, label="crashed")
        with mock.patch.object(gpu_lock, "_process_stamp", return_value=None):
            with gpu_lock.holding("nllb-gpu"):
                self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["pid"], os.getpid())

    def test_other_host_and_unreadable_records_count_as_held(self):
        """A record from another PC cannot be tested, and a broken record is never assumed free."""
        self.write(pid=1, host="another-pc", startedAt=1, label="remote")
        self.assertIsNotNone(gpu_lock.holder_of(self.path, "nllb-gpu"))
        self.path.write_text("not json", encoding="utf-8")
        self.assertIsNotNone(gpu_lock.holder_of(self.path, "nllb-gpu"))

    def test_nested_use_neither_blocks_nor_releases(self):
        """A block inside a block of the same process runs, and the outer record stays until the outer ends."""
        with gpu_lock.holding("nllb-gpu"):
            with gpu_lock.holding("nllb-gpu"):
                pass
            self.assertTrue(self.path.exists())
        self.assertFalse(self.path.exists())

    def test_release_keeps_a_newer_holders_record(self):
        """Only this process's own record is deleted."""
        self.write(pid=424242, host=socket.gethostname(), startedAt=1, label="other")
        gpu_lock.release("nllb-gpu")
        self.assertTrue(self.path.exists())

    def test_unwritable_folder_never_stops_a_run(self):
        """A lock folder that cannot be created is skipped: the block still runs."""
        blocker = Path(self._tmp.name) / "file"
        blocker.write_text("x", encoding="utf-8")
        with mock.patch.dict(os.environ, {gpu_lock.DIR_ENV: str(blocker / "sub")}):
            ran = []
            with gpu_lock.holding("nllb-gpu"):
                ran.append(True)
        self.assertEqual(ran, [True])


class RunRefusalTests(unittest.TestCase):
    """``run_models`` refuses before any model loads when another job holds the GPU, and says why."""

    def setUp(self):
        """A temp project with two missing German texts and a throwaway lock folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        env = mock.patch.dict(os.environ, {gpu_lock.DIR_ENV: self._tmp.name, causes.PROGRESS_ENV: causes.PROGRESS_MODE})
        env.start()
        self.addCleanup(env.stop)
        self.project = wp.make_project(Path(self._tmp.name) / "p", ENGLISH, {"de": {}})
        self.settings = es.resolve({})
        self.plan = runner.plan_run(self.project, locales=["de"], settings=self.settings, model_for=lambda _l: MODEL)

    def test_refused_run_loads_nothing_and_names_the_holder(self):
        """Exit 1, one gpu_lock_held cause with the holder's label, and the backend never asked to load."""
        gpu_lock.lock_path().parent.mkdir(parents=True, exist_ok=True)
        gpu_lock.lock_path().write_text(json.dumps(
            {"pid": 424242, "host": socket.gethostname(), "startedAt": 1, "label": "workspace-pin"}), encoding="utf-8")
        backend = FakeBackend()
        err = io.StringIO()
        with mock.patch.object(gpu_lock, "_process_stamp", return_value=0), contextlib.redirect_stderr(err):
            code = run_cli.run_models(self.plan, self.settings, backend, "run-gpu")
        self.assertEqual(code, run_cli.EXIT_STOPPED)
        records = [json.loads(line[len(causes.CAUSE_PREFIX):]) for line in err.getvalue().splitlines()
                   if line.startswith(causes.CAUSE_PREFIX)]
        self.assertEqual([r["code"] for r in records], ["gpu_lock_held"])
        self.assertEqual(records[0]["holder"], "workspace-pin")
        self.assertIn("workspace-pin", err.getvalue())
        # The other job's record is still there and was not rewritten.
        self.assertEqual(json.loads(gpu_lock.lock_path().read_text(encoding="utf-8"))["pid"], 424242)

    def test_free_lock_lets_the_run_through_and_is_released(self):
        """No holder: the run proceeds (exit 0 with the fake backend) and the record is gone afterwards."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = run_cli.run_models(self.plan, self.settings, FakeBackend(), "run-gpu-free")
        self.assertNotIn("gpu_lock_held", err.getvalue())
        self.assertIn(code, (run_cli.EXIT_OK, run_cli.EXIT_STOPPED))
        self.assertFalse(gpu_lock.lock_path().exists())


if __name__ == "__main__":
    unittest.main()
