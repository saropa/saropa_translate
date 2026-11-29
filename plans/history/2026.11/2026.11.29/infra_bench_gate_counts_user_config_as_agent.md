# BUG: Benchmark gate treats a user setting as an agent session

**Status: Closed**

Created: 2026-11-29
Area: Gate
File: `scripts/.shared/bench/gates.py`
Locales: all
Severity: Medium

---

## Summary

`scripts/bench_run.py`, run from the owner's own PowerShell, refused with "agent
environment variables are present (CLAUDE_CODE_TMPDIR)". It should pass that gate.

## Attribution Evidence

`grep -rn "AGENT_ENV_PREFIXES" scripts/` matches only `scripts/.shared/bench/gates.py`.
No other copy of the agent check exists under `scripts/`.

## Reproducer

`gates.agent_variables({"CLAUDE_CODE_TMPDIR": "x"})` returned the name; expected `[]`.

## Root Cause

Every `CLAUDE_CODE_` name counted as a session marker. `CLAUDE_CODE_TMPDIR` is set at
User scope as configuration. Compared by name against the User and Machine scopes of
the owner's PC, it is the only persistent name the guard matched.

## Changes Made

`USER_CONFIG_ENV_NAMES` (fixed list: `CLAUDE_CODE_TMPDIR`) is skipped. The list is not
read from the persistent scopes at run time, so persisting a marker cannot disable the
guard. Another persistent `CLAUDE_CODE_` setting added later must be added to the list.

## Tests Added

`scripts/.shared/bench/tests/test_gates.py`: the setting alone passes; a full agent
environment is refused; each session variable refuses on its own.

## Commits

- `ccd2faf` fix: let the owner's terminal pass the benchmark agent check

## Environment

- Python 3.14
