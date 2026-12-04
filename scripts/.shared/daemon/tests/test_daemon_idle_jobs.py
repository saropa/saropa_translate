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

from daemon import api, idle_jobs, schema, server  # noqa: E402
from daemon import hub_backend as hb  # noqa: E402
from daemon import queue as q  # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
