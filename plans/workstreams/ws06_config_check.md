# WS06: Per-project translation configuration check

Status: not started. Wave 2. Mode: CLOUD (rules and fixture projects); LOCAL (run against real
projects). Branch: `ws06-config-check`. Requirement R15 ("check each project's individual translation
configuration for issues"); hub plan section 1 item 11, 8.7.

## Goal

Turn the 154 findings of the 2026-11-29 configuration audit into repeatable read-only rules, so the hub
reports the same issues on demand and notices when one is fixed or comes back.

## Read first

`docs/CONFIG_AUDIT_2026-11-29.md` (whole file: findings, cross-project patterns, "Not covered");
hub plan 8.7; `docs/OPEN_ITEMS.md` (R15 thin spot: which files, which issues, which command are not
defined; this workstream defines them and records the proposal under "Open items found").

## Rulings that bind it

Read-only: rules never run project code, hooks, builds or tests, never write into a project (bugs are
filed through the D35 master-and-stub process, by the owner's session). Credential and `.env` files
are never opened.

## Owns

- `scripts/.shared/hub/configcheck/` (new package: `__init__.py`, `rules_*.py` grouped by theme,
  `runner.py`)
- `scripts/.shared/hub/tests/test_configcheck_*.py`, `scripts/.shared/hub/tests/fixtures/configcheck/`
  (tiny fake project trees)
- `changelog.d/ws06.md`

## Interface (contract C8)

```python
@dataclass(frozen=True)
class ConfigFinding:
    rule_id: str              # e.g. "hooks.hookspath_unset", stable once merged
    severity: Literal["critical", "high", "medium", "low"]
    project: str
    evidence: str             # path:line inside the project, relative to its root
    detail: str
    audit_ref: str | None     # e.g. "drift_advisor #1" in CONFIG_AUDIT_2026-11-29.md

@dataclass(frozen=True)
class Rule:
    rule_id: str; severity: str; summary: str
    applies: Callable[[Path], bool]
    check: Callable[[Path], list[ConfigFinding]]

def run(project_root: Path, project: str, rules: Sequence[Rule] | None = None) -> list[ConfigFinding]
```

WS07 wires it as `saropa-translate doctor --config <project>`. Output joins the audit JSON (C5) under
`config_findings`.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | C8 types and runner; rule registry by module | CLOUD | `test_configcheck_runner.py` with a fixture tree |
| 2 | Cross-project rules from the audit's pattern list: hard-coded Ollama URL or `OLLAMA_HOST` without scheme; `num_ctx` missing; `ollama serve`/`ollama pull` called without a gate; locale list discovered from disk with no expected list; locale lists that disagree; `pt` without variant; Traditional Chinese mapped to Simplified; publish l10n steps that can be ignored; `git add -u` or `-A` in an auto-commit | CLOUD | One fixture that triggers and one that passes per rule |
| 3 | Packaging rules: `.vscodeignore` missing `out-test/`, cache folders or pipeline scripts; cache folder neither git-ignored nor package-excluded; `.pubignore` shipping `l10n/` | CLOUD | Fixtures per rule |
| 4 | Hook and CI rules: `core.hooksPath` unset while `.githooks/` exists (reads `.git/config` text only), l10n checks absent from CI and publish | CLOUD, LOCAL-VERIFY | Fixture `.git/config` files; real git layouts checked locally |
| 5 | Interactive-default rule: a menu whose default on Enter or EOF starts machine translation (drift advisor critical finding) | CLOUD | Fixture reproducing the pattern from the audit text |
| 6 | Run every rule against every project in the audit and compare with its findings | LOCAL | Each audit finding is reported by a rule, or listed as "not automatable" with the reason; each rule hit not in the audit explained |

## Dependencies and parallelism

Needs WS01 task 1. Task 2 benefits from WS05 locale-list reading but may parse files itself (no shared
file). Independent of WS02-WS04.

## Windows-specific notes

Real projects use backslash paths, CRLF and PowerShell scripts (`deploy-iis.ps1`); fixtures cover the
patterns, real behavior is LOCAL-VERIFY.

## Open items found

(Contributor appends here: the proposed answer to the R15 thin spot.)

## Status log

(Contributor appends dated lines here.)
