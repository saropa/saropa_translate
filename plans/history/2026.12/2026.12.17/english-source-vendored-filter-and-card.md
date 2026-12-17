# English source candidates: vendored-folder filter and "Two sets" card

English files inside vendored folders (dependency_overrides, example, build) were offered as a second English source, so a project with one real set showed the "Two sets of English files" warning. The card also guessed ("likely") and offered Use This File on the row already in use.

## Changes

- `scripts/.shared/hub/cli/projconf.py`: `_candidates` drops sources where `vendored.vendored_part` is set (single folder list in project_config.vendored); each candidate carries `reason` ("settings" or "languages" for the one in use, empty otherwise).
- `dashboard/js/screens/tabs/overview.js`, `dashboard/strings/overview.en.json`: the card states why the marked file is in use; Use This File appears only on the other file.
- `extension/src/checks/types.ts`, `extension/src/screens/tabs/overview.ts`: candidate type gains optional `reason`.
- Review found no correctness defects; comments cover each changed conditional.
- Known edge, unchanged: a settings file that names a vendored source is filtered from candidates, so the card does not list it; the existing move-resource op handles that case.

## Tests added

- `scripts/.shared/hub/tests/test_projconf.py`: `reason` is "settings" for the file the settings name and "" for the other.
- `extension/test/unit/overview.screen.test.ts`: the in-use row shows the "settings name this file" sentence.

## Tests run

- test_projconf: 50 pass; test_projconf_folder_set: 13 pass; test_projconf_varieties: 18 pass; test_manifest_create: 23 pass.
- overview.screen.test.js (after `tsc -p .`): 50 pass, 0 fail.
- `scripts/build.py check`: PASS.

## Warnings on the touched screen (Languages tab)

- Two sets of English files: fix is Use This File on the file not in use.
- Unsaved changes bar: fix is Save to Project (or Allow Changes when blocked); read-only state is neutral with a plain sentence.
- Settings notes fold: each note carries its own fix; unchanged.
