"""The clean-up every translation run ends with (hub.repair.after_run, run.clean_up_after).

Why (owner, 2026-12-13): a person is never asked to fix what the tool can fix,
and every report is a file an AI can be handed by its path. These tests pin
that the safe rule fixes are written by themselves (and nothing a person must
read first), that what still fails is saved to the hand-over file, and that the
run's cause line carries that file's full path for the screens.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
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

from hub import causes  # noqa: E402
from hub.cli import run as run_cli  # noqa: E402
from hub.l10n import configure  # noqa: E402
from hub.repair import after_run  # noqa: E402
from hub.settings import register  # noqa: E402
from hub.translate import runner  # noqa: E402
from dataclasses import replace  # noqa: E402

ENGLISH = {
    "a": "{count} contacts",
    "b": "Hello {name}, welcome",
    "c": "{count, plural, one{# item} other{# items}}",
    "d": "Delete {name} now",
    "e": "Save",
}
GERMAN = {
    # Renamed placeholder: fixed by rule.
    "a": "{anzahl} Kontakte",
    # Lost placeholder with one place to put it: fixed by rule.
    "b": "Hallo, willkommen",
    # A plural repair a person reads first: never written by the clean-up.
    "c": "{count, plural, other{#}}",
    # No safe place for the placeholder: left for the hand-over file.
    "d": "Jetzt löschen",
    "e": "Speichern",
}


class CleanUpTests(unittest.TestCase):
    """A German project with fixable and unfixable broken texts, a temp hub and backup root."""

    @classmethod
    def setUpClass(cls):
        """English messages regardless of the machine's locale."""
        configure(locale="en")

    def setUp(self):
        """The project (ICU profile), registered and approved, with backups in the temp folder."""
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        made = wp.make_project(self.tmp, ENGLISH, {"de": dict(GERMAN)}, profile="arb")
        self.project = replace(made, backup_root=self.tmp / "backups")
        self.hub = self.tmp / "hub"
        self.hub.mkdir()
        register.add(self.hub, self.project.root, self.project.name)
        register.set_approval(self.hub, self.project.name, True)

    def test_safe_fixes_written_review_fixes_and_unfixable_left(self):
        """a and b are fixed by rule; c (needs review) and d (no safe fix) stay as they were."""
        result = after_run.clean_up(self.project, ["de"], self.hub)
        values = wp.locale_values(self.project, "de")
        self.assertEqual(values["a"], "{count} Kontakte")
        self.assertEqual(values["b"], "Hallo {name}, willkommen")
        self.assertEqual(values["c"], GERMAN["c"])
        self.assertEqual(values["d"], GERMAN["d"])
        self.assertEqual(result.fixed, 2)
        self.assertTrue(result.backup and Path(result.backup).is_dir())
        self.assertEqual(result.error, "")

    def test_what_still_fails_is_saved_to_the_hand_over_file(self):
        """The hand-over file is a Markdown page in the tool's data folder that names the text left broken."""
        result = after_run.clean_up(self.project, ["de"], self.hub)
        self.assertGreaterEqual(result.left, 1)
        page = Path(result.file)
        self.assertTrue(page.is_file())
        self.assertEqual(page.suffix, ".md")
        # Saved with the tool's data, never inside the project.
        self.assertTrue(page.is_relative_to(self.hub))
        self.assertIn("Jetzt löschen", page.read_text(encoding="utf-8"))
        # The fixed texts are no longer in it.
        self.assertNotIn("{anzahl} Kontakte", page.read_text(encoding="utf-8"))

    def test_a_clean_project_writes_no_file(self):
        """Nothing failing: nothing fixed, no hand-over file."""
        clean = dict(GERMAN, a="{count} Kontakte", b="Hallo {name}, willkommen", c="{count, plural, one{# Element} other{# Elemente}}",
                     d="{name} jetzt löschen")
        project = replace(wp.make_project(self.tmp / "clean", ENGLISH, {"de": clean}, profile="arb"),
                          backup_root=self.tmp / "backups")
        result = after_run.clean_up(project, ["de"], self.hub)
        self.assertEqual((result.fixed, result.left, result.file, result.error), (0, 0, None, ""))

    def test_run_end_says_it_and_sends_the_path(self):
        """clean_up_after prints both lines and sends run_cleanup with the file's full path."""
        plan = runner.RunPlan(project=self.project, items=[])
        plan.items = [type("Item", (), {"locale": "de"})()]
        out, err = io.StringIO(), io.StringIO()
        before = os.environ.get(causes.PROGRESS_ENV)
        os.environ[causes.PROGRESS_ENV] = causes.PROGRESS_MODE
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                result = run_cli.clean_up_after(plan, self.hub)
        finally:
            if before is None:
                os.environ.pop(causes.PROGRESS_ENV, None)
            else:
                os.environ[causes.PROGRESS_ENV] = before
        self.assertIn("Fixed by rule after the run: 2 texts.", out.getvalue())
        self.assertIn(result.file, out.getvalue())
        sent = [json.loads(line[len(causes.CAUSE_PREFIX):]) for line in err.getvalue().splitlines()
                if line.startswith(causes.CAUSE_PREFIX)]
        self.assertEqual(sent[-1]["code"], "run_cleanup")
        self.assertEqual((sent[-1]["fixed"], sent[-1]["file"]), (2, result.file))
        self.assertTrue(Path(sent[-1]["file"]).is_absolute())


if __name__ == "__main__":
    unittest.main()
