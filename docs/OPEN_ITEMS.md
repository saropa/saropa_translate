# Open items: unverified facts and decisions

As of 2026-11-29. Recommendations for D1-D27 are in
[PLAN_translation_hub.md section 15](../plans/PLAN_translation_hub.md); this file lists their
status and what each blocks, adds decisions found after the plan (D28 onward), and collects
every unverified fact in one list. A taken decision shows it in the Status column.

## Decisions

| ID | Topic | Blocks | Status |
|---|---|---|---|
| D1 | Authorization model for translation jobs (background, run now) vs the global "run it" rule | background translation, retry action, overnight runs | open; reshaped by job control (run now, pause, priority and more; plan 6.9) |
| D2 | Code location `d:\src\saropa_translate` | none | in effect (repo exists) |
| D3 | Languages: Python core and daemon, Dart (Drift) translation memory service, TypeScript extension | none | decided |
| D4 | NLLB is only a Hebrew fallback; newer models are tested on Hebrew; NLLB is dropped if one passes the benchmark gates, kept until then | NLLB removal waits on the Hebrew test | decided |
| D5 | Hand- or LLM-written translations: "owner-approved only" | manual and review paths | open |
| D6 | Hub auto-commit of translations | write path in consumers | open |
| D7 | Default model | Phases 5-6, ETAs | waits on E1 |
| D8 | Placeholder representation default (raw, tag, sentinel) | prompt adapters | waits on E1 |
| D9 | Ollama settings: stop network exposure, context 4096, max loaded models 1, parallel from benchmark, remove Machine-scope `OLLAMA_MODELS` | safe runs | open; owner's action; **nothing changed** |
| D10 | NVIDIA Sysmem Fallback "Prefer No Sysmem Fallback" | honest VRAM fit | open; owner's action |
| D11 | Pull round-1 candidates (about 13 GB) | E1b | open |
| D12 | Hy-MT2 license (EU exclusion) | Hy-MT2 beyond benchmark | open |
| D13 | Who judges quality; named native reviewers | locale certification | open |
| D14 | Repair policy for committed damage | per-project repair bugs | open |
| D15 | Benchmark allowed before section 0 closes | E1b timing | open |
| D16 | Offload or MoE reviewer models | two-pass review | open |
| D17 | Thresholds in plan 4.4 and 5.7 | E1 pass or fail | open |
| D18 | `check --staged` pre-commit hook in each project | commit gate | open |
| D19 | Drift service as single TM writer | Phase 5 | open |
| D20 | Database location and JSONL export repo | Phase 5 | open |
| D21 | Cross-project reuse rules | Phase 5 | open |
| D22 | Writing bug reports and change sets into other projects' `bugs\` | report action, fix propagation | open |
| D23 | Default corruption actions | Phase 5, 7 | open |
| D24 | Overnight schedule contents | Phase 7 | open |
| D25 | Keep the PC awake during a window | Phase 7 | open |
| D26 | Dashboard hosting | Phase 3, 7 | open |
| D27 | Dashboard run controls | Phase 7 | open |
| D28 (new) | Preserve the damage-count script now in `D:\tmp\l10n_verify_compare_e1fb40c6.py` (only copy of the method behind plan 3.1). Proposal: copy it into the repo as a tracked read-only tool until the Phase 1 `audit` replaces it | reproducibility of 3.1 | open |
| D29 (new) | Plan layout (section 11: `core/`, `bench/`, `daemon/`, `cli/`) vs the `scripts\` plus `scripts\.shared\` convention already in the repo. Proposal: library code under `scripts\.shared\` (for example `scripts\.shared\hub\`), entry points in `scripts\`, and section 11 updated to match | Phase 1 skeleton | done (approved; plan section 11 updated; `adapters` and `report` name collisions listed there stay open) |
| D30 (new) | May saropa_lints ever be a writable target of this repo, and how is approval recorded | lints migration | open ([INTEGRATION_saropa_lints.md](INTEGRATION_saropa_lints.md)) |
| D31 (new) | Hub consumed by absolute path, installed package, or vendored | every migration | open (same doc) |
| D32 (new) | Which copy wins if saropa_lints changes its pipeline before the switch | port drift | open (same doc) |
| D33 (new) | File the section 0 work as bugs in saropa_lints and saropa_workspace (loud-fail loads, workspace test isolation, provenance cause) | Phase 0 | open; needs the owner's ask per project |
| D34 (new) | Run the ported test suite here (`scripts\test.py`, cache-isolated). Proposal: first confirm by reading that every test imports `_isolation` and that no test reaches a real cache path, then run with the owner's OK | verifying the port | open |
| D35 (new) | Filing mechanism for translation and language bugs tracked here, with reports in other projects referring back (plan 8.7) | bug filing, report action | open |

## Unverified facts

From this session:
- What destroyed the saropa_lints provenance entries, and what the "about 90,000" figure of
  2026-11-20 counted.
- Whether the saropa_lints test fix in commit `52e4772c0` works (never run since).
- Whether the translation deny guards named in the `D:\.claude` cleanup notes are absent from
  `settings.json` (reported, not checked).
- Whether the Ollama server runs now with the logged config, and which context length applies
  to a request without `num_ctx`.
- This repo: ported tests, entry points against a real target, and commit hooks (beyond
  `core.hooksPath` being set).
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
