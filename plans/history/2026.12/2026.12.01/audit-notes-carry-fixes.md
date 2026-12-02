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

## Follow-up 2: test attribution and Fix Literal Text

### Failure attribution (extension unit tests)

Method: a clean worktree of 80ee47e and a clean worktree of the then-HEAD db8faa8 (each with the shared `node_modules` linked, `out/` rebuilt from scratch), compared with the shared tree. A first db8faa8 run was discarded because its `node_modules` link was dangling; the numbers below are from the rebuilt runs. The count of 19 failures plus one `tsc` error could not be reproduced as stated: the shared tree moved while the work ran (other sessions committed and fixed between runs).

| Test | Clean at 80ee47e | Clean at db8faa8 | Shared tree | Verdict |
| --- | --- | --- | --- | --- |
| style.guards "new manifest strings use plain words" (`tool.openFinding.param.file/key/line`: "catalog", "key", "finding") | fails | fails | fails | This session's regression from 02477f1. Fixed: the three `package.nls.json` texts use plain words |
| overview.controller approval-refusal wording | passes once the tree loads | passes | passes | Not failing; its wording was updated in eb1e59f. `approval.ts` holds the current text |
| overview.screen, overview.kinds, problems.*, screens.host, inline.anchors, screens.kit | pass once the tree loads | pass | pass | No failure from this session's commits (cfd0817, de085c9, a5732be, 80ee47e) |
| inventory (2), overview.controller, problems.kind, screens.host, settings.tab, style.guards, translate.controller as whole files | fail to load: `./helperClick` missing | pass | pass | Another session's commit referenced an untracked file; committed later |
| translate.controller (about 17), translate.screen (1), project.settings (2) | fail: `translate.ts` has a syntax error (`focus is not defined`) | pass | pass | Another session's merge in 6de1072; repaired in eb1e59f |
| settings.tab (about 12), strings.keys (`settings.dev.helper_*`, `settings.override_fix`) | fail | pass | pass | Settings session's work, repaired later |
| contract "bundle" (2) | fail | pass | one test failed on a later HEAD (the committed bundle holds "Restart Ollama" out of sort order) | Another session's entry; not fixed here |
| style.guards "screen string fragments" (`engines.diskrow.again`: "scan") | n/a | n/a | fails | Another session's `engines.en.json`; not fixed here |
| engines.blobs (2: stray store `--store`, stale token) and the `tsc` error in `engines.blobs.test.ts` / `engines.screen.test.ts` | n/a | tsc error only (engines.screen 413) | pass, `tsc` clean at the end | Another session's Engines work |

A mid-run shared-tree `npm install` was needed: `git worktree remove --force` on the verification worktrees followed their `node_modules` link and emptied `extension/node_modules`; `npm install` restored all 131 packages with `package.json` and the lock file unchanged.

### Fix Literal Text (manifest literal-text note kind)

- Hub: `projconf <folder> manifest-text --preview|--apply [--expect DIGEST] --json` (code in `scripts/.shared/hub/project_config/manifest_text.py`; no new file in `scripts/`). The preview reads only. Key names come from the place of each text in `contributes` in the style of the existing keys (`command.<id>`, `config.<setting>`, `<enum value>`, `view.<container>.<id>`); a key that holds the same text is reused, a key that holds other text is never changed (the new key gets `.2`, `.3`). Edits are made on the exact line, both files are proved to parse and to hold every reference and key before they are offered, texts that cannot be placed without guessing are listed as skipped, and CRLF and BOM are kept. The write goes through the same gate as Save to Project (registered, approved, not protected) and the digest of the previewed plan must match, so only the plan that was shown is written. `package.nls.json` is written first.
- `rules_manifest.literals` is now the single walk shared by the audit finding and the fix.
- Extension and screen: the `manifest.literal_string` note card has one Fix Literal Text button; after the preview the card shows the changed lines of both files inline, a Write Texts to Project button (the inline confirmation, no pop-up) and Cancel; the outcome and run bar open in the same card (`manifestText` target). While changes are not allowed, Allow Changes replaces the write button in the card; a read-only project gets a plain sentence and no button.
- Contract `docs/contracts/project-config-manifest-text.v1.md`; inventory row and Overview control `projconf.manifest_text`.

| Warning | Fix in the same card |
| --- | --- |
| Literal-text note card (problem or attention) | Fix Literal Text, then Write Texts to Project; Allow Changes while held; plain sentence when read-only |

### Tests

- `D:\Tools\Python\Python314\python.exe -m pytest -q hub/tests/test_manifest_text.py hub/tests/test_configcheck_manifest.py hub/tests/test_projconf.py hub/tests/test_configcheck_notefix.py hub/tests/test_l10n_picker.py` in `scripts/.shared`: all pass (new file `test_manifest_text.py`: 13 tests covering keys, collisions, reuse, same-line texts, missing and damaged nls, CRLF and BOM, preview writes nothing, refusal without approval, approved write then the audit finds nothing, digest mismatch).
- `npx tsc -p .` clean; `node --test out/test/unit/*.test.js`: 1374 tests, 2 failures, both other sessions' (bundle sort order, `engines.diskrow.again`).
- No translation, model or Ollama call; the owner go-ahead variable was not set.

## Follow-up 3: Fix Literal Text on real manifests

Method: nine real extension manifests (and their `package.nls.json` where present) were copied into separate folders under the scratch area; every plan and apply ran on those copies through the module functions, never on a real project and never through the CLI gate.

| Manifest | Texts found | Keys proposed | Skipped | Second plan empty | Audit clean after |
| --- | --- | --- | --- | --- | --- |
| saropa-log-capture | 187 | 187 | 0 | yes | yes |
| saropa_drift_advisor (CRLF) | 166 | 166 (164 now share one category key) | 0 | yes | yes |
| versionlens | 116 | 116 | 0 | yes | yes |
| kykto-vscode (CRLF, no nls) | 10 | 10 | 0 | yes | yes |
| vscode-saropa-lints (no nls) | 2 | 2 | 0 | yes | yes |
| claude-chat-explorer, saropa_dart_utils, saropa_lints (extension), saropa_workspace | 0 | 0 | 0 | n/a | n/a |

Checks per applied copy: both files parse, every `%key%` reference resolves, every proposed key holds its text exactly, only the intended lines of `package.json` changed (changed lines equal keys, line count equal), existing nls content kept as a byte prefix.

### Defects found and fixed

- A command category shared by many commands got one key per command (164 identical nls lines in one manifest). It now gets one key named for the text, `category.<camelCase text>`.
- Texts written with another JSON escaping (uppercase `\u00E9`, `\/`, `\u0027`) were not found by the line lookup. Lines are now tokenized and each string token decoded before comparing, in both the audit's line numbers and the edit.
- A text equal in two fields of one minified line (or in two commands on one line) was skipped as ambiguous; the first field-matched hit is now taken, in document order.
- `splitlines` cut at a raw U+2028 or U+0085 inside a text, so the text could not be edited and later line numbers drifted; both modules now cut at line feeds only.
- A new `package.nls.json` for a CRLF manifest was LF; it now takes the manifest's line ending.
- Tool parameters got long keys (`...inputSchema.properties.file.description`); they now follow the extension's own `tool.<tool>.param.<name>`.
- The audit ignored `displayName` and `userDescription` (languageModelTools, customEditors); both are now named.

### Write gate (apply path)

`projconf manifest-text --apply` writes only when: the folder is a registered project with approval recorded (the same flag Allow Changes sets and Save to Project reads); the folder itself is not protected (`target_paths.is_protected`; saropa_lints and its subfolders report protected); every file to write resolves inside the project folder. It refuses with `projconf.refused.protected` or `projconf.refused.not_approved`. With `--expect DIGEST`, a plan that differs from the preview is refused (`changed`). Differences from Save: it does not check that the project's settings file is readable; it checks protection on the folder, not on each written path; `--expect` is optional, so an apply without it writes the current plan. A preview never refuses and writes nothing.

### Tests

`D:\Tools\Python\Python314\python.exe -m pytest -q hub/tests/test_manifest_text.py hub/tests/test_configcheck_manifest.py` in `scripts/.shared`: 22 passed (6 new in `RealShapeTests`; one existing key assertion updated for the shared category key). No translation, model or Ollama call; the owner go-ahead variable was not set.

## Follow-up 4: digest mandatory, fragment diffs for long lines

- The tool now refuses `projconf manifest-text --apply` with no or an empty `--expect` (`projconf.refused.no_digest`) before any other check, so no path writes an unpreviewed plan. A wrong digest stays `projconf.refused.changed`.
- The card drops the plan on either refusal (and never sends `--apply` for a plan without a digest); its one button then reads Preview Again, beside the tool's sentence in the same card.
- Long lines (over `manifest_text.LONG_LINE_LIMIT`, 160) appear in `changes` as fragments: each changed text with `FRAGMENT_CONTEXT` (24) characters around it, an ellipsis at each cut. Screens draw `before` and `after` as given; the limit lives only in the tool.
- Tests: `test_manifest_text_hardening.py` (11, new), `test_manifest_text.py` adjusted to pass a digest; extension `overview.controller` and `overview.screen` tests extended. No translation, model or Ollama call.

## Follow-up 5: full text on request, fallback cut tests, HEAD test file check

- A change the preview cut (a minified line, or a text over `LONG_LINE_LIMIT`) now carries `full_before` and `full_after` beside the cut `before` and `after`, built by the same `fragment_pair` with `clip=False` (one rule, no second limit). A change nothing was cut from carries neither key.
- The Fix Literal Text card shows a Show full text button in the row of each cut change; it swaps the complete text in place of the cut text (Hide full text swaps back), with no pop-up and no tooltip. The open rows survive a redraw.
- Defect found and fixed by the new fallback tests: a clipped fragment on a line that continues ended in two ellipses; it now ends in one.
- Tests: `test_manifest_text_hardening.py` gained 10 (the prefix/suffix cut for differing token counts, a change outside the strings, empty, identical, one ellipsis, very long, unclipped, full keys in the plan, no extra keys when nothing is cut, digest unchanged), 21 in all; `overview.screen.test.ts` gained 1.
- The committed `test_manifest_text.py` was checked from a plain temporary checkout of HEAD: one `RealShapeTests` class, its 6 tests present, 19 tests green; no change was needed.
