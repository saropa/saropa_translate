"""Tests for ``pc_profile --live`` output with fake readers (WS18).

Why: the UI reads this output, so its shape and exit code are pinned. No test
reads the real machine or starts a process.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment (WS01).
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

sys.path.insert(0, str(_hub_env.SHARED / "commands"))
import cmd_pc_profile  # noqa: E402
from hub.pc_profile.live import FakeResources  # noqa: E402


def run(argv: list, resources: FakeResources) -> tuple:
    """(exit code, stdout) of the command with *resources* in place of the machine."""
    out = io.StringIO()
    with mock.patch.object(cmd_pc_profile.live, "SystemResources", lambda ctx: resources), \
            contextlib.redirect_stdout(out):
        code = cmd_pc_profile.main(argv)
    return code, out.getvalue()


class LiveCliTests(unittest.TestCase):
    """--live: JSON shape, text lines, exit code and refused combinations."""

    def test_json_reads_vram_and_ram_only(self):
        """Exit 0 and one entry per GPU plus RAM; disk is not read."""
        fake = FakeResources()
        code, out = run(["--live", "--json"], fake)
        data = json.loads(out)["live"]
        self.assertEqual(code, 0)
        self.assertEqual((data["vram"][0]["kind"], data["ram"]["kind"]), ("vram", "ram"))
        self.assertEqual(fake.reads, ["vram", "ram"])

    def test_failed_reading_is_shown(self):
        """A failed reader prints "unknown" with its reason and exits 1."""
        code, out = run(["--live"], FakeResources(fail={"ram"}))
        self.assertEqual(code, 1)
        self.assertIn("RAM system: unknown (fake failure)", out)
        self.assertIn("free of", out)

    def test_live_refuses_other_modes(self):
        """--live with --write is a usage error, so nothing is silently skipped."""
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            cmd_pc_profile.main(["--live", "--write"])
        self.assertEqual(stop.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
