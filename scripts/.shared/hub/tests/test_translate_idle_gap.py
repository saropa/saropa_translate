"""The gap between strings of a run: the next request overlaps the save, and stores are not re-parsed.

Fake backends only; ``_hub_env`` makes any socket or subprocess fail. The
project is the WS09 synthetic bundle in a temp folder.
"""
from __future__ import annotations

import sys
import tempfile
import threading
import time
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
from hub.engines import settings as es  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.memory import _jsonl  # noqa: E402
from hub.memory import levels as lv  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402

ENGLISH = {"a": "Open {0}", "b": "Save", "c": "Close the window", "d": "Delete {0} now"}
# Long enough for a slow machine, short enough that a broken overlap fails the test quickly.
TIMEOUT = 10.0


class GatedBackend(FakeBackend):
    """A fake that records how many requests run at once and can hold one back."""

    def __init__(self, *args, **kwargs):
        """No request running yet; ``hold`` maps a call number to the event it waits for."""
        super().__init__(*args, **kwargs)
        self.running = 0
        self.most = 0
        self.finished = 0
        self.hold: dict[int, threading.Event] = {}
        self.started: dict[int, threading.Event] = {n: threading.Event() for n in range(1, 20)}
        self._lock = threading.Lock()

    def complete(self, call):
        """Count the request, wait when told to, then answer from the script."""
        with self._lock:
            self.running += 1
            self.most = max(self.most, self.running)
            number = len(self.calls) + 1
        try:
            self.started[number].set()
            if number in self.hold:
                self.hold[number].wait(TIMEOUT)
            return super().complete(call)
        finally:
            with self._lock:
                self.running -= 1
                self.finished += 1


class OverlapTests(unittest.TestCase):
    """``runner.execute`` with the request running ahead of the save."""

    def setUp(self):
        """A temp project with nothing translated into de."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": {}})

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def plan(self):
        """Every de string, with a fixed fake model."""
        return runner.plan_run(self.project, locales=["de"], settings=es.resolve({}),
                               model_for=lambda _l: "fake-model:9b")

    def test_next_request_runs_during_the_save(self):
        """While string n is reported, request n+1 is already at the model; never two at once."""
        backend = GatedBackend()
        plan = self.plan()
        total = len(plan.items)
        seen: list[str] = []

        def on_item(item, outcome, detail):
            """The following request must start before this report returns."""
            seen.append(item.key)
            if len(seen) < total:
                self.assertTrue(backend.started[len(seen) + 1].wait(TIMEOUT))

        report = runner.execute(plan, LadderEngine(backend), run_id="run-overlap", on_item=on_item)
        self.assertEqual(seen, [i.key for i in plan.items])
        self.assertEqual(report.counts(), {runner.WRITTEN: total})
        self.assertEqual(backend.most, 1)
        self.assertEqual(len(backend.calls), total)

    def test_transient_sends_nothing_more(self):
        """A transient answer stops the run with no request after it."""
        backend = GatedBackend(script=["ok", "timeout", "ok"])
        report = runner.execute(self.plan(), LadderEngine(backend), run_id="run-transient")
        self.assertEqual(report.stopped, "timeout")
        self.assertEqual(report.counts(), {runner.NOT_SENT: 3, runner.WRITTEN: 1})
        self.assertEqual(len(backend.calls), 2)

    def test_pause_writes_the_answer_in_and_sends_nothing_more(self):
        """A pause asked during the second request: both answers are written, nothing else is sent."""
        backend = GatedBackend()
        asked = []

        def should_pause():
            """Ask for the pause on the second check (after two answers are in)."""
            asked.append(True)
            return len(asked) >= 2

        plan = self.plan()
        report = runner.execute(plan, LadderEngine(backend), run_id="run-pause", should_pause=should_pause)
        self.assertEqual(report.stopped, runner.PAUSED)
        self.assertEqual(report.counts(), {runner.NOT_SENT: len(plan.items) - 2, runner.WRITTEN: 2})
        self.assertEqual(len(backend.calls), 2)
        # Nothing is left running at the model after a pause.
        self.assertEqual(backend.running, 0)

    def test_pause_not_asked_after_the_last_request(self):
        """The last answer ends the run as finished: a pause check then has nothing to hold back."""
        report = runner.execute(self.plan(), LadderEngine(GatedBackend()), run_id="run-no-pause",
                                should_pause=lambda: False)
        self.assertIsNone(report.stopped)

    def test_failed_save_waits_for_the_request_in_flight(self):
        """The error reaches the caller only after the request already sent has returned."""
        backend = GatedBackend()
        release = threading.Event()
        backend.hold[2] = release

        def settle(*args, **kwargs):
            """Let the second request finish a moment after the save has failed."""
            self.assertTrue(backend.started[2].wait(TIMEOUT))
            threading.Timer(0.2, release.set).start()
            raise OSError("disk full")

        with mock.patch.object(runner, "_settle", settle), self.assertRaises(OSError):
            runner.execute(self.plan(), LadderEngine(backend), run_id="run-failed-save")
        self.assertEqual((backend.running, backend.finished, len(backend.calls)), (0, 2, 2))

    def test_engine_error_comes_after_the_earlier_strings_are_saved(self):
        """An engine that raises on the second string still leaves the first saved."""

        def boom(call):
            """A real error, not a transient answer."""
            raise ValueError("bad option")

        written: list[str] = []
        backend = FakeBackend(script=["ok", boom])
        with self.assertRaises(ValueError):
            runner.execute(self.plan(), LadderEngine(backend), run_id="run-engine-error",
                           on_item=lambda item, outcome, detail: written.append(outcome))
        self.assertEqual(written, [runner.WRITTEN])

    def test_one_level_store_per_run_sees_other_writers(self):
        """The run builds one store, and a block added by someone else mid-run is obeyed."""
        plan = self.plan()
        blocked = plan.items[2]
        real = lv.LevelStore.for_project
        made: list[lv.LevelStore] = []

        def counting(root):
            """Count the stores made for the write path."""
            made.append(real(root))
            return made[-1]

        def on_item(item, outcome, detail):
            """After the first save, another store blocks a later string."""
            if item.key == plan.items[0].key:
                sid = StringId(blocked.ref.path, blocked.key, blocked.locale)
                real(self.project.root).transition(sid, lv.BLOCK, "owner", "owner", reason="keep English")

        with mock.patch.object(lv.LevelStore, "for_project", counting):
            report = runner.execute(plan, LadderEngine(FakeBackend()), run_id="run-store", on_item=on_item)
        self.assertEqual(len(made), 1)
        outcomes = {item.key: outcome for item, outcome, _detail in report.outcomes}
        self.assertEqual(outcomes[blocked.key], runner.REFUSED)
        self.assertEqual(report.counts(), {runner.REFUSED: 1, runner.WRITTEN: len(plan.items) - 1})


class IncrementalReadTests(unittest.TestCase):
    """``_jsonl``: only new lines are parsed, with the same answers as a full read."""

    def setUp(self):
        """An empty store file in a temp folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "store.jsonl"
        self.cache = _jsonl.CachedRecords(self.path, lambda path, number, rec: None)

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    @staticmethod
    def rec(key, when):
        """One minimal record."""
        return {"resource": "r", "key": key, "locale": "de", "time": when}

    def keys(self):
        """Keys in the order the cache holds them."""
        return [r["key"] for r in self.cache.all()]

    def test_an_append_parses_only_the_new_line(self):
        """After an append the earlier records are not parsed again, by the query or the next append."""
        _jsonl.append_record(self.path, self.rec("a", "1"))
        _jsonl.append_record(self.path, self.rec("b", "2"))
        self.assertEqual(self.keys(), ["a", "b"])
        _jsonl.append_record(self.path, self.rec("c", "3"))
        self.cache.forget()
        real = _jsonl.json.loads
        parsed: list[str] = []
        with mock.patch.object(_jsonl.json, "loads", lambda line: parsed.append(line) or real(line)):
            self.assertEqual(self.keys(), ["a", "b", "c"])
            _jsonl.append_record(self.path, self.rec("d", "4"))
        # "c" once for the query; the append checks what was added since its own last check.
        self.assertEqual(len([p for p in parsed if '"key":"a"' in p]), 0)

    def test_a_rewrite_is_read_whole(self):
        """A file replaced by other content drops everything held before."""
        _jsonl.append_record(self.path, self.rec("a", "1"))
        self.assertEqual(self.keys(), ["a"])
        self.path.write_bytes((_jsonl.encode(self.rec("z", "0")) + "\n").encode("utf-8"))
        self.assertEqual(self.keys(), ["z"])
        self.path.unlink()
        self.assertEqual(self.keys(), [])

    def test_an_older_record_is_sorted_in(self):
        """A record appended with an earlier time (a union merge) lands in history order."""
        _jsonl.append_record(self.path, self.rec("b", "2"))
        self.assertEqual(self.keys(), ["b"])
        _jsonl.append_record(self.path, self.rec("a", "1"))
        self.assertEqual(self.keys(), ["a", "b"])
        self.assertEqual([r["key"] for r in self.cache.of(StringId("r", "a", "de"))], ["a"])

    def test_a_damaged_tail_still_stops_reads_and_appends(self):
        """A bad line added later is named by its line number and nothing is appended after it."""
        _jsonl.append_record(self.path, self.rec("a", "1"))
        _jsonl.append_record(self.path, self.rec("b", "2"))
        self.assertEqual(self.keys(), ["a", "b"])
        with self.path.open("ab") as handle:
            handle.write(b"not json\n")
        # File times can be coarse; the size change alone must be enough.
        time.sleep(0.01)
        with self.assertRaisesRegex(_jsonl.StoreReadError, r":3: not JSON"):
            self.cache.all()
        before = self.path.read_bytes()
        with self.assertRaisesRegex(_jsonl.StoreReadError, r":3: not JSON"):
            _jsonl.append_record(self.path, self.rec("c", "3"))
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
