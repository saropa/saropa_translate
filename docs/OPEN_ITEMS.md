# Open items: unverified facts and decisions

As of 2026-11-29. Recommendations for D1-D27 are in
[PLAN_translation_hub.md section 15](../plans/PLAN_translation_hub.md); this file lists their
status and what each blocks, adds decisions found after the plan (D28 onward), and collects
every unverified fact in one list. A taken decision shows it in the Status column.

## Decisions

| ID | Topic | Blocks | Status |
|---|---|---|---|
| D1 | Authorization model for translation jobs (background, run now) vs the global "run it" rule | background translation, retry action, overnight runs | decided: a job the owner queues or schedules is the owner's go-ahead, including pause and resume; agents still need "run it" (plan 6.9), except a job an agent queues at the user's direction where the agent access setting allows it (D36). Job-control values are user settings with defaults (owner guidance R32, WS11 task 7): daily cap 4 GPU-hours, auto-pause at the plan 6.4 values, stop after 3 consecutive failures, alerts at start, finish, failure and every 10 percent under the plan 8.2 toast limits, logs as JSON lines at level info kept 30 days |
| D2 | Code location `d:\src\saropa_translate` | none | in effect (repo exists) |
| D3 | Languages: Python core and daemon, Dart (Drift) translation memory service, TypeScript extension | none | decided |
| D4 | NLLB: no new runs; existing Hebrew strings stay; new Hebrew waits for the benchmark; newer models are tested on Hebrew | new Hebrew strings | decided |
| D5 | Hand- or LLM-written translations: "owner-approved only" | manual and review paths | open |
| D6 | Hub auto-commit of translations | none | decided: off; the hub writes files, the owner or project commits; if switched on later, own paths only |
| D7 | Default model | Phases 5-6, ETAs | decided for the automatic pick (2026-12-17): one rule from the registry: newest model line that fits the card, its largest fitting version (`docs/MEASURED_QUALITY.md`), qwen3.5:9b on 8 GB cards; Index-Translate-9B and the E1 comparison are still open |
| D8 | Placeholder representation default (raw, tag, sentinel) | prompt adapters | waits on E1 |
| D9 | Ollama settings: local connections only, context 4096, max loaded models 1, parallel from benchmark, one consistent `OLLAMA_MODELS` | safe runs | open; owner's action; **nothing changed** |
| D10 | NVIDIA CUDA memory fallback: "Prefer no fallback" (NVIDIA App) or "Prefer No Sysmem Fallback" (Control Panel) | honest VRAM fit | set in NVIDIA App on the owner's PC; the driver stores 1 |
| D11 | Pull for round 1 | E1b | decided: download Index-Translate-9B (about 6 GB, estimate) and Hy-MT3-7B (5.15 GB) for round 1; the pull command is shown first; the owner starts benchmark runs from a command we give |
| D12 | Model licenses (Hy-MT2) | none | decided: licenses are handled by the app, not by per-model owner decisions; it learns model licenses, prefers engines accordingly, shows a table and lets users choose the model and version (plan 5.11) |
| D13 | Who judges quality; named native reviewers | locale certification | decided: blind judge from a different model family, plus native speakers for de, ar, ja, zh, he, hi; reviewers not yet named. Judge model is a user setting (R32), default: an installed model from a different family than the translator, else judging off and the screen says so |
| D14 | Repair policy for committed damage | none | decided: clear (remove) bad translations; retranslation goes through the normal job queue |
| D15 | Benchmark allowed before section 0 closes | none | decided: the benchmark may go ahead now, before the cache-loss fixes; not an approval for any run |
| D16 | Offload or MoE reviewer models | two-pass review | user setting (R32), default off |
| D17 | Thresholds in plan 4.4 and 5.7 | E1 pass or fail | decided: thresholds accepted for round 1; revisit afterwards |
| D18 | `check --staged` pre-commit hook in each project | commit gate | decided: add it, no bypass, per project during its migration (each migration needs the owner's approval) |
| D19 | Drift service as single TM writer | Phase 5 | open |
| D20 | Database location and JSONL export repo | Phase 5 | user setting (R32, WS12 task 8), default: `%LOCALAPPDATA%\saropa-translate\tm.sqlite` or the cache folder the drive profile recommends when the user applies it; export to a `saropa_translate_data` folder next to the hub repository |
| D21 | Cross-project reuse rules | Phase 5 | user setting per project and locale (R32, WS12 task 8), default: share exact hits |
| D22 | Writing bug reports and change sets into other projects' `bugs\` | report action, fix propagation | decided with D35: stub in the project's `bugs\`; standing permission for those bug files and nothing else |
| D23 | Default corruption actions | Phase 5, 7 | user setting (R32), default: the plan 8.3 YAML values (a failed string is removed and ships as English, bad text kept in hub history, per contract C12); who triggers removal stays open (C12 open point 1) |
| D24 | Overnight schedule contents | Phase 7 | user setting (R32, WS11 task 7), default: 23:30-06:30, cap 6 GPU-hours, no project until the user picks one |
| D25 | Keep the PC awake during a window | Phase 7 | user setting (R32, WS11 task 7), default: awake only while a job runs; display may sleep |
| D26 | Dashboard hosting | Phase 3, 7 | open |
| D27 | Dashboard run controls | Phase 7 | open |
| D28 (new) | Preserve the damage-count script now in `D:\tmp\l10n_verify_compare_e1fb40c6.py` (only copy of the method behind plan 3.1). Proposal: copy it into the repo as a tracked read-only tool until the Phase 1 `audit` replaces it | reproducibility of 3.1 | open |
| D29 (new) | Plan layout (section 11: `core/`, `bench/`, `daemon/`, `cli/`) vs the `scripts\` plus `scripts\.shared\` convention already in the repo. Proposal: library code under `scripts\.shared\` (for example `scripts\.shared\hub\`), entry points in `scripts\`, and section 11 updated to match | Phase 1 skeleton | done (approved; plan section 11 updated; the `adapters` and `report` name collisions listed there are resolved) |
| D30 (new) | May saropa_lints ever be a writable target of this repo, and how is approval recorded | lints migration | partly decided: apart from bug files, a project is edited only after the owner approves its migration (the hub prepares it); how approval is recorded is open ([INTEGRATION_saropa_lints.md](INTEGRATION_saropa_lints.md)) |
| D31 (new) | Hub consumed by absolute path, installed package, or vendored | every migration | open (same doc) |
| D32 (new) | Which copy wins if saropa_lints changes its pipeline before the switch | port drift | open (same doc) |
| D33 (new) | File the section 0 work as bugs in saropa_lints and saropa_workspace (loud-fail loads, workspace test isolation, provenance cause) | Phase 0 | done: filed as hub reports in `bugs\` (commit `7c4f38c`) with stubs in each project's `bugs\` |
| D34 (new) | Run the ported test suite here (`scripts\test.py`, cache-isolated) | verifying the port | done: tests reviewed and run (commit `4ab17f7`). Tooling 22/22 passed. i18n: 256 ran, 247 passed, 1 failed (`test_progress` order assertion), 3 errors (`TestFallbackLog`), 5 skipped. The order assertion was changed after that run (commit `132787f`) |
| D35 (new) | Filing mechanism for translation and language bugs tracked here, with reports in other projects referring back (plan 8.7) | bug filing, report action | decided: master and stub. Full report in the hub's `bugs\qa_queue\`; short stub in the project's `bugs\` with the hub ID and path; status only in the hub; standing permission to write those bug files, and nothing else, into other projects |
| D36 (new) | Whether an agent (Claude, Copilot) may start a translation run or write catalog values, and how | WS25 act tools, agent owner record, extension proposal cards | decided 2026-11-30: a user setting `agents.access` with levels off, read, ask (approve by click), user_directed (default: a run or write the user directs an agent to make is allowed) and unattended (per-project caps); D1 extended to agent jobs the setting allows; see `plans/history/2026.12/2026.12.13/ws25_llm_access.md` |

## Design details left open by D1 and D35

D1 (plan 6.9):
- How the hub tells an owner-queued or owner-scheduled job from one created by an agent, hook,
  CI or publish.
- Whether jobs the hub queues by itself (debounced background translation, automatic retry) are
  covered.
- Whether a stored record or an expiry is kept for a queued or scheduled job.
- How a queued or scheduled job satisfies the `SAROPA_TRANSLATE_OWNER_GO` gate in code.
- Whether the admission rules (plan 6.4) apply to Run now.

Job controls, alerts and logging (plan 6.9): limits, auto-pause thresholds, alert channels,
progress frequency, the toast limits for job alerts, and log location, format, level and retention
are user settings with defaults (owner guidance R32; values in the D1 row and WS11 task 7). Still
open:
- The phase that delivers each control, alert and log.

D35 (plan 8.7):
- Hub ID format, file names, and stub content beyond the hub ID and path.
- What keeps the stub's path valid when a closed hub report moves to `plans\history\`, and what
  happens to the stub then.
- Default value of the `report.bugs_folder` setting (plan 8.3).
- Whether a wrong string in a consumer's English source is a "language bug" under D35
  (`bugs\ISSUE_REPORT_GUIDE.md` keeps it out of scope).

License handling and model choice (D12, plan 5.11):
- How the app learns a license.
- The preference rules.
- The table's columns.
- Where the model and version choice is made and stored.
- The phase that delivers it.

Drive profiling (plan 11.2):
- What is measured and when profiling runs.
- How each choice is stored and overridden.
- What happens to existing data when a choice changes.
- The phase that delivers it.

Other:
- Whether "no new NLLB runs" (D4) also covers `nllb_engine --setup` and `--probe`.
- How the owner's approval of a project's migration is recorded (D30).
- D14 and the C12 decision set the `invalidate` default (plan 8.2-8.3 updated: a failed value is
  removed from the project file and ships as English; `reviewed` and `manual` values are never
  removed automatically). Still open: who triggers removal and when (C12 open point 1).

## Unverified facts

From this session:
- What destroyed the saropa_lints provenance entries, and what the "about 90,000" figure of
  2026-11-20 counted.
- Whether the saropa_lints test fix in commit `52e4772c0` works (never run since).
- Whether the translation deny guards named in the `D:\.claude` cleanup notes are absent from
  `settings.json` (reported, not checked).
- Whether the Ollama server runs now with the logged config, and which context length applies
  to a request without `num_ctx`.
- This repo: entry points against a real target, and commit hooks (beyond `core.hooksPath`
  being set).
- Whether the catalog files counted on 2026-11-29 matched their committed `HEAD`.
- Whether any newer model passes the benchmark gates on Hebrew (D4).

Carried from the plan (section 16, full list there):
- Why 4.8 GB of the 32 GB RAM is not visible to Windows.
- Whether Ollama loads the qwen3.5 vision projector for text-only requests.
- Exact GGUF quant names for Index-Translate-9B and Hy-MT2-7B; Hy-MT2-7B KV config;
  Qwen3.5 DeltaNet state dtype.
- TranslateGemma license and language list; which of the 24 locales are Index-Translate "core".
- Ollama 0.40.16 grammar support beyond JSON schema; how each candidate behaves with `format`.
- Offload speeds; the about 2.4 s per-string floor.
- Whether the 200 saropa.com manual entries purged in `973adeaa0` were restored.
- Orphan handling in jupiter, log-capture and contacts; jupiter changed-English detection;
  contacts runtime default engine.
- 5 failing saropa_lints i18n tests (as of 2026-11-27).
- Docs that still name NLLB as primary.
- Completeness of `SCRIPT_INVENTORY.md`.
- jupiter-tablet damage count.
- Native SQLite setup for a pure-Dart Drift CLI; TM service IPC latency; advisor hosting from a
  CLI process.
- Every ETA figure beyond the short-string benchmark rate.
