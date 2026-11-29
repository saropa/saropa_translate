# saropa_translate

Central translation hub for Saropa projects: one place for engines, settings, prompts,
validators, a translation memory database and reporting, with a background scheduler,
a web dashboard and a VS Code extension planned.

## Status

Proposed. Nothing is built. Local repository only.
Read the standing rules at the top of the plan before any translation run in any project.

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
| `CHANGELOG.md` | Change history |
