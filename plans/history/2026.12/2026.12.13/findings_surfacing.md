# Findings surfacing: one engine, three places

> **Archived 2026-12-13.** Items 1-6 built (items 3-6 on 2026-12-13, owner's go in the plans-tidy thread). Item 7
> (rollout per project) and the PC checks of items 3-6 are in `bugs/human/FINDINGS_SURFACING_ROLLOUT.md`.

Status: 2026-12-13. Items 1-6 built; item 7 moved to `bugs/human/FINDINGS_SURFACING_ROLLOUT.md`.

Direction: the hub stays the only check engine. Its findings show (1) in VS Code's native Problems
panel at file and line, (2) in the Overview and Problems screens with status colors and the next action,
(3) as a read-only check in each project's commit and publish step that stops on red and never blocks
on warnings. Saropa Lints keeps only hard-coded Dart strings (read-only to this repo,
`docs/INTEGRATION_saropa_lints.md`). Bug files in other projects only for what a check cannot express.

## Current state (from code)

| Surface | What exists | Where |
|---|---|---|
| Native Problems panel | None: no `createDiagnosticCollection`, no `problemMatchers`, no code actions | `extension/src`, `extension/package.json` |
| Hover in code | Dart/TypeScript strings: English, every language, problems, link to Problems tab | `extension/src/hover.ts:1-33`, `:277` |
| Status bar | One item, shown only while something runs or needs attention | `extension/src/statusBar.ts:1-9`, `extension.ts:102` |
| Notifications | "N new broken texts in M languages" | `extension/src/notifier.ts:99` |
| Suite envelope | `.saropa/diagnostics/translate.json`: broken rows only, cap 500, key line from the hub row (item 2) | `extension/src/envelope.ts` |
| Overview / Problems screens | Read the project check; status colors; actions fix, edit, fine, keep, remove, where | `screens/tabs/problemsModel.ts:24`, `overview.ts:251-254` |
| Open at line | `openFile(file, line)`; the agent tool `saropa_openFinding` uses the hub line (item 2) | `extension.ts`, `agents.ts` `findingLine` |
| Commit gate | `guard install` adds pre-commit `catalog_check <p> --staged`; fails on new hard findings, repeated keys, opt-in missing/orphans; never on warnings | `hub/guard/hookfiles.py:209`, `hub/cli/catalog_check.py:38-40`, `hub/write/baseline.py:370` |
| Gate install from UI | Reports tab "Check Before Every Commit" (status, install, remove, preview) | `screens/tabs/reports.ts:90`, `checks/kinds/reports.ts:116-119` |
| Publish gate | None installed; config rules only flag publish scripts without a localization step | `configcheck/rules_publish.py:94`, `rules_hooks.py:102-127` |

When checks run: `health <folder> --json --incremental --doctor` at startup and 2 s after a saved
translation or settings file; code edits alone do not rerun it (`checks/kinds/project.ts:18-41`, `:102`;
`checks/watch.ts:16`).

| Finding source | File | Line | Ref |
|---|---|---|---|
| Health problems (audit validators, old checks) | `file` (= `resource`) | `line` (item 1); `where` = up to 5 code uses | `docs/contracts/project-check.v1.md:99-112`, cap `:120` |
| Unused / uncertain (keyscan) | `file` (English) | `line` (item 1); `where` = evidence | contract `:31` |
| Extra keys | `file` (language file) | `line` (item 1) | contract `:37` |
| Settings notes (doctor/configcheck) | in `evidence` text `path:line` | Yes, as text | `configcheck/runner.py:38`, contract `:32` |
| catalog_check items | `file` | `line` in JSON (item 1); text lines unchanged (item 5) | `cli/catalog_check.py:138-142` |
| Saropa Lints hard-coded strings | `file` | `line` when given | `envelope.ts:17-18`, `problemsModel.ts:325-326` |

## Gaps

1. No Problems panel entries; a broken text is invisible unless a Saropa screen is open.
2. Closed by items 1 and 2: the hub gives `line`; both `keyLine` copies are removed.
3. Settings note evidence is not a link on Overview.
4. Gate output has no `file:line`, so terminals and CI logs cannot jump to it.
5. No publish-step gate.
6. Critical settings notes never stop a commit or publish.

## Design per surface

Shared rule: every surface reads the same project check document or the same `catalog_check` run; no
surface runs its own validator. The problem id (`p-...`, contract `:114`) is the dedupe and link key.

**1. Problems panel** (one collection, "Saropa Translate")
- Fed from the result the scheduler already holds; no new runs or triggers.
- Placed on the language file at the key line; code uses stay in the hover (no double entries).
- Severity: broken -> Error; warning, short label -> Warning; settings note critical/high -> Error/Warning,
  medium/low -> Information, at its evidence line; certain unused -> Hint, Unnecessary tag; uncertain,
  missing, extra keys -> not listed (counts on screens only).
- Known (baselined) and accepted findings left out, as on the Problems screen.
- Saropa Lints strings never added: Lints reports them itself. One finding, one owner.
- Noise: contract cap (500 per severity); when `problems_truncated`, one Information entry on the English
  file gives the remainder and links to the Problems screen. Level set by picker.
- One quick fix, "Show in Saropa Translate" (`saropaTranslate.openFinding`): opens the row where fix,
  edit and "fine" already exist with inline confirmation. No writes from the editor.
- Failed check keeps the last good entries; folder change clears them.

**2. Overview and Problems screens**
- Same structure. Add: settings note evidence as a link; headline counts equal the panel's (same filter).
- "Fine" and the known-problems list stay the only suppression path. Style guide 5.4: green/yellow/red with
  border, icon and word; a next action on every red card.

**3. Commit and publish gate**
- Same engine, `catalog_check`. Red: new hard findings, repeated keys, critical settings notes; missing and
  orphans only on opt-in. Warnings print, never block. Exit codes 0/1/2 unchanged; no bypass (D18).
- Output lines gain `path:line: severity: text`.
- `guard` gains a publish target adding the same read-only call to the project's publish step; install
  needs approval of that project (existing gate).

## Work items (in order; each needs "go")

1. [x] Hub: `file` and `line` (1-based, null if absent) on `problems[]`, `unused[]`, `extra_keys.items[]` and
   catalog-check.v1 items, from the adapter that read the file. Accept: isolated tests on ARB, JSON and
   `package.nls` fixtures give correct lines; absent key gives null; contract docs updated.
   Done 2026-11-30: `key_lines` on every adapter (`_catalog.py`, nested, static JSON, TS registry), stored
   with each file's result (health cache version 3) and located only for files with rows;
   `test_key_lines.py` (11 tests: ARB, nested JSON, `package.nls`, static JSON, TS registry, BOM, CRLF,
   lone CR, escapes, duplicate JSON key refused, missing text and missing language file null, gate lines
   from staged bytes, repeated key). `repeated` items point at the last path. Contracts and fixtures
   updated. Cost on a large project not measured.
2. [x] Extension: envelope and `openFinding` use the hub line; both `keyLine` copies removed. Accept: unit
   tests pass on hub lines; no `keyLine` left.
   Done 2026-11-30: `hubLine` (envelope), `findingLine` and an optional `line` input (agent tool); no line
   opens the file at the top and says so; a missing language file is reported before opening. 764 unit
   tests pass; no `keyLine` in `extension/src` or `extension/test`.
Items 3-7 below are the build specs for the open items 1-5 of `history/2026.12/2026.12.13/session_open_items_2026_11_30.md`.
Build order: 4 step 1 before 3 (the panel places settings notes with it), then 3, 5, 6, 7. Every new
user-facing string goes in the l10n catalogs; every new function and condition gets a why-comment;
`CHANGELOG.md` gets one line per item in the open section (`## [X.Y.Z] - Unreleased`). Nothing new in the `scripts/` root.

3. [x] Extension: Problems panel per design 1.
   Done 2026-12-13: `extension/src/problemsPanel.ts` (pure `panelEntries`, `PanelController`, the vscode
   registration), wired in `extension.ts`; settings `saropaTranslate.problemsPanel.level|unused|settingsNotes`
   (catalog rows A23-A25, group `problems_panel`); `listedProblems` shared with the Problems screen. Quick fix:
   a text opens its row through `openFinding`, a settings note or the remainder opens its page through
   `openPage` (a note has no key for `openFinding`). Choice made in the build: hints (unused texts) follow
   their own setting at every level but Off; the levels decide Error, Warning and Information. The panel counts
   rows, the screen headline counts texts: the test compares the panel with the screen's listed rows of the
   same document (same filter), not with the headline. 18 tests in `problemsPanel.test.ts`.
   - Files: new `extension/src/problemsPanel.ts` (a pure `panelEntries(doc, choices)` and a small
     controller that owns the one `DiagnosticCollection`); `extension/src/extension.ts` (create on
     activate, feed from `scheduler.onResult` at `:990`, dispose); `extension/package.json` (the three
     panel settings from "Choices", the code action, l10n keys); `screens/tabs/problemsModel.ts` (export
     the shared filter, step 2); new `extension/test/unit/problemsPanel.test.ts` and fixture
     `extension/test/fixtures/panel/project-check.json`.
   - Steps:
     1. `panelEntries` maps one project-check document to rows `{file, line, severity, message, code,
        tags}` by the severity table of design 1. `code` is the problem id. `file` is resolved against the
        open folder. A null line goes on line 1 and the message says the line is not known.
     2. Move the "leave out known and accepted findings" filter from `problemsModel.ts` into one exported
        function that both the screen and the panel call, so their counts cannot drift.
     3. Settings notes use the `file` and `line` fields from item 4 step 1; a note without a file is not
        listed (it stays on Overview).
     4. Cap: past the contract cap of 500 per severity, one Information entry on the English file gives
        the remainder and links to the Problems screen.
     5. Controller: a project result with `ok` replaces the collection; a failed result keeps it; a
        folder change clears it; level "Off" clears it and stops listening.
     6. A `CodeActionProvider` for entries from source "Saropa Translate" with one action, "Show in Saropa
        Translate", that runs `saropaTranslate.openFinding` with the problem id. No writes from the editor.
   - Accept: the fixture gives the exact entry list for each of the four levels (one expected list per
     level in the test); a failed result keeps the entries; a folder change clears them; Error plus Warning
     entries equal the Problems screen headline on the same fixture; a truncated fixture gives one
     remainder entry; no entry for Saropa Lints rows; the quick fix calls `openFinding` with the right id;
     extension unit tests pass.

4. [x] Extension (with one hub step): settings note evidence opens at its line.
   Done 2026-12-13: `configcheck.runner.split_evidence` (one parser), `file`/`line` on every note
   (`health/check.py` `_locate`; a check-failed note gets nulls), `overview.ts` `notePlace`, link in the notes
   card (`overview.js`). Issues' own `evidencePlace` (issues.v1 samples) is unchanged: a separate document.
   - Files: hub `scripts/.shared/hub/configcheck/runner.py` (one evidence parser),
     `scripts/.shared/hub/health/check.py` (`_settings_notes`), `docs/contracts/project-check.v1.md` and its
     fixtures; extension `checks/types.ts:195`, `screens/tabs/overview.ts` (`notesOf` at `:251`), the
     Overview message handler, `dashboard/js/screens/tabs/overview.js` (renders the notes); tests in
     `scripts/.shared/hub/tests/test_configcheck_runner.py`, `extension/test/unit/overview.controller.test.ts`
     and `overview.screen.test.ts`.
   - Steps:
     1. Hub: one function splits `evidence` (`path:line`, or a bare path) into `file` and `line` (null for a
        bare path). Each settings note gains both fields; `evidence` stays as it is. The contract lists the
        new fields; consumers ignore unknown fields.
     2. Extension: the note type gains optional `file` and `line`; `notesOf` passes a ref per note.
     3. Overview shows the evidence as a link; a click opens the file at the line through `openFile`. A file
        that no longer exists says so on the card (no silent click).
     4. An older document without the fields shows the evidence as plain text. No second parser in the
        extension.
   - Accept: hub test: `a/b.py:12` gives file `a/b.py`, line 12; a bare path gives line null; a path with a
     colon in a folder name keeps it. Overview model test gives a ref per note; controller test opens the
     right file and line; an old document shows text and no link.

5. [x] Hub: gate lines carry `path:line`; critical settings notes fail the gate.
   Done 2026-12-13 as written (step 3: staged file only at commit time). `baseline.gate_line`,
   `catalog_check._settings`; a critical rule that raises exits 2; the tool's own repository is skipped like the
   project check skips it. Reports reads `counts.settings` and says when notes stop a release.
   `test_catalog_check_lines.py` (9 tests). No reader parsed the old text lines (checked: the extension reads JSON).
   - Files: `scripts/.shared/hub/write/baseline.py` (`line()` at `:80`, `:95`, `:110`, `:126`),
     `scripts/.shared/hub/cli/catalog_check.py` (`run`, `_document`), `scripts/.shared/hub/configcheck/runner.py`
     (`run` already takes a rule list), `docs/contracts/catalog-check.v1.md`, the gate's l10n catalog; a new
     isolated test file `scripts/.shared/hub/tests/test_catalog_check_lines.py`.
   - Steps:
     1. Text lines become `path:line: error: <current text>`, or `path: error: <current text>` when the line
        is null (missing keys). Everything after the severity word stays as it is, so readers of the old
        text still find it. "error" marks what fails the gate; "warning" marks what only prints.
     2. After the catalog scan, run only the critical settings rules (`runner.run` with the rules whose
        severity is `critical`), so the commit check does not walk the tree for every rule.
     3. With `--staged`, a critical note fails the gate only when its evidence file is staged; without
        `--staged` (the publish check) every critical note fails it. Same rule as findings: a commit is
        stopped for what it touches, so an old note does not block every commit.
     4. JSON: a new `settings` list (`rule_id`, `severity`, `detail`, `file`, `line`) and `counts.settings`;
        `ok` is false when the list is not empty; exit 1. Exit codes 0, 1 and 2 keep their meaning; no
        bypass flag.
     5. Check `checks/kinds/reports.ts` and the Reports preview for parsing of the old text lines; update
        them in the same change if they parse it.
   - Accept: isolated tests: each item kind prints `path:line: error:`; a null line prints `path: error:`;
     a fixture with a critical rule hit exits 1 and lists it in text and JSON; the same fixture with that
     file not staged exits 0 under `--staged`; a high note never fails the gate; the existing catalog-check
     tests pass unchanged apart from the line format; the JSON matches the updated contract.
   - Owner decision: step 3 (staged file only at commit time). Recommended as written; the other choice is
     every critical note on every commit.

6. [x] Hub + extension: `guard` publish target.
   Done 2026-12-13: `hub/guard/publish.py`, `service.py` `_run_publish`, `--target`/`--step`; card on
   Translate > Finish (`publishCheck.ts`), where the commit check moved after this plan was written. Changes
   from the spec: CI workflows are not offered (owner rule: no CI); the call runs the commit check script in a
   new `--publish` mode through a one-off git alias (`git -c "alias.x=!sh <script> --publish <p>" x`) so one
   text works in cmd, PowerShell and sh; the commit check must be installed first and cannot be removed while a
   publish step calls it. 8 tests in `test_guard.py` `PublishTests` run real git and sh.
   - Files: `scripts/.shared/hub/guard/service.py` (a `target` of commit or publish),
     `scripts/.shared/hub/guard/hookfiles.py` (the publish block text per file kind),
     `scripts/.shared/hub/cli/guard.py` (`--target commit|publish`, default commit),
     `scripts/.shared/hub/configcheck/rules_publish.py` (reuse `_release_files` to find publish steps;
     make it public), `docs/contracts/guard.v1.md`, `l10n/locales/en/guard.json`,
     `scripts/.shared/hub/tests/test_guard.py`; extension `checks/kinds/reports.ts:116-119`,
     `screens/tabs/reports.ts:90`, new fixtures beside `extension/test/fixtures/screens/guard.*.json`,
     `extension/test/unit/reports.kind.test.ts` and `reports.tab.test.ts`.
   - Steps:
     1. `status --target publish` lists the publish, release and deploy steps found (same finder as the
        settings rule) and whether each already has the block. When there are several, a picker chooses one;
        default: the first found.
     2. Supported file kinds in the first version: a `package.json` script entry (the check runs first,
        joined with `&&`), PowerShell, POSIX shell and a CI workflow (one step before the publish step).
        The block uses the same start and end markers as the commit hook. Any other kind (for example a
        Python publish script) is refused with a new reason id and the preview shows the exact line to add
        by hand.
     3. The block calls the same check script as the commit hook, without `--staged`, read-only, and stops
        the publish on exit 1 or 2.
     4. `install` and `remove` keep every existing refusal (no git, protected, not approved, foreign hook,
        no settings). `remove` restores the file byte for byte. A second `install` changes nothing.
     5. `guard.v1` gains `target`; output with no target is the current commit output, unchanged.
     6. Reports shows "Check Before Every Publish" under "Check Before Every Commit", with the same status
        colors, preview and inline confirmation.
   - Accept: `test_guard.py` covers status, install, remove and preview for each supported kind, refusal
     without approval and in a protected folder, a byte-identical file after remove, a no-op second
     install, and refusal with a hand line for an unsupported kind; the preview shows the exact bytes added;
     extension unit tests on the new fixtures show the row in each state.

7. [ ] Rollout: install the commit and publish checks in each project, one project at a time.
   Moved 2026-12-13 to `bugs/human/FINDINGS_SURFACING_ROLLOUT.md` (needs the owner's PC and each project's go).
   - Needs: items 5 and 6 built; that project's approval recorded (existing approval gate); the owner's go
     for that project.
   - Steps per project: `guard status` for both targets; show the owner the preview; install; one commit
     with a known broken value staged (it must stop with `path:line`) and one clean commit (it must pass);
     one publish dry step if the project has one; confirm a warning prints and does not stop.
   - Record the per-project state in the local, git-ignored `bugs/human/` notes, not in this plan: this
     plan stays free of project names.
   - Accept per project: status says installed for both targets; the broken commit stops and names the
     file and line; the clean commit passes; removing the checks restores the files byte for byte.

## Choices (pickers with these defaults)

| Choice | Default |
|---|---|
| Problems panel level: Off / Broken only / Broken and warnings / Everything | Broken and warnings |
| Unused texts in the panel | On (faded hint) |
| Settings notes in the panel | On (follows "Include the project settings check") |
| Gate stops on missing texts | Off until a project's languages are complete |
| Gate stops on keys only a language file has | Off |
| Gate runs at | Commit and publish |

Owner decision (not a picker): item 1 extends project-check.v1 in place (recommended; consumers ignore
unknown fields) or bumps to v2.

## Not verified

- `problems[].resource` is the language file for every adapter: verified from code 2026-11-30 (rows are
  built from each pair's target ref, `health/document.py` `_row`, for every adapter including the TS
  registry's bundle).
- Health `broken` equals the gate's HARD severity in every case.
- Suite siblings reading `translate.json` may already show these findings in their own panels.
- The pre-commit hook in a real Windows commit; the extension in a real VS Code window.
- Whether `--fail-on-missing` / `--fail-on-orphans` have a UI control.
