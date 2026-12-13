# BUG: One crashing settings rule ends the whole `doctor` command

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-11-30
Area: Tooling
File: `scripts/.shared/hub/cli/audit.py` (line ~71)
Locales: all
Severity: Medium

---

## Summary

If any one configuration rule raises, `doctor --config <project>` ends with that exception and
shows no findings from any rule. `health` isolates each rule: the crashed rule becomes one note
and the others still report. `doctor` should do the same. `audit --doctor` uses the same path.

---

## Attribution Evidence

```bash
grep -rn "doctor_findings\|failures=failures" scripts/.shared/hub/
# cli/audit.py:48:   block["config_findings"] += doctor_findings(target.root, config.name)
# cli/audit.py:71:   def doctor_findings(root: Path, name: str) -> list[dict]:
# cli/doctor.py:53:  found = audit_cmd.doctor_findings(target.root, target.name)
# health/check.py:   configcheck.run(..., failures=failures) and checked_rules(..., failures=failures)
```

---

## Reproducer

`hub.configcheck.runner.all_rules` patched to return a rule whose `check` raises
`RuntimeError("rule bug")` followed by `locales.lists_disagree`, on a temporary project where
the latter has a finding:

`audit.doctor_findings(root, "fixture")` raises `RuntimeError: rule bug`; no findings are returned.

No model run is involved.

---

## Root Cause

- `configcheck.run` isolates rules only when the caller passes `failures`
  (`hub/configcheck/runner.py`, lines 156-168). Without it a raising rule propagates.
- `doctor_findings` (`hub/cli/audit.py`, lines 71-74) calls `configcheck.run(root, name)` without
  `failures`.
- `doctor.run` (`hub/cli/doctor.py`, lines 52-56) catches only `FileNotFoundError`.
- `health` passes `failures` to both `run` and `checked_rules`, adds one failed note per crashed
  rule and leaves it out of the rules that ran (`hub/health/check.py`, `_settings_notes`, lines
  115-152).
- `audit --doctor` calls `doctor_findings` (`hub/cli/audit.py`, line 48) and
  `configcheck.checked_rules(target.root)` without `failures` (line 52).
- The MCP `doctor` tool runs the same CLI command (`hub/mcp/tools.py`, line 268).

---

## Suggested Fix

- Pass `failures` through `doctor_findings` to `configcheck.run`.
- `doctor`: print each crashed rule as a failed note (text and `--json`), keep the other
  findings, and exit 1. A crashed rule must never read as clean.
- `audit --doctor`: pass `failures` to `checked_rules` too and leave crashed rules out of
  `config_checks`, so the QA engine never closes a report on a rule that did not run.

---

## Changes Made

`doctor_findings` (`hub/cli/audit.py`) takes `failures` and passes it to `configcheck.run`. `doctor` (`hub/cli/doctor.py`) prints each crashed rule as a `settings.check_failed` note (text and `--json`) with what to do, keeps the other findings and exits 1. `audit --doctor` passes `failures` to `checked_rules` and leaves crashed rules out of `config_checks`. New string in `l10n/locales/en/cli.json`.

---

## Tests Added

`scripts/.shared/hub/tests/test_doctor_rule_crash.py` (new).

---

## Commits

`cdb4c8b3`.

---

## Environment

- saropa_translate commit: `cdd15f7`
- Python version: 3.14.5
- Ollama version / model tag (if relevant): not used
- Consumer project and target path (if relevant): temporary fixture only
