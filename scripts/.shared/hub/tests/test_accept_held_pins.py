"""Accept as Is (``set --accept-held``) writes only the answer a person saw, over the text the park kept.

Why (code review of the Accept as Is change):

1. The screen sent no word of which answer it showed, and ``set`` wrote the
   newest park's answer; a later run could park another answer between the
   screen's read and the click, and that answer was written unseen. The
   screen now passes ``--answer-hash`` (``value_hash`` of the answer its card
   shows) and a different newest answer is refused.
2. A park from before ``previous_hash`` was judged by the English alone, so a
   hand edit saved after the park was overwritten. Its provenance history now
   stands in for the missing pin, and with no record the answer is refused
   with Write by Hand named as the fix.

Second harden pass (each test names its item): the held line's command kept
``--settings-dir`` (item 1); Audit > Problems is told by the same check ``set``
runs whether Accept as Is would write (item 2); the stand-in record is the
newest by time, not by file order (item 4); the answer and text hashes are of
the exact bytes (weak spot a); a record in the same instant as the park, or
inside the clock margin before it, is not taken as the text the park kept
(weak spot b); the printed command round-trips through real shells (weak spot
c); and ``--current-hash`` refuses a text changed since the screen showed it
(weak spot d).

Temp folders only; no model runs (the preview test replaces the go-ahead and
the model step with stand-ins that refuse).
"""
from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from hub.cli import set as set_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory import provenance  # noqa: E402
from hub.memory._common import StringId, value_hash  # noqa: E402
from hub.prompts import PROMPT_VERSION  # noqa: E402
from hub.translate import runner, second_tries  # noqa: E402
from hub.translate import parking  # noqa: E402
from hub.translate.parking import ParkingLot  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import settings as es  # noqa: E402
from hub.validate import ValidateContext, validate  # noqa: E402

# The contacts string of the report (statusLinkedWithCount), as in test_singular_one_source.
EN = "Linked with {count, plural, =1{1 other record} other{{count} other records}}"
# The text with its own singular words the refusal kept, and the refused answer whose one form is worded like other.
OLD = "Lié avec {count, plural, one{{count} autre dossier} other{{count} autres dossiers}}"
COLLAPSED = "Lié avec {count, plural, one{{count} autres dossiers} other{{count} autres dossiers}}"
# A second answer a later run parked, and a text someone saved by hand after the park.
NEWER = "Lié avec {count, plural, one{{count} autres fiches} other{{count} autres fiches}}"
EDITED = "Lié avec {count, plural, one{{count} autre fiche} other{{count} autres fiches}}"


class AcceptHeldPinTests(unittest.TestCase):
    """The answer hash (finding 1) and the stand-in pin of a park without ``previous_hash`` (finding 5)."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A registered, approved ARB-profile project holding the old French text."""
        # These tests are about a text no run sends again, so its first second try counts as made (hub.translate.
        # second_tries; test_second_tries covers the tries themselves).
        used = mock.patch.object(second_tries, "context_used", return_value=True)
        used.start()
        self.addCleanup(used.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, {"k": EN}, {"fr": {"k": OLD}}, profile="arb")
        self.hub = self.tmp / "hub"
        self.backups = self.tmp / "backups"
        self.name = wp.approve(self.hub, self.project)
        self.lot = ParkingLot.for_project(self.project.root)
        self.sid = StringId(wp.ref("fr").path, "k", "fr")

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def hold(self, answer: str = COLLAPSED, previous: str | None = OLD, run_id: str = "r-park") -> None:
        """Park *answer* as the run does after the singular refusal; *previous* None makes a park without a pin."""
        runner.park_singular_kept(self.lot, self.sid, EN, answer, attempts=1, model="m:1",
                                  prompt_version=PROMPT_VERSION, run_id=run_id, model_digest=None, previous=previous)

    def accept(self, *extra: str) -> tuple[int, str, str]:
        """Run ``set --accept-held`` for the French text; returns (exit code, stdout, stderr)."""
        return wp.run_cli(set_cli, ["--settings-dir", str(self.hub), self.name, "k", "fr", "--accept-held",
                                    "--backup-root", str(self.backups), *extra])

    def stored(self) -> str:
        """The French text on disk."""
        return wp.locale_values(self.project, "fr")["k"]

    def save_by_hand(self, text: str) -> None:
        """Save *text* into the French file outside the tool (no provenance record), as an editor would."""
        (Path(self.project.root) / wp.PATTERN.replace("{file_tag}", "fr")).write_bytes(wp.dump({"k": text}))

    def record_old(self) -> None:
        """A provenance record of the old text, as the tool's own earlier write of it leaves.

        Stamped a minute ago: a record made milliseconds before the park would sit inside PARK_CLOCK_MARGIN, where
        no real earlier write is (weak spot b), and would be refused as not placeable.
        """
        earlier = (datetime.now(timezone.utc) - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        with mock.patch.object(provenance, "utc_now", return_value=earlier):
            provenance.record(self.project.root, self.sid, set_cli.owner_provenance(), OLD, None, "r-old",
                              source_hash=value_hash(EN))

    # --- finding 1: the answer the person saw ---

    def test_matching_answer_hash_is_written(self):
        """The hash of the answer the card showed matches the newest park: written."""
        self.hold()
        code, out, err = self.accept("--answer-hash", value_hash(COLLAPSED))
        self.assertEqual(code, set_cli.EXIT_OK, out + err)
        self.assertEqual(self.stored(), COLLAPSED)

    def test_newer_answer_than_the_one_shown_is_refused(self):
        """A later run parked another answer after the screen read the list: the unseen answer is not written."""
        self.hold()
        self.hold(answer=NEWER, run_id="r-later")
        code, out, _err = self.accept("--answer-hash", value_hash(COLLAPSED))
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("newer held answer than the one shown", out)
        # The refusal names its fix: the new answer on Problems and the fix its card offers (Accept as Is is offered
        # only where it would write, so the line does not promise it; third review round, self-review).
        self.assertIn("use the fix its card offers", out)
        self.assertEqual(self.stored(), OLD)
        # The answer now shown is accepted.
        self.assertEqual(self.accept("--answer-hash", value_hash(NEWER))[0], set_cli.EXIT_OK)
        self.assertEqual(self.stored(), NEWER)

    def test_answer_hash_usage(self):
        """A malformed hash, or one without --accept-held, is a usage error said up front; nothing is written."""
        self.hold()
        for bad in ("abc", "sha256:XYZ", "md5:" + "0" * 64, value_hash(COLLAPSED).upper()):
            with self.subTest(bad=bad):
                self.assertEqual(self.accept("--answer-hash", bad)[0], set_cli.EXIT_USAGE)
        code, _out, _err = wp.run_cli(set_cli, ["--settings-dir", str(self.hub), self.name, "k", "fr", COLLAPSED,
                                                "--answer-hash", value_hash(COLLAPSED),
                                                "--backup-root", str(self.backups)])
        self.assertEqual(code, set_cli.EXIT_USAGE)
        self.assertEqual(self.stored(), OLD)

    def test_hash_scheme_matches_the_screen(self):
        """The screen's hash (acceptHeldArgs) is sha256: and the hex SHA-256 of the UTF-8 text, as value_hash."""
        import hashlib  # noqa: PLC0415
        self.assertEqual(value_hash("টি ফাইল"), "sha256:" + hashlib.sha256("টি ফাইল".encode("utf-8")).hexdigest())

    # --- finding 5: a park without previous_hash ---

    def test_unpinned_park_with_its_recorded_text_is_written(self):
        """The newest record before the park is the text on disk now, and none follows: written."""
        self.record_old()
        self.hold(previous=None)
        self.assertIsNone(self.lot.records()[-1]["previous_hash"])
        code, out, err = self.accept("--answer-hash", value_hash(COLLAPSED))
        self.assertEqual(code, set_cli.EXIT_OK, out + err)
        self.assertEqual(self.stored(), COLLAPSED)

    def test_unpinned_park_hand_edit_after_the_park_is_kept(self):
        """A text saved outside the tool after the park leaves no record but differs from it: refused, kept."""
        self.record_old()
        self.hold(previous=None)
        self.save_by_hand(EDITED)
        code, out, _err = self.accept()
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("changed since the answer was held", out)
        self.assertIn("Edit", out)
        self.assertEqual(self.stored(), EDITED)

    def test_unpinned_park_tool_write_after_the_park_is_kept(self):
        """A record after the park (a later write by the tool) is a newer word on the text: refused."""
        self.record_old()
        self.hold(previous=None)
        # Same bytes as before, so only the record's time can tell: the rule is the order, not the hash.
        provenance.record(self.project.root, self.sid, set_cli.owner_provenance(), OLD, OLD, "r-after",
                          source_hash=value_hash(EN), revalidated=True)
        code, out, _err = self.accept()
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("changed since the answer was held", out)
        self.assertEqual(self.stored(), OLD)

    def test_unpinned_park_without_any_record_is_refused_with_write_by_hand(self):
        """No record from before the park: a later save cannot be ruled out, so the line names Write by Hand."""
        self.hold(previous=None)
        code, out, _err = self.accept()
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("no record from when the answer was held", out)
        self.assertIn("Write by Hand", out)
        self.assertEqual(self.stored(), OLD)

    # --- the card's kept text: run-dry.v1 held[].current ---

    def test_held_rows_carry_the_text_on_disk(self):
        """The dry run's held row names the text its file holds now, beside the answer (draft), for the card."""
        from hub.cli import run as run_cli  # noqa: PLC0415
        from hub.engines import settings as es  # noqa: PLC0415
        self.hold()
        plan = runner.plan_run(self.project, locales=["fr"], settings=es.resolve({}), model_for=lambda _l: "m:1",
                               levels=("missing", "failed", "outdated", "translated"))
        rows = run_cli.held_with_current(plan)
        self.assertEqual([(r["key"], r["draft"], r["current"]) for r in rows], [("k", COLLAPSED, OLD)])
        # The plan's own rows are not changed: a run still reads them as they were.
        self.assertNotIn("current", plan.held[0])

    def test_pinned_park_still_judged_by_its_pin(self):
        """A park with previous_hash needs no history: it is written with no provenance record at all."""
        self.hold()
        self.assertEqual(self.accept()[0], set_cli.EXIT_OK)
        self.assertEqual(self.stored(), COLLAPSED)

    # --- second harden pass ---

    def plan(self):
        """The run plan holding the French text (a redo plan, so the translated text is planned), under self.name."""
        plan = runner.plan_run(self.project, locales=["fr"], settings=es.resolve({}), model_for=lambda _l: "m:1",
                               levels=("missing", "failed", "outdated", "translated"))
        # The command names the project by its registered name, as a run under --settings-dir does.
        return dataclasses.replace(plan, project=dataclasses.replace(plan.project, name=self.name))

    def row(self) -> dict:
        """The one held row as the dry run lists it (run-dry.v1 held[])."""
        rows = run_cli.held_with_current(self.plan())
        self.assertEqual(len(rows), 1)
        return rows[0]

    def at(self, seconds: float) -> str:
        """A utc_now-form time *seconds* after a fixed instant, so record and park times are set exactly."""
        stamp = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc) + timedelta(seconds=seconds)
        return stamp.strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    def record_at(self, seconds: float, text: str = OLD) -> None:
        """A provenance record of *text* stamped at *seconds*."""
        with mock.patch.object(provenance, "utc_now", return_value=self.at(seconds)):
            provenance.record(self.project.root, self.sid, set_cli.owner_provenance(), text, None, f"r-{seconds}",
                              source_hash=value_hash(EN))

    def hold_at(self, seconds: float, previous: str | None = None) -> None:
        """An unpinned park (by default) stamped at *seconds*."""
        with mock.patch.object(parking, "utc_now", return_value=self.at(seconds)):
            self.hold(previous=previous)

    def test_item2_rows_carry_the_verdict_set_gives(self):
        """Item 2: each held row says whether Accept as Is would write, by the one check set runs; set agrees."""
        cases = {
            "pinned, unchanged": (lambda: self.hold(), True, None, True),
            "pinned, hand edit after": (lambda: (self.hold(), self.save_by_hand(EDITED)), False, "text_changed", False),
            "unpinned, no record": (lambda: self.hold(previous=None), False, "text_unknown", False),
            "unpinned, record before": (lambda: (self.record_old(), self.hold(previous=None)), True, None, True),
        }
        for name, (arrange, acceptable, reason, kept) in cases.items():
            with self.subTest(case=name):
                self.tearDown()
                self.setUp()
                arrange()
                row = self.row()
                self.assertEqual((row["acceptable"], row["acceptable_reason"], row["kept"]), (acceptable, reason, kept))
                # The same verdict at the click: set writes exactly when the row said it would.
                code = self.accept("--answer-hash", row["answer_hash"], "--current-hash", row["current_hash"])[0]
                self.assertEqual(code == set_cli.EXIT_OK, acceptable)

    def test_item2_other_holds_have_no_verdict(self):
        """A number-outside hold has no Accept as Is: not acceptable, no reason, and its text is not called kept."""
        self.lot.park(self.sid, EN, "findings", (), attempts=2, model="m:1", prompt_version=PROMPT_VERSION,
                      run_id="r-x", answer=COLLAPSED, hold="plural_number_outside")
        row = self.row()
        self.assertEqual((row["acceptable"], row["acceptable_reason"], row["kept"]), (False, None, False))

    def test_item2_blocked_line_prints_no_command(self):
        """A held line whose Accept as Is would be refused says why and what to do, and prints no command."""
        self.hold()
        self.save_by_hand(EDITED)
        out = self.dry_run_text()
        self.assertNotIn("keep it with this command", out)
        self.assertIn("It cannot be kept with one command: the text in the file changed since the answer was held", out)
        self.assertIn("write the text by hand", out)

    def test_item4_newest_record_by_time_not_file_order(self):
        """Item 4: after a union merge file order is not time order; the newest record by time decides."""
        # The text on disk (OLD) recorded 5 s before the park, then an older record of another text appended after it.
        self.record_at(5)
        self.record_at(1, text=EDITED)
        self.hold_at(10)
        # By file order the last record before the park is EDITED (not on disk), so the old code refused a right answer.
        self.assertTrue(self.row()["acceptable"])
        self.assertEqual(self.accept("--answer-hash", value_hash(COLLAPSED))[0], set_cli.EXIT_OK)
        self.assertEqual(self.stored(), COLLAPSED)

    def test_round3_item3_other_holds_judge_kept_too(self):
        """Third review round, item 3: a fixed-number hold over an unchanged text is called kept (by its history, as it
        has no pin); a hand edit since, or no record, is not. Still no Accept as Is and no reason for such a hold."""
        cases = {
            "record before, unchanged": (lambda: self.record_at(0), True),
            "record before, hand edit after": (lambda: (self.record_at(0), self.save_by_hand(EDITED)), False),
            "no record": (lambda: None, False),
        }
        for name, (arrange, kept) in cases.items():
            with self.subTest(case=name):
                self.tearDown()
                self.setUp()
                arrange()
                with mock.patch.object(parking, "utc_now", return_value=self.at(10)):
                    self.lot.park(self.sid, EN, "findings", (), attempts=2, model="m:1",
                                  prompt_version=PROMPT_VERSION, run_id="r-x", answer=COLLAPSED,
                                  hold="plural_number_outside")
                row = self.row()
                self.assertEqual((row["acceptable"], row["acceptable_reason"], row["kept"]), (False, None, kept))

    def test_round3_item4_newest_park_by_time_not_file_order(self):
        """Third review round, item 4: after a union merge an older park can follow a newer one in the file. The newest
        park by time is the one the row shows and the one set compares, so the newer answer is the one written."""
        self.hold_at(20, previous=OLD)
        # Appended later but stamped earlier (merged in from another machine): file order would pick it.
        with mock.patch.object(parking, "utc_now", return_value=self.at(10)):
            self.hold(answer=NEWER, previous=OLD, run_id="r-merged")
        self.assertEqual(parking.newest_parks(self.project.root)[(self.sid.resource, "k", "fr")]["answer"], COLLAPSED)
        # Self-review: open_parks had the same file-order reading; it agrees now.
        self.assertEqual([p["answer"] for p in self.lot.open_parks()], [COLLAPSED])
        row = self.row()
        self.assertEqual(row["draft"], COLLAPSED)
        # The older answer is refused as not the newest; the shown (newest by time) one is written.
        self.assertEqual(self.accept("--answer-hash", value_hash(NEWER))[0], set_cli.EXIT_REFUSED)
        self.assertEqual(self.accept("--answer-hash", row["answer_hash"], "--current-hash", row["current_hash"])[0],
                         set_cli.EXIT_OK)
        self.assertEqual(self.stored(), COLLAPSED)

    def test_round3_item4_strict_reading_reports_a_damaged_store(self):
        """newest_parks is lenient for a run (no parks) and strict for set (the error is raised for the caller)."""
        self.lot.path.parent.mkdir(parents=True, exist_ok=True)
        self.lot.path.write_text("{not json\n", encoding="utf-8")
        self.assertEqual(parking.newest_parks(self.project.root), {})
        with self.assertRaises(Exception):
            parking.newest_parks(self.project.root, strict=True)

    def test_weak_b_same_instant_counts_as_after_the_park(self):
        """Weak spot (b): a record stamped at the park's own instant may be after it, so it counts as a newer write."""
        self.record_at(0)
        self.record_at(10)
        self.hold_at(10)
        row = self.row()
        self.assertEqual((row["acceptable"], row["acceptable_reason"]), (False, "text_changed"))
        code, out, _err = self.accept()
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("changed since the answer was held", out)
        self.assertEqual(self.stored(), OLD)

    def test_weak_b_clock_margin(self):
        """Weak spot (b): a record stamped just before the park (inside PARK_CLOCK_MARGIN) may have been written after it
        on a clock running behind, so nothing is written and Write by Hand is named; at the margin it counts as before."""
        margin = parking.PARK_CLOCK_MARGIN.total_seconds()
        self.record_at(10 - margin / 2)
        self.hold_at(10)
        self.assertEqual(self.row()["acceptable_reason"], "text_unknown")
        code, out, _err = self.accept()
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("Write by Hand", out)
        self.assertEqual(self.stored(), OLD)
        # Exactly the margin before the park: placed before it, so the answer is written.
        self.tearDown()
        self.setUp()
        self.record_at(10 - margin)
        self.hold_at(10)
        self.assertTrue(self.row()["acceptable"])
        self.assertEqual(self.accept()[0], set_cli.EXIT_OK)

    def test_weak_a_hashes_are_of_the_exact_bytes(self):
        """Weak spot (a): the row's hashes are of the exact answer and text (no normalization), and set compares the
        same bytes. An NFD answer is named only by its own hash, never by its NFC spelling, and is written as NFD."""
        nfd = unicodedata.normalize("NFD", COLLAPSED)
        self.assertNotEqual(nfd, COLLAPSED)
        self.hold(answer=nfd)
        row = self.row()
        self.assertEqual(row["draft"], nfd)
        self.assertEqual(row["answer_hash"], "sha256:" + __import__("hashlib").sha256(nfd.encode("utf-8")).hexdigest())
        self.assertNotEqual(row["answer_hash"], value_hash(COLLAPSED))
        self.assertEqual(row["current_hash"], value_hash(OLD))
        # The NFC spelling of the same answer names another answer: refused, nothing written.
        self.assertEqual(self.accept("--answer-hash", value_hash(COLLAPSED))[0], set_cli.EXIT_REFUSED)
        self.assertEqual(self.stored(), OLD)
        code, out, err = self.accept("--answer-hash", row["answer_hash"], "--current-hash", row["current_hash"])
        self.assertEqual(code, set_cli.EXIT_OK, out + err)
        self.assertEqual(self.stored(), nfd)
        # A CRLF line end is its own bytes too: the hash of the CRLF text is not the hash of the LF text.
        crlf = "a\r\nb"
        self.assertEqual(value_hash(crlf), "sha256:" + __import__("hashlib").sha256(b"a\r\nb").hexdigest())
        self.assertNotEqual(value_hash(crlf), value_hash("a\nb"))

    def test_weak_d_current_hash_refuses_a_text_changed_since_shown(self):
        """Weak spot (d): the card names the text it showed; a different text on disk is refused with its fix."""
        self.hold()
        code, out, _err = self.accept("--answer-hash", value_hash(COLLAPSED), "--current-hash", value_hash(EDITED))
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertIn("changed in the file since Audit > Problems showed it", out)
        # Third review round, item 2: Accept as Is is not offered for a changed text, so the line names Write by Hand.
        self.assertIn("Write by Hand or Edit", out)
        self.assertNotIn("Accept as Is", out)
        self.assertEqual(self.stored(), OLD)
        self.assertEqual(self.accept("--answer-hash", value_hash(COLLAPSED), "--current-hash", value_hash(OLD))[0],
                         set_cli.EXIT_OK)
        self.assertEqual(self.stored(), COLLAPSED)

    def test_weak_d_current_hash_usage(self):
        """A malformed --current-hash, or one without --accept-held, is a usage error; nothing is written."""
        self.hold()
        self.assertEqual(self.accept("--current-hash", "abc")[0], set_cli.EXIT_USAGE)
        code, _out, _err = wp.run_cli(set_cli, ["--settings-dir", str(self.hub), self.name, "k", "fr", COLLAPSED,
                                                "--current-hash", value_hash(OLD), "--backup-root", str(self.backups)])
        self.assertEqual(code, set_cli.EXIT_USAGE)
        self.assertEqual(self.stored(), OLD)

    # --- item 1: --settings-dir reaches the held line's command through run() ---

    def run_through(self, *argv: str) -> tuple[int, str, str]:
        """``run`` with *argv* through run(), the plan made here (a redo plan, so the held text is listed)."""
        plan = self.plan()

        def refuse_model(*_a, **_k):
            """Fails the test: these runs must never reach the model step."""
            raise AssertionError("the model step was reached")

        def no_go(*_a, **_k):
            """The go-ahead as an agent session has it: refused, so the preview stops before any model."""
            raise run_cli.NoGoAhead("no go-ahead in tests")

        with mock.patch.object(run_cli, "build_plan", return_value=(plan.project, es.resolve({}), plan)), \
                mock.patch.object(run_cli, "_dispatch", refuse_model), \
                mock.patch.object(run_cli.GoAhead, "owner_run", no_go):
            return wp.run_cli(run_cli, ["--settings-dir", str(self.hub), self.name, *argv])

    def dry_run_text(self) -> str:
        """The text dry run's output."""
        code, out, err = self.run_through("--dry-run")
        self.assertEqual(code, run_cli.EXIT_OK, out + err)
        return out

    def test_item1_dry_run_command_keeps_settings_dir(self):
        """Item 1: run() printed the held command without --settings-dir, so it read another folder."""
        self.hold()
        out = self.dry_run_text()
        line = next(x for x in out.splitlines() if "keep it with this command" in x)
        self.assertIn("--settings-dir", line)
        self.assertIn(str(self.hub.resolve()), line)
        # Weak spot (d): the printed command names the text the line was printed against.
        self.assertIn("--current-hash " + value_hash(OLD), line)

    def test_item1_preview_command_keeps_settings_dir(self):
        """Item 1: run_preview() printed it without --settings-dir as well (it stops at the go-ahead here)."""
        self.hold()
        code, out, err = self.run_through("--preview")
        self.assertEqual(code, run_cli.EXIT_USAGE, out + err)
        line = next(x for x in out.splitlines() if "keep it with this command" in x)
        self.assertIn("--settings-dir", line)
        self.assertIn(str(self.hub.resolve()), line)


def _git_sh() -> str | None:
    """A POSIX shell (Git Bash's sh on Windows), or None."""
    candidates = [shutil.which("sh")]
    # Git for Windows keeps sh here even when it is not on PATH.
    if sys.platform == "win32":
        candidates += ["C:/Program Files/Git/usr/bin/sh.exe", "C:/Program Files/Git/bin/sh.exe"]
    return next((c for c in candidates if c and Path(c).is_file()), None)


class CommandRoundTripTests(unittest.TestCase):
    """Weak spot (c): the printed command, run by a real shell, hands the program exactly the argv it was made from.

    A harmless Python script stands in for the entry script: it prints its
    arguments as JSON (ASCII only, so no console encoding is involved).
    Paths with spaces and non-ASCII letters, a quote, ``$`` and ``&`` are
    in the arguments. A shell that is not installed skips its test.
    """

    @classmethod
    def setUpClass(cls):
        """A folder with a space and non-ASCII letters holding the echo script."""
        cls._tmp = tempfile.TemporaryDirectory()
        cls.folder = Path(cls._tmp.name) / "dir with space \u00e9\u00fc \u0985"
        cls.folder.mkdir()
        cls.script = cls.folder / "echo argv.py"
        cls.script.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        """Remove the temp folder."""
        cls._tmp.cleanup()

    def words(self) -> list[str]:
        """The arguments after the program and script, shaped like a held line's command."""
        return ["--settings-dir", str(self.folder / "hub \u00fc"), "set", "proj \u00e9t\u00e9", "key.it's", "fr",
                "--accept-held", "--answer-hash", "sha256:" + "0" * 64, "--current-hash", "sha256:" + "f" * 64,
                "--resource", "lib/l10n/app fr \u0985.arb", "it's $HOME and $x", "a&b", "%PATH%"]

    def echo(self, command: list[str], env: dict | None = None) -> list[str]:
        """Run *command* (a shell with the line) and return the argv the script printed.

        _hub_env refuses every process in hub tests; this test's whole point is a real shell, so it borrows the real
        Popen for this one call (as test_guard does for git). The shell runs only the echo script above.
        """
        with mock.patch.object(subprocess, "Popen", _hub_env.REAL_POPEN):
            done = subprocess.run(command, capture_output=True, timeout=60, env={**os.environ, **(env or {})})
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return json.loads(done.stdout.decode("ascii").strip().splitlines()[-1])

    def test_powershell(self):
        """pwsh -NoProfile -Command with the PowerShell form; the program path itself quoted when it has a space."""
        pwsh = shutil.which("pwsh")
        if not pwsh:
            self.skipTest("PowerShell (pwsh) is not installed")
        words = self.words()
        line = run_cli._command_line([sys.executable, str(self.script), *words], windows=True)
        self.assertEqual(self.echo([pwsh, "-NoProfile", "-NonInteractive", "-Command", line]), [*words])

    def test_powershell_quoted_program(self):
        """A Python under a folder with a space and non-ASCII letters is started with "&" (a junction to this one)."""
        pwsh = shutil.which("pwsh")
        if not pwsh or sys.platform != "win32":
            self.skipTest("PowerShell (pwsh) on Windows is needed")
        link = self.folder / "Py thon \u00e9"
        try:
            import _winapi  # noqa: PLC0415 - Windows only
            # A junction needs no admin rights, unlike a symbolic link.
            _winapi.CreateJunction(str(Path(sys.executable).parent), str(link))
        except (ImportError, OSError) as exc:
            self.skipTest(f"no junction: {exc}")
        try:
            words = self.words()
            line = run_cli._command_line([str(link / Path(sys.executable).name), str(self.script), *words], windows=True)
            self.assertTrue(line.startswith("& '"), line)
            self.assertEqual(self.echo([pwsh, "-NoProfile", "-NonInteractive", "-Command", line]), [*words])
        finally:
            os.rmdir(link)

    def test_posix_shell(self):
        """Git Bash's sh -c with the POSIX form (shlex.join)."""
        sh = _git_sh()
        if not sh:
            self.skipTest("no POSIX shell (Git Bash sh) found")
        words = self.words()
        line = run_cli._command_line([sys.executable, str(self.script), *words], windows=False)
        # Git Bash rewrites arguments that look like POSIX paths for Windows programs; that rewriting is not the
        # quoting under test, so it is turned off. UTF-8 locale so non-ASCII arguments reach the program as typed.
        env = {"MSYS2_ARG_CONV_EXCL": "*", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
        self.assertEqual(self.echo([sh, "-c", line], env), [*words])


class AcceptRepeatTests(unittest.TestCase):
    """Accept as Is on a text held for repeated words (``parking.HOLD_REPEAT``): some languages double a word on purpose."""

    ENGLISH = "Random"
    KEPT = "Zufällig"
    ANSWER = "Zufällig zufällig"

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """A registered, approved project holding a text, and the park of the repeated answer."""
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, {"k": self.ENGLISH}, {"de": {"k": self.KEPT}})
        self.hub = self.tmp / "hub"
        self.name = wp.approve(self.hub, self.project)
        self.sid = StringId(wp.ref("de").path, "k", "de")
        findings = validate(self.ENGLISH, self.ANSWER, ValidateContext("de", "generic"))
        ParkingLot.for_project(self.project.root).park(
            self.sid, self.ENGLISH, "findings", findings, attempts=2, model="m:1", prompt_version=PROMPT_VERSION,
            run_id="r-park", answer=self.ANSWER, suggestion="Zufällig", previous_hash=value_hash(self.KEPT))

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def accept(self, *extra):
        """Run ``set --accept-held`` for the German text."""
        return wp.run_cli(set_cli, ["--settings-dir", str(self.hub), self.name, "k", "de", "--accept-held",
                                    "--backup-root", str(self.tmp / "backups"), *extra])

    def test_the_hold_is_repeated_words_and_keeps_the_suggestion(self):
        """The park names its hold and carries the collapsed text as the start of Write by Hand."""
        [park] = ParkingLot.for_project(self.project.root).open_parks()
        self.assertEqual((park["hold"], park["suggestion"]), (parking.HOLD_REPEAT, "Zufällig"))

    def test_accept_as_is_writes_the_answer_as_given(self):
        """The person decided the doubled word is right: the answer (not the suggestion) is written."""
        code, out, err = self.accept("--answer-hash", value_hash(self.ANSWER))
        self.assertEqual(code, set_cli.EXIT_OK, out + err)
        self.assertEqual(wp.locale_values(self.project, "de")["k"], self.ANSWER)

    def test_refused_when_the_text_changed_since_the_park(self):
        """The pin of the text the park left in place holds for this hold as for the one-form hold."""
        (Path(self.project.root) / wp.PATTERN.replace("{file_tag}", "de")).write_bytes(wp.dump({"k": "Anders"}))
        code, _out, _err = self.accept("--answer-hash", value_hash(self.ANSWER))
        self.assertEqual(code, set_cli.EXIT_REFUSED)
        self.assertEqual(wp.locale_values(self.project, "de")["k"], "Anders")


if __name__ == "__main__":
    unittest.main()
