# saropa_translate

Central translation hub for Saropa projects: one place for engines, settings, prompts,
validators, a translation memory database and reporting, with a background scheduler,
a web dashboard and a VS Code extension.

## Status

In development. Built in the cloud against fixtures and fakes: the span model, validators, adapters,
CLI, audit, write path, daemon, engine client and prompts, reports and dashboard, key store, setup
check, key scan, PC profile, English variants and the VS Code extension (workstream table in
`plans/README.md`). Open: the runs on this PC and on real projects (`bugs/human/`), the E1
benchmark run, and the Dart translation memory service (only its Python client is built). The VS Code
extension packages as a private install file limited to audit reports
(`py -3 scripts/build.py package`, `extension/README.md`). Private GitHub repository; a public
release is planned later (WS19). Start with `docs/README.md`. Read the standing rules at the top of
the plan before any translation run in any project.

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
rows. The benchmark harness is built (`translate.py bench_run`, fake-engine tests only); no real
run has happened. The model tag must also be verified first.

**Nothing is pulled or run without the owner saying "run it".** Details are in
"EARLY TEST E1" near the top of `plans/PLAN_translation_hub.md`.

## Layout

| Path | Content |
|---|---|
| `plans/PLAN_translation_hub.md` | The plan (tracked): placeholder preservation, native readability, model and memory selection, background operation, translation memory (Drift), corruption handling, timing and overnight runs, reports and dashboard, migration, decisions |
| `plans/SCRIPT_INVENTORY.md` | Every translation script found across `d:\src` (846) and `D:\tmp` (279), one row each, with method and exclusions (tracked) |
| `research/` | Research notes, inventories, benchmark script and results, cache backups (git-ignored, this machine only) |
| `scripts/` | Two entry points and a README: `translate.py` (translation tools: validators, engine status, models, bench, `run` translates through the hub engine; numbered menu or `translate.py <command>`) and `build.py` (checks, then tests; `package` builds the VS Code install file) |
| `scripts/.shared/` | Library modules; `commands/` holds the command files, `hooks/` the git hook helpers, `i18n/` the pipeline ported from saropa_lints |
| `API.md` | Developer API: command line, daemon loopback API, the planned agent (MCP) API and the planned Saropa Suite API for the other Saropa extensions |
| `docs/README.md` | Docs index: hazards, findings, damage counts, owner requirements, open items |
| `docs/PROVENANCE.md` | Source path, commit and hash of every copied file; unadapted entry points |
| `docs/INTEGRATION_saropa_lints.md` | How saropa_lints would consume the hub; no lints change needed now |
| `bugs/` | Issue report guide (with the report templates) and the hub's own bug reports; project translation reports in `bugs/qa_queue/` (status list in `plans/README.md`) |
| `plans/history/` | Finished items by date, including saropa_lints translation history |
| `.githooks/` | Commit hooks (`git config core.hooksPath .githooks`) |
| `CHANGELOG.md` | Change history |

## Safety gates

- Model start, pull, download and MT runs need `SAROPA_TRANSLATE_OWNER_GO=run-it`
  for that run (the owner's "run it").
- The target comes from `SAROPA_TRANSLATE_TARGET`; saropa_lints is always refused.
- Tests run with a temporary MT cache (`scripts/.shared/i18n/tests/_isolation.py`). Last recorded
  full build: 2026-11-29, Windows, Python 3.14: 2007 Python tests ran, none failed, 11 skipped;
  extension 125 tests, all passed.
