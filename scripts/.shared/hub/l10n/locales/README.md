# Hub UI catalogs

`<locale>/<area>.json`: one flat JSON object per file, dotted keys to strings, every key prefixed
with the area name (`cli.audit.done` lives in `cli.json`). English (`en/`) is the source and the
per-key fallback. Placeholders are `{name}`.

Each area file belongs to one workstream (WS21 plan, "Owns"): `cli` and `audit` WS07, `report` WS08,
`write` WS09, `engine` WS10, `daemon` WS11, `profile` WS18, `keys` WS20, `setup` WS22, `keyscan`
WS23, `settings` the settings UI plan (`plans/history/2026.11/2026.11.30/settings_ui.md`: labels and (i) explanations of every
setting, keyed by `hub/settings/catalog.py`). WS21 owns this layout, the loader (`scripts/.shared/hub/l10n/`) and the non-English files
written by its translation run.

A new area file also needs a resource entry in this repository's `.saropa-translate/config.yaml` (copy
an existing `hub_<area>` entry), so `audit saropa_translate` covers it; `test_l10n_config.py` fails
until it is there. UI text must not bypass these files: `test_l10n_hardcoded.py` fails on raw text
at a print, help or message call (see `scripts/.shared/hub/l10n/hardcoded.py`).
