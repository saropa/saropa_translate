"""Staged translation: every engine answer is stored, audited and only then written (``hub.translate.holding``).

The model is the scripted fake backend. The project, its hub folder and the
holding database are temp folders, so nothing outside them changes.
"""
from __future__ import annotations

import dataclasses
import sys
import tempfile
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines.fake import FakeBackend  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.memory import echoes as echoes_module  # noqa: E402
from hub.memory.echoes import EchoStore  # noqa: E402
from hub.translate import holding, holding_store as hs, runner  # noqa: E402
from hub.translate.ladder import LadderEngine  # noqa: E402
from hub.validate import VALIDATOR_VERSION  # noqa: E402
from hub.translate.parking import HOLD_REPEAT, ParkingLot  # noqa: E402
from hub.write.commit import end_run  # noqa: E402

ENGLISH = {"a": "Open {0}", "b": "Save the file", "c": "Close the window"}
MODEL = "m:1"
PROVENANCE = dataclasses.asdict(runner.engine_provenance(MODEL, None, "10"))


class _Case(unittest.TestCase):
    """A German project with one value, a temp hub folder and its holding database."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The temp folders and the opened store."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": {"b": "Speichern"}})
        self.store = hs.HoldingStore.open(self.tmp / "hub", self.project.name)
        self.parking = ParkingLot.for_project(self.project.root)

    def tearDown(self):
        """End any open backup run and remove the temp folders."""
        for run_id in list(__import__("hub.write.commit", fromlist=["open_runs"]).open_runs()):
            end_run(run_id)
        self._tmp.cleanup()

    def plan(self, keys=None):
        """A German plan for *keys* (all missing texts by default)."""
        # Only a named key narrows the plan; None plans every missing text.
        extra = {"keys": keys} if keys else {}
        return runner.plan_run(self.project, settings=es.resolve({}), model_for=lambda _l: MODEL, locales=["de"], **extra)

    def go(self, script, keys=None, run_id="run-1"):
        """Execute a plan on the fake backend with this store; returns the report."""
        report = runner.execute(self.plan(keys), LadderEngine(FakeBackend(list(script))), run_id=run_id,
                                holding=self.store)
        end_run(run_id)
        return report

    def stage(self, key, value, previous=None, english=None, state=hs.PENDING, writer=holding.WRITER_RUN):
        """Stage one answer by hand, as an earlier process would have left it; returns its row."""
        row = hs.StagedAnswer(run_id="old", writer=writer, resource="l10n/bundle.l10n.de.json", resource_name="bundle",
                              key=key, locale="de", english=english or ENGLISH[key], previous=previous, value=value,
                              provenance=PROVENANCE, model=MODEL, prompt_version="10", state=state)
        return self.store.get(self.store.stage([row])[0])


class RunThroughTheStoreTests(_Case):
    """A run stores each answer, then writes it."""

    def test_passing_answers_are_written_and_marked_migrated(self):
        """Both missing texts reach the file and their rows are migrated."""
        report = self.go(["ok"])
        self.assertEqual(report.counts(), {runner.WRITTEN: 2})
        self.assertEqual(self.store.counts()[hs.MIGRATED], 2)
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "Openë {0}")

    def test_repeated_word_is_held_with_a_suggestion_and_never_written(self):
        """A word said twice is parked as repeated_words with the collapsed text as the way out."""
        report = self.go(["Offnen offnen {0}"], keys=["a"])
        self.assertEqual(report.counts(), {runner.PARKED: 1})
        self.assertNotIn("a", wp.locale_values(self.project, "de"))
        [row] = self.store.held()
        self.assertEqual((row.reason, row.way_out, row.suggestion), (HOLD_REPEAT, hs.REPAIR, "Offnen {0}"))
        self.assertEqual(row.value, "Offnen offnen {0}")
        # Problems and the next run read the park, which carries the answer and the suggestion.
        [park] = self.parking.open_parks()
        self.assertEqual((park["hold"], park["answer"], park["suggestion"]), (HOLD_REPEAT, "Offnen offnen {0}", "Offnen {0}"))
        self.assertEqual(park["previous_hash"], "none")


class AuditTests(_Case):
    """``holding.audit`` and ``process``: what is judged, and what is only recorded."""

    def test_soft_finding_alone_is_written_and_recorded(self):
        """Owner decision D1: an answer with only soft findings is written; the finding stays on its row."""
        # Over the soft 3.0 length ratio, but under the hard length.blowup limit (4 x 13 + 10 = 62 characters).
        # English "Save the file" (13) is long enough: the ratio now counts at least 12 characters of English, so
        # a 4-character "Save" no longer reaches the soft ratio before it reaches the hard limit.
        long_value = "Schliessen Sie das Fenster, das Sie gerade geoeffnet haben"
        row = self.stage("b", long_value, previous="Speichern")
        self.assertEqual(holding.audit(self.project, row).state, hs.PASSED)
        outcome, _detail = holding.process(self.project, self.store, self.parking, row, "run-s")
        end_run("run-s")
        self.assertEqual(outcome, runner.WRITTEN)
        saved = self.store.get(row.id)
        self.assertEqual(saved.state, hs.MIGRATED)
        self.assertTrue(any(f["check_id"] == "length.ratio" for f in saved.soft))

    def test_text_changed_since_is_stale_and_nothing_is_written(self):
        """The text on disk is neither the one asked about nor this answer: the row is stale."""
        row = self.stage("b", "Sichern", previous="Alt")
        outcome, detail = holding.process(self.project, self.store, self.parking, row, "run-t")
        end_run("run-t")
        self.assertEqual(outcome, runner.REFUSED)
        self.assertEqual(wp.locale_values(self.project, "de")["b"], "Speichern")
        self.assertEqual(self.store.get(row.id).state, hs.STALE)

    def test_preview_writers_are_strict_about_the_text_they_saw(self):
        """A run may find its own answer already in the file; an accepted preview may not."""
        same = self.stage("b", "Speichern", previous="Alt", writer=holding.WRITER_RUN)
        self.assertEqual(holding.audit(self.project, same).state, hs.PASSED)
        strict = self.stage("b", "Speichern", previous="Alt", writer=holding.WRITER_PREVIEW)
        self.assertEqual(holding.audit(self.project, strict).state, hs.STALE)

    def test_english_changed_since_is_stale(self):
        """An answer about older English is never written."""
        row = self.stage("b", "Sichern", previous="Speichern", english="Store")
        self.assertEqual(holding.audit(self.project, row).reasons, (holding.ENGLISH_CHANGED,))


class RecoverTests(_Case):
    """``holding.recover``: what a stopped process left, and answers judged again after a check change."""

    def test_waiting_rows_are_written_once(self):
        """A pending row is audited and written; a second recovery finds nothing to do."""
        row = self.stage("a", "Offnen {0}")
        done = holding.recover(self.project, self.store, "run-r")
        end_run("run-r")
        self.assertEqual([(r.id, outcome) for r, outcome, _ in done], [(row.id, runner.WRITTEN)])
        self.assertEqual(wp.locale_values(self.project, "de")["a"], "Offnen {0}")
        self.assertEqual(holding.recover(self.project, self.store, "run-r2"), [])

    def test_held_row_judged_by_an_older_validator_is_written_when_it_passes_now(self):
        """A check that became looser lets an old hold through, still pinned to the English and the text."""
        row = self.stage("a", "Offnen {0}", state=hs.HELD)
        self.store.set_verdict(row.id, hs.HELD, "13", [{"check_id": "x"}], [], "x", hs.RETRY)
        done = holding.recover(self.project, self.store, "run-v")
        end_run("run-v")
        self.assertEqual([outcome for _r, outcome, _ in done], [runner.WRITTEN])
        self.assertEqual(self.store.get(row.id).state, hs.MIGRATED)

    def test_held_row_that_still_fails_keeps_its_new_findings(self):
        """A held answer that fails today's checks stays held with the new verdict and version."""
        row = self.stage("a", "Offnen offnen {0}", state=hs.HELD)
        self.store.set_verdict(row.id, hs.HELD, "13", [], [], "old", hs.RETRY)
        holding.recover(self.project, self.store, "run-w")
        end_run("run-w")
        held = self.store.get(row.id)
        self.assertEqual((held.state, held.reason, held.way_out, held.validator_version),
                         (hs.HELD, HOLD_REPEAT, hs.REPAIR, VALIDATOR_VERSION))

    def test_nothing_waiting_reads_no_project_file(self):
        """An empty store costs no project read."""
        self.assertEqual(holding.recover(self.project, self.store, "run-e"), [])


class EchoAfterGateTests(_Case):
    """An identical answer the ladder accepted is saved only after the write gate passed and wrote it."""

    def _settle(self, key, value):
        """Mark the string's English as provisionally accepted, stage *value* and process the row."""
        sid = StringId("l10n/bundle.l10n.de.json", key, "de")
        echoes = EchoStore.for_project(self.project.root)
        echoes.provisional(sid, ENGLISH[key])
        row = self.stage(key, value)
        outcome = holding.process(self.project, self.store, self.parking, row, "run-echo")
        end_run("run-echo")
        return echoes, sid, outcome

    def test_held_string_leaves_no_echo(self):
        """The gate holds the string (repeated word): its acceptance is dropped, never pre-approved."""
        echoes, sid, (outcome, _) = self._settle("a", "Offnen offnen {0}")
        self.assertEqual(outcome, runner.PARKED)
        self.assertFalse(echoes.accepted(sid, ENGLISH["a"]))

    def test_written_string_keeps_its_echo(self):
        """A string the gate passed and wrote is remembered for later runs."""
        echoes, sid, (outcome, _) = self._settle("c", "Fenster schliessen")
        self.assertEqual(outcome, runner.WRITTEN)
        self.assertTrue(echoes.accepted(sid, ENGLISH["c"]))


class EchoSurvivesStopTests(_Case):
    """A stop between staging and writing must not lose the ladder's acceptance."""

    def _staged_echo(self):
        """Stage an accepted identical answer, then forget everything held in memory (the process stopped)."""
        result = eb.TranslateResult(status=eb.OK, value=ENGLISH["c"], findings=[], attempts=2,
                                    reason=None, timings={}, meta={"echo_accepted": "1"})
        item = self.plan(["c"]).items[0]
        [(row_id, _why)] = holding.stage(self.store, self.project, [(item, result)], "run-stop")
        # A new process starts with no provisional acceptances.
        echoes_module._PROVISIONAL.clear()
        return row_id, StringId(item.ref.path, "c", "de"), EchoStore.for_project(self.project.root)

    def test_resumed_row_is_written_and_remembered(self):
        """The acceptance travels with the staged row, so recovery writes it instead of parking it."""
        row_id, sid, echoes = self._staged_echo()
        # Nothing permanent before the text is written.
        self.assertFalse(echoes.accepted(sid, ENGLISH["c"]))
        done = holding.recover(self.project, self.store, "run-resume")
        end_run("run-resume")
        self.assertEqual([outcome for _r, outcome, _ in done], [runner.WRITTEN])
        self.assertEqual(self.store.get(row_id).state, hs.MIGRATED)
        self.assertEqual(wp.locale_values(self.project, "de")["c"], ENGLISH["c"])
        self.assertTrue(echoes.accepted(sid, ENGLISH["c"]))

    def test_resumed_row_the_gate_refuses_is_not_remembered(self):
        """The text on disk changed while stopped: the row is stale and leaves no echo."""
        row_id, sid, echoes = self._staged_echo()
        (self.project.root / "l10n/bundle.l10n.de.json").write_text('{"b": "Speichern", "c": "Fenster zu"}', encoding="utf-8")
        holding.recover(self.project, self.store, "run-resume")
        end_run("run-resume")
        self.assertEqual(self.store.get(row_id).state, hs.STALE)
        self.assertFalse(echoes.accepted(sid, ENGLISH["c"]))


if __name__ == "__main__":
    unittest.main()
