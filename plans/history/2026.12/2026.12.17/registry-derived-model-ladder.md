# Registry-derived model choice (D7, automatic pick)

## Finish Report

Owner decision: the automatic model pick derives from the registry instead of the hand-kept `default_ladder`, so qwen3.5:9b is picked on an 8 GB card.

### Rule (`hub/models/model_choice.py`, one ranking used by `model_pick.pick` and `upgrade._best_replacement`)

- Candidates: registry Ollama versions with a tag, a cache stamp and a known `vram_need_gb`, fitting the card.
- Measured quality first, from one reference test (the measured test covering the most candidates, newest on a tie; Q1 today): higher good rate, then lower wrong rate, then larger need. Only measured, all-locales, exact-tag records with both rates count (vendor and wrong-only records give no figure).
- A model with no figure but a measured larger sibling in its own family (qwen3:4b under qwen3:8b) is bounded above by that figure and ranks after every model with its own figure.
- A model with no figure and no measured larger sibling (qwen3:14b) stays ahead of any measured model that needs less memory (today's larger-model rule; keeps today's result at 11 GB and more where no measurement beats it). Only a measurement of that larger model can displace it.
- No measurements at all: newer family generation first, then larger need.
- Nothing fits: the model with the least need. No card read: the registry's `no_gpu_default`.
- `pick` stays pure and never installed-aware. Precedence unchanged: pin, stored selection, card, no card. `model_pick.load` carries the quality records in the registry meta (`measured_quality`) so both callers rank with the same evidence; a damaged store is logged (`crash.note`) and counts as nothing measured.
- Upgrade check: a newer registry model that the ranking holds is offered only when it outranks the default there (so qwen3.5:9b is no longer offered over qwen3:14b on a 12 GB card). Newer models with no cache stamp (qwen3.6, qwen3.8, qwen4) keep the old offer rule.

### Before and after

| Card | Before | After |
|---|---|---|
| 0 or unreadable | qwen3:8b (no_gpu_default) | qwen3:8b (unchanged) |
| 4 GB | qwen3:4b | qwen3.5:4b (Q1 51% good, 14.4% wrong; need 3.0 GB is an estimate) |
| 6 GB | qwen3:4b | qwen3.5:9b (need 5.5 GB measured) |
| 8 GB | qwen3:8b | qwen3.5:9b (Q1 65% good, 5.6% wrong, against 45% and 16.2%) |
| 12 GB | qwen3:14b | qwen3:14b |
| 16 GB | qwen3:14b | qwen3:14b |
| 24 GB | qwen3:14b | qwen3:14b |

Also: below 3 GB (nothing fits) qwen3:4b becomes qwen3.5:4b (the least need).

### Decisions for the owner's review

- `no_gpu_default` stays qwen3:8b: nothing was measured without a card, and the ranking needs a card size. Changing it to qwen3.5:9b is a one-line registry edit.
- 4 GB and 6 GB change too: Q1 measured qwen3.5:4b and 9b above qwen3:8b, and qwen3:4b is bounded by qwen3:8b. 4 GB rests on an estimated need (3.0 GB).
- Cards of 11 GB and more keep qwen3:14b only because it has no Q1 figure. A Q-style run of qwen3:14b recorded in `model_quality.json` changes that pick with no code change.

### Cache

The cache provenance stamp follows the model (`qwen3_8b_local` to `qwen3_5_9b_local`), so the first run after this change re-translates strings cached under the old stamp. Nothing was translated or run here.

### Changes

- New `hub/models/model_choice.py` (ranking, shared `family_generations`); `model_pick.py` (ladder removed, `load` carries quality, pick ranks); `upgrade.py` (`_best_replacement` uses the ranking; `family_generations` re-exported); `qwen_engine.py` (`_QWEN_MODEL_LADDER` and `_QWEN35_PINNABLE` removed); `model_registry.json` (`default_ladder` removed, status text records D7) and `model_registry.py` (`META_DEFAULTS`).
- Docs: `docs/MEASURED_QUALITY.md` (use of Q1), `docs/OPEN_ITEMS.md` (D7), `docs/CLI_REFERENCE.md` (example), hub plan D7 row (git-ignored file, edited locally), CHANGELOG (Fixed and Internal in the open section, which is now `[0.12.0] - Unreleased`).

### Tests (one process per file, isolated)

test_model_choice 22 (new), test_qwen_model_ladder 14, test_engines_upgrade 78, test_models 25, test_quality 31, test_setup_prereqs 38, test_setup_checks 29, test_engines_commands 32, test_engines_data 39, test_configcheck_engine 19, test_settings_overrides 11, test_audit_qa_ledger 17, test_audit_qa_queue 28, test_write_source_scan 4, test_locale_list_sync 17, test_parallel_prefetch 6, test_qwen_process_hygiene 48, test_entry_dispatch 53 (1 skipped). All pass. `scripts/build.py check` passes. No extension code touched: no `tsc`, no node tests, no RAM check needed.

### Code review (medium) and actions

- Fixed: reference test chosen per test over all candidates (a model with a newer test elsewhere no longer loses its reference figure); bounded models rank after every own-figure model; `crash` import guarded and malformed store entries skipped; stale "ladder" header renamed.
- Recorded as deliberate: an unmeasured larger model always stays ahead of a better-measured smaller one (owner rule b).
- Not changed: unstamped newer models are still offered by the old rule; tests read the tracked registry and quality files (a new measurement import can change the decision-table test, by design).

### Warnings on touched screens

No screen touched. Engines page behavior change: the default is no longer shown as old when the pick already is the best-ranked model; every existing warning keeps its fix.

### Superseded (owner ruling, 2026-12-17)

The owner ruled the measured-quality ranking over-engineered: the default model is just a default. The automatic pick is now one rule in `model_choice.best`, shared by `model_pick.pick` and the upgrade offer: the newest family generation with a version that fits the card, and its largest version that fits. The quality ranking, bounded siblings, reference-test choice and unmeasured-model rule were deleted with their tests, and `model_pick.load` no longer carries quality records. `no_gpu_default` is qwen3.5:9b, the one registry literal; its need is the card size the rule is applied with when no card is read or the card reports 0 GB. Pin and stored-selection precedence are unchanged. The tables above describe the replaced behavior. Picks by card size now: no card 9b (was qwen3:8b), 0 GB 9b (was 4b), 4 GB 4b, 6 GB 9b, 8 GB 9b, 12 GB 9b (was qwen3:14b), 16 GB 9b (was 14b), 24 GB 9b (was 14b).
