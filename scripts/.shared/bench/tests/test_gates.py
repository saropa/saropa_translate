"""Agent-session detection: user configuration passes, agent session markers still refuse."""
import sys
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

# Repo rule: the isolation helper is imported first, before any pipeline module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _bench_env  # noqa: E402,F401 - blocks sockets and subprocesses

from bench import gates  # noqa: E402

# Variable names (no real values) seen in a Claude Code agent shell on Windows.
AGENT_SESSION_NAMES = (
    "AI_AGENT", "CLAUDECODE", "CLAUDE_AGENT_SDK_VERSION", "CLAUDE_EFFORT", "CLAUDE_PID", "CLAUDE_CODE_EXECPATH",
    "CLAUDE_CODE_CHILD_NOTES_DIR", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_EMIT_STARTUP_TIMING",
    "CLAUDE_CODE_ENABLE_SDK_FILE_CHECKPOINTING", "CLAUDE_CODE_ENABLE_TASKS", "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_QUESTION_PREVIEW_FORMAT",
    "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_STARTUP_FAILURE_RESULTS",
)
# What the owner's own terminal carries: persistent User/Machine variables, plus the go-ahead
# as a plain dict entry (never set in the process environment).
OWNER_TERMINAL = {"CLAUDE_CODE_TMPDIR": "x", "OLLAMA_MODELS": "x", "GEMINI_API_KEY": "x",
                  "SAROPA_TRANSLATE_OWNER_GO": "run-it"}


class AgentDetectionTest(unittest.TestCase):
    """The guard must tell a configured terminal from an agent session."""

    def test_user_configuration_does_not_count(self):
        """The reported defect: CLAUDE_CODE_TMPDIR alone refused the owner's run."""
        self.assertEqual(gates.agent_variables(OWNER_TERMINAL), [])
        gates.require_real_run(True, "test", OWNER_TERMINAL)

    def test_agent_session_is_still_refused(self):
        """A full agent environment, config variable included and both gates set, is refused."""
        env = {**OWNER_TERMINAL, **{name: "x" for name in AGENT_SESSION_NAMES}}
        self.assertEqual(gates.agent_variables(env), sorted(AGENT_SESSION_NAMES))
        err = StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            gates.require_real_run(True, "test", env)

    def test_each_marker_refuses_on_its_own(self):
        """No marker depends on another being present, so a partial environment cannot pass."""
        for name in AGENT_SESSION_NAMES:
            with self.subTest(name=name):
                self.assertEqual(gates.agent_variables({**OWNER_TERMINAL, name: "x"}), [name])


if __name__ == "__main__":
    unittest.main()
