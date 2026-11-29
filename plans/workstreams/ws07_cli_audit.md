# WS07: CLI, project config and read-only audit

Status: not started. Wave 3 (skeleton may start in wave 2). Mode: CLOUD; LOCAL for the reproduction
of the plan 3.1 counts. Branch: `ws07-cli-audit`. Plan phases 1-3. Hub plan sections: 3.1 (counts to
reproduce), 6.8 (CLI command list), 8.1 (on-demand scan), 8.4 (findings list), 11 (per-project
`.saropa-translate/` folder), 9.3 (registry, read only here).

## Goal

Hub commands of `scripts/translate.py`: read-only status by default, `audit`, `scan`, `findings list` and
`doctor`, over a project described by its `.saropa-translate/config.yaml`. It joins adapters (WS05),
spans (WS02) and validators (WS03) and writes the audit JSON (C5) that reports (WS08) render.

## Read first

Hub plan 6.8, 8.1, 8.4, 11; `docs/DAMAGED_CATALOG_COUNTS.md` (the method behind 3.1); `scripts/README.md`
(entry point convention, environment variables).

## Rulings that bind it

Audit and check need no daemon, no model and no Ollama (plan 11). Translate code paths are unreachable
from audit (plan 11). No subcommand means read-only status (R3 in plan 6.8). Hub auto-commit is off
(D6).

## Owns

- the `audit`, `scan`, `findings`, `doctor` and `status` rows of `scripts/translate.py` (existing entry point)
- `scripts/.shared/hub/cli/` (new package: `__init__.py` dispatcher that discovers subcommand modules,
  `status.py`, `audit.py`, `scan.py`, `findings.py`, `doctor.py`)
- `scripts/.shared/hub/project_config/` (config loader and schema)
- `scripts/.shared/hub/settings/` (contract C15: shared and per-project settings view, change requests,
  validation, atomic writes, history; defined in `plans/workstreams/ws13_extension.md`)
- `scripts/.shared/hub/audit/` (orchestration, C5 writer)
- `scripts/.shared/hub/tests/test_cli_*.py`, `test_audit_*.py`, fixtures under `fixtures/cli/`,
  `fixtures/audit/`
- `changelog.d/ws07.md`

Subcommand rule: other workstreams add their own subcommand as a new module in `hub/cli/` that they
own (`run.py` by WS10, `set.py` and `check.py` by WS09, `report.py` by WS08); the dispatcher finds them,
so no one edits `hub/cli/__init__.py` but this workstream.

## Interface it provides (contract C5, audit JSON `audit.v1`)

```json
{"schema": "audit.v1", "generated_at": "2026-12-01T10:00:00Z", "hub_version": "...",
 "validator_version": "...",
 "projects": [{"name": "saropa_lints", "locales": [{"locale": "de", "total": 2427, "present": 2418,
   "missing": 9, "identical_allowed": 0, "findings_by_check": {"parity.count": 3}}],
   "findings": [{"resource": "...", "key": "...", "locale": "de", "check_id": "parity.count",
     "severity": "hard", "english": "...", "value": "...", "detail": "..."}],
   "config_findings": []}]}
```

No absolute paths in C5 (projects by name, resources relative), so reports can be shared.

Config file `.saropa-translate/config.yaml`: resources (adapter, paths), target locales, profile
overrides, `parity_exceptions` (key pattern, approval date), dnt terms, register. Schema version field.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Decide the YAML reader: PyYAML is a new dependency and needs the owner's permission (contributor rule 3.5). Ask in the first PR; until answered, the loader accepts JSON with the same schema | CLOUD | Owner answer recorded under "Open items found" |
| 2 | Dispatch the hub subcommands from `scripts/translate.py`; no subcommand prints status (registered projects, last audit file) and changes nothing | CLOUD | `test_cli_dispatch.py`: unknown command exits 2; status writes no file |
| 3 | Config loader and schema with clear errors; `parity_exceptions` need an approval date | CLOUD | Fixture configs, valid and invalid |
| 4 | `audit <project>`: adapters to entries, validators to findings, C5 JSON out; fails loudly on unreadable files | CLOUD | Fixture project with seeded damage gives the expected finding counts; output passes a C5 schema test |
| 5 | `scan` and `findings list [--project] [--severity] [--format md|csv|json]` over a C5 file | CLOUD | Output snapshot tests |
| 6 | `doctor --config <project>` calling WS06 | CLOUD | Needs WS06 task 1 |
| 7 | Reproduce plan 3.1 counts on the owner's PC with real configs per project | LOCAL | Counts within explained differences of plan 3.1 (phase 1 acceptance) |
| 8 | Quality levels (contract C12): `levels list` with every C12 filter and scope (string, selection, key, language, project, level); action subcommands `queue`, `clear`, `approve`, `reject`, `block`, `unblock` that print the affected count first and call WS09; source-change detection marks `outdated` | CLOUD | Fixture project: each action at each scope; a blocked string is skipped; history records written through WS09 |
| 9 | Settings library (contract C15, R28): `settings.v1` read view across all registered projects; change requests validated and written to the hub settings files atomically with history; project writes refused unless that project's migration is approved, returning a change set for a D35 bug instead; model selection through `hub.models`, keys only through C13 | CLOUD | Fixture settings folders: valid change, invalid value, non-editable project, history record per change |

## Dependencies and parallelism

Tasks 1-3 depend only on WS01. Task 4 needs WS02, WS03 (C2) and WS05 read side. WS08 can start on the
C5 contract before this lands.

## Windows-specific notes

Project roots on the owner's PC are drive-letter paths: the registry stores them, C5 never does.
LOCAL-VERIFY path handling.

## Open items found

(Contributor appends here.)

- `scripts/translate.py` with no command currently opens a menu (usage and exit 2 without a console); R3 asks for read-only status. Task 2 must reconcile the two.

## Status log

(Contributor appends dated lines here.)
