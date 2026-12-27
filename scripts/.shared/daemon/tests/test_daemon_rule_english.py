"""Rule-made English is never the helper's model work, and set-aside texts are not queued again.

Why: a project's en-GB texts were handed to the background job, which leaves
them out of its model plan, so it set every one aside, ended "done" and was
queued again. These tests pin that the job's count makes them by the spelling
rules instead, that the planner queues only while the rules still have
something to write, and that texts a finished job set aside queue nothing.
Temp folders only; no model, no real project, no socket.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
# Cache isolation first (repo rule), then the hub and daemon test environments.
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402

import json  # noqa: E402
import unittest  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from unittest import mock  # noqa: E402

from daemon import idle_jobs, rule_english  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import status as st  # noqa: E402
from hub.translate import jobs  # noqa: E402
from hub.variants import english  # noqa: E402

# "a" is respelled in British English; "b" is the same there, so the rules never write it.
ENGLISH = {"a": "Color", "b": "Save"}


@dataclass(frozen=True)
class Entry:
    """Stand-in for registry.RegisteredProject."""

    name: str
    path: Path
    active: bool = True
    migration_approved: bool = True
    locales: tuple = ()


def job_for(locales) -> dict:
    """A helper job over *locales* for missing texts."""
    return {"job_id": "j-1", "scope": {"project": "synthetic", "locales": list(locales), "levels": ["missing"],
                                       "keys": []}}


class RuleEnglishTests(unittest.TestCase):
    """The job's count and the planner over a project with en-GB and French."""

    def setUp(self):
        self.project = wp.make_project(env.temp_dir(self), ENGLISH, {"en-GB": {}, "fr": {}})
        self.hub = env.temp_dir(self) / "hub"
        self.entry = Entry("synthetic", Path(self.project.root))

    def british(self) -> dict:
        """The en-GB file as it is on disk."""
        return json.loads((Path(self.project.root) / "l10n" / "bundle.l10n.en-GB.json").read_text(encoding="utf-8"))

    def run_items(self, allowed: bool) -> list:
        """The job's count, with the registry lookups answered here."""
        runner = jobs.JobRunner(self.hub)
        with mock.patch.object(runner, "_project", return_value=self.project), \
                mock.patch.object(runner, "_allowed", return_value=allowed):
            return runner.items(job_for(["en-GB", "fr"]))

    def test_job_leaves_rule_english_out_and_makes_it_by_rules(self):
        found = self.run_items(True)
        self.assertEqual({i.locale for i in found}, {"fr"})
        # Written with no model: only the respelled text; the unchanged one stays out of the file.
        self.assertEqual(self.british(), {"a": english.respell(ENGLISH["a"], "en-GB")})

    def test_job_writes_nothing_when_changes_are_not_allowed(self):
        self.assertEqual({i.locale for i in self.run_items(False)}, {"fr"})
        self.assertEqual(self.british(), {})

    def test_planner_queues_rule_english_only_while_something_is_left_to_write(self):
        before = idle_jobs.project_rows(self.entry, self.hub)
        self.assertEqual(idle_jobs.missing_locales(before), ["en-GB", "fr"])
        self.run_items(True)
        # "b" is still missing in en-GB, but the rules have nothing to write for it.
        after = idle_jobs.project_rows(self.entry, self.hub)
        self.assertEqual(idle_jobs.missing_locales(after), ["fr"])


    def fail_once(self, run_id: str, **patches) -> None:
        """One run of the write that does not succeed."""
        with mock.patch.multiple(rule_english.generate, **patches):
            try:
                rule_english.make(self.project, self.hub, ["en-GB"], run_id)
            except (OSError, ValueError):
                pass

    def fail_until_given_up(self, **patches) -> None:
        """Fail up to the limit, moving past each wait; the value is queued again only after its wait."""
        now = [1000.0]
        with mock.patch.object(rule_english.time, "time", side_effect=lambda: now[0]):
            for attempt in range(1, rule_english.MAX_ATTEMPTS + 1):
                self.fail_once(f"j-{attempt}-v", **patches)
                self.assertEqual(rule_english.pending_locales(self.project, self.hub), [], attempt)
                if attempt < rule_english.MAX_ATTEMPTS:
                    now[0] += rule_english.RETRY_AFTER[attempt - 1]
                    self.assertEqual(rule_english.pending_locales(self.project, self.hub), ["en-GB"], attempt)
            now[0] += 10 ** 6
            self.assertEqual(rule_english.pending_locales(self.project, self.hub), [])

    def test_quick_runs_in_a_short_outage_use_one_try(self):
        with mock.patch.object(rule_english.time, "time", return_value=1000.0):
            for n in range(5):
                self.fail_once(f"j-{n}-v", apply_plan=mock.Mock(side_effect=OSError("disk full")))
        with mock.patch.object(rule_english.time, "time", return_value=1000.0 + rule_english.RETRY_AFTER[0]):
            self.assertEqual(rule_english.pending_locales(self.project, self.hub), ["en-GB"])

    def test_a_write_that_raises_is_tried_a_limited_number_of_times(self):
        """Review fix: any error, a failed backup included, is retried and then given up."""
        from hub.write.backup import BackupError
        for error in (ValueError("boom"), BackupError("disk full"), PermissionError("locked")):
            with self.subTest(type(error).__name__):
                self.setUp()
                self.fail_until_given_up(apply_plan=mock.Mock(side_effect=error))

    def test_a_value_that_did_not_stick_is_tried_a_limited_number_of_times(self):
        """A refused or restored value was remembered at once or, before that, queued at every idle check."""
        self.fail_until_given_up(apply_plan=lambda project, plan, run_id: rule_english.generate.ApplyResult())

    def test_the_limit_holds_when_the_count_cannot_be_saved(self):
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk full")), \
                self.assertLogs("daemon.rule_english", "ERROR"):
            self.fail_until_given_up(apply_plan=mock.Mock(side_effect=ValueError("boom")))


class UndoneRuleEnglishTests(RuleEnglishTests):
    """An undone rule run is not written again by the next idle check."""

    def test_undone_values_are_not_queued_or_written_again(self):
        from daemon import rule_english  # noqa: PLC0415 - only this test reaches into it
        from hub.write import restore  # noqa: PLC0415

        self.run_items(True)
        backup = restore.load_run(self.project.backup_root, self.project.name, "j-1-v")
        items = restore.plan(self.project, backup)
        restore.apply(self.project, items, source_run="j-1-v", run_id="r-1", reason="test")
        rule_english.after_undo(self.project, self.hub, "j-1-v", items, [])
        self.assertEqual(self.british(), {})
        self.assertEqual(rule_english.pending_locales(self.project, self.hub), [])


class SetAsideTests(unittest.TestCase):
    """A job that completed nothing is not queued again for the same texts."""

    @dataclass(frozen=True)
    class Row:
        locale: str
        key: str
        source_hash: str
        level: str = "missing"

    def queued(self, rows, state):
        """Plan over *rows* after a job ending in *state* set ("fr", "a") aside."""
        entry = q.JobEntry(job={"scope": {"project": "demo"}})
        entry.state = state
        entry.finished = {("fr", "a"): {"outcome": q.PARKED, "source_hash": "h1"}}
        return idle_jobs.plan([Entry("demo", Path("."))], lambda _e: rows, set(), env.owner(
            surface="dashboard", session_verified=True), env.START,
            set_aside=idle_jobs.set_aside_texts([entry]))

    def test_same_texts_are_not_queued_again(self):
        decided = self.queued([self.Row("fr", "a", "h1")], st.DONE)
        self.assertEqual(decided.jobs, [])
        self.assertEqual(decided.skipped, [{"project": "demo", "why": idle_jobs.NOTHING_MISSING, "set_aside": 1}])

    def test_changed_english_or_a_new_text_is_queued(self):
        self.assertEqual(len(self.queued([self.Row("fr", "a", "h2")], st.DONE).jobs), 1)
        self.assertEqual(len(self.queued([self.Row("fr", "a", "h1"), self.Row("fr", "c", "h3")], st.DONE).jobs), 1)

    def test_a_failed_job_is_asked_again(self):
        self.assertEqual(len(self.queued([self.Row("fr", "a", "h1")], st.FAILED).jobs), 1)


if __name__ == "__main__":
    unittest.main()
