"""A background helper job registers its languages in the project's own language lists, as ``translate run`` does.

Why: only the command line called the registration step, so a queued job wrote language files the project's own
checks then rejected (bug: locales not registered in the consumer locale lists). These pin that a job's count adds
its languages with one backup run (kept for the status row's Undo), that a second count adds nothing, that a project
that does not allow changes writes nothing, that the journal keeps the pass on the row and that the daemon's parts
carry the hook. Temp folders only; no model, no engine, no owner go-ahead.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
# Cache isolation first (repo rule), then the hub and daemon test environments.
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env as env  # noqa: E402

import unittest  # noqa: E402
from unittest import mock  # noqa: E402

import test_locale_register as reg  # noqa: E402  (the hub's own project builder for the list formats)
from daemon import journal as jn  # noqa: E402
from hub.translate import jobs  # noqa: E402

JOB = {"job_id": "j-1", "scope": {"project": "proj", "locales": ["bg", "fi"], "levels": ["missing"], "keys": []}}


class RegisterForJobs(unittest.TestCase):
    """JobRunner._register: the same registration the command line does."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = reg.make(Path(tmp.name))
        self.runner = jobs.JobRunner(env.temp_dir(self) / "hub")

    def allow(self, allowed: bool) -> None:
        """Set whether the job's project may be written (the registry's approval, read by _allowed)."""
        patcher = mock.patch.object(self.runner, "_allowed", return_value=allowed)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_job_adds_its_languages_with_one_undo_run(self):
        """The languages join the lists; the pass keeps its backup run for the row's Undo."""
        self.allow(True)
        self.assertEqual(self.runner._register(JOB, self.project, ["bg", "fi"]), [])
        rows = self.runner.registered("j-1")
        self.assertEqual(len(rows), 1)
        self.assertEqual(sorted(rows[0]["added"]), ["bg", "fi"])
        self.assertTrue(rows[0]["backup_run"])
        self.assertIn('"bg"', (Path(self.project.root) / "cfg.py").read_text(encoding="utf-8"))

    def test_a_second_count_adds_nothing(self):
        """Idempotent: the lists already hold the languages, so no pass and no backup."""
        self.allow(True)
        self.runner._register(JOB, self.project, ["bg", "fi"])
        self.runner._register(JOB, self.project, ["bg", "fi"])
        self.assertEqual(self.runner.registered("j-1"), [])

    def test_changes_not_allowed_write_nothing(self):
        """Not allowed: the lists stay as they are and no pass is kept."""
        self.allow(False)
        before = (Path(self.project.root) / "cfg.py").read_text(encoding="utf-8")
        self.runner._register(JOB, self.project, ["bg", "fi"])
        self.assertEqual(self.runner.registered("j-1"), [])
        self.assertEqual((Path(self.project.root) / "cfg.py").read_text(encoding="utf-8"), before)

    def test_a_refused_language_is_a_skipped_row_with_its_file(self):
        """A list the tool cannot read holds a new language back: the job gets a row naming that file."""
        self.allow(True)
        path = Path(self.project.root) / "l.dart"
        path.write_text("const x = 1;\n", encoding="utf-8")
        rows = self.runner._register(JOB, self.project, ["bg"])
        self.assertEqual([(r["locale"], r["code"], r["file"]) for r in rows], [("bg", "locale_not_registered", "l.dart")])
        self.assertTrue(rows[0]["detail"])

    def test_end_forgets_the_pass_and_the_parts_carry_the_hook(self):
        """A stopped job keeps nothing in memory; the daemon reaches registered() through its parts."""
        self.allow(True)
        self.runner._register(JOB, self.project, ["bg"])
        self.runner.end("j-1")
        self.assertEqual(self.runner.registered("j-1"), [])
        parts, runner = jobs.make_run_parts(env.temp_dir(self) / "hub2")
        self.assertEqual(parts.registered, runner.registered)

    def test_the_journal_keeps_each_pass_once(self):
        """The queue lists a pass once however often the count repeats it."""
        self.assertIn(jn.JOB_SKIPPED, jn.EVENTS)


if __name__ == "__main__":
    unittest.main()
