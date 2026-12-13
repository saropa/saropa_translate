# WS06: Per-project translation configuration check

> **Archived 2026-12-13.** CLOUD tasks done. Remaining PC work is in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Status: tasks 1-5 done (cloud half of 4; LOCAL-VERIFY half open); task 6 (LOCAL) open. Wave 2. Mode: CLOUD (rules and fixture projects); LOCAL (run against real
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

WS07 wires it as `translate.py doctor --config <project>`. Output joins the audit JSON (C5) under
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

- 2026-11-29, proposed answer to the R15 thin spot (R15: "which files, which issues, which command"
  are not defined). **Command**: `saropa-translate doctor --config <project>` (WS07), calling
  `hub.configcheck.run(project_root, project)`. **Issues**: the 18 rules registered in
  `scripts/.shared/hub/configcheck/` (ids below, stable once merged). **Files**: the project's tracked
  tree minus `files.SKIP_DIRS` (dependencies, build output, caches, `.git`), minus test folders for the
  code-pattern rules, minus every name in `files.NEVER_OPEN` (`.env*`, keys, credential files); plus
  `.git/config` as text for the hook rule. Rule ids: `engine.ollama_url_hardcoded`,
  `engine.ollama_host_no_scheme`, `engine.num_ctx_missing`, `engine.ollama_serve_pull_ungated`,
  `locales.discovered_from_disk`, `locales.lists_disagree`, `locales.pt_without_variant`,
  `locales.zh_traditional_to_simplified`, `publish.l10n_step_ignorable`, `git.add_all_in_autocommit`,
  `packaging.vscodeignore_test_output`, `packaging.vscodeignore_cache`, `packaging.vscodeignore_pipeline`,
  `packaging.cache_not_ignored`, `packaging.pubignore_l10n`, `hooks.hookspath_unset`,
  `ci.l10n_check_unwired`, `interactive.default_starts_translation`. Owner decision: accept this as the
  R15 definition (the owner's session moves it to `docs/OPEN_ITEMS.md`).
- Rule severities are per rule, not per project: the audit rated the same pattern differently in
  different projects (scheme-less `OLLAMA_HOST`: low in log-capture, medium in drift; ungated
  `ollama serve`/`pull`: medium in log-capture and drift, high in saropa.com). Chosen: medium and high.
  Owner may change them before WS07 reports depend on them.
- `Rule` carries one field beyond the C8 sketch: `audit_refs: dict[str, str]` (project folder name to
  audit finding, default empty), so `ConfigFinding.audit_ref` is filled by `run()` and task 6 can trace
  each hit to the audit. C8's call signature is unchanged.
- The rules are line and regex based, not parsers. Measured on this repository's own tree
  (2026-11-29): 14 hits, of which 4 are the rule modules quoting their own patterns in strings
  (`rules_publish.py`, `rules_engine.py`), and 10 are true hits in the ported pipeline under
  `scripts/.shared/i18n/` and `scripts/.shared/bench/` (literal `localhost:11434` 3, l10n checks with
  no automatic caller 3, locales listed from disk 2, one list in `nllb_engine.py` that differs from the 24-locale list, bare
  "Portuguese" in `bench/locales.py`). Task 6 measures precision on the real projects.
- Not automated by these rules (left for task 6 to list as "not automatable" or for later rules):
  per-locale key parity and counts, provenance labels, prompt wording, `runtime.ts`-style base-subtag
  fallback for `zh-tw` (code logic, not a mapping literal), VSIX contents (needs the built artifact).

## Status log

(Contributor appends dated lines here.)

- 2026-11-29 (cloud, Python 3.13.18, Linux): tasks 1, 2, 3, 5 done; task 4 cloud half done
  (LOCAL-VERIFY: real `.git` layouts, worktrees with a `.git` file, global `core.hooksPath`, and
  ignore-file matching against real vsce and pub behavior). 18 rules in 6 modules; 40 new tests in
  `test_configcheck_*.py` (runner 12, engine 5, locales 5, publish 2, packaging 6, hooks 7,
  interactive 3), each rule with one triggering and one passing synthetic fixture under
  `scripts/.shared/hub/tests/fixtures/configcheck/`. Evidence: `PYTHONDONTWRITEBYTECODE=1 python3 -B
  scripts/test.py tooling bench hub models` exit 0 (tooling 23, bench 37, hub 249, models 24);
  `python3 -B scripts/check.py` passed. Task 6 (LOCAL) not started.
- 2026-11-30: checked against code at 347b092. Tasks 1-5: `hub/configcheck/` holds all 18 rule ids
  listed above plus later rule modules (`rules_catalogs.py`, `rules_code.py`, `rules_manifest.py`);
  `test_configcheck_*.py` present; hub suite run on Windows (Python 3.14), every test file passed.
  Open, no recorded result: task 6 and the real-layout half of task 4
  (`bugs/human/WS06_CONFIG_RULES_ON_REAL_PROJECTS.md`).
