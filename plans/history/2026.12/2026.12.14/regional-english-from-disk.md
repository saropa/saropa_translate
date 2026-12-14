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

## Success note (commit 6bed5635)

Adding the found languages removed them from the found list, so the card switched to its normal branch, where the "Added ..." sentence was never drawn. The note and a failure's Open Log now render in both branches through one helper (`foundNoteNodes` in `dashboard/js/screens/tabs/translate.js`, mirrored in `extension/src/screens/tabs/translate.ts`), and the note names languages in plain words ("English (Australia)") instead of tags. A `translate.screen` test covers the success case. The earlier unresolved item (success note not drawn) is closed by this change.

## Set Up This Folder (commit 294a039e)

- New `projconf change --op add-folder-set FOLDER`. Only a folder reported by `ondisk.folder_set` as found and uncovered is accepted; anything else is refused with `projconf.refused.invalid_value` and nothing is written.
- The set takes its file-name shape from the folder's detected set, else from the matching resource's adapter, English file and pattern. No project or folder names are in code.
- The new set reads only the found languages. Every other set without its own language list is given the project's current list first, so the regional files are not also made in its folder.
- The card shows one Set Up This Folder button per uncovered folder. A failure shows what failed, why and what to do, with Open Languages offered only after a failure. One inline Undo takes the save and the change back, newest first.
- Tests: `test_projconf_folder_set` (new), `test_variants_ondisk`, `translate.controller`, `translate.screen`.

## Add-locales fix

- Defect: `projconf add-locales` appended a new language to every resource with its own language list, including the folder set created by add-folder-set, which would have created stray files in the regional folder.
- Fix: a resource may carry `locales_fixed: true` (a hub-owned resource key in `RESOURCE_KEYS`, validated as boolean, kept out of the adapter config, field `Resource.locales_fixed`). add-folder-set sets it on the set it creates, and `_add_locale` skips resources that carry it. The sets narrowed only to keep regional files out still receive the new language.
- Test: `test_added_language_skips_the_folder_set_but_reaches_the_other_sets` in `test_projconf_folder_set`. The contract `docs/contracts/project-config-change.v1.md` documents the marker.

## Review of 2fe04352^..294a039e (medium)

- Findings inside these commits' files: `ondisk.found_regional` keeps one entry per locale tag, so the same tag in two uncovered folders offers a button for the first folder only (the second appears after the first is set up and a re-scan). Left as is; no data is written wrongly.
- Findings in other files of the range (page gate, folder sizes, model-folder wording, per-tab direct ops, helper restart polling) belong to other work and were not changed here.
- The empty-language-list case of add-folder-set is unreachable: a project with no languages fails configuration parsing before the op runs.
- Regional English card warning audit: the attention state (found on disk) carries Add Found Regional English for covered files and Set Up This Folder for each uncovered folder; a failed set-up adds Open Languages and the failure line. No warning lacks a fix.

## Final-tree checks after the add-locales fix

| File | Result |
|---|---|
| `scripts/.shared/hub/tests/test_projconf_folder_set.py` | 7 of 7 pass |
| `scripts/.shared/hub/tests/test_variants_ondisk.py` | 11 of 11 pass |
| `scripts/.shared/hub/tests/test_projconf.py` | 49 of 49 pass |
| `scripts/.shared/hub/tests/test_cli_json_flags.py` | 25 of 25 pass |
| `scripts/.shared/hub/tests/test_variants_generate.py` | 45 of 45 pass |
| `scripts/.shared/hub/tests/test_variants_adapt.py` | 20 of 20 pass |
| `extension/out/test/unit/translate.screen.test.js` | 87 of 87 pass |
| `extension/out/test/unit/translate.controller.test.js` | 136 of 136 pass |
| `scripts/build.py check` | PASS |

`npx tsc -p .` completed without errors before the extension runs.

## Preview change (read-only dry run of Set Up This Folder)

- Goal: show, before Set Up This Folder is clicked, the exact settings lines the change adds and which existing file sets are pinned to their current language list.
- Python: `projconf change --dry-run` (`_change(..., dry_run=True)` in `scripts/.shared/hub/cli/projconf.py`). It runs the same `_apply_op` on the in-memory copy and stops before registration, backup and write; no write lock is taken. The document gains `dry_run: true` and `preview` (`resources_added`, `resources_pinned`, `locales_added`, `lines`), built by `_preview` from the settings before and after, so the preview and the real change share one code path. A refused op is refused exactly as without the flag and carries no `preview`. Contract: `docs/contracts/project-config-change.v1.md`.
- Check: `runTranslateFacts` (`extension/src/checks/kinds/flutter.ts`) runs one dry run per uncovered folder after the regional facts and stores `regional.previews` per folder as `ok` (lines and pinned sets), `refused` (the tool would not set the folder up) or `failed` (no document, with the command's last line). It runs inside the existing check, so the preview refreshes with it and no run bar or log appears.
- Card: each uncovered-folder block holds a closed `Preview change` section between the folder link and the Set Up This Folder button (`folderPreview` in `dashboard/js/screens/tabs/translate.js`; wording in `folderPreviewsOf` in `extension/src/screens/tabs/translate.ts`). An ok preview shows a sentence naming the sets that keep their current languages and the settings lines in a scrollable block; the header pill counts the lines. Without a preview the section's pill reads `No preview` and its body states why and what to do (Refresh at the top of the screen, or Open Languages to add the file set by hand). A host that sends no previews draws the card as before.
- Card states and warnings: found on disk, covered files (Add Found Regional English); found on disk, uncovered folders (Set Up This Folder, with the preview section); after a failed set-up (failure line, Open Languages). The preview section adds no warning; its no-preview text is neutral information that carries its own action in words. No warning on the card lacks a fix.
- Strings: `translate.regional.folder_preview`, `translate.regional.preview_none`, `translate.regional.preview_lines` in `dashboard/strings/translate.en.json`; `projconf.opt.dry_run` in the English hub catalog. Other languages fall back to English until translated.
- Tests: `test_projconf_folder_set` (`FolderSetPreviewTests`: preview content, nothing written or registered, preview equals the real change, refused and covered folders give no preview); extension `translate.controller` (check kind asks one dry run per uncovered folder and shapes ok/refused; the state words each folder's preview) and `translate.screen` (closed sections with lines or reason, button kept, older host unchanged).

## Preview change: bounded cost and review fixes

Review of `03ab1226` (medium) and an inspection of how the per-folder dry runs ran.

### How the dry runs ran before

`folderPreviews` in `extension/src/checks/kinds/flutter.ts` awaited one `projconf change --dry-run` process per uncovered folder, one after another, on every Translate check. Each process loads the whole project settings. The existing per-command check timeout applied to each call, but the number of calls and their total time were unbounded and nothing was reused between checks.

### How the cost is bounded now

- Cap: at most `FOLDER_PREVIEW_MAX` (4) folders are asked per check. A folder past the cap gets the new `skipped` state and a sentence saying that only the first 4 are previewed and to set those up, then Refresh.
- Parallelism: a worker pool of 2 runs the calls; results keep the order the tool listed the folders.
- Timeout: each call goes through `ctx.cli`, so the existing check timeout applies to every dry run.
- Reuse: `regional.previewKey` (project, found files with their covered flag, settings languages) is stored with the previews. When the previous successful check has the same key, its `ok` and `refused` previews are reused and no command runs for them; `failed` and `skipped` folders are asked again. A different key, or a previous check that failed, reuses nothing. The key also holds a 16-character SHA-256 prefix of the text of `<data>/project_configs/<project>.json` and `<project>/.saropa/translate/config.yaml` and `config.json` (an absent file is its own marker), so a settings change that keeps the languages and covered flags re-asks every folder.
- The CLI takes one value per `add-folder-set` call, so a combined dry run is not available; no Python changed.

### Review findings fixed

- A refused dry run always read "no file set can be made from this folder", also when the settings copy was unreadable or changes were not allowed. The refusal's `reason_key` is now kept (`FolderPreviewFact.reason`) and each cause has its own sentence and fix.
- A failed dry run put the command's last line (`exit 2`) into the card sentence. The card now says in plain words that the check did not finish and links the log (`FolderPreviewFact.log`, `logRef`, Open Log button in the dashboard); no command text appears as prose.
- The section header said "No preview" and the body started with "No preview:". The body no longer repeats it.
- Not changed: a dry run without the write lock (`show` already reads the same way and `_change` with `dry_run` registers, backs up and writes nothing); the preview is as of the last check, and Set Up This Folder re-validates the folder against the tool's own scan at click time.

### Warnings on the Preview change section and their fixes

| State | Fix in the same card |
|---|---|
| Refused, no file set can be made or already set up | Sentence: Refresh, or add the file set on Languages |
| Refused, settings copy unreadable | Sentence: repair on Setup > Languages, then Refresh |
| Refused, changes not allowed | Sentence: turn on Allow Changes in Setup > Languages, then Refresh |
| Skipped, past the limit | Sentence: set up the previewed folders first, then Refresh |
| Failed, dry run gave no answer | Sentence plus Open Log; Refresh to try again |

### Tests

| File | Result |
|---|---|
| `scripts/.shared/hub/tests/test_projconf_folder_set.py` | 12 of 12 pass |
| `scripts/.shared/hub/tests/test_projconf.py` | 49 of 49 pass |
| `scripts/.shared/hub/tests/test_variants_ondisk.py` | 11 of 11 pass |
| `extension/out/test/unit/translate.controller.test.js` | 141 of 141 pass (cap and pool size, reuse and re-ask, re-ask after a settings text change) |
| `extension/out/test/unit/translate.screen.test.js` | 94 of 94 pass |
| `extension/out/test/unit/contract.test.js` | 13 of 13 pass |
| `extension/out/test/unit/settingsMarks.test.js` | 5 of 5 pass |
| `scripts/build.py check` | PASS |

### Localization inventory

`contract.test.js` requires every `t()` text to be in `extension/l10n/bundle.l10n.json` and no stale entry. Five preview sentences were missing and three replaced entries were stale; the bundle was regenerated with `node tools/l10n.js` (English only, other locales untouched).

## Same language in two uncovered folders

Defect: `ondisk.found_regional` kept one entry per locale tag, so a regional locale present in two folders no resource reads (for example `en-GB` in both) was reported for the first folder only, and the card offered Set Up This Folder for that folder alone. A configured tag was also dropped whatever its folder, so after the first folder was set up the second folder of the same language disappeared from the scan.

Change:

- The scan keys findings by (language, folder). The same language in two folders is two `found_on_disk` rows; the JSON shape is unchanged (additive, existing consumers read the same fields).
- A language already in the settings is a finding only for a folder that no resource reads (no resource pattern folder, no resource English file). A configured language in a folder a resource reads is not reported.
- `add-folder-set` is unchanged in validation: it accepts a folder the scan reports as uncovered, and the project's language list takes a tag only when it is not already present (case and separator folded), so setting up a second folder for a listed language leaves one entry.
- The Translate card builds one block per uncovered folder with its own Set Up This Folder button and preview, in the found card and, when the language is already in the settings, in the normal regional card (which then raises attention, the button being its fix). Languages in a block are listed once; Add Found Regional English sends each covered language once.

Tests: `test_variants_ondisk` 14 of 14, `test_projconf_folder_set` 13 of 13, `test_projconf` 49 of 49, `test_cli_json_flags` 25 of 25, `translate.screen` 100 of 100, `translate.controller` 142 of 142, `scripts/build.py check` PASS.
