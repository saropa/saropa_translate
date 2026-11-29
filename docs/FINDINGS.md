# Findings

Research of 2026-11-29, collected in one place. Each finding names its label (measured, source,
estimate, unverified) and where the full evidence is. Plan sections are in
[PLAN_translation_hub.md](../plans/PLAN_translation_hub.md); `research\` paths are local-only.

## 1. Placeholders: the biggest problem

- **2,344 committed values are flagged** for placeholder damage or mask residue across seven
  catalog groups; jupiter-tablet is not counted (measured; method and limits in
  [DAMAGED_CATALOG_COUNTS.md](DAMAGED_CATALOG_COUNTS.md)). The worst are saropa-log-capture
  (892) and saropa_drift_advisor (430 host + 466 web).
- **No project checks placeholder parity at publish time**, and no global rule, hook or prompt
  contract tells an engine to keep `{template_value}` whole (measured, plan 3.1).
- **Causes found in code** (plan 3.3, techniques T1-T20, with file and line):
  - prompts describe a token form the model does not see: masked text told about "curly-brace
    tokens", or "placeholder tokens: placeholder tokens" (T2, T11, T13);
  - prompts seeded with example names (`{name}`, `{count}`) that the model then copies into
    output (T15);
  - checks compare token sets, not counts, and skip ICU branches (T4);
  - "repair" code that hides or worsens damage and runs automatically: append a missing token
    to the end (T5), delete unknown brace blocks (T6);
  - manual entry paths write with no validation, and manual values are never pruned (T20);
  - the best multiset audits in saropa_lints are not in its publish gate (T19).
- **Every form in use is listed** with counts per project (plan 3.2), including ICU plural and
  select, positional `{0}`, codicons, `[[x]]` pairs, code spans, URLs and leading or trailing
  spaces.
- The plan's answer is one span parser for every format, an exact per-string element list in
  the prompt, multiset parity per ICU branch, one write path (`commit_value`) and gates at
  write, commit and publish time (plan 3.5-3.11).

## 2. Readability for native speakers

- **No project has ever had native-speaker review** (history report, executive summary).
- 2026-11-29 benchmark, 40 strings x 4 locales (de, ar, ja, zh) per model, **judged by a model
  (Claude), not by native speakers, and not blind**: qwen3.5:9b W 9 / A 47 / G 104; qwen3:8b
  W 26 / A 62 / G 72; qwen3.5:4b W 23 / A 55 / G 82 (measured;
  `research\qwen_benchmark_review.md`). 5 of qwen3.5:9b's 9 W rows come from one prompt defect
  (T2).
- A contacts sample found 165 of 300 accepted live values bad (history report).
- Earlier lints measure (2026-11-20, Claude-graded): qwen3:8b about 21% wrong, NLLB about 59%.
- Same-script wrong meaning on short labels without context is the largest unsolved quality
  problem; context per string, glossary and register are in plan 4.2.

## 3. Model and the 8 GB GPU

- **qwen3.5:9b Q4_K_M is the largest dense model that fits fully on the RTX 3070**: 5.5 GB
  loaded, 100% on GPU (measured). Usable VRAM for one model is about 6.4 GiB (estimate,
  plan 5.2).
- Current production is not the best that fits: qwen3:8b in most projects, qwen2.5:7b in
  saropa_drift_advisor (measured, plan 5.1).
- **Index-Translate-9B** (translation fine-tune of the same architecture, same footprint) is the
  leading candidate. All its quality claims are the maker's: constraint-following score 0.82
  against 0.06 for Qwen3.5-9B (source). **Not pulled, not tested here.** Its exact Hugging Face
  tag is unverified.
- The comparison is **early test E1**, the first test of the project (plan, top). The existing
  `research\compare_qwen_models.py` forces the Qwen prompt and cannot test Index-Translate-9B
  fairly; the harness (plan 5.9) was built afterwards (E1a, now `translate.py bench_run`) and has not
  run against a real model.
- Other candidates and their limits (plan 5.3-5.5): Hy-MT2-7B (conflicting license
  statements, plan 5.3; no Swahili; not in the round-1 download), translategemma:4b (fast draft), translategemma:12b and MoE models
  (do not fit).
- NLLB-200 is CC-BY-NC 4.0, non-commercial (source, not re-read).

## 4. Speed and timing

- Short UI strings at 1 slot: 2.61-2.70 s per string for all three Qwen models; a floor of about
  2.4 s even on tiny strings, cause unverified; per-call overhead dominates (measured).
- Everything else (retry rate, long strings, ICU, slot speedup, specialized models) is
  unmeasured. Full-locale figures in plan 9.2 are estimates.

## 5. Ollama configuration

Measured from the app database and the 2026-11-19 startup log; **no setting was changed**:
- `context_length=262144` (and a printed `default_num_ctx=4096`; which applies is unverified);
- `OLLAMA_NUM_PARALLEL` 1, `OLLAMA_MAX_LOADED_MODELS` 0 (auto), `OLLAMA_KEEP_ALIVE` 5m,
  KV cache f16;
Setup rules the product checks (WS18): the Ollama server accepts connections from this machine only,
and `OLLAMA_MODELS` has one consistent value that is not a source project folder.
Recommendations are decision D9 (plan 5.6, 15).

## 6. Translation memory: what a shared database is worth

- 63,054 English strings, 54,920 globally distinct, across nine projects (measured, plan 7.1).
- **Cross-project reuse saves about 2% of calls**: 974 strings shared exactly (1,230
  normalized), about 20,000-30,600 calls, 1.6-2.6% of all calls, about 14-23 GPU-hours
  (estimate). Existing caches already deduplicate inside each project.
- The larger value is not reuse: one durable store replacing five cache formats that have
  already lost data, a fix or "bad" mark reaching every project that uses the string,
  provenance and review status kept with the value, and one data source for reports and ETAs.
- No translation tool uses SQLite today. No pure-Dart Drift CLI exists in `d:\src`; native
  SQLite setup for one is unverified. saropa_drift_advisor can inspect such a database only
  when hosted in-process (code reading, plan 7.2.1).

## 7. Data loss and fragile state

- saropa_lints `mt_provenance.json`: 352 entries, 240 of them test dummy keys; about 90,000
  recorded on 2026-11-20 (what that counted is unverified); cause of the loss unverified.
  Hazards H1-H3 in [HAZARDS_AND_SAFETY.md](HAZARDS_AND_SAFETY.md).
- Both cache loads return empty on read errors, so the next save overwrites the file; the
  same code is in saropa_lints, saropa_workspace and this repo's port.
- At least 15 distinct data-loss or corruption incidents across projects (history report 2.13);
  plan 11.1 turns each into a tested invariant.

## 8. Fragmentation

- 7 pipelines, at least 5 divergent Qwen engines, 5 sentinel schemes, 8 placeholder regexes in
  saropa_lints alone, 3 brand-shield mechanisms, 4+ override stores (plan 2).
- **846 translation scripts in `d:\src`** (33 not in the earlier inventories) and 279 throwaway
  scripts in `D:\tmp` ([SCRIPT_INVENTORY.md](../plans/SCRIPT_INVENTORY.md)). Completeness is
  unverified: selection was by name and content terms.
- A shared package was rejected on 2026-06-14 with 3 consumers; the fallback named then was
  never built (plan 2).

## 9. State of this repository

- Branch `main`. At the time of this research there was no remote; a private GitHub remote
  (`saropa/saropa_translate`) was added later. The owner manages its git setup.
- The saropa_lints pipeline is ported into `scripts/.shared/i18n` from lints commit `77846a46e`
  with path and run gates (`target_paths.py`): a configured target, saropa_lints always
  refused, and model starts blocked unless `SAROPA_TRANSLATE_OWNER_GO=run-it`
  ([PROVENANCE.md](PROVENANCE.md)).
- **Left unadapted, exit with an error:** `translate.py run`, `generate_locales.py`
  (`main`), `audit_coverage.py`, `migrate_manifest_nls.py` (each calls
  `target_paths.unadapted`, read 2026-11-29).
- Ported tests reviewed and run (commit `4ab17f7`): tooling 22/22 passed; i18n 256 ran, 247
  passed, 1 failed (`test_progress` order assertion), 3 errors (`TestFallbackLog`), 5 skipped.
- **Unverified:** the entry points against a real target, and the commit hooks beyond
  `core.hooksPath=.githooks` being set.
- The ported `translator.py` still carries the T5 append and `mt_fallback.py` the silent empty
  loads.
- The plan's status line and layout (plan 11) follow the `scripts/` plus `scripts/.shared/`
  convention (decision D29). The two name collisions listed in plan 11 are resolved.
