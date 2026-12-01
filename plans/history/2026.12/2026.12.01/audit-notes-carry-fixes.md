# Audit notes carry fixes and group by kind

Project-settings audit notes now carry a fix sentence and a kind title from the hub (`notefix.py`, `health.fix.*`), and the Overview screen groups them into one card per kind instead of one row per note. The review found two defects in the delivered work: a held-settings header that stayed yellow with no fix inside it when the approval state was unknown, and a stale unit assertion that did not expect the `pattern` field added to uncertain unused texts.

## Scope

Commits 02477f1, ee838ce, de085c9, 78352d3, cfd0817, 4c329c2 (Python hub, extension and dashboard):

- Manifest command category and tool parameter texts are `%key%` references into `package.nls.json`.
- The Qwen stall restart (`restart_ollama`) needs the owner go-ahead; locale coverage is floored at 99 while strings are missing.
- One target-locale list (`hub.locale_tags.TARGET_LOCALES`) feeds Qwen's supported set, the project language names and the flag table, guarded by `test_locale_list_sync.py`.
- The pre-commit hook runs `check_locale_garbage.py` and the `locale_catalog_check` import when a locale catalog is staged.
- Every settings note carries `fix` and `title`; Overview and `overview.ts` group notes by rule id.

## Review findings

Fixed:

- `dashboard/js/screens/tabs/overview.js` (`updateProjectSettings`): the "Project choices" header was yellow whenever the copy was held unless the project was read-only. The Allow Changes button inside the section is drawn only when the approval is known to be "needed". With an unknown approval the header was yellow with no fix. The level is now yellow only for "needed" and neutral otherwise (UI guide 7.11).
- `scripts/.shared/hub/tests/test_health.py` (`UncertainTests.test_listed_uncertain_not_counted`): the expected record lacked `"pattern": "oldBanner"`, which c259797 added to uncertain unused texts. The assertion now includes it.

Verified, no change needed:

- The inline Allow Changes action dropped in the "Needs attention" note of ca0e59e is present. `allowButton` builds the kit's `approvalLine`, takes its first button (the Allow Changes button when the state is "needed"), and keeps the kit's one-click token handler and trusted-click check. It is used in the held headline cards, the Save bar and the held project-choices section. Read-only projects get no button and a neutral frame, which is correct because nothing can be allowed.
- Note groups always show a fix (the tool's sentence, else `overview.notes.fix_generic`), and the section header shows `overview.notes.next` while the part is closed.
- User-facing strings go through `dashboard/strings/overview.en.json`; no first-person copy found in the touched strings.

Left (not changed, reason):

- The manifest-left-out files appear twice on Overview: once as the red "Extension texts left out of the settings" block in the Files section (`unlistedBlock`) and once as the `settings.manifest_not_listed` group card in the notes, each with an Add to Settings button. Removing either changes tested screen structure and needs an owner decision.
- `CHANGELOG.md` has a blank line between two bullets of the 0.2.6 Fixed list and one bullet without a final period. The file also holds another session's uncommitted edit, so it was not touched.

## Overview screen: warnings and their fixes

| Warning (level) | Fix in the same card |
| --- | --- |
| Headline "changes not allowed" (attention) | Allow Changes button (primary) |
| Suggestion card held by approval (attention or problem) | Allow Changes button inside the card; neutral with no button when read-only or translation runs are off |
| Save to Project bar while blocked (attention) | Allow Changes button; neutral with a read-only sentence for a read-only project |
| Project choices header while copy is held (attention) | Allow Changes button inside the section; neutral when read-only or approval unknown |
| Project choices refusal (problem) | The refusal reason in the row's outcome line, with the choice still editable |
| Two English file sets found (attention) | Use This File button per candidate |
| Manifest files left out of the settings (problem) | Add to Settings button per file |
| Project settings notes, one card per kind (problem or attention) | The kind's fix sentence from the tool (generic sentence if absent); Add to Settings button for `settings.manifest_not_listed` |
| Notes section header (problem or attention) | One line naming the next step (`overview.notes.next`) |

## Tests

Run from `scripts/.shared`, interpreter `D:\Tools\Python\Python314\python.exe`, no translation, model or Ollama call, owner go-ahead variable not set:

`-m pytest -q hub/tests/test_configcheck_notefix.py hub/tests/test_locale_list_sync.py hub/tests/test_health.py hub/tests/test_projconf.py i18n/tests/test_qwen_process_hygiene.py`

- Before the test fix: 125 passed, 1 failed (`test_listed_uncertain_not_counted`).
- After: 126 passed, 31 subtests passed.

Extension unit tests (`npm test` in `extension`) did not run: `tsc` stops with `TS2688: Cannot find type definition file for 'node'` because `@types/node` is not installed. Unverified: `overview.screen.test.ts`, `overview.controller.test.ts`, `engines.*` and `project.settings.test.ts`. `node --check dashboard/js/screens/tabs/overview.js` passes (syntax only).

## Follow-up: hardening and Add All

### Hardening

- Extension tests now run. `@types/node` is declared in `extension/package.json` (22.20.7), so `npm install` in `extension` restored it. `npx tsc -p .` still reports one error in `test/unit/engines.blobs.test.ts` from another session's uncommitted Engines work; it emits regardless, and the compiled tests run.
- `project.settings.test.ts` (held choices) was stale: it looked for Allow Changes inside the one-line note, but the button had moved to its own row in the section. It now pins both states: approval unknown gives a neutral header and no button, approval needed gives a yellow header with Allow Changes inside the section, read-only gives neutral and no button.
- Header rule confirmed: "neutral when approval unknown" satisfies the no-warning-without-fix rule (7.11). A neutral header carries no warning icon, no color and no count, and the held-copy sentence stays as a plain fact; yellow appears only when the Allow Changes button is drawn in the same section.
- Duplicate removed: a manifest file left out of the settings is held once. While the notes are shown, the `settings.manifest_not_listed` note card holds the list and the Add to Settings buttons. The red "Extension texts left out of the settings" block (Files section) now lists only files the notes do not name (notes hidden by the gear option, or a file the notes missed), and the Files header count follows it, so no file is invisible and none is drawn twice.
- Linux start command: `test_engines_commands.py` now tests `tools.start_command` for Linux directly (unknown program gives none, a program gives `<program> serve`, an install folder without the tray app changes nothing) and through the page's plan (found program, plain `ollama serve`, never `open`).
- CHANGELOG: the blank line between two Fixed bullets was removed and the bullet without a final period got one.

### Add All

- The `settings.manifest_not_listed` card shows "Add All N to Settings" when at least two of its files can be added. The click only asks, in an inline bar inside the card. The confirmed run reads the list again from the tool's own detection (never from the screen) and runs the existing `projconf change --op add-resource` once per file, stopping at the first refusal or failure. It changes only the tool's copy, so nothing reaches the project without the existing Save to Project bar and its Allow Changes approval.
- The question, the run bar and the result line (one summary, or the refusal's reason) all open in that card (`notes` target).
- Manifest literal-text kind: no button. The tool has no operation that rewrites `package.json` and `package.nls.json` for it, and the new keys would need names chosen by a person, so no deterministic safe edit exists yet.

### Warnings touched and their fixes

| Warning | Fix in the same card |
| --- | --- |
| Project choices header, copy held (attention) | Allow Changes inside the section; neutral when approval unknown or read-only |
| Manifest files left out (problem) | Add to Settings per file and Add All, in the one note card |

### Tests

- `npx tsc -p .` then `node --test` on `overview.kinds`, `overview.controller`, `overview.screen`, `project.settings`, `inline.anchors`, `screens.host`, `screens.status`, `screens.kit`, `engines.*` and `settings.tab`: the Overview, project-choices, kit and host tests pass. Failures in `engines.*`, `settings.*`, `inline.anchors` (Settings), and one Overview approval-wording assertion come from other sessions' uncommitted edits.
- `D:\Tools\Python\Python314\python.exe -m pytest -q hub/tests/test_engines_commands.py hub/tests/test_setup_prereqs.py` in `scripts/.shared`: all pass. No translation, model or Ollama call; the owner go-ahead variable was not set.
