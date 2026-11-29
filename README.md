# saropa_translate

Central translation hub for Saropa projects: one place for engines, settings, prompts,
validators, a translation memory database and reporting, with a background scheduler,
a web dashboard and a VS Code extension planned.

## Status

Proposed. The hub itself is not built. The saropa_lints translation pipeline is ported into
`scripts/.shared/i18n` with its translation entry points disabled until adapted. Local
repository only.
Start with `docs/README.md`. Read the standing rules at the top of the plan before any
translation run in any project.

## Early test E1: model comparison (first test of the project)

`qwen3.5:9b` at Q4_K_M (4-bit) is installed and is the largest dense model that fits fully
on this PC's 8 GB GPU (5.5 GB loaded, 100% on GPU, measured). **Index-Translate-9B** has the
same size and is the leading candidate to be better. It is **untested here**: its quality
claims are the maker's.

A benchmark decides between them before any design choice that depends on the model. It
measures:
- placeholder retention, including token counts and ICU structure;
- readability per language, by blind judging and native spot checks;
- speed;
- VRAM and full GPU fit.

Index-Translate-9B wins only if it passes every criterion and has at least 30% fewer wrong
rows. The benchmark harness is **not built yet**: the existing Qwen script forces the Qwen
prompt and cannot test it fairly. The model tag must also be verified first.

**Nothing is pulled or run without the owner saying "run it".** Details are in
"EARLY TEST E1" near the top of `plans/PLAN_translation_hub.md`.

## Layout

| Path | Content |
|---|---|
| `plans/PLAN_translation_hub.md` | The plan (tracked): placeholder preservation, native readability, model and memory selection, background operation, translation memory (Drift), corruption handling, timing and overnight runs, reports and dashboard, migration, decisions |
| `plans/SCRIPT_INVENTORY.md` | Every translation script found across `d:\src` (846) and `D:\tmp` (279), one row each, with method and exclusions (tracked) |
| `research/` | Research notes, inventories, benchmark script and results, cache backups (git-ignored, this machine only) |
| `scripts/` | Entry points (`check.py`, `test.py`, validators, `translate.py` disabled) |
| `scripts/.shared/` | Library modules; `i18n/` is the pipeline ported from saropa_lints |
| `docs/README.md` | Docs index: hazards, findings, damage counts, owner requirements, open items |
| `docs/PROVENANCE.md` | Source path, commit and hash of every copied file; unadapted entry points |
| `docs/INTEGRATION_saropa_lints.md` | How saropa_lints would consume the hub; no lints change needed now |
| `bugs/` | Issue report guide and bug report template |
| `plans/history/` | Finished items by date, including saropa_lints translation history |
| `.githooks/` | Commit hooks (`git config core.hooksPath .githooks`) |
| `CHANGELOG.md` | Change history |

## Safety gates

- Model start, pull, download and MT runs need `SAROPA_TRANSLATE_OWNER_GO=run-it`
  for that run (the owner's "run it").
- The target comes from `SAROPA_TRANSLATE_TARGET`; saropa_lints is always refused.
- Tests run with a temporary MT cache (`scripts/.shared/i18n/tests/_isolation.py`). Last
  recorded run (commit `4ab17f7`): tooling 22/22 passed; i18n 256 ran, 247 passed, 1 failed,
  3 errors, 5 skipped.
