"""One count: what is left is the same number everywhere, and its parts add up to it (no model, temp projects).

Owner report (2027-01-02): "The app says 1800 open issues but only 45 problems and 450 to translate." These tests
hold the three numbers together: the project check's ``left``, its parts (``next``) and the texts a translation run
plans, per language and in total. They also hold the file of every open text to the same number, and the way back.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures" / "write"))
import write_project as wp  # noqa: E402

from hub.cli import failed_report as report_cli  # noqa: E402
from hub.cli import health as health_cli  # noqa: E402
from hub.cli import import_overrides as import_cli  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.engines import base as eb  # noqa: E402
from hub.engines import settings as engine_settings  # noqa: E402
from hub.health import coverage as cov  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.memory import levels as lv  # noqa: E402
from hub.memory._common import StringId  # noqa: E402
from hub.prompts import PROMPT_VERSION  # noqa: E402
from hub.translate import second_tries  # noqa: E402
from hub.translate.parking import HOLD_REPEAT, ParkingLot  # noqa: E402

MODEL = "fake-model:9b"
ENGLISH = {"good": "Save", "gone": "Open the file", "redo": "Delete {0}", "stuck": "Close the window",
           "held": "Print the page", "signed": "Move {0}", "paint": "Color of the page"}
# "redo" and "signed" lost their {0}; "gone", "stuck" and "held" have no value.
GERMAN = {"good": "Speichern", "redo": "Weg", "signed": "Hin", "paint": "Farbe der Seite"}


def level(key: str, to: str) -> dict:
    """One level record of a German text."""
    return {"resource": "l10n/bundle.l10n.de.json", "key": key, "locale": "de", "level_from": "translated", "level_to": to}


class OneCountTests(unittest.TestCase):
    """German with one text in every state, and British English the spelling rules write."""

    def setUp(self):
        """The project, its level history and one held answer."""
        configure(locale="en")
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.hub = self.tmp / "hub"
        self.project = wp.make_project(self.tmp, ENGLISH, {"de": GERMAN, "en-GB": {}})
        self.name = wp.approve(self.hub, self.project)
        # "redo" is recorded as translated and broken in the file: a run takes it. "stuck" is blocked and "signed"
        # approved: no run takes either.
        records = [level("redo", "translated"), level("stuck", "blocked"), level("signed", "human_approved")]
        for patch in (mock.patch.object(lv.LevelStore, "records", return_value=records),
                      mock.patch.object(engine_settings, "model_for", return_value=MODEL)):
            patch.start()
            self.addCleanup(patch.stop)
        # Its second try was made and failed too; test_second_tries holds the count while one is still open.
        lot = ParkingLot.for_project(self.project.root)
        park = lot.park(
            StringId("l10n/bundle.l10n.de.json", "held", "de"), ENGLISH["held"], eb.REASON_FINDINGS, [], attempts=2,
            model=MODEL, prompt_version=PROMPT_VERSION, run_id="r1", answer="Seite Seite", hold=HOLD_REPEAT)
        lot.record_try(park, second_tries.entry(second_tries.CONTEXT, model=MODEL, model_digest=None,
                                                prompt_version=PROMPT_VERSION, run_id="r2", reason="findings"))

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def cli(self, module, *args) -> dict:
        """The ``--json`` result of one subcommand."""
        code, out, err = wp.run_cli(module, ["--settings-dir", str(self.hub), *args])
        self.assertTrue(out, f"exit {code}: {err}")
        return json.loads(out)

    def check(self) -> dict:
        """The project check's document."""
        return self.cli(health_cli, str(self.project.root), "--json")

    def test_left_is_the_sum_of_its_parts_and_of_the_run(self):
        """Per language and in total: left = broken + missing + rules = its parts; the first part is the run's plan."""
        doc = self.check()
        rows = {r["locale"]: r for r in doc["languages"]}
        self.assertEqual(rows["de"]["next"], {"translate": 2, "rules": 0, "by_hand": 3})
        self.assertEqual((rows["de"]["broken"], rows["de"]["missing"], rows["de"]["left"]), (2, 3, 5))
        self.assertEqual(rows["de"]["missing_by_hand"], 2)
        self.assertEqual(rows["en-GB"]["next"], {"translate": 0, "rules": 1, "by_hand": 0})
        for row in rows.values():
            self.assertEqual(row["left"], sum(row["next"].values()))
            self.assertEqual(row["left"], row["broken"] + row["missing"] + row["rules_pending"])
        total = doc["coverage"]
        self.assertEqual(total["left"], sum(r["left"] for r in rows.values()))
        self.assertEqual(total["next"], {"translate": 2, "rules": 1, "by_hand": 3})
        plan = self.cli(run_cli, str(self.project.root), "--dry-run", "--summary", "--json", "--model", MODEL)
        german = plan["by_locale"]["de"]
        self.assertEqual(german["missing"] + german["broken"], rows["de"]["next"]["translate"])

    def test_each_problem_row_names_its_step(self):
        """A count that opens a list can only open the right rows when each row says which count it is in."""
        steps = {(r["locale"], r["key"]): r.get("next") for r in self.check()["problems"]
                 if r["severity"] in ("broken", "missing")}
        self.assertEqual(steps, {("de", "gone"): "translate", ("de", "redo"): "translate", ("de", "stuck"): "by_hand",
                                 ("de", "held"): "by_hand", ("de", "signed"): "by_hand"})

    def test_export_lists_every_text_left_and_the_filled_file_closes_them(self):
        """The file lists every text left, writes nothing into the project, and imports from the same path."""
        before = {p: p.read_bytes() for p in Path(self.project.root).rglob("*") if p.is_file()}
        made = self.cli(report_cli, str(self.project.root), "--export", "--json")
        self.assertEqual({p: p.read_bytes() for p in Path(self.project.root).rglob("*") if p.is_file()}, before)
        self.assertEqual((made["left"], made["listed"], made["by_rules"]), (6, 5, 1))
        self.assertEqual(made["left"], self.check()["coverage"]["left"])
        # Nothing changed: the same file again, never a pile of copies.
        self.assertEqual(self.cli(report_cli, str(self.project.root), "--export", "--json")["file"], made["file"])
        file = Path(made["file"])
        doc = json.loads(file.read_text(encoding="utf-8"))
        answers = {"gone": "Datei öffnen", "redo": "{0} löschen", "held": "Seite drucken"}
        for row in doc["overrides"]:
            row["new_value"] = answers.get(row["key"], "")
        file.write_text(json.dumps(doc), encoding="utf-8")
        result = self.cli(import_cli, self.name, str(file), "--origin", "ai", "--json",
                          "--backup-root", str(self.tmp / "backups"))
        self.assertEqual(result["counts"], {"apply": 3})
        after = self.check()["coverage"]
        self.assertEqual((after["left"], after["next"]), (3, {"translate": 0, "rules": 1, "by_hand": 2}))
        # A new export never replaces the filled file: another one may still wait for its import.
        self.assertNotEqual(self.cli(report_cli, str(self.project.root), "--export", "--json")["file"], str(file))
        self.assertTrue(file.exists())

    def test_export_of_one_language(self):
        """Only that language; a language with nothing for an AI makes no file and says what the rules still owe."""
        german = self.cli(report_cli, str(self.project.root), "--export", "--locale", "de", "--json")
        self.assertEqual((german["left"], german["listed"]), (5, 5))
        british = self.cli(report_cli, str(self.project.root), "--export", "--locale", "en-GB", "--json")
        self.assertEqual((british["left"], british["listed"], british["file"]), (1, 0, None))


class CoverageTests(unittest.TestCase):
    """The sum over the language rows."""

    def test_an_unknown_split_is_never_guessed(self):
        """One language without its parts: the total is still right, its parts are not known."""
        row = {"total": 10, "broken": 1, "missing": 2, "rules_pending": 1, "warnings": 0}
        total = cov.coverage([{**row, "next": None}])
        self.assertEqual((total["left"], total["done"], total["next"]), (4, 6, None))


if __name__ == "__main__":
    unittest.main()
