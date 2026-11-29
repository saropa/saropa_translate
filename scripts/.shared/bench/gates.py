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

import sys
from pathlib import Path

_I18N = Path(__file__).resolve().parents[1] / "i18n"

RUN_IT_FLAG = "--i-said-run-it"


def __getattr__(name: str):
    """The agent marker sets, kept importable here; they are defined once in ``target_paths``."""
    if name in ("AGENT_ENV_NAMES", "AGENT_ENV_PREFIXES", "USER_CONFIG_ENV_NAMES"):
        return getattr(_target_paths(), name)
    raise AttributeError(name)


def _target_paths():
    """Import the repo's gate module; it sits in the i18n folder, imported flat."""
    if str(_I18N) not in sys.path:
        sys.path.insert(0, str(_I18N))
    import target_paths  # noqa: PLC0415 - deferred so importing bench stays side-effect free
    return target_paths


def agent_variables(environ: dict | None = None) -> list[str]:
    """Names of agent-session variables present (non-empty) in *environ* (``target_paths``' one list)."""
    return _target_paths().agent_variables(environ)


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
