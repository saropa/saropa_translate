# Finish report: project language settings, varieties and bulk US spelling lists

Two defects were found in the US spelling list box on Overview: a single phrase containing a comma was split into several phrases, and a refused paste was erased by a later unrelated save in the same row. Both were fixed in dashboard/js/screens/tabs/overview.js.

## Scope

Commit ca0e59e: tick-box language varieties (D9), paste/import/filter/paging for US spelling texts and phrases (D10, D11), the `add-keep-many` and `add-phrase-many` operations in `scripts/.shared/hub/cli/projconf.py`, and an Allow Changes button on the held-copy note.

## Review findings

| Severity | Finding | Outcome |
|---|---|---|
| Important | D11 phrase with a comma sent as a list and split on commas | Fixed: D11 becomes a list only on a line break; D10 keeps comma splitting |
| Important | `ui.sent` stayed set after a refused send, so a later save cleared the unsent draft | Fixed: any settled outcome clears `sent`; only `saved` clears the draft |
| Nit | A .csv row such as `colour,color` is stored whole (one entry per line) | Open |
| Nit | stdin decoded with `errors="replace"`, so U+FFFD entries count as added | Open |
| Nit | A stored custom `language_names` value shows nothing ticked and is replaced on the next tick | Open |
| Nit | `listUi` is keyed by row id only, so an unsent paste carries over between projects | Open |

## Tests

- `python -m pytest scripts/.shared/hub/tests/test_projconf.py test_cli_projects.py test_contract_fixtures.py test_l10n_picker.py`: 62 passed, 379 subtests passed.
- Extension unit tests (`node --test out/test/unit/*.test.js`): 1300 passed, 1 failed (`style.guards` "new manifest strings use plain words" on `tool.openFinding.param.*`).
- The style.guards failure also occurs on the parent of ca0e59e (1 failed of 12 in that file); the strings come from commit 02477f1, an ancestor. Unrelated to ca0e59e.
- `test_available_matches_the_fixture` fails on the parent of ca0e59e and passes on ca0e59e: the commit updated the fixture.
- `npm test` stops at `tsc` on a type error in `engines.screen.test.ts` line 413 (`models` vs `engines`), a file ca0e59e does not touch. Tests were run from the emitted output.
- No assertion pinned the old dropdown, single add box or Not set behavior.
- No overview.js test exists; the two fixes are unverified by automated tests.

## Extension l10n

`node tools/l10n.js --check`: bundle up to date, 0 missing.

## Tracking

- CHANGELOG: single open section 0.2.6, each `###` group once, one-line bullets; one Fixed bullet added for the two fixes.
- UI guide 7.11: the held-copy note is yellow only while the Allow Changes button is drawn in the section; read-only or unknown approval renders neutral. Refused rows show their own outcome in the row. No warning on the touched screen lacks a fix.
