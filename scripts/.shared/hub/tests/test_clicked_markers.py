"""The Python gate against the extension's one dropped variable (extension/src/pageGate.ts).

Why: a clicked run in the extension removes one agent variable that another
extension leaks. The gate must still count that variable and every other
marker, so a terminal, a check or an automatic run stays refused. These tests
fail when the gate is loosened or the extension drops a name Python lacks.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS.parents[1] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(_TESTS))
import _hub_env  # noqa: E402,F401  (after _isolation)

import unittest  # noqa: E402

from hub.engines.gate import agent_variables  # noqa: E402
from i18n import target_paths  # noqa: E402

# parents: tests -> hub -> .shared -> scripts -> repo root.
_PAGE_GATE = _TESTS.parents[3] / "extension" / "src" / "pageGate.ts"


def dropped_name() -> str:
    """The one name the extension removes from a clicked run, read from its source."""
    found = re.findall(r'LEAKED_BY_ANOTHER_EXTENSION = "([A-Z_]+)"', _PAGE_GATE.read_text(encoding="utf-8"))
    # Exactly one definition: a second one would be a second place to keep in step.
    assert len(found) == 1, found
    return found[0]


class ClickedMarkerTests(unittest.TestCase):
    """What the gate refuses, next to what the extension drops."""

    def test_the_dropped_name_alone_is_still_refused_by_the_gate(self) -> None:
        """Without a click the variable reaches Python, and Python counts it."""
        name = dropped_name()
        self.assertIn(name, target_paths.AGENT_ENV_NAMES)
        self.assertEqual(agent_variables({name: "1"}), [name])

    def test_every_other_marker_is_refused_after_the_drop(self) -> None:
        """Each remaining marker refuses on its own, so a real session is still seen."""
        name = dropped_name()
        others = sorted(target_paths.AGENT_ENV_NAMES - {name})
        others += [prefix + "SOMETHING_NEW" for prefix in target_paths.AGENT_ENV_PREFIXES]
        for other in others:
            with self.subTest(other=other):
                self.assertEqual(agent_variables({other: "1"}), [other])


if __name__ == "__main__":
    unittest.main()
