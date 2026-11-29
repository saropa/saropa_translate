"""Run gates for the benchmark: owner go-ahead, run-it flag, no agent session.

Plan 5.9: ``run_bench`` "refuses to start without --i-said-run-it written by
the owner, and refuses when agent environment variables are present". The
repo convention (target_paths.require_owner_go) adds
``SAROPA_TRANSLATE_OWNER_GO=run-it`` for the same run. A real run needs all
three; a dry run needs none, because it contacts nothing.

Every check runs before any socket is opened, and a failure exits through
target_paths' loud REFUSED message so the owner sees exactly which gate
stopped the run.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_I18N = Path(__file__).resolve().parents[1] / "i18n"

# Variables that agent tools set in the shells they spawn. Exact names plus
# the CLAUDE_CODE_ prefix (Claude Code sets a growing family of them).
AGENT_ENV_NAMES = frozenset({
    "CLAUDECODE", "AI_AGENT", "CLAUDE_PID", "CLAUDE_EFFORT", "CLAUDE_AGENT_SDK_VERSION",
    "CURSOR_AGENT", "CURSOR_TRACE_ID", "CODEX_SANDBOX", "CODEX_SANDBOX_NETWORK_DISABLED",
    "GEMINI_CLI", "AIDER_MODEL",
})
AGENT_ENV_PREFIXES = ("CLAUDE_CODE_",)
# Names under the prefix that a user sets persistently (User/Machine scope) as
# configuration, so the owner's own terminal has them too. Counting them refused
# the owner's real run. They say nothing either way: every other marker still
# refuses. Fixed list on purpose - reading the persistent scopes at run time
# would let anything that persists a marker (setx) switch the guard off.
USER_CONFIG_ENV_NAMES = frozenset({"CLAUDE_CODE_TMPDIR"})
RUN_IT_FLAG = "--i-said-run-it"


def _target_paths():
    """Import the repo's gate module; it sits in the i18n folder, imported flat."""
    if str(_I18N) not in sys.path:
        sys.path.insert(0, str(_I18N))
    import target_paths  # noqa: PLC0415 - deferred so importing bench stays side-effect free
    return target_paths


def agent_variables(environ: dict | None = None) -> list[str]:
    """Names of agent-session variables present (non-empty) in *environ*."""
    env = os.environ if environ is None else environ
    # User configuration is skipped before the prefix match would catch it.
    return sorted(name for name, value in env.items()
                  if value and name not in USER_CONFIG_ENV_NAMES
                  and (name in AGENT_ENV_NAMES or name.startswith(AGENT_ENV_PREFIXES)))


def refuse(message: str):
    """Loud exit through the repo's standard REFUSED message."""
    _target_paths()._fail(message)


def require_real_run(flag_given: bool, action: str, environ: dict | None = None) -> None:
    """All three gates for a run that contacts Ollama; exits on the first failure."""
    found = agent_variables(environ)
    # Checked first: an agent must be stopped even if it also set the other gates.
    if found:
        refuse(f"{action}: agent environment variables are present ({', '.join(found)}). "
               "Run it from your own terminal, not from an agent session.")
    if not flag_given:
        refuse(f"{action}: a real run needs {RUN_IT_FLAG}, typed by the owner. "
               "Use --dry-run to see every request without contacting anything.")
    tp = _target_paths()
    if environ is not None:
        # Tests pass their own environment; check it with the same rule.
        if environ.get(tp.OWNER_GO_ENV, "").strip().lower() != tp.OWNER_GO_VALUE:
            tp._fail(f"{action} needs {tp.OWNER_GO_ENV}={tp.OWNER_GO_VALUE} for this run.")
        return
    tp.require_owner_go(action)


def is_protected(path: Path) -> bool:
    """saropa_lints and extra protected roots, per target_paths."""
    return _target_paths().is_protected(path)
