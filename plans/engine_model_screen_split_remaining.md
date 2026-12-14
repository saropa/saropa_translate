# Plan: split model choice from runtime setup, open items

Status: OPEN. Finished work (W1, W2, W3, W5, W7, W9, W10) and the full design are in
`plans/history/2026.12/2026.12.14/engine_model_screen_split.md`; its section numbers are cited below.

Goal still open: one **Models** screen for choose, size, download, compare and use; one **Engine** screen for the
runtime only. Nothing is removed, only moved. Rules: `docs/UI_STYLE_GUIDE.md`, CLAUDE.md UI warnings and errors.

## Decisions already made

- Ollama model folder: the hub sets it with Undo (built).
- The tab is renamed Models and placed after Engine.
- Models has no project picker: it works on the open project only (replaces the picker in section 14 row "Compare This project's texts").

## Brief rules (repeat in every agent brief)

No new files in `scripts/` root; no model, translation or download run; install nothing; focused tests only, by path;
comment every change; changelog entry (user-facing under Added/Fixed, tooling under Internal); report every warning on
a touched screen with its fix; read `docs/UI_STYLE_GUIDE.md`.

## Open items

### W4 Move model rows to the Models tab (after W3, W5: both done)

Move per section 7 of the original: model rows and "..." menu, Use for One Language picker, larger-model main
button, upgrade card, default-changed Undo and follow-ups, Speed test, Model checks, About the model list.
Rename the tab label to Models (style guide 2.1).
Files: `extension/src/screens/tabs/benchmark.ts`, `extension/src/screens/tabs/benchmarkModels.ts`,
`dashboard/js/screens/tabs/benchmark.js`, `extension/src/screens/tabs/engines.ts`, `dashboard/js/screens/tabs/engines.js`,
`extension/src/screens/registry.ts` (label), `dashboard/strings/benchmark.en.json`, `dashboard/strings/engines.en.json`.
Risk: confirmation anchors (`ANCHOR_SECTION`, `ANCHOR_MORE`) and deep links (`extension/src/deepLinks.ts`, "Open Engine",
"Show Model Folders") must target the new home; each moved anchor needs a test that its question opens in view.
Tests: `benchmark.screen.test.ts`, `benchmark.tab.test.ts`, `benchmark.trial.test.ts`, `engines.controller.test.ts`,
`engines.settings.test.ts`, `engines.checks.test.ts`, `sidebar.test.ts` (all under `extension/test/unit/`).

### W6 DONE (delivered inside W4; verified, no further code): Engine "How models run", Backup models, runtime status line

Verified in the tree: Engine sections `how` (count pill of ways) and `backup` (count pill of models), both closed by default; Models runtime line `engineLine` (green "Engine ready" or the first runtime problem, with an Open Engine button); tests `models.screen`, `engines.screen`, `engines.density`, `benchmark.screen` pass. Nothing left under W6.

Engine gets its own closed sections: How models run (Split or Whole model in Ollama, recommendation, memory needed) and
Backup models and memory; Models gets a one-line runtime status with "Open Engine" (green "Engine ready" or the first
runtime problem in words). Section 2 items 1 and 3 of the original.
Files: `dashboard/js/screens/tabs/engines.js`, `extension/src/screens/tabs/enginesLlamacpp.ts` (wayChoices),
`extension/src/screens/tabs/enginesSettings.ts`, `dashboard/js/screens/tabs/benchmark.js`,
`extension/src/screens/tabs/benchmark.ts`, both string files.
Tests: as W4.

### W8 Style guide docs (DONE)

`docs/UI_STYLE_GUIDE.md` 2.1 (tab label Models, placement), 2.3 (Models uses the open project only), 2.4 (screen headers: "This PC" on
machine-wide screens, the project name on project screens), 2.9 (scope areas). Not yet reworded because the tab rename
and the scope areas have not landed; the new numbered rules of this session (no orphan controls, count pills, one
click for reversible acts, no instruction a button can do, failures in the card plus a toast, no hidden-reason
headers) are already in the guide. Also `CHANGELOG.md`.

### W11 "This PC" sidebar area and its screens (DONE except the leftovers below)

Section 14 of the original. Final names: sidebar sections Translate, Check, Setup, This PC. Setup tabs: Languages, After
Translating, Project Settings (tab id `projectSettings`). This PC tabs: Engine, Models, Projects, Background Helper (tab id
`helper`), PC Settings (tab id `settings`). The This PC gear holds Developer functions and the daily online check.
- (a) DONE: `SectionId` "pc", registry, `sidebarModel.ts`, `package.json` view `saropaTranslate.pc`, gear and refresh commands.
- (b) DONE: Settings split into PC Settings and Project Settings; one script (`dashboard/js/screens/tabs/settings.js`) draws the three screens by tab id.
- (c) DONE: Background Helper screen; Projects keeps its one-line status and now opens Background Helper; the all-projects developer list moved to Projects (developer only).
- (d) DONE: each language has a model row on Languages (Use Model, Use the Default, Undo); the Models row menu item opens Languages and the old inline picker is removed.
- Wording sweep DONE: the strings and messages that named Setup > Settings, Engine, Models or Projects name the new places.

Leftovers (not done):
- The read-only "Checked projects" catalog group stays in PC Settings for everyone (it shows which projects allow changes); only the developer list moved.
- Section 14 rows not built: Engine "Translation files" step labeled "This project: {name}", the "This PC" label on "Allow on this PC" in After Translating, and the Languages background-runs line wording.
- Translated copies (Arabic, French) of messages whose English changed keep the old English-keyed text until the translations are redone.
- The new model row on Languages does not show which model a language uses now (the tool status does not expose it); it only sets and undoes.
- `docs/UI_STYLE_GUIDE.md` 2.1, 2.3, 2.4, 2.9 reworded to the shipped structure (W8 done).
Tests: `sidebar`, `inventory`, `settings.tab`, `projects.screen`, `projects.controller`, `languages.tab`, `screens.host`, `after.tab`, `agents`, `translators`, `benchmark.tab`, `engines.controller`, `engines.screen`, `runService.queue` (all under `extension/test/unit/`).

## Known leftovers from the finished audit (Appendix A of the original)

Orphan controls still open: B1 resolved by W5 (Change Folder now on the folder's row); B2, B4, B8 not re-checked.
Header warnings C1 rows 1 to 13: rows 1 and 5 handled by `kit.fold` `fixes`; rows 2 to 4 and 6 to 13 not re-verified.
Messages that tell the person to do what a button could do (C2, 35 strings) are open, except those fixed in the
refusal and Open Settings work. Top-banner cases C3 rows 1 to 4 (`frame.js` run bar, engines top parts) are open.
