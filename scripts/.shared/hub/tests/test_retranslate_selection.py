"""Hardening 2c: the Repairs card's "N need retranslation" is exactly what its Retranslate button sends.

Why: the card counted the repair preview's broken texts with no repair, while the button writes the safe repairs and
then runs ``run <project> --level failed``. They disagreed: a text with a suggested fix was counted as "needs your
check" but retranslated; a held text (its model answer refused before) was counted but never sent; a text whose
finding was accepted with "It's Fine" was counted but is not "failed". The preview now lists ``retranslate``,
planned by the run itself (``hub.repair.retranslate``).

The proof here runs the button's route on a temporary project with fakes only: the preview, the safe repairs written
through ``repair --apply`` (the card's first step), then the run's own plan for ``--level failed``. No model is
called (planning contacts nothing; the model choice is a fake tag), and nothing outside the temp folder is written.
"""
from __future__ import annotations

import json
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

from hub.cli import repair as repair_cli  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines import settings as engine_settings  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.prompts import PROMPT_VERSION  # noqa: E402
from hub.repair import retranslate  # noqa: E402
from hub.translate import second_tries  # noqa: E402
from hub.translate.parking import HOLD_NUMBER_OUTSIDE, ParkingLot  # noqa: E402

# The model every language "has": a tag only, never contacted.
MODEL = "fake-model:1b"
ENGLISH = {
    "a": "{count} contacts",                                   # safe fix: placeholder renamed
    "b": "Hello {name}, welcome",                               # safe fix: placeholder restored
    "c": "{count, plural, one{# item} other{# items}}",          # suggestion: a copied plural form needs a check
    "d": "Delete {name} now",                                   # no fix: retranslate
    "e": "Save",                                                # fine
    "f": "{name}: {count, plural, one{# item} other{# items}}",  # two problems: retranslate
    "g": "Remove {name} for good",                              # no fix, but held: the run leaves it out
    "h": "Open {name} again",                                   # no fix, finding accepted with It's Fine
}
GERMAN = {
    "a": "{anzahl} Kontakte",
    "b": "Hallo, willkommen",
    "c": "{count, plural, other{#}}",
    "d": "Jetzt löschen",
    "e": "Speichern",
    "f": "{nom}: {count, plural, other{# Elemente}}",
    "g": "Endgültig entfernen",
    "h": "Erneut öffnen",
}


def texts(rows) -> set[tuple[str, str]]:
    """``(key, locale)`` of each row: one text per language (the fixture has one file per language)."""
    return {(r["key"], r["locale"]) for r in rows}


class RetranslateSelectionTests(unittest.TestCase):
    """The count and the run, on one temporary German project."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": dict(GERMAN)}, profile="arb")
        self.hub = self.tmp / "hub"
        wp.approve(self.hub, self.project)
        self.path = wp.ref("de").path
        # Every language's model is the fake tag, in the preview and in the run's plan alike.
        chosen = mock.patch.object(engine_settings, "model_for", lambda _s, _loc, _d: MODEL)
        chosen.start()
        self.addCleanup(chosen.stop)
        # g: the model's answer was refused for a number written into a plural form, so the run holds it.
        # Its second try was made and failed too, so no run sends it (hub.translate.second_tries).
        lot = ParkingLot.for_project(self.project.root)
        park = lot.park(
            StringId(self.path, "g", "de"), ENGLISH["g"], eb.REASON_FINDINGS, [], attempts=2, model=MODEL,
            prompt_version=PROMPT_VERSION, run_id="r-test", hold=HOLD_NUMBER_OUTSIDE)
        # h: the owner accepted its finding ("It's Fine"), so it is not a failed text.
        store = repair_cli.engine.acceptances(self.project.root, self.hub)
        for finding in ("parity.count", "parity.names"):
            store.accept_finding(StringId(self.path, "h", "de"), GERMAN["h"], finding, "kept on purpose", "owner")
        lot.record_try(park, second_tries.entry(second_tries.CONTEXT, model=MODEL, model_digest=None,
                                                prompt_version=PROMPT_VERSION, run_id="r2", reason="findings"))

    def cli(self, *args) -> tuple[int, dict]:
        """``repair`` on the temp project; the document."""
        code, out, err = wp.run_cli(repair_cli, ["--settings-dir", str(self.hub), self.project.name, *args,
                                                 "--backup-root", str(self.tmp / "backups")])
        self.assertIn(code, (0, 1), err)
        return code, json.loads(out)

    def test_count_is_what_the_run_sends_after_the_safe_repairs(self):
        """The preview's retranslate list equals the run's plan once the card's safe repairs are written."""
        _code, preview = self.cli("--preview", "--json")
        counted = texts(preview["retranslate"])
        # The card's first step: every safe repair (suggestions are left for Accept).
        safe = [r["id"] for r in preview["repairs"] if not r["needs_review"]]
        self.assertTrue(safe)
        select = self.tmp / "select.json"
        select.write_text(json.dumps(safe), encoding="utf-8")
        _code, applied = self.cli("--apply", "--select", str(select), "--json")
        self.assertEqual(sorted(applied["written"]), sorted(safe))
        # The button's second step, as the run plans it: the texts `run --level failed` sends now.
        sent = texts(retranslate.run_rows(self.project, self.hub))
        self.assertEqual(counted, sent)
        # What that means for each case.
        self.assertIn(("c", "de"), sent, "a suggestion is retranslated, so it is counted")
        self.assertIn(("d", "de"), sent)
        self.assertIn(("f", "de"), sent)
        self.assertNotIn(("a", "de"), sent, "a safe repair is written first")
        self.assertNotIn(("g", "de"), sent, "a held text is not sent, so it is not counted")
        self.assertNotIn(("h", "de"), sent, "an accepted finding is not a failed text")

    def test_the_old_count_disagreed(self):
        """The count the card used before (broken texts without a repair) is not what the run sends."""
        _code, preview = self.cli("--preview", "--json")
        offered = texts(preview["repairs"])
        old = {(s["key"], s["locale"]) for s in preview["skipped"] if s.get("key")} - offered
        self.assertNotEqual(old, texts(preview["retranslate"]))
        # The held text was counted though the run never sends it; the suggestion was sent though not counted.
        self.assertIn(("g", "de"), old)
        self.assertNotIn(("c", "de"), old)
        # The accepted text was counted too, though it is not a failed text.
        self.assertIn(("h", "de"), old)

    def test_a_language_choice_narrows_both(self):
        """With --locale the list covers that language only, as the card's run does."""
        _code, preview = self.cli("--preview", "--json", "--locale", "de")
        self.assertEqual({loc for _k, loc in texts(preview["retranslate"])}, {"de"})


if __name__ == "__main__":
    unittest.main()
