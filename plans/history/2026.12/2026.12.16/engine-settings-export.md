# Engine settings export

Setup > Engine has an Export Settings button that runs `translate.py engines export-settings` and saves every engine setting to one JSON file under `<hub root>/exports`, with no secrets. On success the card names the file and a toast offers Copy Path and Copy JSON.

## What changed (commit d2103e31)
- Hub: `hub/engines/settings_export.py` builds the document (engine settings with defaults, saved engine block, model selection, per-language models, key presence only), redacts secret-looking field names, and writes a new timestamped file atomically. `cli/engines.py` adds the `export-settings` action; damaged-settings and write failures say what failed and what to do. Strings in `hub/l10n/locales/en/engines.json`.
- Extension: `screens/tabs/enginesExport.ts` (busy flag, outcome, failure kept in the card with Open Log), wiring in `engines.ts`, `tab.ts` (`exportedFile`), `screenPanel.ts`, `extension.ts` (non-modal toast), `inventory.ts` and `CONTROLS` (`engines.export_settings`), l10n bundle.
- Dashboard: `exportCard` in `dashboard/js/screens/tabs/engines.js`, strings in `dashboard/strings/engines.en.json`.

## Review findings
- Redaction gap (fixed): the secret-name pattern missed `private_key`, `access_key`, `bearer` and a bare `key` / `key_id`. Pattern extended in `settings_export.py`; a bare `key` matches only as a whole word between separators, so `keep_alive` is kept. Test added.
- Current engine settings contain no secret-named fields (checked against `hub/engines/settings.py`); keys list carries `engine_id` and `status` only.
- Warnings on the touched card: none. Failure sentences each carry their fix (press Export Settings again, free space or allow writing, repair or restore the damaged file) and the card offers Open Log; the Copy JSON read failure toast says to open the file and copy by hand. Other Engine screen warnings are unchanged by the commit.
- Error-in-card rule met (failures render in the Export card, role alert; the toast is success-only plus the read-failure notice). No modals. Comments explain why. Strings are l10n keys (dashboard, hub) and `t()` (extension); literals defined once (`EXPORT_ANCHOR`, `EXPORT_OPS`, `EXPORTS_FOLDER`, `SCHEMA`).
- Observation: the card has no section heading while neighboring parts are sections; left as built.

## Test audit
Grepped the Python test folders and `extension/test` for the changed symbols and strings. Covering files: hub `test_engines_export_settings.py`, extension `engines.export.test.ts`, `inventory.test.ts`, `strings.keys.test.ts`, `engines.controller.test.ts`. No broken assertions found.

## Tests run
- `test_engines_export_settings` (isolated, one process): 3 tests, OK.
- `npx tsc -p .` in `extension/`: exit 0.
- `node --test out/test/unit/engines.export.test.js`: 8 pass, 0 fail.
- `inventory.test.js`: 21 pass. `strings.keys.test.js`: 1 pass. `engines.controller.test.js`: 95 pass.
- `scripts/build.py check`: PASS (syntax, US spelling, changelog).

## Unverified
- The dashboard card rendering and the VS Code toast in a live window (no UI run).
- `engines export-settings` CLI error paths (damaged settings, unwritable folder) have no automated test.
- CHANGELOG not edited for the redaction fix (same unreleased feature).
