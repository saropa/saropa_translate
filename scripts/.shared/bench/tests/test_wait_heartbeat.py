"""A benchmark waiting for the GPU repeats its wait line every minute, with numbers (logging audit, item 2).

Why: a benchmark waited 16 minutes for the graphics card with one line at the start and then silence, so the
wait looked like a hang. Each wait line now ends with the time waited, the limit, the clock time the run gives
up and what ends the wait, and is repeated every 60 seconds while the reason stays the same. The clock, the
sleep and the probe are fakes: no GPU, no mutex, no process.
"""
import sys
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402

import unittest  # noqa: E402
from datetime import datetime, timedelta  # noqa: E402

sys.path.insert(0, str(_bench_env.SHARED / "commands"))
from bench import admission  # noqa: E402
import cmd_bench_run as bench_run  # noqa: E402


class Ticker:
    """A fake monotonic clock that sleeping advances."""

    def __init__(self):
        self.now = 0.0

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class HeartbeatTests(unittest.TestCase):
    def run_wait(self, limit, clear_at=None, reasons=None):
        """Wait with a probe busy until *clear_at* seconds; returns the logged lines."""
        tick, lines = Ticker(), []
        wall = datetime(2026, 12, 20, 14, 24, 2)

        def probe():
            if clear_at is not None and tick.now >= clear_at:
                return None
            return reasons(tick.now) if reasons else "Local\\saropa-gpu-llm is held by another tool"

        try:
            admission.wait_until_clear([probe], limit, 15.0, tick.clock, tick.sleep, lines.append,
                                       ends=lambda: "that job finishes or yields",
                                       now=lambda: wall + timedelta(seconds=tick.now))
        except admission.AdmissionTimeout:
            pass
        return lines

    def test_a_line_at_the_start_and_one_every_minute(self):
        lines = self.run_wait(limit=200, clear_at=190)
        # At 0, 60, 120 and 180 seconds; polls every 15 s in between add nothing.
        self.assertEqual(len(lines), 4)
        self.assertIn("[waited 0 s of 3 min 20 s; gives up at 2:27 PM; ends when that job finishes or yields]",
                      lines[0])
        self.assertIn("[waited 1 min 0 s of 3 min 20 s; gives up at 2:27 PM;", lines[1])
        self.assertTrue(all(line.startswith("[bench] waiting for the GPU (up to 200 s): ") for line in lines))

    def test_a_new_reason_is_logged_at_once(self):
        lines = self.run_wait(limit=100, clear_at=50,
                              reasons=lambda t: "reason A" if t < 20 else "reason B")
        self.assertEqual(len(lines), 2)
        self.assertIn("reason A", lines[0])
        self.assertIn("reason B", lines[1])

    def test_without_an_ends_text_the_default_is_used(self):
        tick, lines = Ticker(), []
        admission.wait_until_clear([lambda: "busy" if tick.now < 20 else None], 100, 15.0, tick.clock, tick.sleep,
                                   lines.append)
        self.assertIn("ends when the other tool finishes", lines[0])

    def test_the_run_bar_label_ignores_the_detail_and_names_the_holder(self):
        line = ("[bench] waiting for the GPU (up to 900 s): Local\\saropa-gpu-llm is held by another tool: "
                "helper job j-1 (contacts, translating since 2:06 PM) [waited 1 min 0 s of 15 min 0 s; "
                "gives up at 2:39 PM; ends when that job finishes or yields]")
        label = bench_run.wait_label(line, None)
        self.assertIn("held by helper job j-1 (contacts, translating since 2:06 PM)", label)
        self.assertNotIn("waited", label)
        # No holder named: the general sentence stays.
        plain = bench_run.wait_label("[bench] waiting for the GPU (up to 9 s): Local\\saropa-gpu-llm is held by another tool",
                                     None)
        self.assertIn("another Saropa tool", plain)


if __name__ == "__main__":
    unittest.main()
