"""The background helper never blocks a language without issues (owner rule, contacts duplicate-key report).

Why: one language file the hub cannot read (an Arabic ARB that lists a key
twice) failed the helper's whole job and its idle queue, so every other
language waited too. These tests pin that the helper's count leaves out only
the unreadable language and names it (JobRunner.skipped), that the service
journals it into the job's status row (JOB_SKIPPED, the row's "skipped"
field, kept over a reopen and cleared by a clean count), and that the idle
queue's rows still cover the readable languages. Temp folders only; no model,
no real project, no socket.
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

import unittest  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from unittest import mock  # noqa: E402

from daemon import idle_jobs, service, worker  # noqa: E402
from daemon import journal as jn  # noqa: E402
from daemon import queue as q  # noqa: E402
from daemon import scheduler as sch  # noqa: E402
from daemon import settings as cfg  # noqa: E402
from daemon import status as st  # noqa: E402
from hub.translate import jobs  # noqa: E402

ENGLISH = {"a": "Open", "b": "Save", "c": "Close"}
# German as an editor left it: "b" twice with different texts, so the file cannot be read.
GERMAN_DUPES = '{\n  "a": "Öffnen",\n  "b": "Speichern",\n  "b": "Sichern"\n}\n'
# One skipped-language row as hub.causes.skipped_rows gives it.
ROW = {"locale": "de", "resource": "bundle", "file": "l10n/bundle.l10n.de.json", "code": "duplicate_keys",
       "detail": "duplicate key 'b'", "key": "b"}


def project_with_german_dupes(tmp: Path):
    """A project with German (unreadable: duplicate keys) and French (readable, two texts missing)."""
    project = wp.make_project(tmp, ENGLISH, {"de": {}, "fr": {"a": "Ouvrir"}})
    (Path(project.root) / "l10n" / "bundle.l10n.de.json").write_text(GERMAN_DUPES, encoding="utf-8", newline="")
    return project


def job_for(locales, job_id="j-1") -> dict:
    """A helper job over *locales* at every level a missing text can have."""
    return {"job_id": job_id, "scope": {"project": "demo", "locales": list(locales), "levels": ["missing"],
                                        "keys": []}}


class JobRunnerTests(unittest.TestCase):
    """The helper's count: the readable languages are counted, the unreadable one is named."""

    def setUp(self):
        self.project = project_with_german_dupes(env.temp_dir(self))
        self.runner = jobs.JobRunner(env.temp_dir(self) / "hub")
        # The registry lookup is the daemon's business; the count reads this project.
        patcher = mock.patch.object(self.runner, "_project", return_value=self.project)
        patcher.start()
        self.addCleanup(patcher.stop)

    def allow(self, allowed: bool) -> None:
        """Set whether the job's project may be written (the registry's approval, read by _allowed)."""
        patcher = mock.patch.object(self.runner, "_allowed", return_value=allowed)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_items_fix_the_duplicates_then_count_the_language(self):
        """Owner decision: German is fixed (backup kept) and its texts join the job, the removed one included."""
        self.allow(True)
        found = self.runner.items(job_for(["de", "fr"]))
        self.assertIn(("de", "b"), {(i.locale, i.key) for i in found})
        self.assertIn("fr", {i.locale for i in found})
        self.assertEqual(self.runner.skipped("j-1"), [])
        fixed = self.runner.fixed("j-1")
        self.assertEqual([(r["locale"], r["removed"]) for r in fixed], [("de", ["b"])])
        self.assertTrue(fixed[0]["backup_run"])

    def test_changes_not_allowed_skip_with_allow_changes(self):
        """Not allowed: French is counted, German is skipped with the cause whose fix is Allow Changes."""
        self.allow(False)
        found = self.runner.items(job_for(["de", "fr"]))
        self.assertEqual({i.locale for i in found}, {"fr"})
        rows = self.runner.skipped("j-1")
        self.assertEqual([(r["locale"], r["code"], r.get("key")) for r in rows], [("de", "duplicate_keys_not_allowed", "b")])
        self.assertEqual(self.runner.fixed("j-1"), [])

    def test_a_job_for_other_languages_names_nothing(self):
        """A French-only job has no German news to give and never rewrites the German file."""
        self.allow(True)
        self.runner.items(job_for(["fr"]))
        self.assertEqual((self.runner.skipped("j-1"), self.runner.fixed("j-1")), ([], []))
        self.assertEqual((Path(self.project.root) / "l10n" / "bundle.l10n.de.json").read_text(encoding="utf-8"), GERMAN_DUPES)

    def test_end_forgets_the_skipped_languages(self):
        """A stopped job keeps nothing in memory (the journal holds the status)."""
        self.allow(False)
        self.runner.items(job_for(["de", "fr"]))
        self.runner.end("j-1")
        self.assertEqual((self.runner.skipped("j-1"), self.runner.fixed("j-1")), ([], []))

    def test_run_parts_carry_the_hook(self):
        """The daemon's parts reach skipped(), or the service could never name the language."""
        parts, runner = jobs.make_run_parts(env.temp_dir(self) / "hub2")
        self.assertEqual((parts.skipped, parts.fixed), (runner.skipped, runner.fixed))


class Gpu:
    """A GpuLock stand-in that is always free."""

    # How the last acquire went, as the real lock reports it (the service checks for "abandoned").
    last = "acquired"

    def acquire(self, timeout_ms=0):
        """Always granted."""
        return True

    def release(self):
        """Nothing to release."""


class ServiceTests(unittest.TestCase):
    """The service journals the skipped languages into the job's status row and runs the rest."""

    def setUp(self):
        self.root = env.temp_dir(self)
        self.clock = env.fake_clock()
        self.skipped = [dict(ROW)]
        self.fixed: list = []

    def make(self):
        """A service whose count gives two French texts and names German as skipped."""
        def translate(job, item):
            return worker.Outcome(worker.OUT_OK, value="v")

        items = [worker.Item("fr", f"k{i}", f"Source {i}", f"h{i}", "c") for i in range(2)]
        parts = service.RunParts(translate, lambda job, loc, vals: {}, lambda job: list(items),
                                 skipped=lambda job_id: [dict(r) for r in self.skipped],
                                 fixed=lambda job_id: [dict(r) for r in self.fixed])
        self.svc = service.Service(self.root, clock=self.clock, parts=parts, settings_loader=lambda: cfg.resolve({}),
                                   keep_awake=sch.FakeKeepAwake(), gpu_lock=Gpu(), nightly=env.temp_dir(self))
        return self.svc

    def test_skipped_language_is_named_and_the_rest_runs(self):
        """The job ends done for French while its status row names German with its cause."""
        svc = self.make()
        job_id = svc.queue.add(env.job(self.clock.now(), window="now")).job_id
        # Admission says go at every string (no machine readings in a test), so the French texts run to the end.
        go = mock.Mock(admitted=True, reason=None, params={})
        with mock.patch.object(svc, "_read", return_value=object()),                 mock.patch.object(service.adm, "decide", return_value=go):
            svc._run(svc.queue.get(job_id))
        row = next(r for r in svc.queue.status_rows() if r["job_id"] == job_id)
        self.assertEqual((row["state"], row["done"]), (st.DONE, 2))
        self.assertEqual([(r["locale"], r["code"]) for r in row["skipped"]], [("de", "duplicate_keys")])
        # Kept over a restart: the journal replays it.
        again = q.JobQueue.open(svc.queue.journal.path, self.clock)
        self.assertEqual(again.get(job_id).skipped, [ROW])

    def test_a_clean_count_clears_the_name(self):
        """A language fixed since the last count is no longer named."""
        svc = self.make()
        job_id = svc.queue.add(env.job(self.clock.now(), window="now")).job_id
        svc.queue.record(jn.JOB_SKIPPED, job_id=job_id, skipped=[dict(ROW)])
        self.skipped = []
        svc._run(svc.queue.get(job_id))
        self.assertEqual(svc.queue.get(job_id).skipped, [])

    def test_fixed_files_are_kept_on_the_row_for_undo(self):
        """Each fix the count made is journaled on the job's row with its backup run, once, and kept over a restart."""
        svc = self.make()
        self.skipped = []
        self.fixed = [{"file": "l10n/bundle.l10n.de.json", "locale": "de", "collapsed": [], "removed": ["b"],
                       "meta_removed": [], "backup_run": "duplicate-keys-1"}]
        job_id = svc.queue.add(env.job(self.clock.now(), window="now")).job_id
        svc._run(svc.queue.get(job_id))
        # The same fix reported again (a second count) is not listed twice.
        svc.queue.record(jn.JOB_SKIPPED, job_id=job_id, skipped=[], fixed=self.fixed)
        row = next(r for r in svc.queue.status_rows() if r["job_id"] == job_id)
        self.assertEqual([(r["locale"], r["backup_run"]) for r in row["fixed"]], [("de", "duplicate-keys-1")])
        again = q.JobQueue.open(svc.queue.journal.path, self.clock)
        self.assertEqual(again.get(job_id).fixed, self.fixed)

    def test_fixes_without_undo_are_all_kept(self):
        """Review finding 6: two fixes with no Undo record (backup_run None) are two fixes, not one."""
        svc = self.make()
        job_id = svc.queue.add(env.job(self.clock.now(), window="now")).job_id
        first = {"file": "l10n/bundle.l10n.de.json", "locale": "de", "collapsed": [], "removed": ["b"], "backup_run": None}
        second = dict(first, file="l10n/bundle.l10n.ar.json", locale="ar")
        svc.queue.record(jn.JOB_SKIPPED, job_id=job_id, skipped=[], fixed=[first])
        svc.queue.record(jn.JOB_SKIPPED, job_id=job_id, skipped=[], fixed=[first, second])
        self.assertEqual([r["locale"] for r in svc.queue.get(job_id).fixed], ["de", "ar"])

    def test_status_document_passes_its_check_with_skipped(self):
        """The additive field keeps jobs.v1 valid."""
        svc = self.make()
        job_id = svc.queue.add(env.job(self.clock.now(), window="now")).job_id
        svc._run(svc.queue.get(job_id))
        doc = st.build(self.clock.now(), st.daemon_block(), svc.queue.status_rows())
        self.assertEqual(st.check_status(doc), [])


@dataclass
class Entry:
    """A registry entry as idle_jobs reads it."""

    name: str
    path: Path


class IdleRowsTests(unittest.TestCase):
    """The idle queue counts the readable languages instead of failing the project."""

    def test_project_rows_queue_the_duplicate_language_too(self):
        """Owner decision: the duplicate language is queued (its job fixes the file), and planning writes nothing."""
        project = project_with_german_dupes(env.temp_dir(self))
        rows = idle_jobs.project_rows(Entry(project.name, Path(project.root)))
        self.assertEqual(idle_jobs.missing_locales(rows), ["de", "fr"])
        self.assertEqual((Path(project.root) / "l10n" / "bundle.l10n.de.json").read_text(encoding="utf-8"), GERMAN_DUPES)

    def test_a_file_the_fix_cannot_change_queues_nothing(self):
        """Review finding 3: a protected folder or a file the fix refuses gets no stand-in, so no empty job repeats."""
        project = project_with_german_dupes(env.temp_dir(self))
        entry = Entry(project.name, Path(project.root))
        with mock.patch("hub.write.approval.is_read_only", return_value=True):
            self.assertEqual(idle_jobs.missing_locales(idle_jobs.project_rows(entry)), ["fr"])
        with mock.patch("hub.write.duplicate_keys.plan_bytes", side_effect=jobs.duplicate_keys.DuplicateFixError("no")):
            self.assertEqual(idle_jobs.missing_locales(idle_jobs.project_rows(entry)), ["fr"])


if __name__ == "__main__":
    unittest.main()
