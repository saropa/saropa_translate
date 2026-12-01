# saropa_translate

Central translation hub for Saropa projects: one place for engines, settings, prompts,
validators, a translation memory database and reporting, with a background scheduler,
a web dashboard and a VS Code extension.

The hub translates app and extension strings with a local model (through Ollama), and above
all protects what must not change: placeholders, ICU plural and select structure, markup,
code spans and brand names. Every translated value is checked before it is written, and a
damaged value is refused rather than saved.

![The VS Code extension's Audit overview, from test data](docs/images/screen-overview.png)

## Status

In development. Built and tested against fixtures and fake engines: the span model, validators,
adapters, CLI, audit, write path, daemon, engine client and prompts, reports and dashboard, key
store, setup check, key scan, PC profile, English variants and the VS Code extension (workstream
table in `plans/README.md`). Open: runs on real projects, the E1 model benchmark run, and the Dart
translation memory service (only its Python client is built). The VS Code extension packages as an
install file limited to audit reports (`py -3 scripts/build.py package`, see `extension/README.md`).
Start with `docs/README.md`.

## Early test E1: model comparison

The first test compares two local models of the same size: `qwen3.5:9b` at Q4_K_M (4-bit), the
largest dense model that fits fully on an 8 GB graphics card, and **Index-Translate-9B**, the
leading candidate to translate better. Index-Translate-9B is untested here; its quality claims are
the maker's.

The benchmark measures:
- placeholder retention, including token counts and ICU structure;
- readability per language, by blind judging and native spot checks;
- speed;
- graphics memory use and full GPU fit.

Index-Translate-9B wins only if it passes every criterion and has at least 30% fewer wrong rows.
The harness is built (`translate.py bench_run`, tested with fake engines only); no real run has
happened. The test set is `bench/sets/round1.jsonl`.

**Nothing is pulled or run without an explicit go-ahead for that run** (see Safety gates).

## Layout

| Path | Content |
|---|---|
| `scripts/` | Three entry points and a README: `translate.py` (translation tools: validators, engine status, models, bench, `run` translates through the hub engine; numbered menu or `translate.py <command>`) `build.py` (checks, then tests; `package` builds the VS Code install file) and `publish.py` (releases the extension to the VS Code Marketplace and GitHub, from which a workflow publishes to Open VSX; dry run by default) |
| `scripts/.shared/` | Library modules; `commands/` holds the command files, `hooks/` the git hook helpers, `i18n/` the pipeline ported from saropa_lints |
| `extension/` | The VS Code extension (TypeScript) |
| `bench/` | Benchmark test set |
| `tests/` | Golden placeholder corpus and incident fixtures shared by the test suites |
| `API.md` | Developer API: command line, daemon loopback API, the agent (MCP) API and the planned Saropa Suite API for the other Saropa extensions |
| `docs/README.md` | Docs index: hazards, findings, owner requirements, open items |
| `docs/PROVENANCE.md` | Source path, commit and hash of every copied file; unadapted entry points |
| `docs/INTEGRATION_saropa_lints.md` | How saropa_lints would consume the hub |
| `plans/` | Workstream plans and finished items by date (`plans/history/`) |
| `bugs/` | Issue report guide (with the report templates) and the hub's own bug reports |
| `.githooks/` | Commit hooks (`git config core.hooksPath .githooks`) |
| `CHANGELOG.md` | Change history |

Some planning and QA material is kept out of the repository because it describes private
projects (see `docs/README.md`); references to "the plan" point at it.

## Safety gates

- Model start, pull, download and machine-translation runs need
  `SAROPA_TRANSLATE_OWNER_GO=run-it` set for that run only.
- The target project comes from `SAROPA_TRANSLATE_TARGET`; saropa_lints is always refused.
- Tests run with a temporary translation cache (`scripts/.shared/i18n/tests/_isolation.py`) and
  never touch a real cache.

## Running the checks

```
python scripts/build.py full
```

Runs the checks and the Python and extension test suites. The extension needs Node.js and its
`npm` dependencies installed in `extension/`.

## License

See `LICENSE`. CLDR plural data in `scripts/.shared/hub/validate/cldr_plurals.py` is used under the
Unicode License v3; its notice is in that file.
