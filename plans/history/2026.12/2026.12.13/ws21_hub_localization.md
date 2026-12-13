# WS21: Localize the hub itself (first project: this one, French first)

> **Archived 2026-12-13.** Tasks 1-4 done; Windows UI language verified on the owner's PC. Remaining model run is in `bugs/human/FIRST_REAL_MODEL_RUNS.md`.

Status: tasks 1-4 done (2026-11-29); task 5 LOCAL. Starts with the first user-facing string (wave 2) and runs alongside every UI
workstream. Mode: CLOUD for catalogs, loaders and checks; the French translation run is LOCAL (an
owner-queued job or the owner's "run it"). Branch: `ws21-l10n`. Owner ruling R29.

## Goal

The first project the hub translates is this project's own UI. Every user-facing string in the Python
CLI, the web pages and the VS Code extension lives in a catalog from the start; no hard-coded UI text.
One language first: French. Languages are never fixed in code: the language list comes from settings
(C15), and a language picker is part of the configuration screens.

## Rulings that bind it

R29 (above). Contributor rules 4.7 (no first-person voice; strings through `l10n()` or a catalog). The
French run follows contributor rule 1 and D1. The hub's own catalogs go through the same validators
(C2), write path (C6) and quality levels (C12) as any other project.

## Proposal: one approach per part (owner may change it)

| Part | Proposal | Why |
|---|---|---|
| Python CLI and library messages | JSON catalogs under `scripts/.shared/hub/l10n/locales/<locale>/`, keyed by dotted ids, loaded by a small `t(key, **params)` helper with `{name}` placeholders; English fallback per key; locale from settings (C15), then `SAROPA_TRANSLATE_LOCALE`, then the OS locale | Same placeholder form the hub's own parser and validators handle (`{name}`); no new dependency (gettext would need `.po` tooling); one format the hub's `vscode_en_json` adapter already reads |
| Web pages (`dashboard/`, WS08) | `dashboard/strings.<locale>.json`, keyed ids, loaded by `data.js`; same placeholder form | One catalog for the browser and the webview |
| VS Code extension (WS13) | `vscode.l10n` with `l10n/bundle.l10n.<locale>.json` and `package.nls.<locale>.json` | VS Code's built-in mechanism; the hub already has adapters for both formats |

A check (task 4) fails the test suite when a user-facing string is passed to `print`, an exception
shown to the user, an HTML template or an extension message without going through the catalog.

## Owns

- `scripts/.shared/hub/l10n/` (new: `t()` helper, locale resolution, catalog layout; area files are
  owned as listed below)
- `.saropa-translate/config.yaml` of this repository (the hub as its own first consumer)
- `scripts/.shared/hub/tests/test_l10n_*.py`
- `changelog.d/ws21.md`

Python catalogs are split by area so no two workstreams edit one file:
`scripts/.shared/hub/l10n/locales/<locale>/<area>.json`, where each area file is owned by its
workstream (`cli` and `audit` WS07, `report` WS08, `write` WS09, `engine` WS10, `daemon` WS11,
`profile` WS18, `keys` WS20, `setup` WS22, `keyscan` WS23); keys are prefixed with the area. This
workstream owns the folder layout, `fr` files after the French run, and the loader. Dashboard strings
live in WS08's files, extension strings in WS13's.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | `t()` helper, locale resolution, English fallback per key, missing-key report | CLOUD | Tests: French value used when present, English when absent, placeholder parity enforced by C2 validators |
| 2 | This repository's `.saropa-translate/config.yaml` naming the three catalog sets and target locales from settings (default list: `fr`) | CLOUD | `audit` of this repo runs on the fixture of its own catalogs |
| 3 | Language picker contract for WS08 and WS13: `settings.shared.languages` (list, default `["fr"]`) and `settings.ui_locale` (default: OS locale if a catalog exists, else English) | CLOUD | C15 fixture with the fields; no language list in code (grep test) |
| 4 | Hard-coded UI text check over `hub/`, `dashboard/`, `extension/` | CLOUD | Fixture module with a raw user-facing string fails the check |
| 5 | French run for the hub's own catalogs, then review | LOCAL | Owner queues the job (D1) or says "run it"; values pass every hard check; quality levels recorded (C12) |

## Dependencies and parallelism

Task 1 should land before other UI workstreams write user-facing strings (WS07, WS08, WS13, WS20, WS22,
WS23). Task 5 needs WS09 and WS10.

## Open items

None that are user choices: the language list and UI language are user settings with the defaults
above. Design open: the proposal table, for the owner to confirm.

## Status log

(Contributor appends dated lines here.)

- 2026-11-29: Task 1 done (cloud). `scripts/.shared/hub/l10n/` (`t()`, `Localizer`, `resolve`,
  `catalog`, `compare_catalogs`) and `test_l10n_t.py` (23 tests), `test_l10n_resolve.py` (12 tests).
  Evidence, Python 3.13.18 on Linux: `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/test.py tooling
  bench hub models`: tooling 23, bench 37, hub 407, models 24, 0 failures; `python3 -B
  scripts/check.py` passed. Unverified: the Windows UI language lookup (`GetUserDefaultUILanguage`
  through `locale.windows_locale`), tested only with the call mocked (LOCAL-VERIFY).

- 2026-11-29: Tasks 2-4 done (cloud). Task 2: `.saropa-translate/config.yaml` (JSON content, as
  WS07 reads it) with one `vscode_en_json` resource per hub area file (seven) plus the WS08 dashboard catalog (`web_json`), profile `generic`, locales
  `["fr"]`; `test_l10n_config.py` (7 tests) audits a temp copy of it. Task 3: `hub.l10n.picker`
  (`language_picker`, `change_request`, schema `language-picker.v1`) over WS07's C15 fields
  `ui_locale` and `shared.languages`; `test_l10n_picker.py` (10 tests) with the C15 fixture
  `fixtures/l10n/settings_shared.json` and the no-language-list scan. Task 4: `hub.l10n.hardcoded`
  and `hardcoded_baseline.json` (61 entries); `test_l10n_hardcoded.py` (10 tests). Evidence, Python
  3.13.18 on Linux: `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build.py test tooling bench hub
  models`: tooling 48, bench 37, hub 710 (60 files), models 24, 0 failures; `python3 -B
  scripts/build.py check` passed.
- 2026-11-30: checked against the code on `build/plans` (suites not re-run, so whether the task 4 check
  passes today is unverified). Tasks 1-4 are present; `config.yaml` now lists the hub area catalogs, the
  dashboard set and both extension sets. Gap: the screen fragments `dashboard/strings/<area>.en.json`
  (10 files) are not listed in `.saropa-translate/config.yaml`, so a run would not translate them. The
  hard-coded baseline still holds the `models_cli.py` and `storage.py` strings. Task 5 (French run)
  stays open: no `fr` catalog, needs the owner's run.
- 2026-11-30: on `main` (2134ff5, 63d5a28) the 10 screen fragments are listed in
  `.saropa-translate/config.yaml` and the hard-coded baseline is empty. This supersedes both gaps above.

## Language picker contract (task 3, for WS08 and WS13)

A screen reads `hub.settings.view()`, passes it to `hub.l10n.language_picker(view)` and shows two
pickers. `ui_locale`: choices are `ui_locale.choices` (English first, then every catalog folder)
plus "follow the system" (null; `follows_system` true); `effective` is the catalog in use now.
`shared.languages`: a list of target tags (default `["fr"]`, English refused). A change is sent as
`hub.settings.apply_change(hub.l10n.picker.change_request(path, value, reason), actor=...)`; the
library validates and records history. No screen keeps its own language list.

## Open items found

- The C15 settings code (WS07) is not merged, so `t()` takes `settings.ui_locale` as an argument
  (`configure(settings_locale=...)`); WS07 calls it once the settings are read.
- `locales/` holds only a README: area files are created by their owning workstreams (WS07, WS08,
  ...). The catalogs use span profile `generic`; a dedicated `hub_l10n` profile would need WS02.
- The extension (WS13, `package.nls.json`, `l10n/bundle.l10n.json`) catalog sets are not in
  `config.yaml` yet: their files do not exist and the audit stops on a missing English file.
  `test_l10n_config.py` fails once one exists without an entry, so WS13 adds its entry in its PR
  (an edit to a WS21 file the owner may want to allow). The dashboard set (WS08) and the `report`
  and `write` areas are listed, added after WS08 and WS09 merged.
- Hard-coded UI text that predates the catalogs: 41 strings in `hub/models/models_cli.py` (WS17) and
  20 in `hub/storage.py` (WS18), listed in `hub/l10n/hardcoded_baseline.json`. Their owners move
  them into `model` and `profile` area files and delete the baseline lines.
- The check does not look at raised exception messages: they are details wrapped by a catalog
  template (`audit.error.config` with `detail=`). Whether those details need catalogs too is for
  the owner.
- HTML convention proposed for WS08: an element with `data-l10n="<key>"` (and
  `data-l10n-<attr>="<key>"` for an attribute) is filled from the catalog, so the check skips it.
