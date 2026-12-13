# WS07: CLI, project config and read-only audit

> **Archived 2026-12-13.** Tasks 1-6, 8, 9 done. Checks for the QA-queue items with no check continue as `plans/detect_missed_error_types.md`; the unlinked-report check is obsolete (no stubs in projects). Remaining PC work is in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Status: tasks 1-6, 8 and 9 done (task 1: config stays JSON, decided 2026-11-29); 7 LOCAL, in `bugs/human/WS07_AUDIT_COUNTS_AND_SETTINGS_ON_WINDOWS.md`. QA queue requirement: intake and closing built; fixing reports and checks for unlinked reports not built. Wave 3 (skeleton may start in wave 2). Mode: CLOUD; LOCAL for the reproduction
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
from audit (plan 11). R3 (plan 6.8, owner ruling): `translate.py` with no command opens the menu;
read-only status is `translate.py status`. Hub auto-commit is off
(D6).

## Owns

- the `audit`, `scan`, `findings`, `doctor`, `settings` and `status` rows of `scripts/translate.py` (existing entry point)
- `scripts/.shared/hub/cli/` (new package: `__init__.py` dispatcher that discovers subcommand modules,
  `status.py`, `audit.py`, `scan.py`, `findings.py`, `doctor.py`, `settings.py`)
- `scripts/.shared/hub/project_config/` (config loader and schema)
- `scripts/.shared/hub/settings/` (contract C15: shared and per-project settings view, change requests,
  validation, atomic writes, history; defined in `plans/history/2026.11/2026.11.30/ws13_extension.md`)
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

## Requirement: QA queue intake

Intake and closing built (2026-11-29); fixing not built. The tool's QA engine (audit and findings, C5) reads the reports in `bugs/qa_queue/` as
input and resolves them: each report becomes tracked work for its project, a fix goes through the one
write path or a change set, and the report closes when the engine's checks show the defect is gone.
Claude does not resolve these reports by hand.

Intake: `translate.py findings qa [--queue DIR] [--audit FILE] [--project NAME] [--status S]
[--category AREA] [--format md|csv|json]` (`hub/audit/qa_queue.py`, `hub/cli/findings.py`). Each report
becomes a QA item (project, category from `Area`, report status, severity, config-audit identifiers).
An item links to the WS06 rules whose `audit_refs` name the same project and identifier; its tool
status comes from the newest audit's `config_findings`: `detected`, `resolved`, `checks_clear` (linked
rules clear, some covered findings have no rule), `not_audited`, or `no_check` ("no check yet"). Read
only: no report is edited, moved or closed. First count on the real queue: 111 reports, 111 parsed,
31 linked to a check, 80 with no check yet.

Evidence (2026-11-29): each project's newest audit in the hub's `audits` folder is its evidence
(`audit <project>` writes one file per project). `audit --doctor` lists the WS06 rules that ran
under the C5 project field `config_checks`. A linked rule missing from that list gives
`unverified` ("checks not run"), never `resolved`: an audit without `--doctor`, or a rule that does
not apply to the project, is no evidence.

Lifecycle (`hub/audit/qa_ledger.py`): status lives only in this repo, in
`bugs/qa_queue/qa_status.json` (schema `qa-status.v1`, one entry per report id). No entry means
`open`. `translate.py findings qa-close [--queue DIR] [--audit FILE] [--ledger FILE] [--project NAME]
[--dry-run] [--format md|json]` is the only writer:

- open or reopened -> closed: the item is `resolved`. That means it parsed, every covered
  identifier has a rule, every linked rule ran and none fired.
- closed -> reopened: a linked rule fires, or the covered identifiers or linked rules changed
  since closing and the item is not `resolved`.
- No other status moves an entry: no evidence neither closes nor reopens.
- Evidence older than an entry's last change is ignored.
- Each change appends a history record (status, reason, audit file, audit time, run time, firing
  evidence).
- Entries whose report file is gone are listed as orphans and kept.
- Report files are never edited, moved or deleted.

`findings qa` shows the QA status per item (`qa_status`, `--qa-status` filter,
`counts.by_qa_status`). Output of `qa-close --format json` (schema `qa-close.v1`): `audit`,
`dry_run`, `changes[]` (`id`, `project`, `from`, `to`, `reason`, `audit`, `generated_at`, `checks`,
`evidence`), `counts` (open, reopened, closed) and `orphans`.

Links added (2026-11-29): 45 of 111 reports linked.

- New rules in `hub/configcheck/rules_catalogs.py`: `arb.template_key_no_metadata`,
  `arb.template_key_no_description`, `arb.template_empty_value`, `arb.untranslated_messages_unset`,
  `platform.ios_locales_undeclared`, `platform.android_locale_config_missing`,
  `resx.default_empty_value`.
- New rules in `hub/configcheck/rules_code.py`: `code.load_error_returns_empty`,
  `vscode.notification_literal`, `vscode.l10n_field_missing`, `packaging.l10n_tmp_not_ignored`.
- `manifest.literal_string` is now also linked to saropa-log-capture #8 and claude-chat-explorer E2.

Not built: fixing reports, and checks for the remaining `no_check` items. Many of those are
judgment calls (prose accuracy, translation register, runtime behavior). Others name no audit
identifier, so nothing can link them.

UI (every CLI function needs a UI element; for the extension sidebar owner): a "QA queue" view that runs
`findings qa --format json` (schema `qa-queue.v1`: `counts.total`, `parsed`, `linked`, `by_status`,
`by_project`; `items[]` with `id`, `project`, `category`, `severity`, `tool_status`, `checks`,
`unchecked_refs`, `evidence`, `file`), with filters for project, status and area and a badge per tool
status. Since closing was built, the view also needs a QA status badge (`qa_status`) and a "Close
resolved reports" action. That action runs `findings qa-close --dry-run --format json` first and
shows the changes inline, then runs it without `--dry-run`.

## Open items found

(Contributor appends here.)

1. **Task 1, YAML reader (owner decision).** PyYAML is a new dependency (contributor rule 3.6).
   Asked here; until answered, `config.yaml` and `registry.yaml` are read as JSON (JSON is valid
   YAML 1.2, so files written now keep working). YAML syntax gives an error naming this decision.
   Decided 2026-11-29: keep JSON content in `.yaml` files; no PyYAML. Task 1 is done.
2. **Branch.** The cloud session could push only to its assigned branch (`claude/project-thread-r0csx0`,
   not `ws07-cli-audit`).
3. **Config schema `project-config.v1`** (proposal, `hub/project_config/schema.py`): `schema`, `name`,
   `locales`, `resources[]` (`name`, `adapter`, optional `locales` that narrow the project list,
   optional `profile`; all other keys go to the WS05 adapter), `parity_exceptions[]` (`key` glob,
   required `approved_on` YYYY-MM-DD, optional `resource`, `locales`, `reason`), `identical_allowed[]`
   (added: key globs whose value may equal English; the plan's C5 counts `identical_allowed` but named
   no config field for it), `dnt_terms`, `register`. Unknown top-level keys are refused; the plan's
   later-phase keys (`corruption`, `engines`, `placeholder_modes`, `plural_rules`, `stability`,
   `coverage`, `glossary`, `context`) are accepted unchecked. Owner: confirm, or rename fields now
   before projects write configs.
4. **Registry `registry.v1`** (read only here): `projects` keyed by name with `path`, `active`
   (default true), `migration_approved` (default false), `locales`. `migration_approved` is how this
   code reads the D30 approval; how the owner records it is still open.
5. **C15 choices (WS13 open items 2 and 6, proposed answers).** Per-project settings are read from the
   project's own config and overlaid by a hub-side file `settings/projects/<name>.json`; writes go to
   that hub file only (never into the project), and only when `migration_approved`. Settings history is
   `settings/history.jsonl` under the hub root until the translation memory exists. The "who" of a
   record is a role (`cli`, `extension`, `dashboard`), not a user name. Shared settings may be changed
   by any caller of the library (WS13 open item 5 is not enforced here).
6. **C15 additions.** `ui_locale` at the top of the view (WS21 `settings.ui_locale`, null means the OS
   locale); `source.keys` says whether the key store was readable; project `allow_cloud_engines`
   (WS20 task 7, default false, must be a real boolean). Change-request paths mirror the view:
   `shared.<section>[.field]`, `ui_locale`, or `settings.<section>[.field]` with scope
   `project:<name>`; `null` resets a field; lists are replaced whole. Results: `applied`, `unchanged`,
   `invalid`, `refused` (keys), `change_set` (with the D35 payload).
7. **Shared setting shapes** (proposal): `schedule` `{overnight: {start, stop_by, days}, max_gpu_hours_per_night}`
   (plan 9.3); `limits` `{max_strings, max_hours, max_validation_failures}` (plan 6.9 names the limits,
   not their keys); `storage` `{models, cache, tm}` folders; `glossary` entries
   `{term, translations: {locale: text}, note}`. WS11 and WS18 should confirm before reading them.
8. **Keys.** The key file is `<hub root>/keys.dpapi` (WS20 file name, same root as the other settings,
   so `--settings-dir` redirects it). The engines listed are the WS17 registry entries with
   `needs_key`; the registry has none yet, so the view lists no keys. LOCAL-VERIFY: reading the key
   status with DPAPI on Windows.
9. **Audit counting rules.** A configured locale file that is missing counts all its keys as missing
   and adds a config finding `audit.locale_file_missing` (high). Keys that exist only in a locale file
   are not counted (WS05 open item 4: `read` does not expose them; a `locale_keys` call is needed).
   `hub_version` is `0.0.0-dev` until the owner says where the hub version lives.
10. **doctor exit code.** `doctor` exits 1 on any finding, including `low`, so a publish script can
    stop on it. Owner: say if only `high` and `critical` should fail.
11. **Extra commands.** `settings show|set|history` was added to `hub/cli/` (WS07 owns the package)
    so the C15 library is usable before the screens exist. Settings tests are in
    `tests/test_cli_settings.py` to stay inside the owned `test_cli_*` names.
12. **Task 8** (done 2026-11-29 after WS09 merged): `levels list|queue|clear|approve|reject|block|unblock|detect`
    (`hub/audit/levels.py`, `hub/cli/levels.py`, a `levels` row in `scripts/translate.py` and its
    expected-name line in `test_entry_dispatch.py`). Choices for the owner: (a) `--apply` writes only into
    a registered project with `migration_approved` (a folder given by path is never written), because
    the level history lives in the project's `.saropa-translate/levels.jsonl`; (b) a value the hub never
    recorded shows as `failed` when it has a hard finding (else `translated`, as in `commit_value`), so
    it cannot be approved; (c) `queue` records the request in the level history, the job queue is WS11's;
    (d) `reject` stays refused by WS09 (C12 open point 3); (e) "language across projects" (C12 open
    point 10) is not offered yet: one project per call; (f) `clear` backs files up under
    `<hub root>/backups` unless `--backup-root` is given.
13. **Resolved 2026-11-29 by WS09 PR #22** (write records carry `source_hash_after`; `commit_value` takes
    `action_id=`, which `levels clear` now passes). Original text: **Source-change detection needs the English hash at write time.** WS09's `commit_value` write
    records carry no `source_hash_after`, so only strings approved (or already marked outdated) through
    `levels` can be checked; the rest are counted as "no recorded source". Proposal for WS09: pass
    `source_hash_after=value_hash(entry.english)` on its `write` transitions (one line in
    `hub/write/commit.py`). Also `clear` records carry no bulk `action_id`, because `commit_value` takes
    none.
14. **`audit --fail-on new`** (WS09 open item 9) added: hard findings not in the project's
    `.saropa-translate/baseline.json` go to stderr and exit 1; an unreadable baseline exits 1.
15. **Entry point and no-command behavior (open item 13 before task 8 renumbered the list). Closed 2026-11-29.** `scripts/saropa_translate.py` was folded into `scripts/translate.py` on merge (scripts/ holds only `translate.py`, `build.py` and the README): each `hub/cli/` subcommand is a `translate.py` row of kind `hub` that calls `hub.cli.main`, with the global `--settings-dir` and `--ui-locale` accepted after the command name. Owner ruling (R3): `translate.py` with no command opens the menu on a console (usage and exit 2 without one); `translate.py status` prints the read-only status.

## Status log

(Contributor appends dated lines here.)

- 2026-11-29 (cloud, Python 3.13.18, Linux): tasks 2, 3, 4, 5, 6 and 9 done; task 1 asked (open item 1,
  JSON interim); task 8 not started (needs WS09); task 7 LOCAL. Evidence:
  `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/test.py tooling bench hub models` exit 0: tooling 23,
  bench 37, hub 555 (85 new in `test_cli_*.py` and `test_audit_*.py`; 1 skipped Windows-only storage
  test), models 24; `python3 -B scripts/check.py` passed. Unverified: Windows paths in the registry,
  `os.replace` over an open settings file, DPAPI key status (LOCAL-VERIFY).
- 2026-11-29 (cloud, Python 3.13.18, Linux): task 8 done, plus `audit --fail-on new`. Evidence:
  `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build.py full tooling bench hub models` passed: tooling
  48, bench 37, hub 785 (15 new: `test_cli_levels.py` 14, one `--fail-on` test), models 24; 2 skipped.
- 2026-11-29 (cloud, Python 3.13.18, Linux): `translate.py projects add PATH...` and `projects list`
  (`hub/cli/projects.py`, `hub/settings/register.py`, `hub/project_config/detect.py`): registers folders
  with `migration_approved: false` and writes a first config from catalogs found by file name (arb,
  vscode_nls, vscode_l10n_bundle, vscode_en_json or web_json); html_tm, ts_registry and static_json stay
  hand-written. Evidence: `test_cli_projects.py` 18 tests; full build: check passed, tooling, bench,
  models passed, hub 2 failures in `test_l10n_config.py` (new catalog area needed a resource in
  `.saropa-translate/config.yaml`), fixed and that file re-run: 7 passed. Owner step:
  `bugs/human/HUB_PROJECT_SETUP_PREREQUISITE.md`.
- 2026-11-29: task 1 decided: config and registry files stay JSON content (no PyYAML). Every manual
  or PC item of WS07 is in `bugs/human/WS07_AUDIT_COUNTS_AND_SETTINGS_ON_WINDOWS.md` and
  `bugs/human/HUB_PROJECT_SETUP_PREREQUISITE.md`. No cloud work left.
- 2026-11-30: checked against code at 347b092. Tasks 1-6, 8 and 9: `hub/cli/`, `hub/audit/`,
  `hub/project_config/`, `hub/settings/` and their tests present; the commands are rows of
  `scripts/translate.py`; hub suite run on Windows (Python 3.14), every test file passed. Task 7 open:
  no reproduced counts recorded. "No cloud work left" above covers the numbered tasks only: under
  "Requirement: QA queue intake", fixing reports and checks for the `no_check` items are not built.
  The "QA queue" UI described there now exists in the extension's Problems screen
  (`extension/src/screens/tabs/problems.ts`: Reported Bugs, Close Fixed Reports); not run in a VS
  Code host here (unverified).
