# Plans

Status: 2026-12-13. Cut down from 45 plans to 9: the work that is really open. Finished, obsolete and
PC-only plans moved to `history/2026.12/2026.12.13/`; their PC and model-run items are files in
`bugs/human/` (listed below). The full design is the local, git-ignored `PLAN_translation_hub.md`.

Before any work: [docs/CONTRIBUTOR_RULES.md](../docs/CONTRIBUTOR_RULES.md) (binding).

Local-only (git-ignored, on the owner's disk): `PLAN_translation_hub.md`, `SCRIPT_INVENTORY.md`, the
WS16 and WS24 plans, and `bugs/qa_queue/`.

## Open plans

| Plan | What | State |
|---|---|---|
| [findings_surfacing.md](findings_surfacing.md) | Translation findings in VS Code's Problems panel, clickable settings notes, `path:line` gate output, a publish check, rollout | Items 1-2 built; 3-7 have build specs; waits for the owner's go |
| [detect_missed_error_types.md](detect_missed_error_types.md) | Checks for the error types no hub check finds (8 machine-checkable, 10 not) | Plan with build order; waits for the owner's go |
| [activity_page_and_queue.md](activity_page_and_queue.md) | One Activity view and one job queue instead of the many progress bars | Researched; build waits for the owner's go |
| [issues_page_remaining.md](issues_page_remaining.md) | Issues history: daemon view, job failures as issues, paging, two-writer test | Open, not started |
| [PLAN_measure_gpu_memory_spill.md](PLAN_measure_gpu_memory_spill.md) | Measure whether a loaded model spills into main memory | Not started; its key open point (which Windows counter shows a spill) needs research on the owner's PC |
| [workstreams/ws09_write_path.md](workstreams/ws09_write_path.md) | The one catalog write path | Built; backup retention (open item 12) not built |
| [tm_hub_wiring.md](tm_hub_wiring.md) | Hub calls the translation memory service: write path, reuse, level history, start and stop | Open, not started; the service itself is built (WS12, closed 2026-12-13) |
| [workstreams/ws19_public_release.md](workstreams/ws19_public_release.md) | Public repository, saropa_suite, saropa.com page | Blocked: waits for the owner to open the phase |
| [workstreams/contract_c12_quality_levels.md](workstreams/contract_c12_quality_levels.md) | Quality level per string and language | Reference contract; 6 points need owner rulings (1, 2, 3, 6, 8, 9) |

Blocked features from archived plans: overnight runs (wow feature 8) wait for ruling O3; "fix once,
fixed everywhere" (wow feature 10) waits for the hub wiring of the translation memory (`tm_hub_wiring.md`); queueing a job with a scope
and a time window (from WS13) waits for O3. Ordinal spellings for `de fa pl sw tr ar he fil` wait for a
source other than CLDR, such as a native speaker (`hub/validate/ordinal_forms.py` says why per language).

## Work on the owner's PC

Each file says why, the exact steps, the expected result and where to record it.

| File | What |
|---|---|
| [HUB_ON_REAL_PROJECTS_PC_CHECKS.md](../bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md) | Register every project, then span round trip, entry counts, config rules, audit counts, key scan, precision sample, screenshots |
| [FIRST_REAL_MODEL_RUNS.md](../bugs/human/FIRST_REAL_MODEL_RUNS.md) | Model runs that each wait for "run it": pilot, French UI, English variants, regional varieties, benchmark round 2, engine upgrade trial |
| [WINDOWS_AND_REAL_CLIENT_CHECKS.md](../bugs/human/WINDOWS_AND_REAL_CLIENT_CHECKS.md) | Daemon signals, locks and soak; DPAPI keys; drive profile; Setup fixes; agent clients; Saropa Suite; the extension in a real window |
| [QWEN4_LLAMACPP_8GB_PC_CHECKS.md](../bugs/human/QWEN4_LLAMACPP_8GB_PC_CHECKS.md) | Qwen4-35B-A3B on an 8 GB card |
| [MODEL_RUN_CHECKS_PLURAL_AND_SCRIPT.md](../bugs/human/MODEL_RUN_CHECKS_PLURAL_AND_SCRIPT.md) | Model-run checks for plural forms and wrong script |
| [OLLAMA_OFFLOAD_SPEED_CHECK.md](../bugs/human/OLLAMA_OFFLOAD_SPEED_CHECK.md) | Ollama offload speed |
| [TRANSLATION_MEMORY_PC_CHECKS.md](../bugs/human/TRANSLATION_MEMORY_PC_CHECKS.md) | Translation memory service on Windows, level history import, WS12 tasks 4-6 |

`bugs/human/` is git-ignored; these files are force-added so cloud sessions can write them. The owner's
local, untracked files in that folder stay as they are.

## History

`history/` holds finished plans and closed bugs: `history/YYYY.MM/YYYY.MM.DD/<name>.md` by completion
date, lowercase, no date prefix, no `_done` suffix; never `plans/done/`. A finished plan moves there
with a one-line note on where any remaining item went.

## Contracts between hub areas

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

Workstream plans that define a contract are archived in `history/2026.12/2026.12.13/` and stay the
reference for it; the JSON documents the CLI prints are in `docs/contracts/`.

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
