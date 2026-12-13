# Region variety files: full or only differences, per format

WS27 Design 7 (`plans/history/2026.12/2026.12.13/ws27_regional_varieties.md`). A region variety such as `pt-PT` or
`fr-CA` is made from its language's base. Its translation file is filled one of two ways, set per
resource as `variety_fallback`:

- `full` (default): every text is in the region file, copies of the base where nothing differs.
  Correct in every format, because the app finds every text in the region file.
- `base` ("Only differences"): the region file holds only the texts that differ from the base. Correct
  only when the app falls back to the base language's file for a text the region file lacks.

Each adapter module carries `variety_fallback_default` (`hub.adapters.base.VARIETY_FALLBACK_FULL`);
`hub/tests/test_adapters_protocol.py` pins it. No adapter models its app's runtime lookup: adapters map
a tag to a file and read and render it. So no format's fallback is proven by the hub's code, and every
adapter defaults to `full`. A project can still pick `base` for a resource when it knows its app.

## Per format (checked in code 2026-12-03)

| Adapter | What the code confirms | Default | Proof needed before defaulting to `base` |
|---|---|---|---|
| `arb` | One file per tag through `pattern` and `file_tags`; `@@locale` checked against the file tag | full | gen-l10n output of a fixture app with a sparse `app_fr_CA.arb` (needs local Flutter) |
| `vscode_l10n_bundle` | One file per tag; no lookup logic | full | VS Code's bundle lookup order for a region tag, and whether it ever asks for pt-PT, fr-CA or es-419 |
| `vscode_nls` | One file per tag; no lookup logic | full | Same as `vscode_l10n_bundle` |
| `vscode_en_json` | One file per tag; no lookup logic | full | Same as `vscode_l10n_bundle` |
| `web_json` | One file per tag; no lookup logic | full | The project's own loader; the user's choice is the only source |
| `static_json` | One file per tag; no lookup logic | full | The project's own loader; the user's choice is the only source |
| `ts_registry` | One registry per tag; no lookup logic | full | The project's own loader; the user's choice is the only source |
| `html_tm` | One translation memory per tag; `ENGLISH_FALLBACK` marks provenance, not a lookup rule | full | The page's loader |

## Moving an adapter to `base`

Only with a recorded proof: the fixture, the command that produced the output, and the output itself,
added under this heading with the adapter's name. Change `variety_fallback_default` and the pinning test
in the same commit. No adapter has been moved.
