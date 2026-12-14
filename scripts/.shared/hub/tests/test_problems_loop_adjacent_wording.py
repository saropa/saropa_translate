"""The Problems screen words ``loop.adjacent`` (a word said twice in a row) exactly as the tool's check list does.

The dashboard cannot import the hub's strings, so its two sentences are copies; this test fails when either side
changes alone, which keeps one wording for the MCP tool and the Problems card. No model, no engine, no go-ahead.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

REPO = _SHARED.parents[1]
HUB_STRINGS = _SHARED / "hub" / "l10n" / "locales" / "en" / "mcp.json"
SCREEN_STRINGS = REPO / "dashboard" / "strings" / "problems.en.json"


class LoopAdjacentWordingTest(unittest.TestCase):
    """What and fix sentences match between the tool and the screen."""

    def test_screen_sentences_equal_the_tools(self) -> None:
        """A drift between the two files would show two wordings of one problem."""
        hub = json.loads(HUB_STRINGS.read_text(encoding="utf-8"))
        screen = json.loads(SCREEN_STRINGS.read_text(encoding="utf-8"))
        self.assertEqual(screen["problems.loop.adjacent.what"], hub["mcp.check.loop.adjacent.what"])
        self.assertEqual(screen["problems.loop.adjacent.fix"], hub["mcp.check.loop.adjacent.fix"])


if __name__ == "__main__":
    unittest.main()
