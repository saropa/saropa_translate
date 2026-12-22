"""``plural_forms.scan``: the per-file time bound, per-text progress and the skipped-file rows.

Why: one stuck file used to hold the whole project check until its own limit. These tests pin that a file past its
budget is skipped with the text it stopped in and the other files are still read, that a text that never returns
is abandoned, that every text is announced, and that the console and JSON documents name the skipped file.
Temp folders only.
"""
from __future__ import annotations

import json
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(_hub_env.fixture_dir("write")))
import write_project as wp  # noqa: E402
from test_plural_forms import _Case  # noqa: E402

from hub.cli import plural_forms as cli  # noqa: E402
from hub.write import plural_forms as engine  # noqa: E402

# A text whose value makes the patched reader hang, standing in for a text that takes forever.
STUCK = "STUCK"
PAIR = "{n, plural, =1{eins} one{ein} other{viele}}"


def _hanging_reader(real, entered=None, release=None):
    """``extra_ranges`` that blocks on the STUCK text until *release* is set (never, when None), standing in for a text
    that takes forever. *entered* is set when the text is reached, so a test can wait for it without sleeping."""
    def reader(value, *args, **kwargs):
        if value == STUCK:
            if entered is not None:
                entered.set()
            (release or threading.Event()).wait()
        return real(value, *args, **kwargs)
    return reader


class BudgetTests(_Case):
    """Two language files, the German one holding a stuck text."""

    def setUp(self):
        """German with a stuck text between two normal ones; French with one pair to fix."""
        super().setUp()
        self.german.write_bytes(wp.dump({"@@locale": "de", "a": PAIR, "b": STUCK, "c": PAIR}))
        french = self.german.parent / "app_fr.arb"
        french.write_bytes(wp.dump({"@@locale": "fr", "k": "{n, plural, =0{z} =1{a} one{b} other{c}}"}))
        config_path = self.project.root / ".saropa/translate/config.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        config["locales"] = ["de", "fr"]
        config_path.write_text(json.dumps(config), encoding="utf-8")
        self.project = type(self.project).load(self.project.root, "app")

    def test_stuck_text_skips_its_file_and_the_other_file_is_read(self):
        """The worker is abandoned at its stuck text; the file is flagged with the text; French is still scanned."""
        skipped: list = []
        release = threading.Event()
        # Frees the abandoned worker at the end so no thread outlives the test.
        self.addCleanup(release.set)
        with mock.patch.object(engine, "extra_ranges", _hanging_reader(engine.extra_ranges, release=release)):
            fixes = engine.scan(self.project, skipped=skipped, budget=0.3)
        self.assertEqual([(s.path, s.key) for s in skipped], [("lib/l10n/app_de.arb", "b")])
        self.assertEqual(skipped[0].total, 3)
        # French has a pair to fix; German contributes nothing because it was skipped as a whole.
        self.assertEqual([f.ref.path for f in fixes], ["lib/l10n/app_fr.arb"])

    def test_timer_firing_at_the_boundary_never_fails_the_scan(self):
        """The wait reports a timeout although the worker already finished (and, in the other case, the worker is still
        stuck): the scan keeps the finished file whole, skips the stuck one, and returns French's result either way.
        No sleeps: the fake wait decides when the 'timer' fires."""
        # Case 1: every file finishes, but the wait still says "timed out" (the boundary race).
        def late_timeout(event, seconds):
            event.wait()
            return False
        skipped: list = []
        fixes = engine.scan(self.project, skipped=skipped, budget=999, wait=late_timeout)
        # German finished inside its boundary and is kept (its stuck text is not stuck here), as is French.
        self.assertEqual(skipped, [])
        self.assertEqual(sorted(f.ref.path for f in fixes), ["lib/l10n/app_de.arb", "lib/l10n/app_fr.arb"])

        # Case 2: German's worker is blocked when the 'timer' fires; French is still returned and the late worker
        # finishing afterwards raises nothing anywhere.
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def fire_when_stuck(event, seconds):
            # German (first file) blocks on its stuck text: fire the 'timer' once it is reached. Every later file
            # is waited for until it finishes, as a real wait would that stays inside its budget.
            if not entered.is_set():
                entered.wait()
                return False
            return event.wait()
        skipped = []
        with mock.patch.object(engine, "extra_ranges", _hanging_reader(engine.extra_ranges, entered, release)):
            fixes = engine.scan(self.project, skipped=skipped, budget=999, wait=fire_when_stuck)
            release.set()
        self.assertEqual([(s.path, s.key) for s in skipped], [("lib/l10n/app_de.arb", "b")])
        self.assertEqual([f.ref.path for f in fixes], ["lib/l10n/app_fr.arb"])

    def test_abandoned_workers_are_capped_logged_and_the_rest_reported_not_started(self):
        """After MAX_ABANDONED stuck workers no further file is started: the rest are reported as not started (with
        their path, so the card can offer Open File and Try Again), and each abandoned worker is logged with its file
        and the seconds. A fake wait stands in for the clock: no sleeps."""
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        lines: list = []

        def fire_when_stuck(event, seconds):
            # German (first file) blocks on its stuck text; the 'timer' fires once it is reached.
            entered.wait()
            return False
        skipped: list = []
        with mock.patch.object(engine, "MAX_ABANDONED", 1), \
                mock.patch.object(engine, "extra_ranges", _hanging_reader(engine.extra_ranges, entered, release)):
            fixes = engine.scan(self.project, skipped=skipped, budget=30, wait=fire_when_stuck, log=lines.append)
            release.set()
        self.assertEqual([(s.path, s.key, s.not_started) for s in skipped],
                         [("lib/l10n/app_de.arb", "b", False), ("lib/l10n/app_fr.arb", "", True)])
        # Nothing was read after the cap, so French contributes no fix.
        self.assertEqual(fixes, [])
        # One log line, naming the file, the seconds and the text.
        self.assertEqual(len(lines), 1)
        self.assertIn("app_de.arb", lines[0])
        self.assertIn("30 s", lines[0])
        self.assertIn("b", lines[0])
        # The rows the documents carry say not_started.
        self.assertEqual([r["not_started"] for r in cli._skipped_rows(skipped)], [False, True])

    def test_the_bound_is_one_documented_constant(self):
        """The 30 s bound is a single module constant, not a setting."""
        self.assertEqual(engine.FILE_BUDGET_S, 30.0)

    def test_check_between_texts_names_the_text_and_counts(self):
        """With a clock that jumps, the check between texts stops the file before the second text."""
        ticks = iter(range(0, 1000, 10))
        skipped: list = []
        engine.scan(self.project, skipped=skipped, budget=5, clock=lambda: next(ticks))
        row = skipped[0]
        self.assertEqual((row.path, row.key, row.done, row.total, row.seconds), ("lib/l10n/app_de.arb", "a", 0, 3, 5.0))

    def test_no_budget_means_no_bound(self):
        """A budget of 0 reads every text, however long (the old behavior)."""
        self.german.write_bytes(wp.dump({"@@locale": "de", "a": PAIR}))
        skipped: list = []
        fixes = engine.scan(self.project, skipped=skipped, budget=0)
        self.assertEqual(skipped, [])
        self.assertEqual(len(fixes), 2)

    def test_every_text_is_announced_before_it_is_read(self):
        """on_text hears (done, total, file, key) for each text of each file, in file order."""
        heard: list = []
        engine.scan(self.project, on_text=lambda *a: heard.append(a), budget=0)
        self.assertEqual([h[3] for h in heard if h[2].endswith("_de.arb")], ["a", "b", "c"])
        self.assertEqual(heard[0][:3], (0, 3, "lib/l10n/app_de.arb"))

    def test_json_and_console_name_the_skipped_file(self):
        """The preview document lists the skipped file and the console prints a plain row for it."""
        real = engine.extra_ranges
        release = threading.Event()
        self.addCleanup(release.set)
        with mock.patch.object(engine, "extra_ranges", _hanging_reader(real, release=release)), \
                mock.patch.object(engine, "FILE_BUDGET_S", 0.3):
            _code, doc = self.run_cli("--preview")
            _code, out, _err = wp.run_cli(cli, ["--settings-dir", str(self.hub), self.project.name, "--preview"])
        row = doc["skipped_files"][0]
        self.assertEqual((row["resource"], row["key"], row["done"], row["total"]), ("lib/l10n/app_de.arb", "b", 1, 3))
        self.assertIn("app_de.arb: skipped, text b took longer than", out)
        # The fixable French pair is still counted: one text in one file.
        self.assertEqual((doc["texts"], [f["resource"] for f in doc["files"]]), (1, ["lib/l10n/app_fr.arb"]))


class ReporterTests(unittest.TestCase):
    """The progress lines: throttled per text, always one per file, with done of total, percent and seconds."""

    def test_text_lines_are_throttled_and_carry_counts(self):
        """Five texts within one window give one line; a later text gives another; a new file always speaks."""
        now = [100.0]
        lines: list = []
        with mock.patch.object(cli._common, "progress", lambda *a, **k: lines.append((a, k))):
            rep = cli._Reporter(clock=lambda: now[0])
            rep.file(2, 33, "lib/l10n/app_ar.arb")
            for i in range(5):
                rep.text(i, 10, "lib/l10n/app_ar.arb", f"k{i}")
            now[0] += 3.0
            rep.text(5, 10, "lib/l10n/app_ar.arb", "k5")
            rep.file(3, 33, "lib/l10n/app_bg.arb")
        # file line, first text line, the later text line, the next file line
        self.assertEqual(len(lines), 4)
        late_label = lines[2][0][0]
        self.assertIn("app_ar.arb", late_label)
        self.assertIn("k5", late_label)
        self.assertIn("5 of 10", late_label)
        self.assertIn("50%", late_label)
        self.assertIn("3 s", late_label)
        # The bar stays on files; the key names the text.
        self.assertEqual(lines[2][0][1:3], (2, 33))
        self.assertEqual(lines[2][1]["key"], "k5")


if __name__ == "__main__":
    unittest.main()
