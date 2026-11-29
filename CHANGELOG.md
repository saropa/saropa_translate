# Changelog

## Unreleased

- Created the repository and moved the translation hub plan here from saropa_lints.
- Rewrote the plan in depth: placeholder preservation first (every form found, each existing technique with file and line, one span model, raw/tag/sentinel and structured-output modes made testable in the benchmark, multiset parity, ICU, retry ladder, write and commit gates, manual-fix validation, golden corpus from real corrupted values, per-project damage counts and repair list); native readability; model selection and VRAM budget for the 8 GB GPU with verified Ollama settings; background operation; migration phases; decisions D1-D27.
- Added sections on a Drift translation memory database, corruption handling policy, timing and overnight runs, and quality reports with a web dashboard.
- Made the qwen3.5:9b versus Index-Translate-9B comparison a named early test (E1) at the top of the plan and in the README, with phases E1a (harness) and E1b (run) ahead of model-dependent work.
- Added `plans/SCRIPT_INVENTORY.md`: 846 translation scripts in `d:\src` (33 not in the earlier inventories) and 279 throwaway scripts in `D:\tmp`, one row each.
