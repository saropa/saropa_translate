# Changelog

## Unreleased

- Created the repository and moved the translation hub plan here from saropa_lints.
- Rewrote the plan in depth: placeholder preservation first (every form found, each existing technique with file and line, one span model, raw/tag/sentinel and structured-output modes made testable in the benchmark, multiset parity, ICU, retry ladder, write and commit gates, manual-fix validation, golden corpus from real corrupted values, per-project damage counts and repair list); native readability; model selection and VRAM budget for the 8 GB GPU with verified Ollama settings; background operation; migration phases; decisions D1-D27.
- Added sections on a Drift translation memory database, corruption handling policy, timing and overnight runs, and quality reports with a web dashboard.
- Made the qwen3.5:9b versus Index-Translate-9B comparison a named early test (E1) at the top of the plan and in the README, with phases E1a (harness) and E1b (run) ahead of model-dependent work.
- Added `plans/SCRIPT_INVENTORY.md`: 846 translation scripts in `d:\src` (33 not in the earlier inventories) and 279 throwaway scripts in `D:\tmp`, one row each.
- Ported the saropa_lints translation pipeline (engines, MT fallback, validators, curated dictionaries, 20 test files) into `scripts/.shared/i18n` from commit 77846a46e; translation entry points stay disabled until adapted. Provenance is in `docs/PROVENANCE.md`.
- Added path and run gates: a configured target, saropa_lints refused as target, and the owner's per-run go-ahead for any model or MT action.
- Added process-wide cache isolation for the translation tests.
- Added `.gitignore` rules that keep AI-agent material out of git, plus commit hooks that reject AI attribution and block force-added agent files.
- Added `scripts/check.py`, `scripts/test.py`, contributing, security, license, code of conduct, issue templates, the bug guide and template, and saropa_lints translation plans with their original dates.
- Added `docs/` index with hazards and safety rules, research findings, damaged-catalog counts with their method, owner requirements mapped to the plan, and open items (unverified facts, decisions D1-D34); README layout and safety gates updated.
- Matched the plan's layout and harness paths to the `scripts/` plus `scripts/.shared/` convention (decision D29), updated its status line and the docs that cite them, and listed the open `adapters` and `report` name collisions.
- Recorded owner rulings in the plan and docs: take over every project's translation scripts and workflows and check their configuration; bugs tracked and QA managed here (filing mechanism open, D35); job control reshapes D1; D3 and D4 decided.
- Fixed unsafe ported Qwen process tests: the POSIX kill tests now mock every OS call (one could signal a real process on Windows), and the port-conflict tests no longer launch `nvidia-smi`.
- Recorded owner rulings: bug filing is master and stub (D35, D22); an owner-queued or scheduled job is the go-ahead (D1), with required job controls, alerts and logging; other projects are edited only after their migration is approved; no new NLLB runs (D4); hub auto-commit off (D6); blind judge plus native speakers (D13); bad translations are removed and re-queued (D14); staged-check hook during migration (D18); ported test results recorded (D34).
- Fixed an order-dependent assertion in the prefetch progress test: parallel translation reports completions in arbitrary order, so the test now checks that each pending string is reported exactly once without requiring submission order; the monotonic `done` count is still asserted.
- Recorded owner rulings: the benchmark may go ahead before the cache-loss fixes, without approving any run (D15); thresholds accepted for round 1 (D17); the Hy-MT2 license is to be read first (D12, open).
- Recorded that round 1 downloads only Index-Translate-9B and the owner starts benchmark runs (D11), and that the Hy-MT2 license read from Hugging Face conflicts with the plan's earlier EU-exclusion statement (D12, open).
- Recorded owner requirements in the plan and docs: the app handles model licenses, prefers engines accordingly, shows a table and lets users choose model and version (D12, decided); drive profiling chooses where engines run and where cache and similar data are kept.
