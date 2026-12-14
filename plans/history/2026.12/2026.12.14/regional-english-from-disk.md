# Regional English found on disk

The Regional English card on the Translate tab decided from the settings' `locales` alone, so a project whose regional English files (for example en-GB) existed in a folder the settings never named read as "Not set up", with no way forward from that card. The card now scans the project's own files and reports what it finds, with its fix beside the warning.

Range: `b05e4fb3..2fe04352`, plus the review fixes listed below.

## What changed

- `hub/variants/ondisk.py` (new): `found_regional(root, config)` returns the rule-made English locales whose files exist on disk but are not in `config.locales`. Two generic passes, no project, folder or file-prefix literals: folders holding files shaped like a configured resource's language files, and the catalog sets `project_config.detect` finds. Vendored, example and build folders are skipped. Empty when regional English is turned off.
- `hub/cli/variants.py`: `variants-dry.v1` gains the additive `found_on_disk` list (`locale`, `source`, `folder`, `covered`); `docs/contracts/variants-dry.v1.md` documents it.
- `extension/src/checks/kinds/flutter.ts`: `RegionalFacts.found`, read defensively (malformed rows dropped, absent from an older tool).
- `extension/src/screens/tabs/translate.ts` and `dashboard/js/screens/tabs/translate.js`: the card reads "Found on disk, not set up" and carries the fix; `addFoundRegional` adds the covered locales through `projconf change --op add-locales` and saves the project settings when the change needs a save.

## Warnings on the Regional English card and their fixes (UI_STYLE_GUIDE 7.11)

| Warning | Fix in the same card |
|---|---|
| Found on disk, not set up (files in a folder a settings resource reads) | Add Found Regional English |
| Found on disk, not set up (folder no resource covers) | Sentence naming the folder and saying to add its English file as a file set on Setup > Languages, plus Open Languages |
| Last add failed (problem note) | The tool's reason in plain words, and Open Log when a log exists |
| Stale button (nothing waiting) | The note says the screen is read again; the check re-runs |

No warning on the card lacks a fix.

## Review findings fixed

- `ondisk.py`: a file matching one resource's name shape inside another resource's folder was marked covered, so Add Found Regional English could be offered for a folder no resource reads. Covered now requires the matching pattern's own folder; a covered finding replaces an uncovered duplicate of the same locale. Test added.
- `ondisk.py`: unused `covered_folders` removed.
- `translate.ts`: `addFoundRegional` left `regionalFoundBusy` set if a run threw, disabling the button permanently; the run section is now in `try/finally`. The redundant `failure = null` on the cancel path was removed.

## Tests (focused, one process per file)

| File | Result |
|---|---|
| `scripts/.shared/hub/tests/test_variants_ondisk.py` | 8 of 8 pass |
| `scripts/.shared/hub/tests/test_cli_json_flags.py` | 25 of 25 pass |
| `scripts/.shared/hub/tests/test_variants_adapt.py` | 20 of 20 pass |
| `scripts/.shared/hub/tests/test_variants_generate.py` | 45 of 45 pass |
| `extension/out/test/unit/translate.screen.test.js` | 86 of 86 pass |
| `extension/out/test/unit/translate.controller.test.js` | 132 of 132 pass |
| both extension files in one `node --test` call | 218 of 218 pass |
| `scripts/build.py check` | PASS (syntax, US spelling, changelog) |

`npx tsc -p .` in `extension/` completed without errors. The test audit over the hub, i18n, bench, daemon and extension test folders found no other test asserting `found_on_disk`, `ondisk`, `found_regional` or the `variants-dry` document shape beyond the files above; the two `variants-dry` fixtures gained `"found_on_disk": []` and `test_cli_json_flags` compares against them.

## Combined-run failures

An earlier combined run of the two extension test files showed 4 failures in the Adapt and Translate Again tests. After the compile above, the same combined call passes 218 of 218. `node --test` runs each file in its own process, so one file cannot affect the other; the earlier failures came from the compiled `out/` state at that moment (the Adapt and Translate Again tests assert the direct-question behavior from the "first click acts at once" work, which was being compiled while the run took place), not from this change. No fix was needed.

## Language gap note

New dashboard strings exist in English only: `translate.regional.word_found`, `found_covered`, `add_found`, `found_loose`, `found_loose_fix`, `open_languages` in `dashboard/strings/translate.en.json`, and the new extension notes ("Adding {languages}", "Saving the project's languages", "Added {languages}. Regional English now follows the spelling rules for them.", and the two failure sentences and the stale-button sentence). French and Arabic fall back to English until the strings are translated. No translation was run.

## Unresolved

- A successful add shows no note in the card: the added files leave `found`, the card switches to its normal branch, and the success note is not drawn there. The change itself is visible (the languages appear), so the click is not silent, but the note is dead for the success case.
