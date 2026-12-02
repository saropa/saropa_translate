# Plans and workstreams

Status: 2026-11-30, merge state checked against `main` at 1257974 (suites not re-run). The full design is [PLAN_translation_hub.md](PLAN_translation_hub.md) (sections
0-17, over 1,000 lines). The build is split into the workstreams below so several contributors,
including Claude Code on the web, can work in parallel without reading the whole plan. Each workstream
plan stands alone: goal, rulings, owned files, contracts, tasks with acceptance, CLOUD or LOCAL per
task, and the hub plan sections to read for depth.

Before any work: [docs/CONTRIBUTOR_RULES.md](../docs/CONTRIBUTOR_RULES.md) (binding).

Local-only: the hub plan, `SCRIPT_INVENTORY.md`, the WS16 and WS24 plans, `bugs/qa_queue/` and
`bugs/human/` describe private projects or the owner's PC and are git-ignored. Their links below
work only on the owner's disk.

## Other files in this folder

| File | What |
|---|---|
| [PLAN_translation_hub.md](PLAN_translation_hub.md) | The hub design; read-only for workstreams |
| [CLOUD_HANDOVER.md](CLOUD_HANDOVER.md) | Prompt the owner pastes into a Claude Code on the web session, per workstream |
| [SCRIPT_INVENTORY.md](SCRIPT_INVENTORY.md) | Every translation script found in the owner's projects |
| [PORTING_i18n_pipeline_pending_signoff.md](PORTING_i18n_pipeline_pending_signoff.md) | How the saropa_lints pipeline was ported |
| [PLAN_extension_ux.md](PLAN_extension_ux.md) | The VS Code extension rebuilt around new users. Waves 1-2, visual pass, click path, walkthrough, old checks in the project check and old-page removal are on `main`; release build and a check in a real VS Code window unverified |
| [findings_surfacing.md](findings_surfacing.md) | Translation findings in the Problems panel, the screens and the commit/publish check from one engine. Items 1-2 built; 3-7 (Problems panel, clickable settings notes, gate lines and critical notes, publish check, rollout) planned with files, steps and checks |
| [detect_missed_error_types.md](detect_missed_error_types.md) | Plan, not built: checks for the 18 error types no hub check finds, in priority order; 8 machine-checkable, 10 not (with what covers them instead) |
| [PLAN_wow_features.md](PLAN_wow_features.md) | Standout features. 1-7, 9, 11, 12 built with the rebuild; 8 waits on O3, 10 on the translation memory |
| [PLAN_engine_upgrade.md](PLAN_engine_upgrade.md) | Notice and upgrade an old engine model. B1-B3, B5-B10 built (on `main`); B4 manual hash proof, D7 and the first real trial open |
| [sidebar_unwired_functions.md](sidebar_unwired_functions.md) | Command-line functions no screen offers, and choices the removed pages had; a test keeps the table in step with the inventory. |
| [PLAN_stricter_check_preview.md](PLAN_stricter_check_preview.md) | Read-only list of stored translations a stricter check would fail. `levels preview` built (7921f9c); task 5 (timing on 140,000 values) has no recorded result |
| [PLAN_measure_gpu_memory_spill.md](PLAN_measure_gpu_memory_spill.md) | Measure whether a loaded model spills into main memory and show it on the memory fallback card. Not started |
| [followup_ordinal_spelling_dictionary.md](followup_ordinal_spelling_dictionary.md) | Follow-up task: how each language writes ordinals, for the prompt; built for 12 locales (on `main`), 12 wait for a source the owner accepts |
| [followup_unsaved_translations_on_final_save.md](followup_unsaved_translations_on_final_save.md) | Follow-up, open: work since the last save is lost if the cache is still held at a final save; needs looking into, no fix approved |
| `deferred/`, `guides/` | Copied from saropa_lints |
| `history/` | Finished plans and closed bugs: `history/YYYY.MM/YYYY.MM.DD/<name>.md` by completion date, lowercase, no date prefix, no `_done` suffix; never `plans/done/` |

A finished workstream plan moves to `history/` under the same rule.

## What is on `main` (2026-11-30)

`build/integ` and the `build/...` branches merged into it are on `main`: Waves 1 and 2 of the extension
rebuild, the per-tab visual pass, the click-as-yes path (7f30b12), the walkthrough (2a1770a), the old
checks in the project check (84202c2), `levels preview` (ede755f), the engine upgrade,
`findings qa-close`, the ordinal forms, the data-folder move and the removal of the old form pages.
Merged is not the same as checked: no run of the
new screens in a real VS Code window is recorded (`bugs/human/EXTENSION_ON_REAL_PC.md`).

## Open items carried from archived plans

- From WS13 (archived 2026-11-30, superseded by the rebuild): queueing a job with a scope and a window
  (waits on O3, background runs); `build.py test` does not run the extension's `npm test` (only
  `build.py package` does).

## Workstreams

| ID | Plan | Goal in one line | Mode | Status |
|---|---|---|---|---|
| WS01 | [ws01_foundation.md](workstreams/ws01_foundation.md) | Hub test environment, changelog fragments, Unicode-safe `check.py`, CI proposal | CLOUD | tasks 1-3, 5, 6 built; task 4 declined; Windows console and hook checks (3, 6) open |
| WS02 | [ws02_spans.md](workstreams/ws02_spans.md) | One span parser and renderer with a byte-identical round trip | CLOUD (1 LOCAL run) | tasks 1-5 built; full-corpus round trip (task 6, LOCAL) open |
| WS03 | [ws03_validate.md](workstreams/ws03_validate.md) | Validators: multiset parity, ICU and CLDR categories, residue, leaks, soft checks | CLOUD (precision sample LOCAL) | tasks 1-7 and 9 built; precision sample (task 8, LOCAL) open |
| WS04 | [ws04_golden_corpus.md](workstreams/ws04_golden_corpus.md) | Golden reject/accept records and incident fixtures with a verdict runner | CLOUD (real export LOCAL) | tasks 1-4 built; real damaged-value records (task 5, LOCAL) open |
| WS05 | [ws05_adapters.md](workstreams/ws05_adapters.md) | Read and byte-preserving render for every catalog format | CLOUD (real projects LOCAL) | tasks 1-4 and cloud half of 6 built; real-catalog read and round trip (LOCAL) open |
| WS06 | [ws06_config_check.md](workstreams/ws06_config_check.md) | The configuration audit's findings as repeatable read-only rules | CLOUD (real projects LOCAL) | tasks 1-5 built; real git layouts (task 4) and real-project run (task 6) open |
| WS07 | [ws07_cli_audit.md](workstreams/ws07_cli_audit.md) | `translate.py` audit subcommands, project config, read-only audit, scan, findings | CLOUD (3.1 reproduction LOCAL) | tasks 1-6, 8, 9 built; count reproduction (task 7, LOCAL) open; checks for unlinked QA-queue reports and report fixing not built |
| WS08 | [ws08_reports_dashboard.md](workstreams/ws08_reports_dashboard.md) | Reports, and the reporting and configuration pages shared by the browser and VS Code (proposal) | CLOUD (screenshots LOCAL) | tasks 1-4, 4b, 6-11 built; screenshots (task 5) and live clicks (LOCAL) open |
| WS09 | [ws09_write_path.md](workstreams/ws09_write_path.md) | `commit_value`, protected and known-bad stores, shrink-only baseline, `check --staged` | CLOUD, LOCAL-VERIFY | tasks 1-7, 9 built; task 8 (hook in a project) and Windows checks open; restore from a run backup (open item 13) not built |
| WS10 | [ws10_engine_prompts.md](workstreams/ws10_engine_prompts.md) | Prompt contract, placeholder modes, retry ladder, Ollama client, `run` | CLOUD with fakes; runs LOCAL | tasks 1-6 built on fakes; task 7 (pilot run) open; D7, D8 undecided |
| WS11 | [ws11_daemon.md](workstreams/ws11_daemon.md) | Background daemon, admission, yield, job control, alerts, live dashboard | CLOUD logic; Windows code LOCAL-VERIFY | tasks 1-8, 10 built; Windows checks (4, 5) and task 9 open; journal rotation (open item 8) not built |
| WS12 | [ws12_tm_service.md](workstreams/ws12_tm_service.md) | Dart (Drift) translation memory service and Python client | CLOUD only with a Dart SDK (unverified); else LOCAL | tasks 1, 8 built (Python client, settings); tasks 2-7 open (no Dart package) |
| WS13 | [ws13_extension.md](history/2026.11/2026.11.30/ws13_extension.md) | VS Code extension (first version) | archived | superseded by [PLAN_extension_ux.md](PLAN_extension_ux.md); two open items carried above |
| WS14 | [ws14_port_hardening.md](workstreams/ws14_port_hardening.md) | Loud-fail cache loads, failing ported tests, no token append, qwen3.5 in the ladder | CLOUD | tasks 1-3, 3b built; task 4 (i18n counts on this PC, save over an open file) open |
| WS15 | [ws15_bench_followup.md](workstreams/ws15_bench_followup.md) | E1 benchmark: harness status, quality output (C11), missing adapters, E1b run | CLOUD follow-ups; E1b LOCAL | harness and tasks 1-8 done; task 9 partly (round 1 in `docs/MEASURED_QUALITY.md`; D7, D8 and round 2 open) |
| WS16 | [ws16_owner_local.md](workstreams/ws16_owner_local.md) | Section 0 safety, data exports, Ollama settings, bug filing, migrations | LOCAL only | task 2 done; 6c and 9 partly; 1, 3-8 open (6b unverified) |
| WS17 | [ws17_model_table.md](workstreams/ws17_model_table.md) | Model table and licenses; expected quality per model from measured results | CLOUD follow-ups; license checks LOCAL | tasks 1-3, 7, 8, 10 built; LOCAL tasks 4, 5, 6, 9 open |
| WS18 | [ws18_storage_profile.md](workstreams/ws18_storage_profile.md) | Full PC setup profile (C14) and setup gaps; drive profiling follow-ups | CLOUD format, loader, gap rules; Windows probes LOCAL | tasks 1, 2, 6-11 built; LOCAL-VERIFY of 10-11 and LOCAL 3-5 open |
| WS19 | [ws19_public_release.md](workstreams/ws19_public_release.md) | Later phase: public repository, saropa_suite, saropa.com page | CLOUD prep; LOCAL per-project | not started; waits on the owner opening the phase |
| WS20 | [ws20_api_keys.md](workstreams/ws20_api_keys.md) | API keys for engines that need them: encrypted file outside the repo, never shown or logged | CLOUD with a fake protector; DPAPI LOCAL-VERIFY | tasks 1, 3-7 built; DPAPI check (task 2) open; key set from the extension wired (7f30b12), not checked in VS Code |
| WS21 | [ws21_hub_localization.md](workstreams/ws21_hub_localization.md) | This project is the first one translated: every UI string in catalogs, French first, language picker | CLOUD; French run LOCAL | tasks 1-4 built; French run (task 5) open |
| WS22 | [ws22_setup_check.md](workstreams/ws22_setup_check.md) | Configuration screens check the setup and fix on click after a preview; admin items as instructions | CLOUD; fixes LOCAL-VERIFY | tasks 1-4 built; task 5 partly (extension Fix click wired by 7f30b12, not checked in VS Code); LOCAL checks and task 6 open |
| WS23 | [ws23_key_scan.md](workstreams/ws23_key_scan.md) | Two-way key scan per project: used but missing, present but unused, undetermined dynamic keys | CLOUD; real projects LOCAL | tasks 1-4 built; task 5 (real projects) open; removal from the extension wired (7f30b12), not checked in VS Code |
| WS24 | [ws24_english_variants.md](workstreams/ws24_english_variants.md) | Rule-made US-to-regional English variants | CLOUD; first run LOCAL | tasks 1-4, 6, 7 built; first run (task 5) open |
| WS25 | [ws25_llm_access.md](workstreams/ws25_llm_access.md) | Let LLM agents drive the hub: MCP server, Claude Code plugin and skills, VS Code tools | CLOUD; real clients LOCAL | proposal; D36 decided (agent access setting) |
| WS26 | [ws26_saropa_suite_api.md](workstreams/ws26_saropa_suite_api.md) | Saropa Suite API: exports, daily summary, deep links and the shared envelope for Capture, Workspace, Lints, Drift, Chats | CLOUD (Node); sibling repos separately; Suite check LOCAL | tasks 1-5 done; task 6 LOCAL |
| C12 | [contract_c12_quality_levels.md](workstreams/contract_c12_quality_levels.md) | Shared contract: quality level per string and language, transitions, actors, history, controls | owner's session edits it | ruling R25 plus two decisions; of 11 points 5 settled, 6 open (1, 2, 3, 6, 8, 9) |
| BUGS | `bugs/` | Hub defect reports at the root; project translation reports in `bugs/qa_queue/` (master here, stubs in projects, D35); owner checks in `bugs/human/` | LOCAL | root: 3 reports still marked Open although fix commits are on `main` (f5a0dd0, 303438f, a553979; closure unverified); `qa_queue/`: 111 reports, resolved by the tool (`findings qa-close`); `human/`: 14 |

## State of the code (2026-11-29)

The status column above is per task; each workstream plan has its status log. The code is under
`scripts/.shared/` (`hub/`, `daemon/`, `bench/`, `i18n/`), `dashboard/` and `extension/`. Last full
build (`py -3 scripts/build.py full`, Windows, Python 3.14): 2007 Python tests ran, none failed, 11
skipped. The only real model runs recorded are the owner's benchmark rounds (`docs/MEASURED_QUALITY.md`);
no real translation run or pull through the hub is recorded. The Dart translation memory service
(WS12) is not built. The extension rebuild and engine upgrade are on `main` (see "What is on
`main`").

Bug reports: hub defects in `bugs/`, project translation reports in `bugs/qa_queue/` as input for the
hub's audit and repair work (no stubs in the projects), owner checks in `bugs/human/`. `CHANGELOG.md`
has one open section, headed `## [X.Y.Z] - Unreleased` (or `## Unreleased`).

## Where workstreams meet (contracts)

| ID | Contract | Defined in | Provider | Consumers |
|---|---|---|---|---|
| C1 | Span model: `Span`, `Run`, `IcuBlock`, `Parsed`, `parse`, `render`, profiles | WS02 | WS02 | WS03, WS05, WS09, WS10, WS15 |
| C2 | `Finding`, `ValidateContext`, `validate`, check ids, `VALIDATOR_VERSION` | WS03 | WS03 | WS04, WS07, WS09, WS10, WS15 |
| C3 | Golden record JSONL schema | WS04 | WS04 | WS03, WS09 |
| C4 | Adapter: `ResourceRef`, `Entry`, `discover`, `read`, `render` (bytes, no disk write) | WS05 | WS05 | WS06, WS07, WS09 |
| C5 | Audit JSON `audit.v1` (no absolute paths) | WS07 | WS07 | WS08, WS11, WS16 |
| C6 | `commit_value`, `Provenance`, `RefusedWrite`: the only catalog write | WS09 | WS09 | WS10, WS11, WS12 |
| C7 | `Engine`, `TranslateRequest`, `TranslateResult` | WS10 | WS10 | WS11 |
| C8 | Config check `Rule`, `ConfigFinding`, `run` | WS06 | WS06 | WS07 |
| C9 | Model registry and selection (`hub.models`) | WS17 | WS17 (done) | WS08, WS10, WS11 |
| C10 | Storage profile JSON | WS18 | WS18 (done; schema to write down) | WS09, WS11, WS12 |
| C11 | Quality results `quality.v1.json`: benchmark report to model registry to configuration screen | WS15, WS17 | WS15 writes, WS17 stores and serves | WS08, WS13 |
| C12 | Quality level per string and language (`missing`, `failed`, `translated`, `blind_approved`, `native_approved`, `blocked`, `outdated`), transitions, actors, history | [contract_c12_quality_levels.md](workstreams/contract_c12_quality_levels.md) | WS09 enforces and stores; WS03 and the audit trigger | ruling R25 plus two decisions; of 11 points 5 settled, 6 open (1, 2, 3, 6, 8, 9) |
| C13 | Key store: `Protector`, `key_status`, `get_key`, `set_key`, `delete_key`, `redact` | WS20 | WS20 | WS08, WS10, WS11, WS13, WS17 |
| C14 | PC setup profile `profile.json` (`profile_version` 1) and setup gaps | WS18 | WS18 | WS08, WS09, WS10, WS11, WS12, WS13, WS17 |
| C15 | Settings view `settings.v1` and change requests (shared and per project) | WS13 (text), WS07 (code) | WS07 | WS08, WS11, WS13 |
| C16 | Setup items, previews and fix on click | WS22 | WS22 | WS08, WS13 |
| C17 | Key scan results (joins C5 as `key_scan`) | WS23 | WS23 | WS07, WS08, WS13 |
| - | Daemon status and loopback API | WS11 | WS11 | WS08, WS13 |

A contract change after merge needs every consumer's agreement in the PR. Each provider's first PR is
the contract alone, so consumers can start.

## Ownership

Every file belongs to exactly one workstream (listed in its plan under "Owns"). Hub tests share
`scripts/.shared/hub/tests/` by file prefix (`test_<stream>_*.py`, `fixtures/<stream>/`). Hub CLI
subcommands are separate modules in `scripts/.shared/hub/cli/`, one owner each. Shared files follow
contributor rules 7.

Name collisions listed in hub plan 11: `adapters` is resolved by qualified imports (`hub.adapters` and
`bench.adapters` are different packages); `report` no longer collides (the benchmark command is
`bench_report`). Hub plan 11 records both.

## Order and parallelism

Cloud sessions share the owner's usage limits, so run at most three CLOUD workstreams at once.

| Wave | Start | Why |
|---|---|---|
| 1 | **WS01 first** (hours), then WS02, WS05, WS04 tasks 1-2 and 4 in parallel | No dependencies; C1 and C4 unlock most later work |
| 2 | WS03 (after WS02 task 1), WS06, WS14, WS21 task 1 (before any UI string is written) | Need only WS01 and C1 |
| 3 | WS07, WS08, WS09, WS20, WS22, WS23; WS04 task 3; WS15 tasks 1-6; WS17 tasks 1-3, 7-8; WS18 tasks 1-2 | Need C1, C2, C4 |
| 4 | WS10 (after E1b decides D7 and D8), WS11 | Need the write path and the benchmark result |
| 5 | WS13; WS12 when D19-D21 are decided; WS19 when the owner opens it | Need the daemon API or owner decisions |

LOCAL work (WS16, and the LOCAL rows of every plan) runs on the owner's PC at any time. WS16 tasks 3
and 4 (English corpus and damaged-value exports, each owner-approved) turn several LOCAL acceptance
runs into CLOUD tests, so do them early.

## CLOUD and LOCAL summary

Counted from the task tables (a task tagged "CLOUD, LOCAL-VERIFY" counts as CLOUD; "CLOUD if ..."
counts as conditional):

| Workstream | CLOUD | Conditional | LOCAL |
|---|---|---|---|
| WS01 | 6 | 0 | tasks 1-3, 5, 6 built; task 4 declined; Windows console and hook checks (3, 6) open |
| WS02 | 5 | 0 | tasks 1-5 built; full-corpus round trip (task 6, LOCAL) open |
| WS03 | 7 | 1 | tasks 1-7 and 9 built; precision sample (task 8, LOCAL) open |
| WS04 | 4 | 0 | tasks 1-4 built; real damaged-value records (task 5, LOCAL) open |
| WS05 | 5 | 0 | tasks 1-4 and cloud half of 6 built; real-catalog read and round trip (LOCAL) open |
| WS06 | 5 | 0 | tasks 1-5 built; real git layouts (task 4) and real-project run (task 6) open |
| WS07 | 8 | 0 | tasks 1-6, 8, 9 built; count reproduction (task 7, LOCAL) open; checks for unlinked QA-queue reports and report fixing not built |
| WS08 | 11 | 0 | tasks 1-4, 4b, 6-11 built; screenshots (task 5) and live clicks (LOCAL) open |
| WS09 | 8 | 0 | tasks 1-7, 9 built; task 8 (hook in a project) and Windows checks open; restore from a run backup (open item 13) not built |
| WS10 | 6 | 0 | tasks 1-6 built on fakes; task 7 (pilot run) open; D7, D8 undecided |
| WS11 | 9 | 0 | tasks 1-8, 10 built; Windows checks (4, 5) and task 9 open; journal rotation (open item 8) not built |
| WS12 | 2 | 3 | tasks 1, 8 built (Python client, settings); tasks 2-7 open (no Dart package) |
| WS13 | [ws13_extension.md](history/2026.11/2026.11.30/ws13_extension.md) | VS Code extension (first version) | archived | superseded by [PLAN_extension_ux.md](PLAN_extension_ux.md); two open items carried above |
| WS14 | 4 | 0 | tasks 1-3, 3b built; task 4 (i18n counts on this PC, save over an open file) open |
| WS15 | 6 | 1 | harness and tasks 1-8 done; task 9 partly (round 1 in `docs/MEASURED_QUALITY.md`; D7, D8 and round 2 open) |
| WS16 | 0 | 0 | task 2 done; 6c and 9 partly; 1, 3-8 open (6b unverified) |
| WS17 | 6 | 0 | tasks 1-3, 7, 8, 10 built; LOCAL tasks 4, 5, 6, 9 open |
| WS18 | 8 | 0 | tasks 1, 2, 6-11 built; LOCAL-VERIFY of 10-11 and LOCAL 3-5 open |
| WS19 | 4 | 0 | not started; waits on the owner opening the phase |
| WS20 | 7 | 0 | tasks 1, 3-7 built; DPAPI check (task 2) open; key set from the extension wired (7f30b12), not checked in VS Code |
| WS21 | 4 | 0 | tasks 1-4 built; French run (task 5) open |
| WS22 | 5 | 0 | tasks 1-4 built; task 5 partly (extension Fix click wired by 7f30b12, not checked in VS Code); LOCAL checks and task 6 open |
| WS23 | 4 | 0 | tasks 1-4 built; task 5 (real projects) open; removal from the extension wired (7f30b12), not checked in VS Code |
| **All** | **124** | **11** | **41** |

CLOUD code that is Windows-specific and can only be verified on the owner's PC (LOCAL-VERIFY): WS01
task 3 (cp1252 console), WS05 task 6 and its CRLF, BOM and backslash-path handling, WS06 task 4 (git
layouts), WS09 task 1 (atomic replace over open files, `%LOCALAPPDATA%`), WS11 tasks 4 and 5 (Win32
signals, named mutexes, Job Objects, Task Scheduler), WS13 named-pipe transport, WS14 task 4, WS15 task
3, WS18 drive detection, WS19 task 3 (path configuration), WS20 task 2 (DPAPI), WS22 task 3 (fixers that change the PC).

## User choices with stated defaults (owner guidance R32)

User-facing choices are not open questions for the owner: each is a setting the user changes in the
configuration screens, with a stated default. Converted in the workstream plans:

| Choice | Default | Where |
|---|---|---|
| Target languages; UI language | `fr`; OS locale if a catalog exists, else English | WS21 task 3 |
| Model per language | the global selection | WS17 task 7 |
| Cloud-API engines per project | off | WS20 open item 5 |
| Also read an engine key from an environment variable | off | WS20 open item 2 |
| Native reviewers may block | off | C12 open point 9 |
| Language action scope; queue `translated` for upgrade | current project; off | C12 open point 10 |
| Daily cap, overnight window, keep-awake, auto-pause, failure limit, job alerts, logs | 4 GPU-hours; 23:30-06:30 with 6 GPU-hours and no project until picked; only while running; plan 6.4 values; 3; start, finish, failure, every 10 percent; JSON lines, info, 30 days | WS11 task 7 |
| Translation memory location, export folder, cross-project reuse | per-machine folder or the profiled cache folder; `saropa_translate_data` next to the hub; share exact hits | WS12 task 8 |

Items in `docs/OPEN_ITEMS.md` that are user choices under the same rule, converted there on
2026-11-29: D13 judge model (default: an installed model from a different family than the
translator, else judging off and the screen says so), D16 offload reviewer (default off), D20
(default above), D21 (default above), D23 corruption actions (default: the plan 8.3 YAML values, updated so a failed string is
removed and ships as English), D24
overnight schedule (default above), D25 keep-awake (default above), and the D1 job-control values
(limits, auto-pause thresholds, alert channels, progress frequency, log location and retention:
defaults above). Kept open as real design or safety decisions: D1's owner-versus-agent job proof,
D5, D19, D22 details, D30 approval record, C12 points 1 and 2 (removal of failed values), 3 (meaning
rejection), 6 (judge effects), 8 (re-approving outdated values) and the locale limit in 9, the WS13
security items, the WS20 platform, backup and daemon-access items.
