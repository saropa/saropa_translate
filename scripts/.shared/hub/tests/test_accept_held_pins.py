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

Temp folders only; no model runs.
"""
from __future__ import annotations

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
from hub.cli import set as set_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory import provenance  # noqa: E402
from hub.memory._common import StringId, value_hash  # noqa: E402
from hub.prompts import PROMPT_VERSION  # noqa: E402
from hub.translate import runner  # noqa: E402
from hub.translate.parking import ParkingLot  # noqa: E402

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
        """A provenance record of the old text, as the tool's own earlier write of it leaves."""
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
        # The refusal names its fix: the new answer on Problems, then Accept as Is or Edit.
        self.assertIn("Accept as Is or Edit", out)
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


if __name__ == "__main__":
    unittest.main()
