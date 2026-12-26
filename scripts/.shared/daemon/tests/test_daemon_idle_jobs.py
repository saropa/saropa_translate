"""Tests for idle-run jobs (UI reorganization plan 9.2, work item 17).

Why: turning on "Translate when the PC is idle" is the owner's go-ahead for
scheduled jobs, so the helper must queue exactly the jobs the owner asked
for: one idle job per included project that allows changes and has missing
texts, never a second job for a project that already waits, and never a
job from a helper started in an agent session. Every other project must get
a reason the screen can turn into a fix. No real project is read, no job is
run and no model is started: rows are injected and the queue is a temp
journal.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import unittest  # noqa: E402
from dataclasses import dataclass  # noqa: E402

from daemon import api, idle_jobs, locks, schema, server  # noqa: E402
from daemon import hub_backend as hb  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import service  # noqa: E402
from daemon import settings as cfg  # noqa: E402
from daemon import status as st  # noqa: E402


@dataclass(frozen=True)
class Row:
    """Stand-in for hub.audit.levels.Row (the fields idle_jobs reads)."""

    locale: str
    level: str


@dataclass(frozen=True)
class Entry:
    """Stand-in for registry.RegisteredProject."""

    name: str
    active: bool = True
    migration_approved: bool = True
    locales: tuple = ()
    path: Path = Path(".")


class PlanTests(unittest.TestCase):
    """idle_jobs.plan: one job or one reason per project."""

    def setUp(self):
        self.owner = env.owner(surface="dashboard", session_verified=True)

    def _plan(self, projects, rows, open_names=frozenset()):
        """Plan with *rows* keyed by project name; a missing key raises like an unreadable project."""
        return idle_jobs.plan(projects, lambda e: rows[e.name], set(open_names), self.owner, env.START)

    def test_one_idle_job_over_missing_locales(self):
        decided = self._plan([Entry("demo")], {"demo": [Row("fr", "missing"), Row("de", "missing"),
                                                        Row("es", "translated"), Row("fr", "failed")]})
        self.assertEqual(len(decided.jobs), 1)
        job = decided.jobs[0]
        # Only missing texts, in the idle window, for the locales that have them.
        self.assertEqual(job["scope"]["locales"], ["de", "fr"])
        self.assertEqual(job["scope"]["levels"], ["missing"])
        self.assertEqual(job["scope"]["keys"], [])
        self.assertEqual(job["window"], schema.WINDOW_IDLE)
        self.assertEqual(schema.check_job(job), [])
        self.assertEqual(decided.skipped, [])

    def test_every_other_project_gets_a_reason(self):
        projects = [Entry("off", active=False), Entry("locked", migration_approved=False), Entry("waiting"),
                    Entry("broken"), Entry("done")]
        decided = self._plan(projects, {"waiting": [Row("fr", "missing")], "done": [Row("fr", "translated")]},
                             open_names={"waiting"})
        self.assertEqual(decided.jobs, [])
        self.assertEqual([(s["project"], s["why"]) for s in decided.skipped],
                         [("off", idle_jobs.NOT_INCLUDED), ("locked", idle_jobs.CHANGES_NOT_ALLOWED),
                          ("waiting", idle_jobs.ALREADY_QUEUED), ("broken", idle_jobs.UNREADABLE),
                          ("done", idle_jobs.NOTHING_MISSING)])

    def test_registry_locale_limit_is_kept(self):
        decided = self._plan([Entry("demo", locales=("fr",))], {"demo": [Row("fr", "missing"), Row("de", "missing")]})
        self.assertEqual(decided.jobs[0]["scope"]["locales"], ["fr"])

    def test_priority_follows_the_owner_project_order(self):
        """The first project in the owner's order gets the lowest idle priority; all sit behind priority 0."""
        decided = self._plan([Entry("first"), Entry("second")],
                             {"first": [Row("fr", "missing")], "second": [Row("fr", "missing")]})
        self.assertEqual([(j["scope"]["project"], j["priority"]) for j in decided.jobs],
                         [("first", idle_jobs.IDLE_PRIORITY_BASE), ("second", idle_jobs.IDLE_PRIORITY_BASE + 1)])

    def test_open_projects_ignores_finished_jobs(self):
        clock = env.fake_clock()
        queue = q.JobQueue.open(env.temp_dir(self) / "journal.jsonl", clock)
        waiting = queue.add(env.job(project="a"))
        ended = queue.add(env.job(project="b"))
        queue.cancel(ended.job_id)
        self.assertEqual(idle_jobs.open_projects(queue.entries.values()), {"a"})
        self.assertEqual(waiting.state, st.QUEUED)


class BackendTests(unittest.TestCase):
    """The jobs.queue_idle action through HubBackend."""

    def setUp(self):
        self.clock = env.fake_clock()
        self.root = env.temp_dir(self)
        self.queue = q.JobQueue.open(self.root / "journal.jsonl", self.clock)
        self.backend = hb.HubBackend(self.root, self.queue, lambda: {}, clock=self.clock, agent_env=lambda: [])
        self.backend._projects = lambda: [Entry("demo"), Entry("off", active=False)]
        self.backend._idle_rows = lambda e: [Row("fr", "missing")]

    def test_action_is_known_with_no_fields(self):
        self.assertEqual(api.check_action({"kind": "jobs.queue_idle"}), [])

    def test_queues_once_then_reports_already_queued(self):
        first = self.backend.act({"kind": "jobs.queue_idle"})
        self.assertEqual([(j["project"], j["locales"]) for j in first["queued"]], [("demo", ["fr"])])
        self.assertEqual(first["skipped"], [{"project": "off", "why": idle_jobs.NOT_INCLUDED}])
        entry = self.queue.get(first["queued"][0]["job_id"])
        # The owner record of a click on a token-checked surface: valid, so the helper's gate accepts the job.
        self.assertEqual(schema.check_owner(entry.job["owner"]), [])
        second = self.backend.act({"kind": "jobs.queue_idle"})
        self.assertEqual(second["queued"], [])
        self.assertIn({"project": "demo", "why": idle_jobs.ALREADY_QUEUED}, second["skipped"])
        self.assertEqual(len(self.queue.entries), 1)

    def test_queue_runs_idle_jobs_in_project_order_after_owner_runs(self):
        """Owner order b, a: b's idle job runs first; a job the owner started (priority 0) runs before both."""
        self.backend._projects = lambda: [Entry("b"), Entry("a")]
        self.backend.act({"kind": "jobs.queue_idle"})
        now_job = self.queue.add(env.job(project="c", window=schema.WINDOW_NOW))
        order = [self.queue.entries[i].job["scope"]["project"] for i in self.queue.order]
        self.assertEqual(order, ["c", "b", "a"])
        self.assertEqual(self.queue.next_job().job_id, now_job.job_id)

    def test_reordered_projects_move_their_waiting_idle_jobs(self):
        """The owner moves a above b after both were queued; the next queue_idle puts a's job first."""
        self.backend._projects = lambda: [Entry("b"), Entry("a")]
        self.backend.act({"kind": "jobs.queue_idle"})
        self.backend._projects = lambda: [Entry("a"), Entry("b")]
        again = self.backend.act({"kind": "jobs.queue_idle"})
        # No second job: both still wait, only their places changed.
        self.assertEqual(again["queued"], [])
        order = [self.queue.entries[i].job["scope"]["project"] for i in self.queue.order]
        self.assertEqual(order, ["a", "b"])

    def test_helper_started_by_an_agent_queues_nothing(self):
        self.backend.agent_env = lambda: ["CLAUDECODE"]
        with self.assertRaises(server.ActionError) as ctx:
            self.backend.act({"kind": "jobs.queue_idle"})
        self.assertEqual(ctx.exception.code, api.ERR_REFUSED)
        self.assertEqual(len(self.queue.entries), 0)

    def test_helper_started_by_an_agent_refuses_before_reading_projects(self):
        """Fix: the refusal came only after every project was read."""
        read, refused = [], []
        self.backend.agent_env = lambda: ["CLAUDE_AGENT_SDK_VERSION"]
        self.backend._projects = lambda: read.append(1) or []
        self.backend.on_refused = lambda kind, problems: refused.append((kind, problems))
        with self.assertRaises(server.ActionError) as ctx:
            self.backend.act({"kind": "jobs.queue_idle"})
        self.assertEqual(read, [])
        # Same words and same log entry as the gate gave before.
        self.assertEqual(ctx.exception.problems, [schema.agent_refusal(["CLAUDE_AGENT_SDK_VERSION"])])
        self.assertEqual([kind for kind, _ in refused], ["jobs.queue_idle"])

    def test_status_says_a_check_runs_then_how_it_ended(self):
        """The client gives up after a time limit; the status carries the outcome of a check of any length."""
        seen = []

        def rows(_entry):
            """Read the status from inside the running check."""
            seen.append(self.backend.status()["idle_check"])
            return [Row("fr", "missing")]

        self.backend._idle_rows = rows
        before = self.backend.status()["idle_check"]
        self.assertEqual((before["running"], before["finished"], before["result"], before["refused"]),
                         (False, 0, None, None))
        answer = self.backend.act({"kind": "jobs.queue_idle"})
        self.assertEqual((seen[0]["running"], seen[0]["finished"]), (True, 0))
        after = self.backend.status()["idle_check"]
        self.assertEqual((after["running"], after["finished"], after["result"]), (False, 1, answer))
        self.assertEqual(after["instance"], before["instance"])

    def test_a_check_that_queues_nothing_still_reports_its_result(self):
        self.backend._idle_rows = lambda e: []
        self.backend.act({"kind": "jobs.queue_idle"})
        check = self.backend.status()["idle_check"]
        self.assertEqual((check["finished"], check["result"]["queued"]), (1, []))

    def test_an_agent_started_helper_says_so_with_a_code(self):
        self.backend.agent_env = lambda: ["CLAUDECODE"]
        self.assertEqual(self.backend.status()["idle_check"]["refused"], idle_jobs.REFUSED_AGENT_SESSION)
        with self.assertRaises(server.ActionError):
            self.backend.act({"kind": "jobs.queue_idle"})
        check = self.backend.status()["idle_check"]
        self.assertEqual((check["running"], check["finished"], check["result"]), (False, 1, None))

    def test_only_jobs_a_person_queued_want_a_helper(self):
        """Overnight jobs the owner queued count; the switch's own jobs and ended ones do not."""
        self.backend.act({"kind": "jobs.queue_idle"})
        entries = self.queue.entries.values
        self.assertEqual(idle_jobs.owner_waiting(entries(), self.clock.now()), 0)
        own = self.queue.add(env.job(project="c", window=schema.WINDOW_OVERNIGHT))
        self.assertEqual(idle_jobs.owner_waiting(entries(), self.clock.now()), 1)
        self.queue.cancel(own.job_id)
        self.assertEqual(idle_jobs.owner_waiting(entries(), self.clock.now()), 0)

    def test_ask_during_a_check_is_refused_at_once(self):
        """Fix: later asks waited for the lock, one parked server thread each (the memory leak)."""
        inner = []

        def rows(_entry):
            """Ask again from inside the running check; a blocking lock would hang here."""
            try:
                self.backend.act({"kind": "jobs.queue_idle"})
            except server.ActionError as exc:
                inner.append((exc.code, exc.problems))
            return [Row("fr", "missing")]

        self.backend._idle_rows = rows
        first = self.backend.act({"kind": "jobs.queue_idle"})
        self.assertEqual(inner, [(api.ERR_REFUSED, [hb.IDLE_BUSY])])
        self.assertEqual(len(first["queued"]), 1)
        # The lock is free again afterwards.
        self.backend._idle_rows = lambda e: [Row("fr", "missing")]
        self.assertEqual(self.backend.act({"kind": "jobs.queue_idle"})["queued"], [])

    def test_a_failed_check_frees_the_lock(self):
        """A check that raised must not leave every later ask reading busy."""
        def broken():
            """An unreadable registry."""
            raise ValueError("broken")

        self.backend._projects = broken
        with self.assertRaises(server.ActionError):
            self.backend.act({"kind": "jobs.queue_idle"})
        self.assertFalse(self.backend._idle_lock.locked())


class SkipDetailTests(unittest.TestCase):
    """A skip the person has to act on says why, and a protected project never asks for Allow Changes."""

    def setUp(self):
        self.owner = env.owner(surface="dashboard", session_verified=True)
        self.root = env.temp_dir(self)

    def test_protected_project_is_read_only_not_unallowed(self):
        entry = Entry("saropa_lints", migration_approved=False, path=self.root / "saropa_lints")
        decided = idle_jobs.plan([entry], lambda e: [], set(), self.owner, env.START)
        self.assertEqual(decided.skipped, [{"project": "saropa_lints", "why": idle_jobs.READ_ONLY}])

    def test_no_settings_anywhere_is_its_own_cause(self):
        entry = Entry("demo", path=self.root)
        decided = idle_jobs.plan([entry], idle_jobs.project_rows, set(), self.owner, env.START)
        self.assertEqual(decided.skipped, [{"project": "demo", "why": idle_jobs.UNREADABLE, "cause": "no_settings",
                                            "reason": "", "file": None}])

    def test_settings_kept_in_the_tool_folder_are_read_and_a_fault_names_the_file(self):
        hub = self.root / "hub"
        held = hub / "project_configs" / "demo.json"
        held.parent.mkdir(parents=True)
        held.write_text('{"schema": "wrong"}', encoding="utf-8")
        entry = Entry("demo", path=self.root)
        decided = idle_jobs.plan([entry], lambda e: idle_jobs.project_rows(e, hub), set(), self.owner, env.START,
                                 hub_root=hub)
        skip = decided.skipped[0]
        self.assertEqual((skip["cause"], skip["file"]), ("error", str(held)))
        self.assertIn("schema", skip["reason"])


class SwitchJobTests(unittest.TestCase):
    """A job the idle switch queued lives only while the owner's choices still cover it."""

    def setUp(self):
        self.clock = env.fake_clock()
        self.root = env.temp_dir(self)
        self.queue = q.JobQueue.open(self.root / "journal.jsonl", self.clock)
        self.backend = hb.HubBackend(self.root, self.queue, lambda: {}, clock=self.clock, agent_env=lambda: [])
        self.projects = [Entry("demo"), Entry("other")]
        self.backend._projects = lambda: self.projects
        self.backend._idle_rows = lambda e: [Row("fr", "missing")]

    def _queued(self):
        """Queue the idle jobs and return them by project name."""
        answer = self.backend.act({"kind": "jobs.queue_idle"})
        return {j["project"]: self.queue.get(j["job_id"]) for j in answer["queued"]}

    def test_switch_off_cancels_switch_jobs_only(self):
        jobs = self._queued()
        mine = self.queue.add(env.job(project="mine", window=schema.WINDOW_IDLE))
        self.queue.pause(jobs["other"].job_id)
        self.assertEqual(api.check_action({"kind": "jobs.cancel_idle"}), [])
        answer = self.backend.act({"kind": "jobs.cancel_idle"})
        self.assertEqual(set(answer["canceled"]), {e.job_id for e in jobs.values()})
        self.assertEqual({e.state for e in jobs.values()}, {st.STOPPED})
        # A run the person queued for the idle window themselves is theirs.
        self.assertEqual(mine.state, st.QUEUED)

    def test_run_now_job_is_kept(self):
        jobs = self._queued()
        self.queue.run_now(jobs["demo"].job_id)
        self.backend.act({"kind": "jobs.cancel_idle"})
        self.assertEqual(jobs["demo"].state, st.QUEUED)

    def test_left_out_unapproved_or_removed_projects_are_uncovered(self):
        jobs = self._queued()
        entries = list(self.queue.entries.values())
        for projects in ([Entry("demo", active=False), Entry("other")],
                         [Entry("demo", migration_approved=False), Entry("other")], [Entry("other")],
                         [Entry("demo", locales=("de",)), Entry("other")]):
            self.assertEqual(idle_jobs.uncovered(entries, projects), [jobs["demo"].job_id])
        # The same tag written either way is still covered.
        self.assertEqual(idle_jobs.uncovered(entries, [Entry("demo", locales=("FR",)), Entry("other")]), [])

    def test_next_ask_drops_a_left_out_project(self):
        jobs = self._queued()
        self.projects = [Entry("demo", active=False), Entry("other")]
        self.backend.act({"kind": "jobs.queue_idle"})
        self.assertEqual(jobs["demo"].state, st.STOPPED)
        self.assertEqual(jobs["other"].state, st.QUEUED)

    def test_owner_idle_window_run_keeps_its_priority(self):
        """Fix: reprioritize moved the person's own idle-window run behind the switch's jobs."""
        mine = self.queue.add(env.job(project="demo", window=schema.WINDOW_IDLE))
        self.backend.act({"kind": "jobs.queue_idle"})
        self.assertEqual(mine.job["priority"], 0)

    def test_unknown_origin_is_refused(self):
        job = env.job()
        job["origin"] = "anything"
        self.assertTrue(any(p.startswith("origin") for p in schema.check_job(job)))


class ServiceTests(unittest.TestCase):
    """The helper's own sweeps (service.py)."""

    def setUp(self):
        self.clock = env.fake_clock()
        self.root = env.temp_dir(self)
        self.daemon = service.Service(self.root, clock=self.clock, nightly=self.root / "nightly", port=0,
                                      settings_loader=cfg.DaemonSettings)
        self.projects = [Entry("demo")]
        self.daemon._projects = lambda: self.projects

    def _switch_job(self):
        """One job as the idle switch queues it."""
        return self.daemon.queue.add(env.job(project="demo", window=schema.WINDOW_IDLE, priority=100,
                                             origin=schema.ORIGIN_IDLE_SWITCH))

    def test_tick_drops_a_project_left_out(self):
        entry = self._switch_job()
        self.daemon.tick()
        self.assertEqual(entry.state, st.QUEUED)
        self.projects = [Entry("demo", active=False)]
        self.daemon.tick()
        self.assertEqual(entry.state, st.STOPPED)

    def test_unreadable_registry_reads_as_no_projects(self):
        daemon = service.Service(env.temp_dir(self), clock=self.clock)
        daemon.hub_root.joinpath("registry.yaml").write_text("not json", encoding="utf-8")
        self.assertEqual(daemon._projects(), [])

    def test_a_queued_owner_run_is_waiting_ahead_of_a_running_idle_job(self):
        entry = self._switch_job()
        self.daemon.queue.set_state(entry.job_id, st.RUNNING)
        self.assertFalse(self.daemon._owner_waiting(entry))
        self.daemon.queue.add(env.job(project="other", window=schema.WINDOW_NOW))
        self.assertTrue(self.daemon._owner_waiting(entry))

    def test_an_owner_run_never_yields_to_another(self):
        entry = self.daemon.queue.add(env.job(project="demo", priority=5))
        self.daemon.queue.set_state(entry.job_id, st.RUNNING)
        self.daemon.queue.add(env.job(project="other"))
        self.assertFalse(self.daemon._owner_waiting(entry))


class StopHolderTests(unittest.TestCase):
    """``daemon stop`` over a fake process table: no real process is ever signaled."""

    def setUp(self):
        self.folder = env.temp_dir(self)
        (self.folder / locks.LOCK_FILE).write_text('{"pid": 4242, "start": "s1"}', encoding="utf-8")
        (self.folder / "session.json").write_text("{}", encoding="utf-8")
        self.running = {4242: "s1"}
        self.killed = []

    def stop(self, kill=None):
        """Run stop_holder with the fake table."""
        def ends(pid, _signal):
            self.killed.append(pid)
            self.running.pop(pid, None)

        return locks.stop_holder(self.folder, start_of=self.running.get, kill=kill or ends, sleep=lambda s: None,
                                 session_file="session.json")

    def test_ends_the_lock_holder_and_removes_its_files(self):
        self.assertEqual(self.stop(), locks.STOPPED)
        self.assertEqual(self.killed, [4242])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_reused_pid_is_never_touched(self):
        self.running[4242] = "another process"
        self.assertEqual(self.stop(), locks.NOT_RUNNING)
        self.assertEqual(self.killed, [])

    def test_a_dead_helper_leaves_no_stale_session_behind(self):
        self.running.clear()
        self.assertEqual(self.stop(), locks.NOT_RUNNING)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_a_replacement_helper_keeps_its_files(self):
        """A new helper started while the old one was being stopped."""
        def replaced(pid, _signal):
            self.running.pop(pid)
            self.running[5151] = "s2"
            (self.folder / locks.LOCK_FILE).write_text('{"pid": 5151, "start": "s2"}', encoding="utf-8")

        self.assertEqual(self.stop(replaced), locks.STOPPED)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), [locks.LOCK_FILE, "session.json"])

    def test_no_lock_file_means_nothing_to_stop(self):
        (self.folder / locks.LOCK_FILE).unlink()
        self.assertEqual(self.stop(), locks.NOT_RUNNING)

    def test_a_process_that_will_not_end_is_reported(self):
        def denied(_pid, _signal):
            raise PermissionError("access denied")

        self.assertEqual(self.stop(denied), locks.NOT_STOPPED)
        self.assertEqual(self.stop(lambda pid, sig: None), locks.NOT_STOPPED)


if __name__ == "__main__":
    unittest.main()
