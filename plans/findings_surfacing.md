# Findings surfacing: one engine, three places

Status: 2026-11-30. Items 1 and 2 built; items 3-7 not started. Direction approved; each work item needs "go".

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
3. Extension: Problems panel per design 1. Accept: fixture document gives the exact entry list per level;
   failed check keeps entries; screen count equals panel count.
4. Extension: settings note evidence opens at its line. Accept: Overview model test gives a ref per note.
5. Hub: gate lines carry `path:line`; critical settings notes fail the gate. Accept: isolated tests for
   both; other exit codes unchanged.
6. Hub + extension: `guard` publish target (status, install, remove, preview), shown on Reports beside
   "Check Before Every Commit". Accept: guard.v1 tests; preview shows exact lines; refused without approval.
7. Rollout: install commit and publish gates per project only after that project is approved.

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
