# Plans and workstreams

Status: 2026-11-29. The full design is [PLAN_translation_hub.md](PLAN_translation_hub.md) (sections
0-17, over 1,000 lines). The build is split into the workstreams below so several contributors,
including Claude Code on the web, can work in parallel without reading the whole plan. Each workstream
plan stands alone: goal, rulings, owned files, contracts, tasks with acceptance, CLOUD or LOCAL per
task, and the hub plan sections to read for depth.

Before any work: [docs/CONTRIBUTOR_RULES.md](../docs/CONTRIBUTOR_RULES.md) (binding).

## Other files in this folder

| File | What |
|---|---|
| [PLAN_translation_hub.md](PLAN_translation_hub.md) | The hub design; read-only for workstreams |
| [SCRIPT_INVENTORY.md](SCRIPT_INVENTORY.md) | Every translation script found in the owner's projects |
| [PORTING_i18n_pipeline_pending_signoff.md](PORTING_i18n_pipeline_pending_signoff.md) | How the saropa_lints pipeline was ported |
| `deferred/`, `guides/` | Copied from saropa_lints |
| `history/` | Finished plans and closed bugs: `history/YYYY.MM/YYYY.MM.DD/<name>.md` by completion date, lowercase, no date prefix, no `_done` suffix; never `plans/done/` |

A finished workstream plan moves to `history/` under the same rule.

## Workstreams

| ID | Plan | Goal in one line | Mode | Status |
|---|---|---|---|---|
| WS01 | [ws01_foundation.md](workstreams/ws01_foundation.md) | Hub test environment, changelog fragments, Unicode-safe `check.py`, CI proposal | CLOUD | not started |
| WS02 | [ws02_spans.md](workstreams/ws02_spans.md) | One span parser and renderer with a byte-identical round trip | CLOUD (1 LOCAL run) | not started |
| WS03 | [ws03_validate.md](workstreams/ws03_validate.md) | Validators: multiset parity, ICU and CLDR categories, residue, leaks, soft checks | CLOUD (precision sample LOCAL) | not started |
| WS04 | [ws04_golden_corpus.md](workstreams/ws04_golden_corpus.md) | Golden reject/accept records and incident fixtures with a verdict runner | CLOUD (real export LOCAL) | not started |
| WS05 | [ws05_adapters.md](workstreams/ws05_adapters.md) | Read and byte-preserving render for every catalog format | CLOUD (real projects LOCAL) | not started |
| WS06 | [ws06_config_check.md](workstreams/ws06_config_check.md) | The configuration audit's findings as repeatable read-only rules | CLOUD (real projects LOCAL) | not started |
| WS07 | [ws07_cli_audit.md](workstreams/ws07_cli_audit.md) | `saropa-translate` CLI, project config, read-only audit, scan, findings | CLOUD (3.1 reproduction LOCAL) | not started |
| WS08 | [ws08_reports_dashboard.md](workstreams/ws08_reports_dashboard.md) | Reports, and the reporting and configuration pages shared by the browser and VS Code (proposal) | CLOUD (screenshots LOCAL) | not started |
| WS09 | [ws09_write_path.md](workstreams/ws09_write_path.md) | `commit_value`, protected and known-bad stores, shrink-only baseline, `check --staged` | CLOUD, LOCAL-VERIFY | not started |
| WS10 | [ws10_engine_prompts.md](workstreams/ws10_engine_prompts.md) | Prompt contract, placeholder modes, retry ladder, Ollama client, `run` | CLOUD with fakes; runs LOCAL | waits on E1 (D7, D8) |
| WS11 | [ws11_daemon.md](workstreams/ws11_daemon.md) | Background daemon, admission, yield, job control, alerts, live dashboard | CLOUD logic; Windows code LOCAL-VERIFY | not started |
| WS12 | [ws12_tm_service.md](workstreams/ws12_tm_service.md) | Dart (Drift) translation memory service and Python client | CLOUD only with a Dart SDK (unverified); else LOCAL | blocked on D19-D21 |
| WS13 | [ws13_extension.md](workstreams/ws13_extension.md) | VS Code extension: cross-project reporting and configuration in webviews, status bar, toasts | CLOUD only with Node (unverified); visuals LOCAL | not started |
| WS14 | [ws14_port_hardening.md](workstreams/ws14_port_hardening.md) | Loud-fail cache loads, failing ported tests, no token append, qwen3.5 in the ladder | CLOUD | not started |
| WS15 | [ws15_bench_followup.md](workstreams/ws15_bench_followup.md) | E1 benchmark: harness status, quality output (C11), missing adapters, E1b run | CLOUD follow-ups; E1b LOCAL | harness done; see placeholder |
| WS16 | [ws16_owner_local.md](workstreams/ws16_owner_local.md) | Section 0 safety, data exports, Ollama settings, bug filing, migrations | LOCAL only | not started |
| WS17 | [ws17_model_table.md](workstreams/ws17_model_table.md) | Model table and licenses; expected quality per model from measured results | CLOUD follow-ups; license checks LOCAL | table done; see placeholder |
| WS18 | [ws18_storage_profile.md](workstreams/ws18_storage_profile.md) | Full PC setup profile (C14) and setup gaps; drive profiling follow-ups | CLOUD format, loader, gap rules; Windows probes LOCAL | drive profiler done; see placeholder |
| WS19 | [ws19_public_release.md](workstreams/ws19_public_release.md) | Later phase: public repository, saropa_suite, saropa.com page | CLOUD prep; LOCAL per-project | later phase |
| WS20 | [ws20_api_keys.md](workstreams/ws20_api_keys.md) | API keys for engines that need them: encrypted file outside the repo, never shown or logged | CLOUD with a fake protector; DPAPI LOCAL-VERIFY | not started |
| C12 | [contract_c12_quality_levels.md](workstreams/contract_c12_quality_levels.md) | Shared contract: quality level per string and language, transitions, actors, history, controls | owner's session edits it | ruling R25 plus two decisions; 11 open points |
| BUGS | `bugs/` | Bug reports written by another session | LOCAL | see placeholder below |

## Status of streams that were in progress at the time of writing

### Benchmark harness (E1a): WS15

Done per the coordinator, commits `f6b8e41`, `01319d6`, `29fdb35`, `af43031`, `cacd3ca`. Details and
follow-ups in WS15.

Placeholder: (latest status, to be updated on request)

### Model table and licenses: WS17

Done per the coordinator, commit `04b06d9`. Details and follow-ups in WS17.

Placeholder: (latest status, to be updated on request)

### Storage profiling: WS18

Done per the coordinator, commit `68769bb`. Details and follow-ups in WS18.

Placeholder: (latest status, to be updated on request)

### Bug reports (`bugs/`)

In progress at the time of writing (another session).

Placeholder: (bug list and status, to be updated on request)

### CHANGELOG

In progress at the time of writing (another session). From now on workstreams use `changelog.d/`
fragments (contributor rules 7).

Placeholder: (to be updated on request)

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
| C12 | Quality level per string and language (`missing`, `failed`, `translated`, `blind_approved`, `native_approved`, `blocked`, `outdated`), transitions, actors, history | [contract_c12_quality_levels.md](workstreams/contract_c12_quality_levels.md) | WS09 enforces and stores; WS03 and the audit trigger | WS07, WS08, WS11, WS12, WS13 |
| C13 | Key store: `Protector`, `key_status`, `get_key`, `set_key`, `delete_key`, `redact` | WS20 | WS20 | WS08, WS10, WS11, WS13, WS17 |
| C14 | PC setup profile `profile.json` (`profile_version` 1) and setup gaps | WS18 | WS18 | WS08, WS09, WS10, WS11, WS12, WS13, WS17 |
| C15 | Settings view `settings.v1` and change requests (shared and per project) | WS13 (text), WS07 (code) | WS07 | WS08, WS11, WS13 |
| - | Daemon status and loopback API | WS11 | WS11 | WS08, WS13 |

A contract change after merge needs every consumer's agreement in the PR. Each provider's first PR is
the contract alone, so consumers can start.

## Ownership

Every file belongs to exactly one workstream (listed in its plan under "Owns"). Hub tests share
`scripts/.shared/hub/tests/` by file prefix (`test_<stream>_*.py`, `fixtures/<stream>/`). Hub CLI
subcommands are separate modules in `scripts/.shared/hub/cli/`, one owner each. Shared files follow
contributor rules 7.

Name collisions listed in hub plan 11: `adapters` is resolved by qualified imports (`hub.adapters` and
`bench.adapters` are different packages); `report` no longer collides (the benchmark entry point is
`scripts/bench_report.py`). The owner's session records this in the hub plan (WS16 task 9).

## Order and parallelism

Cloud sessions share the owner's usage limits, so run at most three CLOUD workstreams at once.

| Wave | Start | Why |
|---|---|---|
| 1 | **WS01 first** (hours), then WS02, WS05, WS04 tasks 1-2 and 4 in parallel | No dependencies; C1 and C4 unlock most later work |
| 2 | WS03 (after WS02 task 1), WS06, WS14 | Need only WS01 and C1 |
| 3 | WS07, WS08, WS09, WS20; WS04 task 3; WS15 tasks 1-6; WS17 tasks 1-3, 7-8; WS18 tasks 1-2 | Need C1, C2, C4 |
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
| WS01 | 6 | 0 | 0 |
| WS02 | 5 | 0 | 1 |
| WS03 | 7 | 1 | 1 |
| WS04 | 4 | 0 | 1 |
| WS05 | 5 | 0 | 1 |
| WS06 | 5 | 0 | 1 |
| WS07 | 8 | 0 | 1 |
| WS08 | 10 | 0 | 1 |
| WS09 | 8 | 0 | 1 |
| WS10 | 6 | 0 | 1 |
| WS11 | 9 | 0 | 1 |
| WS12 | 1 | 3 | 3 |
| WS13 | 0 | 5 | 1 |
| WS14 | 4 | 0 | 1 |
| WS15 | 6 | 1 | 2 |
| WS16 | 0 | 0 | 11 |
| WS17 | 6 | 0 | 4 |
| WS18 | 8 | 0 | 3 |
| WS19 | 4 | 0 | 3 |
| WS20 | 7 | 0 | 0 |
| **All** | **109** | **10** | **38** |

CLOUD code that is Windows-specific and can only be verified on the owner's PC (LOCAL-VERIFY): WS01
task 3 (cp1252 console), WS05 task 6 and its CRLF, BOM and backslash-path handling, WS06 task 4 (git
layouts), WS09 task 1 (atomic replace over open files, `%LOCALAPPDATA%`), WS11 tasks 4 and 5 (Win32
signals, named mutexes, Job Objects, Task Scheduler), WS13 named-pipe transport, WS14 task 4, WS15 task
3, WS18 drive detection, WS19 task 3 (path configuration), WS20 task 2 (DPAPI).
