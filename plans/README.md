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
| [CLOUD_HANDOVER.md](CLOUD_HANDOVER.md) | Prompt the owner pastes into a Claude Code on the web session, per workstream |
| [SCRIPT_INVENTORY.md](SCRIPT_INVENTORY.md) | Every translation script found in the owner's projects |
| [PORTING_i18n_pipeline_pending_signoff.md](PORTING_i18n_pipeline_pending_signoff.md) | How the saropa_lints pipeline was ported |
| [followup_ordinal_spelling_dictionary.md](followup_ordinal_spelling_dictionary.md) | Follow-up task: how each language writes ordinals, for the prompt |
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
| WS07 | [ws07_cli_audit.md](workstreams/ws07_cli_audit.md) | `translate.py` audit subcommands, project config, read-only audit, scan, findings | CLOUD (3.1 reproduction LOCAL) | not started |
| WS08 | [ws08_reports_dashboard.md](workstreams/ws08_reports_dashboard.md) | Reports, and the reporting and configuration pages shared by the browser and VS Code (proposal) | CLOUD (screenshots LOCAL) | not started |
| WS09 | [ws09_write_path.md](workstreams/ws09_write_path.md) | `commit_value`, protected and known-bad stores, shrink-only baseline, `check --staged` | CLOUD, LOCAL-VERIFY | not started |
| WS10 | [ws10_engine_prompts.md](workstreams/ws10_engine_prompts.md) | Prompt contract, placeholder modes, retry ladder, Ollama client, `run` | CLOUD with fakes; runs LOCAL | waits on E1 (D7, D8) |
| WS11 | [ws11_daemon.md](workstreams/ws11_daemon.md) | Background daemon, admission, yield, job control, alerts, live dashboard | CLOUD logic; Windows code LOCAL-VERIFY | not started |
| WS12 | [ws12_tm_service.md](workstreams/ws12_tm_service.md) | Dart (Drift) translation memory service and Python client | CLOUD only with a Dart SDK (unverified); else LOCAL | blocked on D19-D21 |
| WS13 | [ws13_extension.md](workstreams/ws13_extension.md) | VS Code extension: cross-project reporting and configuration in webviews, status bar, toasts | CLOUD only with Node (unverified); visuals LOCAL | not started |
| WS14 | [ws14_port_hardening.md](workstreams/ws14_port_hardening.md) | Loud-fail cache loads, failing ported tests, no token append, qwen3.5 in the ladder | CLOUD | not started |
| WS15 | [ws15_bench_followup.md](workstreams/ws15_bench_followup.md) | E1 benchmark: harness status, quality output (C11), missing adapters, E1b run | CLOUD follow-ups; E1b LOCAL | harness built; follow-ups not started |
| WS16 | [ws16_owner_local.md](workstreams/ws16_owner_local.md) | Section 0 safety, data exports, Ollama settings, bug filing, migrations | LOCAL only | task 2 (section 0 bugs) filed; rest not started |
| WS17 | [ws17_model_table.md](workstreams/ws17_model_table.md) | Model table and licenses; expected quality per model from measured results | CLOUD follow-ups; license checks LOCAL | table built; follow-ups not started |
| WS18 | [ws18_storage_profile.md](workstreams/ws18_storage_profile.md) | Full PC setup profile (C14) and setup gaps; drive profiling follow-ups | CLOUD format, loader, gap rules; Windows probes LOCAL | drive profiler built; PC profile not started |
| WS19 | [ws19_public_release.md](workstreams/ws19_public_release.md) | Later phase: public repository, saropa_suite, saropa.com page | CLOUD prep; LOCAL per-project | later phase |
| WS20 | [ws20_api_keys.md](workstreams/ws20_api_keys.md) | API keys for engines that need them: encrypted file outside the repo, never shown or logged | CLOUD with a fake protector; DPAPI LOCAL-VERIFY | not started |
| WS21 | [ws21_hub_localization.md](workstreams/ws21_hub_localization.md) | This project is the first one translated: every UI string in catalogs, French first, language picker | CLOUD; French run LOCAL | not started |
| WS22 | [ws22_setup_check.md](workstreams/ws22_setup_check.md) | Configuration screens check the setup and fix on click after a preview; admin items as instructions | CLOUD; fixes LOCAL-VERIFY | not started |
| WS23 | [ws23_key_scan.md](workstreams/ws23_key_scan.md) | Two-way key scan per project: used but missing, present but unused, undetermined dynamic keys | CLOUD; real projects LOCAL | not started |
| C12 | [contract_c12_quality_levels.md](workstreams/contract_c12_quality_levels.md) | Shared contract: quality level per string and language, transitions, actors, history, controls | owner's session edits it | ruling R25 plus two decisions; 11 open points |
| BUGS | `bugs/` | Hub defect reports; project translation reports in `bugs/qa_queue/` (master here, stubs in projects, D35) | LOCAL | 108 filed, all open; see below |

## Status of work done before the split (2026-11-29)

Test counts below are from `python -B scripts/test.py tooling bench hub models` on the owner's PC
(Windows, Python 3.14), 2026-11-29: tooling 22, bench 34, hub 23, models 24; 103 ran, all passed. The
`i18n` suite was not part of that run. No suite has run on Linux yet.

### Benchmark harness (E1a): WS15

Built: commits `f6b8e41`, `01319d6`, `29fdb35`, `af43031`, `cacd3ca`. Commands
`bench_run`, `bench_blind_export`, `bench_report` (`scripts/.shared/commands/`); library
`scripts/.shared/bench/`; test set `bench/sets/round1.jsonl` (167 rows); suite `bench`, 34 fake-engine
tests pass. No real run and no pull is recorded. Open: WS15 tasks 1-9 (C11 `quality.v1.json`, adapters
C, C5 and D, busy-GPU wait, slot check, bold spans, CLDR table, re-score, plan command names, E1b).

### Model table and licenses: WS17

Built: commit `04b06d9`. `translate.py models` and `scripts/.shared/hub/models/` (registry, license
learning, ranking, stored choice); suite `models`, 24 tests pass. `learn` and `fetch-license` have never
run against the real model store or a real URL. Open: WS17 tasks 1-10; Gemma 4 license conflict (task 5).

### Storage profiling: WS18

Built: commit `68769bb`. `translate.py profile_storage` and `scripts/.shared/hub/storage.py`; suite `hub`,
23 tests pass on temp folders. Never run against the owner's real drives from the tracked script. The
full PC profile (C14) is not built. Open: WS18 tasks 1-11.

### Bug reports (`bugs/`)

Filed: commits `91d7b10`, `2af4f7f`, `7c4f38c`, `c51eceb`; 108 reports plus the guide and template.

- Configuration audit (`docs/CONFIG_AUDIT_2026-11-29.md`): all 154 findings handled; 152 filed in
  hub reports (findings with one cause share a report) and 2 not filed because saropa_drift_advisor
  already has open reports for them. Per project: contacts, saropa.com, saropa_kykto,
  saropa_radiance_vector (`2af4f7f`); saropa_lints, saropa_workspace, jupiter-tablet,
  claude-chat-explorer, web.app.dotnet, web.prototype.vb (`7c4f38c`); saropa_drift_advisor,
  saropa-log-capture (`c51eceb`).
- Plan section 0 (D33, WS16 task 2): loud-fail cache loads in saropa_lints and saropa_workspace,
  workspace test isolation, provenance-loss cause (`7c4f38c`); the hub's own copy of the cache-load bug
  (`91d7b10`).
- Cross-project: the contacts owner-run gate that only blocks agent sessions (`2af4f7f`).
- Each report has a stub in the owning project's `bugs/` (D35); status lives only here. Every report
  is **Open**; none is fixed.

### CHANGELOG

`CHANGELOG.md` has one `## Unreleased` section covering the work above. No `changelog.d/` fragments
exist yet; WS01 task 2 creates the folder. From now on workstreams write `changelog.d/<ws-id>.md`
fragments (contributor rules 7) and the owner's session folds them (WS16 task 9).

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
| WS01 | 6 | 0 | 0 |
| WS02 | 5 | 0 | 1 |
| WS03 | 7 | 1 | 1 |
| WS04 | 4 | 0 | 1 |
| WS05 | 5 | 0 | 1 |
| WS06 | 5 | 0 | 1 |
| WS07 | 8 | 0 | 1 |
| WS08 | 11 | 0 | 1 |
| WS09 | 8 | 0 | 1 |
| WS10 | 6 | 0 | 1 |
| WS11 | 9 | 0 | 1 |
| WS12 | 2 | 3 | 3 |
| WS13 | 0 | 6 | 1 |
| WS14 | 4 | 0 | 1 |
| WS15 | 6 | 1 | 2 |
| WS16 | 0 | 0 | 11 |
| WS17 | 6 | 0 | 4 |
| WS18 | 8 | 0 | 3 |
| WS19 | 4 | 0 | 3 |
| WS20 | 7 | 0 | 0 |
| WS21 | 4 | 0 | 1 |
| WS22 | 5 | 0 | 1 |
| WS23 | 4 | 0 | 1 |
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
D5, D19, D22 details, D30 approval record, C12 points about meaning rejection, `manual` level and judge
effects, the WS13 security items, the WS20 platform, backup and daemon-access items.
