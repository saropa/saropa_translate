# First real model runs: each waits for "run it"

Status: Open. Created 2026-12-13 from the plans that were archived that day; each plan's code is built
and tested with fake engines only.

Why: contributor rule 1.1 allows no translation, model run, pull or download without the owner saying
"run it" for that specific run, so no agent can start these on its own. Until one of them runs, no real
translation through the hub is recorded, and decisions D7 (default model) and D8 stay open.

How: the owner says "run it" for one item (or queues the job from the extension, which counts as the
go-ahead under ruling D1). The agent on the PC then runs it, checks the result and records it here.

Where to record: under the item, with the date, the command, the counts and any hard finding. Move this
file to `plans/history/` when every item is recorded.

## Items

1. **Pilot run** (WS10 task 7, `plans/history/2026.12/2026.12.13/ws10_engine_prompts.md`): translate
   saropa_workspace into 2 locales through `translate.py run`. Expected: zero hard findings written;
   the owner reviews a sample of the written values.
2. **The hub's own French catalogs** (WS21 task 5): run the French translation of this repository's own
   UI catalogs, then review. Expected: every value passes every hard check; quality levels recorded
   (contract C12). Never edit the US English source catalogs.
3. **Rule-made English variants, first run** (WS24 task 5): `translate.py variants <project> --dry-run`,
   review, then the real run on one project (en-GB first). No model is used by the rules themselves.
4. **Regional varieties, first run** (WS27 task 14): on one project, `variety_preview`, then the rules,
   then the adapt pass on a small sample. Open items 1, 4 and 6 of
   `plans/history/2026.12/2026.12.13/ws27_regional_varieties.md` (word lists and Qwen quality for the new
   tags are unverified) are judged on this run.
5. **Benchmark round 2 and decisions D7, D8** (WS15 task 9): round 1 is in `docs/MEASURED_QUALITY.md`.
   Run round 2 from the command the bench tools print, blind export, judge, report against the E1 pass
   criteria, then decide D7 and D8.
6. **Engine upgrade, first trial** (`plans/history/2026.12/2026.12.13/engine_upgrade.md`): the first
   real model trial and download from Setup > Engines (owner click). Also step B4: prove once that the
   registry hash equals the local digest of one installed model (network only, no model run); until
   then `digest_check.proven` stays false and the same-tag newer-build check stays off.
7. **Qwen4-35B-A3B on 8 GB**: steps in `QWEN4_LLAMACPP_8GB_PC_CHECKS.md` (this folder).
