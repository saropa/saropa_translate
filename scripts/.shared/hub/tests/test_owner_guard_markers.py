"""The owner guard still refuses a process that carries an agent marker and accepts the same environment stripped.

Why: the extension now removes agent-session markers only from spawns that carry an owner signal (a click, the owner's
saved opt-in, the helper they started; ``extension/src/pageGate.ts`` OwnerSignal), and leaves every other spawn alone.
That is only safe while the Python side is unchanged: ``schema.check_owner`` must keep refusing a job whose owner record
was made in a process with a marker, and keep accepting the one made in the stripped environment the extension builds.
These tests use the real ``check_owner`` and ``agent_variables`` over FAKE environment mappings: ``os.environ`` is never
read for the marker names, the owner go-ahead variable is never set, and no model, socket or process is started.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import os  # noqa: E402
import unittest  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

from daemon import schema  # noqa: E402
from hub.engines.gate import agent_variables  # noqa: E402

NOW = datetime(2027, 1, 15, 8, 0, tzinfo=timezone.utc)

# A VS Code extension host opened from an agent's terminal: markers, the owner's own CLAUDE_CODE_TMPDIR setting, PATH.
MARKED = {
    "PATH": "p", "CLAUDE_CODE_TMPDIR": "D:\\t", "CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "claude-vscode",
    "CLAUDE_AGENT_SDK_VERSION": "0.2.1", "AI_AGENT": "claude-code", "CLAUDE_PID": "123", "CLAUDE_EFFORT": "high",
    "CURSOR_AGENT": "1",
}


def stripped(env: dict[str, str]) -> dict[str, str]:
    """The environment the extension builds for an owner-signaled spawn: every marker the guard reads is removed.

    Built from the guard's own list (not a second copy), so the test checks the contract between the two sides: what
    ``agent_variables`` names is exactly what must be removed for the guard to accept the job.
    """
    gone = set(agent_variables(env))
    return {k: v for k, v in env.items() if k not in gone}


def owner_problems(env: dict[str, str], surface: str = "extension") -> list[str]:
    """Problems ``check_owner`` finds for an owner record made in a process whose environment is *env*."""
    record = schema.owner_record(surface, NOW, agent_env=agent_variables(env), session_verified=True)
    return schema.check_owner(record)


class OwnerGuardMarkers(unittest.TestCase):
    """check_owner against fake environments (the guard itself is unchanged)."""

    def test_the_go_ahead_is_not_set_by_these_tests(self) -> None:
        # The repo rule: tests never set the owner go-ahead (the isolation module removes it).
        self.assertNotIn("SAROPA_TRANSLATE_OWNER_GO", os.environ)

    def test_a_process_with_markers_is_refused(self) -> None:
        names = agent_variables(MARKED)
        self.assertIn("CLAUDECODE", names)
        self.assertIn("CLAUDE_CODE_ENTRYPOINT", names)
        problems = owner_problems(MARKED)
        self.assertEqual(len(problems), 1, problems)
        # The plain refusal, the helper wording: the record came from the extension surface.
        self.assertEqual(problems[0], schema.agent_refusal(names, helper=True))

    def test_the_terminal_surface_gets_the_terminal_wording(self) -> None:
        problems = owner_problems(MARKED, surface="cli")
        self.assertEqual(problems, [schema.agent_refusal(agent_variables(MARKED), helper=False)])

    def test_the_stripped_environment_is_accepted(self) -> None:
        clean = stripped(MARKED)
        self.assertEqual(agent_variables(clean), [])
        self.assertEqual(owner_problems(clean), [])
        # The owner's own configuration and PATH are untouched by the strip.
        self.assertEqual(clean["CLAUDE_CODE_TMPDIR"], "D:\\t")
        self.assertEqual(clean["PATH"], "p")

    def test_one_leftover_marker_is_enough_to_refuse(self) -> None:
        # The strip must be complete: a single survivor (the leaked SDK variable, say) refuses the job.
        almost = stripped(MARKED)
        almost["CLAUDE_AGENT_SDK_VERSION"] = "0.2.1"
        self.assertEqual(agent_variables(almost), ["CLAUDE_AGENT_SDK_VERSION"])
        self.assertEqual(len(owner_problems(almost)), 1)

    def test_an_empty_value_is_no_marker_and_user_configuration_is_kept(self) -> None:
        env = {"CLAUDECODE": "", "CLAUDE_CODE_TMPDIR": "D:\\t", "PATH": "p"}
        self.assertEqual(agent_variables(env), [])
        self.assertEqual(owner_problems(env), [])

    def test_a_missing_marker_list_is_not_accepted(self) -> None:
        # A record that never looked (no agent_env list) is refused, so a path that skipped the check cannot pass.
        record = schema.owner_record("extension", NOW, agent_env=[], session_verified=True)
        del record["agent_env"]
        self.assertTrue(any("agent_env" in p for p in schema.check_owner(record)))


if __name__ == "__main__":
    unittest.main()
