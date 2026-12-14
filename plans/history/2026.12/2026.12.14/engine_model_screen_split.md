# Plan: split model choice from runtime setup

Status: PARTLY BUILT. Finished items are recorded in the Finish Report at the end; open items moved to `plans/engine_model_screen_split_remaining.md`.


Owner complaint: picking a model needs Setup > Compare Models and Setup > Engine > Models. Goal: one **Models** screen for choose, size, download, compare and use; one **Engine** screen for the runtime
(Ollama, llama.cpp, how a model runs, folders, memory, backup models, keys). Nothing is removed, only moved.
Rules applied: `docs/UI_STYLE_GUIDE.md` (2, 3.3, 5.4, 7.11, 7.14), CLAUDE.md UI warnings/errors, memory rules
(native look, no modals, inline confirms, one container one signal, hide nothing, undo not confirm, no chores).

## 1. Current state (file:line)

| Control | Where now |
|---|---|
| Tab "Compare Models", title "Which model should translate?" | `extension/src/screens/registry.ts:47`; `dashboard/js/screens/tabs/benchmark.js:1-15`; `extension/src/screens/tabs/benchmark.ts:1-37` |
| Model rows Downloaded / Not downloaded, size, Download, Install llama.cpp, memory/too-big lines | `benchmark.js:105-220`; facts `benchmarkModels.ts:74-121`; download `benchmarkModels.ts:217-250` |
| Compare (sample texts / this project), Use This Model, Try | `benchmark.js:283-300,316,474-494`; `benchmark.ts:434-530`; `benchmarkTrial.ts:147-340` |
| Speed test section | `engines.js:2089-2097,2356` (Engine tab, though it is a comparison) |
| Engine headline + steps Ollama / Model / Translation files | `engines.js:347-383,2138-2150`; `engines.ts` |
| Upgrade card, default-changed Undo, follow-ups (Go Back, Remove old model) | `engines.js:463-546,2151-2159` |
| Models section: machine line, model rows + "..." menu (Make Default, Use for One Language, Download, Remove) | `engines.js:815-891,1886-1982,2199-2260` |
| "Larger model" expander: status, warnings, main button, **Advanced model settings** | `engines.js:1243-1284`; view `enginesLlamacpp.ts:570-680` |
| Advanced > How to run it (Split / Whole model in Ollama) | `engines.js:1290-1309`; `enginesLlamacpp.ts:473-503` |
| Advanced > needs X GB, PC RAM, **llama.cpp build line** (only llama.cpp status) | `engines.js:1310-1318`; string `dashboard/strings/engines.en.json:460-463` |
| Advanced > Model size list, Use This Size, Choose Automatically | `engines.js:1197-1235`; `enginesLlamacpp.ts:428-446,730-757`; `engines.ts:1580` |
| Advanced > Folder (llama.cpp program + model folder, Move, Choose) | `engines.js:1320-1331`; `enginesLlamacpp.ts:326-419,775-860` |
| Backup models and memory expander (fallback, offload per model) | `engines.js:746-764,859-875,2261-2263`; `enginesSettings.ts` |
| Model checks section | `engines.js:1397-1430`; `enginesChecks.ts` |
| Start Ollama at sign-in | `engines.js:1358-1386`; `enginesSignin.ts` |
| Online engines and keys, setting switches | `engines.js:548-715,2169-2198` |
| Folders and disk: Model folder (no path shown, Change Folder) | `engines.js:1921-1950`; strings `engines.en.json:222-224` |
| ... Ollama program and its logs | `engines.js:1431-1556`; `enginesProgram.ts`, `enginesData.ts` |
| ... Unused model files | `engines.js:1087-1178`; `enginesBlobs.ts` |
| ... About the model list (licenses, list date, online lookup) | `engines.js:2280-2303` |

Section mount order: `engines.js:2349-2385`. Paths are drawn as plain `<code>` (not clickable) at
`engines.js:1322,1433,1447,1493-1547`; the kit already turns known paths into links (`dashboard/js/screens/kit.js:1427-1470`,
`extension/src/pathLinks.ts:106`).

## 2. Information architecture

**Setup > Models** (tab id `benchmark` kept; label "Models"; title "Which model should translate?"). Order:
1. In-use line: "Translating with {model}, {size}" + Undo of the last change. One-line **runtime status** with link
   "Open Engine" (green "Engine ready" / the first runtime problem in words, e.g. "llama.cpp needs an update").
2. Model list, one row per model, sizes folded in as sub-rows (section 4). Row: name, kind, chosen size, state
   chip (In use / On this PC / Not on this PC), tick for Compare, "..." menu (Use This Model, Use for One Language,
   Remove, Copy Download Command). Older / too-big rows in a "More models" expander (moved logic `engines.js:2231-2256`).
3. Compare card: texts (sample / this project), language, Compare (ticked rows and ticked sizes), results with
   verdict and next action (Use This Model / Use These Translations + Undo). Try (quick trial) beside it.
4. Upgrade offer and default follow-ups (Go Back, Remove the old model, texts the old model made).
5. Closed: Speed test; Model checks; About the model list (licenses, list date, online lookup).

**Setup > Engine** (runtime only). Order:
1. Headline + steps Ollama / Model / Translation files (Model step keeps one line and "Open Models").
2. **llama.cpp status card** (section 3).
3. Closed: How models run (per model: Split vs Whole in Ollama, recommendation, memory it needs);
   Backup models and memory; Start Ollama at sign-in; Online engines and keys; Folders and disk (section 5).

From need to running model on one screen: Models > tick a size row > Download (in row) > Compare (optional) >
Use This Model (one click, Undo). If the runtime blocks it, the row says so with the fix button that runs the
runtime action in place (Install llama.cpp, Start Ollama), plus "Open Engine" for the rest. No trip required.

## 3. llama.cpp status card (Engine)

Automatic check with spinner (reuses `llamacpp status --format json`, already read by `llamaStatus`,
`enginesLlamacpp.ts:278`). One card, one status (style guide 5.4), four facts as plain lines inside:

| Fact | Green | Non-green | Fix button in the card |
|---|---|---|---|
| Installed | "llama.cpp installed" | red "Not installed" | Set Up llama.cpp (`llamacpp install`, inline confirm, download size) |
| Build vs required | "Build 13023 (needs 12973 or newer)" | yellow "Build X is older than needed Y" | Update llama.cpp |
| Folder exists | path, clickable | red "Folder missing: {path}" | Choose Folder... / Use Default |
| Can start | "Starts" (last start check) | red "Could not start" + Open Log | Set Up Again (`server_broken` path, `engines.en.json:463`) |

Not-needed state (no llama.cpp model chosen or listed): neutral "Not needed: no model uses it", Set Up stays offered.
Models screen: the same status as one line in the runtime status (section 2.1) and in a Qwen 4 row's chip.

## 4. Size rows in the model list (reconcile with the in-flight per-quant Download work)

Another agent is adding per-quant Download rows to the Compare Models picker. That work is the base: its rows
become the size sub-rows below. Item W3 starts only after it merges and extends its shape; it does not rewrite it.
Sub-row per quant (best first, plain names per style guide 3.3; file code only in the tooltip):
"Lowest quality · 21.3 GB download · needs 22.1 GB" + state + action:
- not on PC: **Download** in row (inline confirm with size; progress and errors in the row's run slot);
- on PC: tick for Compare, **Use This Size** (one click, Undo; replaces `llamaQuant` at `engines.js:1207`);
- Choose Automatically once per model when a size is fixed (`engines.js:1230`).
Too-big sizes stay in an expander under the model (hide nothing).

Fixes for the current panel confusion (owner report):
1. **Chosen = 32 GB Best, while 23.4 GB Lower is on this PC.** Chosen and On this PC are separate chips today.
   Fix: the chosen row says "Chosen, not on this PC" with Download (32 GB) and, beside it, "Use the size on this PC
   (23.4 GB)" as one click; the model row's summary names the size it would really run. W3 confirms from
   `quant_source` (`enginesLlamacpp.ts:445`) whether a stored setting or the auto rule picked 32 GB and states it.
2. **"Needs more free memory than is free now" on every size, no fix** (`engines.en.json:513`, `engines.js:1206`).
   It runs anyway, slower (memory-mapped, `enginesLlamacpp.ts:449-452`). Fix: the chosen size alone carries one
   line "Runs slower now: needs {need} GB free, {free} GB free" with **Check Again** (re-reads free memory) and
   "Close other apps to free memory" as the sentence; other sizes show it as neutral info "slower now" with no
   marker (no warning without a fix).

## 5. Folders and disk (Engine)

Every folder the hub uses as one row: plain name, full path (clickable, opens in Explorer via the kit's path
links), size, free space on its drive, **Change** and **Use Default** (Use Default only when not default; Undo
after either). Rows:

| Folder | Path source | Change / Use Default |
|---|---|---|
| Ollama model folder (OLLAMA_MODELS) | `view.machine.storePath` (today only in the machine line) | Change = steps + Copy (hub never edits Ollama env, `engines.js:1916-1919`); decision D1 |
| Ollama program folder | `enginesProgram.ts` `p.folder` | Move Ollama (exists) / none |
| Ollama logs folder | `enginesData.ts` | Open only |
| llama.cpp program folder | `placesFor` `enginesLlamacpp.ts:356` | Choose Folder... / Use Default (`llamacpp folder --set` / unset) |
| llama.cpp model folder (e.g. `f:\Ollama\saropa-llamacpp`) | same | same |
| Hub cache (`SAROPA_TRANSLATE_CACHE_DIR` or `.cache/`) | hub data folder | Open only (W5 checks for an existing setter) |
| Hub logs (`reports\`) | hub data folder | Open only |

Collapsed headers carry the key fact (hide nothing): "Ollama program and its logs · C:\...\Ollama · logs 1.2 GB";
"Unused model files · 3 files, 14.0 GB"; "About the model list · listed 2026-12-10, 12 models". Header text
from data the view already has (`view.program`, `view.ollamaData`, `view.blobs`, `view.machine.listDate`).
Size and free space need a reader: W5 checks `engines` / `llamacpp` JSON first; if a figure is missing, the CLI
adds it (no new entry script; `scripts/.shared/hub/cli/`).

## 6. Compare one quant against any model (one click from Models)

Current flow cannot: `bench_run --candidates` takes fixed IDs (`extension/src/checks/kinds/bench.ts:29`, Q4 =
Qwen 4) and the llama.cpp backend uses the stored or auto quant (`scripts/.shared/hub/engines/llamacpp/backend.py:265-280`).
Try (`run --preview --model TAG`) has no quant either. Missing pieces:
1. `bench_run --quant Q4=UD-IQ1_S` (same shape as `--full-combo`), passed to the llama.cpp maker for that run only,
   never written to engine settings (`scripts/.shared/commands/cmd_bench_run.py:75,323-334`).
2. Result meta records the quant; `bench_report` names it ("Qwen 4, lowest quality 21.3 GB").
3. Screen: a ticked size row becomes a contestant; `benchArgs` (`benchmark.ts:143`) emits `--quant`; ticking two
   sizes of one model runs each as its own contestant (two runs in sequence, ids `Q4@UD-IQ1_S`).
4. Verdict card: "Qwen 4 lowest quality scored X, Qwen 3.5 scored Y on the same 40 texts: Qwen 3.5 is better"
   + Use This Model (or Use This Size). Ties and incomplete runs say so and what to do.
The run is gated on the owner's Compare click and `SAROPA_TRANSLATE_OWNER_GO`; this plan runs nothing.

## 7. What moves where (nothing removed)

| Item | From | To |
|---|---|---|
| Model rows, "..." menu, Use for One Language picker | Engine > Models | Models list |
| Size list, Use This Size, Choose Automatically | Engine > Larger model > Advanced | Models, size sub-rows |
| Larger model main button (Download / Get it) | Engine > Larger model | Models, Qwen 4 row |
| Upgrade card, default-changed Undo, follow-ups | Engine top | Models top |
| Speed test, Model checks, About the model list | Engine sections | Models, closed sections |
| How to run it (Split / Whole in Ollama) | Advanced | Engine > How models run |
| llama.cpp build line, install/update | Advanced | Engine > llama.cpp status card |
| llama.cpp folders, Move, Choose | Advanced > Folder | Engine > Folders and disk |
| Backup models and memory | Engine > Models | Engine, own section |
| Machine line (card, free disk) | Engine > Models | Models (above rows) and Folders (per drive) |

## 8. Warnings and fixes (both screens)

| Warning | Fix (same card) |
|---|---|
| Models: status failed / state unknown | Check Again + Open Log (`benchmark.js:202-206`); + Open Engine (`:217`) |
| Row: needs llama.cpp / update | Install / Update llama.cpp in row |
| Row: chosen size not on this PC | Download, or Use the size on this PC |
| Row: chosen size slower now (memory) | Check Again; sentence "close other apps" |
| Row: too big for graphics card | neutral info, Allow partly in memory (link to Backup models and memory) |
| Row: not enough disk | Open Engine > Folders and disk (scrolls to the drive's row) |
| Row: download failed / Compare held | Try Again + Open Log in row / sentence on what to tick (`benchmark.js:223`) |
| Preview needs approval | Open Languages (`benchmark.js:394`) |
| Runtime status line not green | Open Engine (lands on the card that warns) |
| Engine: Ollama not running / missing | Start Ollama / Get Ollama (flow step) |
| Engine: llama.cpp states | section 3 table |
| Engine: model folder disk low | Change steps + Copy, open (`engines.js:1938-1940`) |
| Engine: program folder / data / big log | Move Ollama, Finish Recovery, Clear Log (existing) |
| Engine: unused files | Delete / Move (existing, Undo where reversible) |
| Engine: online key missing / sign-in start off | Add Key (opens field) / Start at Sign-In |
| Engine: model check verdict | Check This Model (moves to Models) |

## 9. Decisions for the owner

- D1: Ollama model folder Change. Keep "steps + Copy" (hub never edits Ollama env) or let the hub set the user
  `OLLAMA_MODELS` variable with Undo. Recommended: hub sets it with Undo (hub manages everything).
- D2: Tab label "Models" replacing "Compare Models" (style guide 2.1 update). Placement per section 14.
- D3: Models' project-texts pick conflicts with style guide 2.3 ("No screen asks for or switches the project").
  Recommended: allow it on machine-wide screens only, defaulting to the open project; 2.3 reworded by W8.

## 14. Scope-based placement (machine-wide vs this project)

Today Setup mixes scopes. Proposal: two sidebar areas.
- **This PC** (machine-wide, same for every project): Engine, Models, Projects, Background Helper (helper and
  idle settings moved out of Settings), PC Settings (the machine-wide part of Settings, incl. the catalog).
- **Setup** (the open project): Languages, After Translating, Project Settings (Settings' "This project" part).

Mixed-scope controls, each moved or labeled with its scope:

| Control | Now | Placement |
|---|---|---|
| Engine "Translation files" step (`engines.ts:690`) | Engine flow | stays as status, labeled "This project: {name}", fix opens Setup > Languages |
| Use for One Language picker, per-language model (`engines.ts:1408-1427,1671`) | Engine row menu | Setup > Languages (per-language model column); Models row menu links there |
| Background runs line (`languages.en.json:64-67`) | Languages | one line + link to This PC > Projects |
| "Allow on this PC" (`afterRunSteps.ts:6,835`) | After Translating | stays (per step), labeled "This PC" |
| "This project" group (`settings.ts:1417`) | Settings | Setup > Project Settings |
| All-projects developer list (`settings.ts:1997`) | Settings | This PC > Projects (developer only) |
| Helper / idle settings, idle banner (`projects.js:152-155`) | Settings, Projects | This PC > Background Helper; Projects keeps a one-line status + link |
| Compare "This project's texts" (`benchmark.ts:63,364`; `benchmarkTrial.ts:260`) | implied open project | Models: project picker (registered projects from Projects; default the open one; D3) |

Every machine-wide screen header says "This PC"; every project screen header names the project (style guide 2.4).

## 10. Work items (Sonnet, run in this order; parallel where marked)

Every brief repeats: CLAUDE.md scope, UI warnings/errors rules, read `docs/UI_STYLE_GUIDE.md`, no new files in
`scripts/` root, no model/translation/download run, install nothing, focused tests only, comment every change,
changelog entry, report every warning on the touched screen with its fix.

- **W0 (wait):** the in-flight per-quant Download rows, and the "Models 4" header fix, merge first.
- **W1 Bench quant input (parallel with W2, W5).** `scripts/.shared/commands/cmd_bench_run.py`,
  `scripts/.shared/bench/llamacpp_client.py`, `scripts/.shared/hub/engines/llamacpp/backend.py` (per-run override only),
  `scripts/.shared/commands/cmd_bench_report.py`, strings in `scripts/.shared/hub/l10n/locales/en/`.
- **W2 llama.cpp status card (parallel).** `extension/src/screens/tabs/enginesLlamacpp.ts` (new `llamaStatusCard` view),
  `dashboard/js/screens/tabs/engines.js` (new part, mount), `dashboard/strings/engines.en.json`.
- **W5 Folders and disk rows (after W2, same files as W2 in engines.js).** `engines.js` (diskFolder, folders section,
  collapsed headers), `extension/src/screens/tabs/engines.ts`, `enginesProgram.ts`, `enginesData.ts`, `enginesBlobs.ts`,
  `engines.en.json`; CLI figure additions in `scripts/.shared/hub/cli/engines.py` / `llamacpp.py` if needed.
- **W3 Size sub-rows on Models (after W0).** `extension/src/screens/tabs/benchmarkModels.ts`, `benchmark.ts`,
  `dashboard/js/screens/tabs/benchmark.js`, `dashboard/strings/benchmark.en.json`; reads quant data via
  `enginesLlamacpp.ts` exports only (no edit there).
- **W4 Move model rows, menu, upgrade, follow-ups, speed, checks, about to Models (after W3, W5).**
  `benchmark.ts`, `benchmark.js`, `benchmarkModels.ts`, `engines.ts`, `engines.js` (remove-from-Engine is a move:
  same views re-rendered on Models), `extension/src/screens/registry.ts` (label, D2), both string files.
- **W6 Engine "How models run" + Backup models section + runtime status line on Models (after W4).**
  `engines.js`, `enginesLlamacpp.ts` (wayChoices), `enginesSettings.ts`, `benchmark.js`, `benchmark.ts`.
- **W7 Quant contestants + verdict (after W1, W3).** `benchmark.ts` (`benchArgs`), `benchmarkTrial.ts`,
  `extension/src/checks/kinds/bench.ts`, `benchmark.js`, `benchmark.en.json`.
- **W9 Count pill, shared (parallel with W1; before W2-W6 touch folds).** `dashboard/js/screens/kit.js` (`fold`,
  `kit.js:652-720`: `count` required, worst `level` from items; groupedList collapsed groups use the same pill),
  `engines.js` `section`/`more` (`engines.js:1563,1601`) call through it; new check test
  `extension/test/unit/screens.collapsible.test.ts` (section 13). Then per-screen fixes, one agent per file group:
  (a) problems.js, issues.js, reports.js; (b) translate.js, overview.js, review.js, finish.js; (c) after.js,
  languages.js, settings.js, website.js; (d) activity.js, progress.js, benchParts.js, benchmark.js (after W7).
- **W10 Orphan-control audit (after W9, read-only first).** Lists every button whose target value is not shown
  beside it, by file:line, across `dashboard/js/screens/tabs/*.js`; fixes go to the owning file group of W9.
- **W11 Scope areas (after W4, W6; section 14).** (a) sidebar + registry: `extension/src/screens/registry.ts`
  (new `SectionId` "pc"), `extension/src/sidebar.ts`, `extension/src/sidebarModel.ts`, `extension/src/deepLinks.ts`.
  (b) Settings split: `extension/src/screens/tabs/settings.ts`, `dashboard/js/screens/tabs/settings.js`,
  `projectSettings.ts`, `dashboard/strings/settings.en.json`. (c) Projects + helper: `projects.ts`,
  `dashboard/js/screens/tabs/projects.js`. (d) Per-language model to Languages: `engines.ts`, `languages.ts`,
  `dashboard/js/screens/tabs/languages.js`. (e) Models project picker: `benchmark.ts`, `benchmarkTrial.ts`,
  `benchmark.js`. (a) first; (b), (c) parallel; (d) after W6; (e) after W7.
- **W8 Style guide + docs (last).** `docs/UI_STYLE_GUIDE.md` 2.1, 2.3 (D3), 2.4, 2.9 (scope areas) and the two new
  rules of section 13 (numbered in section 7), `CHANGELOG.md`.

## 11. Tests (focused, by path)

- W1: `scripts/.shared/bench/tests/test_runner.py`, `scripts/.shared/hub/tests/test_llamacpp_bench.py`,
  `scripts/.shared/hub/tests/test_llamacpp.py` (all import `_isolation`/bench env first).
- W2: `extension/test/unit/engines.llamacpp.test.ts`, `extension/test/unit/engines.screen.test.ts`.
- W5: `extension/test/unit/engines.density.test.ts`, `engines.program.test.ts`, `engines.data.test.ts`,
  `engines.blobs.test.ts`, `extension/test/unit/screens.kit.test.ts` (path links).
- W3, W7: `extension/test/unit/benchmark.screen.test.ts`, `benchmark.tab.test.ts`, `benchmark.trial.test.ts`.
- W4, W6: the above plus `engines.controller.test.ts`, `engines.settings.test.ts`, `engines.checks.test.ts`,
  `extension/test/unit/sidebar.test.ts` (label).
- W11: `sidebar.test.ts`, `benchmark.trial.test.ts`, plus the existing settings, projects and languages unit tests
  under `extension/test/unit/` (the agent lists them by path before running).

## 12. Risks

- engines.js (2432 lines) is shared by W2, W5, W4, W6, W9: strictly sequential on that file. Confirmation anchors move (`ANCHOR_SECTION`, `ANCHOR_MORE`, `engines.js:1792-1798`): every moved anchor gets a
  test that its question opens in view on the new screen.
- Deep links and other screens' "Open Engine" / "Show Model Folders" (`deepLinks.ts`, `benchmark.js:72`) must
  target the new home of each item.
- Per-run quant override must not leak into engine settings (W1 test asserts settings unchanged after a run).
- Density limit (about six controls open): size sub-rows stay under their model row's expander except the chosen one.

## 13. Project-wide rules (owner; added to the style guide by W8)

- **R1 No orphan controls.** A control never appears without the value it acts on beside it: no Change Folder
  without the folder path, no Use This Size without the size. Known case: `engines.js:1933` Change Folder with no
  path; W5 puts it on the folder's row. W10 audits every screen.
- **R2 Every collapsed section shows a count pill** (items inside; worst status color where items carry status).
  No collapsible without one. Single source: `kit.fold` (`kit.js:652`) owns the pill; no screen draws its own.
  Check: `extension/test/unit/screens.collapsible.test.ts` mounts each screen with fixture data and fails when a
  rendered fold header has no pill; a source scan in the same test fails on `<details>` or a fold built outside
  `kit.fold`. A fold whose items are not countable (free text) shows a pill with its key fact instead; the test
  allows only folds marked that way.
- **Audit (W9 first step):** list every collapsible with file:line and what its pill shows. Known sites by
  `kit.fold(`/`<details>` count: problems.js 10, engines.js 6 (+ `section`/`more` wrappers), overview.js 5,
  translate.js 5, after.js 4, issues.js 3, languages.js 3, reports.js 3, settings.js 3, website.js 3,
  benchParts.js 2, finish.js 2, review.js 2, activity.js 1, benchmark.js 1, progress.js 1; plus kit groupedList
  collapsed groups (`engines.js:2254` "More models"). The audit table goes in this plan's appendix before fixes.
- **Header warnings:** the same audit flags every header-level warning icon whose reason and fix are not stated
  in the header's fix lines or the card it opens. Known case: Setup > Engine "Models 4 [warning]"
  (`engines.js:2025`): bare count reads like "Qwen 4", triangle has no reason. That instance is being fixed by
  another agent now; the sweep covers every other header, and the pill makes counts unambiguous ("4 models").

## Appendix A. W9 audit (read-only sweep; facts, no fixes made)

All `file:line` below are in `dashboard/js/screens/tabs/` unless a directory is given; `kit.js` is `dashboard/js/screens/kit.js`.
The pill is `kit.fold`'s `count` (`kit.js:656`, unit-less number; no word). "none" = the fold is built with no `count`.
`extension/src/screens/` holds no collapsible: `kit.fold(`, `<details>` and `createElement('details')` find nothing there; the
`collapsed` hits in `extension/src/screens/duplicates.ts:34,63,73,77,125,151,161` are a data field of the duplicate-keys report, not a UI fold.
`extension/test/unit/screens.collapsible.test.ts` (R2) does not exist yet.

### A. Collapsibles (58 rows)

Rows whose pill is "yes" already have one. "Should show" is for rows without one.

| # | file:line | Header shows | Count pill | Pill should show |
|---|---|---|---|---|
| 1 | after.js:143 | "Details" (per step) | none | not countable (buttons Run/Disable/Open Log/Edit/Remove); key fact: last run result |
| 2 | after.js:290 | Add or Edit step form | none | not countable (form); key fact: "Editing {step}" or "Draft" |
| 3 | after.js:418 | "Add steps" (presets + form) | none | number of presets offered ("N steps to add") |
| 4 | after.js:423 | "More" (log folder, app files) | none | key fact: the log folder; or count of lines inside |
| 5 | benchmark.js:250 | Advanced (title set at :592) | none | count of advanced sections inside (unverified which) |
| 6 | engines.js:541 | Follow-ups | yes, `actions.length` | ok; should read as "N follow-ups" |
| 7 | engines.js:1276 | larger model "Advanced" | none | key fact: chosen size, or count of sizes ("N sizes") |
| 8 | engines.js:1571 via 2349 | Models | yes `view.models.length` (:2025), bare "4" next to warning | "4 models" |
| 9 | engines.js:1571 via 2350 | Start Ollama at sign-in | none (:2031) | not countable; key fact: on/off |
| 10 | engines.js:1571 via 2352 | Model checks | none (:2037) | count of checks ("N checks") |
| 11 | engines.js:1571 via 2353 | Engines (online) | yes `shownEngines.length` (:2042) | "N services" |
| 12 | engines.js:1571 via 2354 | Folders | none (:2045), note = disk line | count of folders ("N folders") |
| 13 | engines.js:1571 via 2356 | Speed test | none (:2096) | not countable; key fact: last result or "not run" |
| 14 | engines.js:1602 via 2348 (llama) | larger model title | none (:2056) | key fact: model name and state |
| 15 | engines.js:1602 (settings) | model settings | yes `settingRows.length` (:2060) | "N settings" |
| 16 | engines.js:1602 (online) | more engines | yes `laterEngines.length` (:2064) | "N more services" |
| 17 | engines.js:1602 (files) | folders files | none (:2069) | count of folders listed (data + program) |
| 18 | engines.js:1602 (cleanup) | model cleanup | none (:2073) | count of stores found (`blobs`) |
| 19 | engines.js:1602 (about) | about folders | none (:2076) | not countable (free text); key fact: lookup state |
| 20 | engines.js:2255 (kit.groupedList, `collapsed: true`) | "More models" group | native group count pill (`kit.js:843`, from `group.count`) | ok; unverified that `laterRows.length` is passed as `group.count` |
| 21 | engines.js:1119 (raw `<details>`) | "Why" unused files | none | count of unused files; raw `<details>` bypasses `kit.fold` |
| 22 | engines.js:1512 (raw `<details>`) | "Show files" | none | count of files; raw `<details>` bypasses `kit.fold` |
| 23 | finish.js:241 | History | yes `state.history.length` | ok |
| 24 | finish.js:615 | Project checks (gates) | none; level + word + note | count of gates (`g.gates.length`) |
| 25 | issues.js:850 (raw `<details>`, per issue) | issue head slot | none | not countable (one issue); key fact: status; raw `<details>` |
| 26 | issues.js:1191 | add-issue form | none | not countable (form); key fact: none |
| 27 | issues.js:1260 | developer QA list | yes `qa.rows.length` | ok |
| 28 | languages.js:477 | "Tone and wording" | none | count of sections inside (run, regional, names) or the settings they hold |
| 29 | languages.js:555 | "Files, changes, commits and old project data" | none; level + note "Open this section for the fix." | count of items needing attention (worst color); see C1 |
| 30 | languages.js:129-145 (`flattenFolds`) | removes Overview's notes fold inside #29 | n/a | n/a (replaces folds with titled sections, so no pill by design) |
| 31 | overview.js:316 | app languages | yes `texts.languages.length` | ok |
| 32 | overview.js:1006 | project notes | none; count is inside the title text (`tp("overview.notes.title", notes.length)`) | move count into the pill ("23") |
| 33 | overview.js:1096 | "Show all N" manifest text changes | none; count inside the title text | move into the pill |
| 34 | overview.js:1153 | "N places" per note group | none; count inside the title text | move into the pill |
| 35 | overview.js:1753 | Progress chart | none | count of languages charted |
| 36 | problems.js:413 | causes list | yes (`:2148`, broken + warning) | ok |
| 37 | problems.js:456 (groupedList `collapsed:` groups) | label/unused/lang maybe-used groups | native group pills | ok |
| 38 | problems.js:1504 | earlier undos | yes | ok |
| 39 | problems.js:1567 | plurals file | yes `f.texts` | ok |
| 40 | problems.js:1721 | long translations | yes only when texts remain (`:1717-1720`); none while it holds only a result | ok |
| 41 | problems.js:1730 | old tool's bad translations | yes `bad.found` | ok |
| 42 | problems.js:1823 | past failed reports | yes | ok |
| 43 | problems.js:1827 | failed texts | yes `f.items \|\| null` (none at 0) | ok |
| 44 | problems.js:1894 | needs a person | yes | ok |
| 45 | problems.js:1902 | broken files | yes `files.length` | ok |
| 46 | problems.js:1947 | removals | yes `r.texts` | ok |
| 47 | reports.js:51 (`card`) | Files card | yes only when caller passes it (`:392` yes, `:378` null) | ok; other callers of `card` use none (only two call sites) |
| 48 | reports.js:401 (`part`) | release parts (include, gate, readme) | none; word instead (`reports.gate.<state>`) | count of items in the part (languages in include, checks in gate) |
| 49 | reports.js:438 | "new README table" | none | not countable (preview text); key fact: file name |
| 50 | review.js:376 | Tools | none; note + level at :240 | count of tool sections (steps, redo, actions, restore, past) |
| 51 | review.js:864 | Narrow | none; static note | not countable (filters); key fact: active filter count |
| 52 | settings.js:555 | "set-more" line list | yes | ok |
| 53 | settings.js:1307 | every Setup section (`sectionFor`) | yes only setup (`:1444`) and history (`:1452`); every other call passes `null` (`:1425`, `:1429`, `:1435`, `:1453`, `:1465`, `:1466`) | count of settings rows in the section (catalog groups have rows); project/background: count of rows |
| 54 | settings.js:2029 | "App-wide settings" | none; note counts warnings (`kit.tp("settings.appwide.note_short")`) | count of sections inside |
| 55 | translate.js:98 (`card`) | regional, differences, list cards | yes only `differences` (`:1219`, `total \|\| null`); regional and list pass none | regional: count of changes; list: count of texts |
| 56 | translate.js:1053 | regional changes preview | yes | ok |
| 57 | translate.js:1602 | reuse locales | none | `s.reuseLocales.items.length` ("N languages") |
| 58 | translate.js:1782 / 1801 | Languages (yes via `:394`) / "This run" (none) | Languages yes; This run none | This run: not countable (summary); key fact: the run's text count |
| - | website.js:47 | card (texts, build, sitemap, gate, scope, test) | none; gate (`:248`) and scope (`:338`) put "x of y" in `note`, not the pill | pill = shipped files / skipped files; texts/build/sitemap/test: key fact |
| - | website.js:87 | files written / would write | yes `files.length` | ok |
| - | website.js:291 | generator cards | none | not countable; key fact: generator state |
| - | activity.js:266 (raw `<details>`) | "Also on this PC" | none | count of Saropa processes found (`others.rows.length`); raw `<details>` |

Totals: 58 numbered rows (row 30 is a non-fold note) plus 4 unnumbered rows (website.js:47, :87, :291, activity.js:266) = 62 rows. `kit.fold(` call sites: 60 in 16 files (engines `section()` and `more()` wrappers feed rows 8-19). Raw `<details>`: 4 (activity.js:266, engines.js:1119, :1512, issues.js:850). `groupedList` collapsed groups: 2 sites (engines.js:2255, problems.js:456). Rows with no pill today: 37 (rows 1-5, 7, 9, 10, 12-14, 17-19, 21, 22, 24-26, 28, 29, 32-35, 48-51, 53, 54, 55, 57, 58, website.js:47, :291, activity.js:266); rows 53, 55 and 58 are partial (some instances have one).

Row-expanders that are not sections (outside R2): `kit.js:1029` (list row toggle), `overview.js:787` (language row toggle), `kit.js:841` (group toggle, has its own count).

### B. Orphan controls (14 rows)

Row = a button whose target value is not beside it (same row/line).

| # | file:line | Control | What is missing beside it |
|---|---|---|---|
| 1 | engines.js:1933 (card at :1931-1949) | "Change Folder" (`engines.folder.change`) | the Ollama model folder in use; the card has a title and intro (:1947-1948) but no path; button is hidden while the disk is low (:1938) |
| 2 | engines.js:1326-1330 (`llamaAdvanced`) | Move llama.cpp / Choose Folder... (`v.folderButtons`, `v.move.button`) | paths are listed above as separate `<p>` lines (:1321-1323) under the heading; buttons sit after the list, not on a path's row; two paths, one button group (no way to tell which path Choose Folder changes) |
| 3 | engines.js:1067-1068 (`blobsStore`) | Open Folder / Move / Delete per store | path is on the same row (:1060): ok; Move's destination select (:1031-1035) shows only when a model is checked; the destination for Delete/Move of the whole store is not named on the button. Not an orphan for Open Folder; listed for Move (target folder hidden until a model is ticked) |
| 4 | engines.js:1033 (select `engines.blobs.move_to`) | Move to dropdown | no current folder named in the select's own label (only "Move to"); the source is on the store row above |
| 5 | engines.js:1207-1208 (`llamaSizeRow`) | Use This Size | NOT an orphan: size heading and facts are in the same `<li>` (:1209-1213); recorded as verified-ok |
| 6 | languages.js:314 (via `placeRow` :307-316) | Change Folder... / Change File... | NOT an orphan: path (`<code class="kit-path">`) is in the same row (:310); verified-ok. Same for translate.js:1265-1266 (`placeRow` there; unverified body) |
| 7 | languages.js:445 | "Open Projects" (`languages.background.change`) | the label says "Change" in its string key but reads "Open Projects"; the on/off words are beside it (:443) so the value is present; the button's name does not say it changes background runs |
| 8 | overview.js:1804 (`ov-change-languages`, built at :1757, in `.ov-languages-head`) | Change Languages | the language list is below the header (`v.rows`), visible only while the Languages section is expanded rows; with the Progress fold closed and the filter set to a status, the shown languages are a subset, so the button acts on the full set but the full set is not stated beside it |
| 9 | overview.js:676 | Change Languages per row | row names its own language (`ov-row-toggle`); button is in the expanded row: ok; recorded for completeness (verified-ok) |
| 10 | translate.js:441, :448 | Change Languages / Change Model | NOT orphans: value is in the same line (`languagesText(rows)`, `modelText`); verified-ok |
| 11 | review.js:308 | Change Model | NOT an orphan: model name `p.modelName` is beside it (:306-307); verified-ok |
| 12 | settings.js:416, :457 | Choose Folder... / Choose Program... | NOT orphans: path or "Ollama's own choice"/"Automatic" is in the same row (:415, :456); verified-ok |
| 13 | settings.js:742 | Open Folder (`settings.folders.open`) | the select to its left names the folder to open; value is the select's current option: ok (verified-ok) |
| 14 | after.js:274 | Choose Script... | the script field is beside it (`field(t("after.script"), script)` :277): ok (verified-ok) |

Orphans proper (value not beside the control): rows 1, 2, 4, 8 = 4; row 3 is partial (Move's destination is hidden until a model is ticked). Verified ok: rows 5, 6, 9-14 = 8. Row 7 is a naming issue, not an orphan. Not swept line by line: `problems.js` row buttons, `finish.js` file rows, `projects.js` rows, `overview.js:1525` and `:1556` (Remove Name, Switch Base; the row names the item at :1553, unverified).

### C. Warnings without reason or fix; messages doing a button's job; top banners; confirm cards

#### C1. Warning headers / levels lacking reason and fix in the same card (13 rows)

Excludes engines.js:2025 (Models header, in-flight by another agent).

| # | file:line | What shows | Lacks |
|---|---|---|---|
| 1 | languages.js:555-556 (+ `languages.en.json:4`) | red/yellow header "Files, changes, commits and old project data - Open this section for the fix." | reason and fix. Level comes from `levels` at :553: `files.level` (:401), `notes.level` (:422, `problem` if any note is `problem`, else `attention` for ANY note), `needsAllow` (:550), `legacy.level`. Known case: 23 notes about scripts (`mt_backtranslate_audit.py` etc.) set `attention` through :422 although the fix (Add to Settings / Fix Literal Text) is inside notes' own cards. Fold opens by default only for `files.level \|\| needsAllow` (:558), never for notes, so a header-red note case is closed with no reason or fix on the header |
| 2 | overview.js:1006-1008 | notes fold header; note = generic `overview.notes.next` | reason (which note, which file); fix is "click the refresh icon" (see C2) |
| 3 | engines.js:2056 | larger-model expander `level` with no note/count | reason (open by default only while it warns, `:2057`) |
| 4 | engines.js:2065 | "more engines" expander `level` + count, `open: false` | reason and fix: closed with a warning icon and no line; only `sections.online` shows fix lines under its own header (:2042) |
| 5 | engines.js:2069-2070, :2073, :2076 | folder-files, cleanup, about expanders `level` only | reason on the header (open by default when warning, fix inside) |
| 6 | settings.js:1401, :1422, :1429, :1435, :1482, :1513 (`failed_note`) | section headers red because the settings check failed; note = `settings.failed_note` | the fix is "the card at the top" (a pointer, not an act); sections hold no fix |
| 7 | problems.js:1730 | "bad translations" header `attention` + count, closed by default (no `open`) | reason on header; fix button (Forget) only inside the closed fold |
| 8 | problems.js:1894 | "needs a person" header `attention` + count, closed | same: no reason/fix on header |
| 9 | problems.js:1947 | removals header `attention` when `repeats \|\| unreadable`, closed | reason (which) and fix on header; `problems.removals.unreadable` says "Use Refresh" |
| 10 | problems.js:1827 | failed texts header `problem` when `f.state === "failed"` with `f.items` 0 (closed, `open: f.items > 0`) | reason and fix on header |
| 11 | issues.js:1260 | developer QA list `level: worst`, no open | reason on header |
| 12 | translate.js:980-981, :1172-1175, :1231-1232 (`card(..., "problem", ..., false)`) | regional / differences / list cards red, closed (`open=false`) | reason and fix: `partFailure` / buttons inside the closed card, nothing on the header |
| 13 | finish.js:615-616 | gates header `level` + word, note empty once run (`g.worst === null` only) | reason on header for a failed gate; fix inside; reports.js:51 / :401 pass `level` with callers' fix inside (unverified per caller) |

Other warning sites found (not exhaustive, each has a reason and a fix in the card unless listed above): engines.js:677-698 (yellow setting banners with button/sentence), engines.js:1556 (data card), engines.js:1999-2004 (unavailable card with buttons), overview.js:908-921 (save bar), languages.js:589 (legacy line markers, level from :623-628).

Phantom "N changes to the project's languages is not saved yet" (`overview.en.json:150-151`): drawn by `overview.js:894-921` (`saveBar`), placed at `languages.js:270`. Its count is `config.save_preview.diff.length` (`extension/src/screens/tabs/overview.ts:671-674`), the number of diff entries of any field, not only languages, while the sentence says "languages". The bar is `attention` (:921) with the Save button; a diff entry that Save would not change shows the bar anyway (cause of the empty diff entry not traced).

#### C2. Messages telling the user to do what a button could do (35 strings)

`dashboard/strings/` (`*.en.json:line`); a button for each act exists or could sit in the card.

"Refresh" / "refresh icon" / "Check Again" / "Look Again" (tell the user to find a header control):
benchmark 20, 145, 146 (also "Start Ollama on Setup > Engine"), 215; engines 19, 78, 79, 85, 86, 152, 412, 414; overview 195, 196, 199, 218; problems 31, 32, 142, 358, 399; review.en 133; finish 114; languages 111, 112; after 30 (open log + "check again").

"Try again" / "press the same button" with no Try Again control named in the string (the card's own button exists in most; the string only points to it): benchmark 10, 12, 90, 93, 185, 189, 197 (also "Download it on Setup > Engine, then try again"), 211; engines 167, 168, 378; finish 11, 88, 120, 121, 156, 158; issues 158, 159; projects 32, 38, 39; reports 128; review 26; settings 293, 294, 295, 298, 300.

"Open X then Y" / "go to Setup > ...": a navigation button in the card could replace the sentence: benchmark 137, 146, 197; finish 18, 19, 52, 90; issues 162, 175, 188; overview 65, 71, 297; problems 285; reports 21; engines 148-152 ("Update Ollama, then download again"), 330, 391; languages 85.

#### C3. Errors in a top banner, or on Activity only

| # | file:line | Fact |
|---|---|---|
| 1 | frame.js:504-523 (`placeRun`), `frame.js:111` run-bar | a run with no anchor, or whose card is not drawn, puts its run bar (with failure, Open Log, fix) in the screen header (`screen.insertBefore(runBox, body)` :512); same for the paused bar (:519) |
| 2 | frame.js:548-552 | a run whose tab shows the result (`run.inTab`) hides the bar after it ends, so a failure is only in that tab's own line |
| 3 | engines.js:2358 | `confirm`, `unavailable`, `error`, `upgrade`, `changed`, `follow`, `settingBanners` are drawn first in the Engine holder (top of screen); `error` (:2129-2132) is the whole-screen read failure, `settingBanners` (:677-698) are the two yellow banners (named "banners" in code) |
| 4 | engines.js:2121, :1881 | the engine confirm bar falls back to the top `confirm` part |
| 5 | activity.js:25, :51, :189, :207 | failed jobs and memory failures are drawn as Activity rows (`problem` level, verdict text); the Activity tab is the only place those rows are drawn; the clicked card gets a line only through the host's run-slot routing (commit `ba13d2e0` for helper jobs; other job kinds unverified) |
| 6 | extension/src/extension.ts:1097-1098, :2191, :2784, :2823, :2888-2889 | notifications (`showErrorMessage`/`showWarningMessage`) for errors; notifications are allowed by guide 7.6/7.14 only for no-card actions; per-site card mirroring unverified |
| 7 | languages.js:731 (`failedCard`), engines.js:2129, finish.js:653/726, after.js:406, benchmark.js:337, projects.js:187, reports.js:174/387, review.js:762, settings.js:1796, translate.js:364/1727, website.js:201, problems.js:698 | screen/tab read failures drawn as `kit.failure` cards at the top of their own tab (a read has no clicked button); each has Try Again or fix; not action errors |
| 8 | extension/src/services/cancelStuck.ts:126 | comment records an earlier refusal that had been shown as a banner ("Refresh status, then try again"); no banner remains in `dashboard/js`: `grep -i banner` finds only comments and the engine `settingBanners` (:677-698) |

#### C4. Inline confirm-card pattern (pending-confirm state with a repeated action button and Cancel)

One kit component: `kit.confirmBar` (`kit.js:2215-2240`: text, the action's own label button, `kit.confirm.cancel` at :2226, backup line :2236), placed by `kit.confirmPlacer` (`kit.js:2268`). Sites that build it (11 files, 20 call sites):
after.js:61-63; engines.js:1881 (+ `confirming` :139); finish.js:428, :487, :552, :624; issues.js:338-343; languages.js:707; overview.js:144-147 (`confirmFor`, used at :897, :915); problems.js:425 (placer) + `barFor` :3124; review.js:277; settings.js:1783; translate.js:1575, :1773; website.js:69-71; benchmark.js:255 (placer).
Fallback "top" slots where the bar has no card: benchmark.js:255 (`parts.confirm`), issues.js:338 (`slots.confirmTop`), problems.js:425 (`parts.confirm`), review.js:277 (`p.confirm`), translate.js:1773 (`view.confirm`), engines.js:2358 (`confirm`).
Style guide 7.3 limits the bar to irreversible acts and the gear option "Ask before every file change"; whether each site is gated that way is unverified.

### Counts

- Table A: 62 rows (58 numbered, 4 unnumbered); 37 without a pill today (3 of those partial); 4 raw `<details>`; 2 groupedList sites. Extension: 0 collapsibles.
- Table B: 14 rows; 4 orphans (B1, B2, B4, B8), 1 partial (B3), 8 verified ok, 1 naming issue (B7).
- Table C1: 13 rows plus the phantom-banner note. C2: three string groups (refresh/check-again, try-again, navigation text; strings can appear in more than one group). C3: 8 rows. C4: 1 component (`kit.confirmBar`), 20 call sites, 6 top-slot fallbacks.

## Finish Report

Completed 2026-12-14. Scope of this file: the items below were built; the open items live in `plans/engine_model_screen_split_remaining.md`.

### Done

| Item | What | Commit |
|---|---|---|
| W1 | `bench_run --quant ID=SIZE`: one llama.cpp size for a single run, never written to engine settings; run meta records `quant` | `bbd3c0ec` |
| W2 | Setup > Engine llama.cpp status card (installed, build against needed, folder, starts) with its fix in the card | `9ac601bb` |
| W3 + W7 | Compare Models: each size of Qwen 4 is a sub-row (Download, Compare tick, Use This Size); ticked sizes are compared and end in one plain verdict card | `2e97a61e` |
| W5 | Folders and disk rows (path, size, drive space, Change, Use Default, Undo); `engines model-folder` sets OLLAMA_MODELS with Undo; l10n bundle regenerated | `648ed152`, `148b6f46`, `5362717a` |
| W9 | Count pill on every collapsible (`kit.fold` / `kit.pill`), quiet style, `screens.collapsible.test.ts`, per-screen folds | `79e5a550`, `6f4ca257`, `26e8b726`, `3d2c9b1a`, `28f83b86`, `eb9b9071` |
| W10 | Orphan-control, header-warning, banner and confirm-card audit: Appendix A below | plan appendix |

### Decisions settled

- D1: the hub sets the Ollama model folder itself, with Undo (built in W5).
- D2: the tab is renamed Models and sits after Engine (not yet applied; see the remaining plan).
- D3: Models uses the open project only, no project picker; the section 14 table row for a Models picker is superseded.

### Not done (moved)

W4, W6, W8, W11 and the Project Settings screen: `plans/engine_model_screen_split_remaining.md`.

### Tests

Focused files per item as listed in section 11 passed in the agents' reports (`tsc` clean); a live run of the new screens in VS Code is unverified.
