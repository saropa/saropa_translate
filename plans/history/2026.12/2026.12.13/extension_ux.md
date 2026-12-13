# Saropa Translate in VS Code: user experience plan

> **Archived 2026-12-13.** Built (Waves 1-2, visual pass, click path, walkthrough, old checks folded in, old pages removed). The real-window check is in `bugs/human/WINDOWS_AND_REAL_CLIENT_CHECKS.md`; functions with no control are in `docs/SIDEBAR_UNWIRED_FUNCTIONS.md`.

**Status (2026-11-30): in build.** The owner's rulings of 2026-11-29 (O1, O2, O7; no Project tab;
Overview as the dashboard; Setup flowchart) override this text where they differ. On `main`: Waves 1 and 2
(screen host, check scheduler, run service, UI kit, all nine tabs less Project, the Python commands
`health`, `repair`, `render`, `lookup`, `projconf`, `guard`, `engines`, the hover and the screenshot
tool), the per-tab visual pass, the click path for typed-yes commands (7f30b12), the walkthrough (2a1770a)
the old checks folded into the project check (W3-2, 84202c2), and removal of the old pages with the
strict inventory test (step 14, W4-1; gaps in `docs/SIDEBAR_UNWIRED_FUNCTIONS.md`). Unverified: the release build with screenshots for the owner
(W4-Z, no record) and any check in a real VS Code window (tests use fakes;
`bugs/human/EXTENSION_ON_REAL_PC.md`). The work breakdown and rulings are in `d:\tmp\st_wt\BUILD_PLAN.md`
(outside the repository).
Written 2026-11-29 against `origin/main` at `464f8e5`. Companion documents:
[docs/UI_STYLE_GUIDE.md](../../../../docs/UI_STYLE_GUIDE.md) (the checkable rules and the 10/10 score sheet) and
[PLAN_wow_features.md](wow_features.md) (the ranked list of standout features).

The main text uses plain words. Command names, file names and line numbers are only in the two
appendices at the end, for whoever builds it.

---

## 1. The short version

Today the extension shows nine pages of raw forms: one card per command, text boxes for every option,
buttons that run a command and print its output. It asks the user to know what the tool can do before
it shows anything. It is a remote control for the command line, not an app.

The new design turns it around:

1. **It checks by itself.** Every screen runs its read-only checks when it opens and when files
   change, with a spinner and what it is checking, then a plain status report with the time of the
   check and what to do. Buttons are only for changes, downloads and model runs (section 4A).
2. **One obvious next step per screen.** Each tab has one primary button, and its label says exactly
   what happens ("Fix 12 broken placeholders", "Translate 51 missing texts in German").
3. **Lists instead of forms.** Problems, translations and models are rows the user can see, filter,
   select and act on. Nobody types a "Text ID" into a box again.
4. **The tool detects; the user confirms.** Languages, file locations, Python, the translation engine,
   graphics card memory and installed models are found automatically. Settings only hold what cannot
   be detected.
5. **Everything runs in the screen it started from.** A progress bar with "done of total", the current
   step, a Stop button, then a plain summary, the log file path and the next action. No terminals, no
   output tabs, no pop-up dialogs, no time estimates.
6. **It notices when the engine is out of date.** Setup > Engines says plainly when a better model has
   been measured and upgrades with one click (section 8 and PLAN_engine_upgrade.md).
7. **Progress is visible over time.** Animated rings show each language's state today, and a line
   chart shows how it moved since the first check.
8. **Ordinary users see ordinary functions.** The tool's own build and test buttons, and the
   benchmark's internal steps, appear only when "Show tool developer functions" is ticked.

The base structure stays as the owner ruled: a sidebar with three sections (Setup, Audit, Run), and
three editor screens with two or three tabs each (Setup has two).

---

## 2. Who the new user is

**A developer who owns an app or extension with translation files**, for example a Flutter app with
`.arb` files or a VS Code extension with `package.nls.*.json` files. Typical facts about them:

- They know their code, not localization. Words like "locale", "ICU", "placeholder parity",
  "provenance", "baseline" or "registry" mean nothing to them, or mean something else.
- They have English text that is complete, and some other languages that are partly done, partly
  machine-translated by an older tool, and partly broken in ways they cannot see.
- They want three answers, in this order:
  1. **"Are my translations OK?"** (a yes or no, then what is wrong, per language)
  2. **"Can you fix what is broken?"** (preferably without a model, and without breaking anything else)
  3. **"Can you fill in what is missing?"** (on their own PC, with a model they control)
- Later, they want to **trust** it enough to run it before every release, and to see it get better
  over time.
- They will give the tool about one minute on first use. If the first screen is a form, they leave.

**The owner** is also a user: a power user with many projects, a measured model benchmark and strong
rules about safety. The design serves the owner through the same screens, with more shown when the
developer option is ticked, never through a separate set of pages.

---

## 3. What the research says

The full notes, with sources, are in section 14. The five findings that shaped this plan:

1. **VS Code says webviews only when necessary, and never as a wizard or on install.** A custom
   screen must be themeable, accessible and must not open by itself. Welcome content in the sidebar
   should be short with few buttons, and a sidebar should hold three to five views at most.
   ([webviews](https://code.visualstudio.com/api/ux-guidelines/webviews),
   [views](https://code.visualstudio.com/api/ux-guidelines/views),
   [sidebars](https://code.visualstudio.com/api/ux-guidelines/sidebars)) The three-section sidebar
   fits; the screens must earn their place by showing what a tree view cannot (charts, side-by-side
   review, live progress).
2. **The tools people like detect first.** i18n Ally finds the translation folders and the framework
   on first open and only asks when detection fails, with one "configure" button
   ([FAQ](https://github.com/lokalise/i18n-ally/wiki/FAQ)). Its progress view is a per-language row
   with a bar, a percent and "translated of total"
   ([source](https://raw.githubusercontent.com/lokalise/i18n-ally/main/src/views/items/ProgressRootItem.ts)).
3. **The hosted tools open on a dashboard of per-language progress and problem counts**, and they keep
   "changed since translated" separate from "missing". Lokalise's dashboard shows percent, words,
   keys and QA issues per language ([Lokalise](https://docs.lokalise.com/en/articles/1458324-dashboard));
   Transifex adds an activity graph over time
   ([Transifex](https://help.transifex.com/en/articles/6303953-transifex-dashboard)); Weblate has a
   "needs rewriting" state when the source changed
   ([Weblate](https://docs.weblate.org/en/latest/workflows.html)).
4. **Machine translation is always an explicit, scoped action with counts first.** Crowdin's
   pre-translate shows what will be translated per language before the run and a report of added and
   skipped after ([Crowdin](https://support.crowdin.com/pre-translation/)). i18n Ally can save machine
   output as candidates to approve instead of writing files. Problems carry a suggested fix the user
   applies with one click, and an ignore that can be undone
   ([Tolgee](https://docs.tolgee.io/platform/translation_process/qa_checks)).
5. **Empty and error states must explain and offer the next step.** Never a blank screen; tell apart
   "not checked yet", "checking" and "checked, nothing wrong"; an error says how to fix it
   ([NN/g](https://www.nngroup.com/articles/empty-state-interface-design/),
   [Primer](https://primer.style/product/ui-patterns/empty-states/)). VS Code's own rule for progress:
   show stages, offer cancel, link to details, and do not stack notifications
   ([notifications](https://code.visualstudio.com/api/ux-guidelines/notifications)).

One practical finding: Microsoft archived its webview control kit in January 2025 and named no
official replacement ([issue 561](https://github.com/microsoft/vscode-webview-ui-toolkit/issues/561)).
"VS Code standard buttons and controls" therefore means: plain HTML controls styled only with VS Code's
own theme colors, which the dashboard already does. A community kit exists
([VS Code Elements](https://github.com/vscode-elements/elements)) but would be a new dependency
(section 12, choice C3).

---

## 4. The first-run journey

**Goal: from install to a first useful answer in one click, with nothing to type.**

### 4.1 The happy path

| Step | What the user does | What the user sees |
|---|---|---|
| 1 | Installs the extension and opens their app folder | A new Saropa icon in the activity bar. Nothing opens by itself (VS Code guideline). |
| 2 | Clicks the icon | The sidebar: **Setup**, **Audit**, **Run**, each with three entries. A small blue dot on **Overview** marks where to start. |
| 3 | Clicks **Overview** (the one action) | The Audit screen opens on the Overview tab and checks the project at once (it only reads; it changes no file in the project). A progress bar shows "Reading translation files: 3 of 8 languages". |
| 4 | Waits a few seconds | The result animates in: one ring per language (complete, broken, missing), a headline ("8 languages, 1,380 texts. German is 96% complete. 162 texts are broken."), and one primary button: **Fix 162 broken texts** or, when nothing is broken, **Translate 51 missing texts**. |
| 5 | Clicks the primary button | Problems tab, already filtered to what the headline named. Each row shows English, the translation and what is wrong, with a suggested fix where one exists. |

That is the first useful result: within one click the user knows how healthy each language is and
what to do next, and no setting was asked.

### 4.2 When something is missing

The Overview tab replaces the result with one plain card. Each card names the problem, what the user
gets after fixing it, and one button. The check reruns by itself when the window regains focus, so
the user never needs a "check again" button after installing something.

| Situation | Card title | Body (one line) | Primary button | Secondary |
|---|---|---|---|---|
| No Python found | Python is needed | Saropa uses Python 3.11 or newer to read translation files. | **Get Python** (opens the download page in the browser) | Use a different Python (opens the setting) |
| Python too old | Python 3.11 or newer is needed | Found Python 3.9 at C:\...\python.exe. | **Get Python** | Use a different Python |
| Tool files not found (only while the tool is not bundled; see choice C1) | Saropa's tool files are not on this PC | They come with the full install. | **Locate Tool Files** | none |
| No folder open | Open your app's folder | Saropa checks the project open in this window. | **Open Folder** (VS Code's own command) | none |
| No translation files found | No translation files found | Searched for Flutter .arb, VS Code extension and web JSON files in this folder. | **Show Supported Formats** | Point to Translation Files (here, on Overview) |
| Only English present | Only English found | 1,380 texts in English, no other language yet. | **Add Languages** (Audit > Overview, language list) | none |
| Check failed | The check did not finish | One line from the error, then "Full log: reports\2026-11-29_14-03-11_saropa_translate.log". | **Open Log** | none (the header's Refresh icon rechecks) |
| Everything clean | All 8 languages are complete and clean | Checked 1,380 texts just now. | **Check Before Every Commit** (offers the commit guard, section 5.7) | See Progress Over Time |

No translation model is needed for any of this. The engine is only checked when the user goes to
**Run > Translate**; there the missing pieces appear as a short checklist (section 7.7), each with one
button.

### 4.3 What is deliberately not in the first run

- No welcome page, no tour and no walkthrough opening by itself (VS Code guidelines; choice C4 keeps
  an optional four-step walkthrough reachable from the overflow menu).
- No "add project" step. The project is the folder open in the window. The tool keeps its own list of
  checked projects in its data folder silently; the user never sees or manages it.
- No questions about licenses, models, drives or keys. Those appear only where they matter (Engines,
  Translate) and always with a default already chosen.
- No pop-up dialogs.

---

## 4A. First principle: the extension checks by itself

Owner ruling: "the extension should auto-check, not wait for users to click buttons. Show spinners and
give status reports."

**Rule.** Every screen and tab runs its read-only checks by itself when it opens and when the files it
depends on change. It shows a spinner with what it is checking, then a plain status report: the
result, when it was last checked, and what to do next. There are no "Check ..." or "Show ..." buttons
for read-only information; each screen has one quiet **Refresh** icon in its header for the rare case
a user wants to force a recheck. Buttons exist only for actions that **change something, download
something or run a model**, and those never run by themselves.

### 4A.1 What is checked, and when

| Check | Reads | Runs when | Shown on |
|---|---|---|---|
| Project check (translation files, broken text, missing text, unused text, project settings notes) | The project's translation and settings files, its source code for text use | VS Code starts with the folder open (after startup settles); a translation or settings file is saved or changed on disk; Audit opens and the last result is older than the newest file change | Overview, Problems, Reports, sidebar counts |
| Progress history | The tool's own history file | After every project check | Overview chart |
| Engine and model status | Whether the engine is installed and running, which models are on this PC (from the model folder), which is in use, measured results shipped with the tool | Setup or Run opens; every 10 minutes while a Saropa screen is visible; after an engine action | Engines, Translate, sidebar Engines color |
| PC and setup check | Graphics card, memory, drives, Python and engine versions, setup gaps | Once per VS Code session, and when Settings opens if the last check is over a day old | Settings, Engines |
| Service key status | Stored or not stored, per service (never the key) | Engines opens; after a key change | Engines |
| English changed and old-engine detection | Translation history and old saved records, read only | After every project check; Review opens | Review, sidebar Review count |
| Flutter text list status | The project's Flutter files | Translate opens (Flutter projects only) | Translate |

### 4A.2 Order

1. **Python and tool files** first: without them nothing else can run, and the screen shows the card
   from 4.2 instead of spinners.
2. **Project check** next, because every Audit and Run screen reads its result.
3. **Progress history and old-translation detection** after the project check, from its result.
4. **Engine, key and PC checks** in parallel with the project check; they touch different files.

One check of each kind runs at a time per window. A new trigger while it runs marks it to run once more
when it ends; triggers never stack up.

### 4A.3 Show the last result while rechecking

- Every result is cached in the tool's data folder with the time it was made. A screen opens on the
  cached result **at once**, with "Checked 2 hours ago" in the header and a small spinner with
  "Checking again: reading German (3 of 8)" beside it.
- When the new result arrives, numbers that changed animate to their new value and a one-line
  change note appears ("4 new broken texts in German since the last check").
- With no cached result, the screen shows skeleton rows (gray placeholders in the shape of the result)
  under the spinner, never an empty page.
- A failed recheck keeps the last good result on screen, marks it "Last good check: 2 hours ago",
  and shows the failure line with the log path and the next action.

### 4A.4 Debouncing

- File changes are collected for **2 seconds after the last change** before a check starts, so saving
  several files, switching git branches or a formatter run starts one check, not many.
- Changes inside folders the tool never reads (build output, `.git`, `node_modules`, `reports`) are
  ignored.
- While a translation run or a fix is writing files, file-change triggers from those writes are
  ignored; the run triggers one check when it ends.

### 4A.5 Cost on large projects

- The first check reads everything; later checks re-read only files whose size or modified time
  changed since the cached result, and reuse the rest (choice C13 in section 12 if this needs new
  code in the checker; default: build it in step 3).
- The text-use scan of source code (unused texts) is the slowest part; it runs last, and its counts
  show "still counting" until it finishes, so the rest of the result is not held up.
- Checks run in a background process with low priority; the window never freezes. A check that runs
  long keeps showing "done of total" for the step it is on; there is no time estimate.
- The project check never loads a model and never uses the graphics card.

### 4A.6 What a check may never do

- **No network.** Automatic checks never contact the internet. Looking online for newer models or
  newer engine versions happens only on a click or when the user ticks the gear option for it (both
  default off).
- **No writes into the project.** A check writes only into the tool's own data folder (its results,
  history and cache). It never changes a translation file, a settings file or anything else in the
  project. Log files for automatic checks follow choice C6 (only when a check fails).
- **No model, no download, no engine start.** Starting the engine is a button.
- **No notifications for routine results.** A check's result appears on its screen and as sidebar
  counts. A notification appears only when a check finds something new and serious while no Saropa
  screen is visible (for example "12 new broken texts in German"), at most one at a time, with
  **Open** and "Do not show again".

### 4A.7 Background status

- **Sidebar counts** (Problems, Translate, Review) and the **Audit badge** on the activity bar icon
  update after every check, even when no Saropa screen is open.
- **Sidebar icons** show the state of their area: a spinning icon while that area is checking, the
  warning color when it needs attention (for example Engines when a better model is available), the
  normal color when all is well. Tooltips give the one-line reason and the last-checked time.
- **Status bar**: one item, only while something runs or needs attention: a spinning icon and
  "Saropa: checking" during a check, "Saropa: 162 broken" after one that found broken text; clicking it
  opens Overview. It disappears when all is clean (VS Code guideline: at most one item, no custom
  colors).

---

## 5. Everyday workflows

Each workflow names where it starts, the clicks, and where it ends. "Click" means one visible button.

### 5.1 Check my translations

Audit > Overview. The check runs by itself when the screen opens and when a translation file is saved
(choice C5). The headline and rings update in place; a change since the last check is called out
("German: 4 new broken texts since yesterday"). Ends on Overview, or one click to Problems.

### 5.2 Fix problems

Audit > Problems. The list opens grouped by kind of problem, worst first, each group with a count and
a one-line plain explanation ("Placeholder changed: the translation lost or renamed a {name} that the
app fills in"). Per row: **Fix** (when a safe mechanical fix exists, shown as a before and after),
**Edit** (inline text field, checked as the user types), **It's fine** (records the reason, hides the
row, can be undone), **Remove translation** (the app shows English for it). Bulk: select rows or a
whole group, then the same actions. Nothing is written until the inline confirmation bar is clicked
("Write 12 fixes to German and French? A backup is kept." with **Write Fixes** and **Cancel**). Ends
with a summary bar and the log path; the rows animate out and the counts drop.

### 5.3 Translate missing text

Run > Translate. Opens showing what is missing per language and whether the engine is ready. The user
ticks languages (all are ticked by default), sees the count ("51 texts in 8 languages, 408 in all"),
and clicks **Translate 408 Texts**. That click is the go-ahead for that run only. Progress shows done
of total per language, the current language and text, how many passed the checks and how many were
held back. Every new translation is checked before it is written; a text that fails is not written and
appears in Review. Ends with a summary ("396 written, 12 held back for review"), the log path and
**Review 12 Held Back**.

### 5.4 Redo translations made by an old engine

Run > Review, filter chip **Made by an old engine** (or the offer at the end of a model upgrade,
section 8). The list shows each text with the engine that made it, where known. The user selects
rows or a whole language and clicks **Redo 240 Texts**. The old text stays in the app until the new
one passes every check. Afterward each row shows old and new side by side with **Keep New** and
**Restore Old**. Values from old records that only say "qwen" are labeled "Qwen, version unknown",
because those records cannot tell an older Qwen from a newer one.

### 5.5 Review

Run > Review. One list of every translation that needs a person's eye: held back by a check, made by
an old engine, English changed since it was translated, redone and not yet accepted. Filter chips
across the top with counts. Per row: **Keep**, **Edit**, **Redo**, **Approve**, **Lock** (never
change automatically). Approving records who approved and when.

### 5.6 Track progress over time

Audit > Overview, lower half. A line chart of "complete and clean" per language since the first
check, one line per language, with the total in bold. Hover shows the date and numbers; clicking a
point shows what changed that day. The rings above show the current state. Reports holds the
printable version.

### 5.7 Release

Audit > Reports. The **Release readiness** status is already there when the tab opens (worked out
from the latest automatic check with the strict rules: nothing broken, nothing missing unless marked
"stays English", no unused texts), as "Ready to release" or a short list of blockers with links to
fix them. Secondary actions: **Update README
Progress Table**, **Export Report** (web page, spreadsheet or document), and **Check Before Every
Commit**, which adds the project's commit check after showing exactly what it adds (a project change,
so it follows the owner's approval rules).

---

## 6. The sidebar

Owner ruling: three sections, icon plus short plain label, no sentences, not busy, a gear per section
with checkable options, an overflow menu.

```
SAROPA TRANSLATE                         [...]
v SETUP                            [gear][...]
    [server]   Engines          (!)
    [gear]     Settings
v AUDIT                     162 [gear][...]
    [dash]     Overview          *
    [warning]  Problems        162
    [file]     Reports
v RUN                              [gear][...]
    [globe]    Translate        51
    [checks]   Review           12
    [pulse]    Benchmark
```

Rules:

- **Labels are one word.** No sentences, no descriptions, no file paths.
- **The only extra text is a number**, on the right, and only when it asks for attention: problems on
  Problems, missing texts on Translate, items waiting on Review. The Audit section header carries the
  same problem count as a badge (shown on the activity bar icon too).
- **Status uses the icon color**, never extra words: the Engines icon turns to a warning color when a
  better model is available or the engine is not ready, and the entry's tooltip says why in one line.
  A spinning icon replaces an entry's icon while that tab runs something.
- **Clicking an entry opens its screen at that tab.** The screen is one editor tab per section
  ("Saropa Translate: Audit"), reused, never duplicated.
- **The blue dot** on Overview shows only until the first check has run.

Gear (checkable options) and overflow menu per section:

| Section | Gear options (default) | Overflow menu |
|---|---|---|
| Setup | Show tool developer functions (off; on when the open folder is Saropa Translate itself) · Look online once a day for newer versions (on) · Show only what needs attention (off) | Refresh · Open Log Folder · Open the Tool's Data Folder |
| Audit | Include the project settings check (on) · Show the problem count (on) · Count warnings as problems (off) | Refresh · Open Report in Browser · Open Log Folder |
| Run | Show a notification when a run ends while the screen is hidden (on) · Ask before every file change (off) · Allow translation runs in the background when the PC is idle (off) | Stop Current Run · Open Last Log · Get Started (the optional walkthrough, choice C4) |

---

## 7. The three screens and their tabs

Every screen shares one frame:

```
+----------------------------------------------------------------------------+
| Saropa Translate · Audit                       my_app  ·  Checked 2 min ago |
| [ Overview ]  Problems  162   Reports                                       |
+----------------------------------------------------------------------------+
| <run bar: only while something runs, or after it ends>                     |
| (spinner) Checking German · 3 of 8 languages  [=====-----]  38%    [Stop]   |
| (check)   Check finished · 162 broken, 51 missing · Log: reports\..log  [Open Log] |
+----------------------------------------------------------------------------+
| <tab content>                                                              |
+----------------------------------------------------------------------------+
```

- The header always says **Saropa Translate**, the section, the project's folder name (never chosen,
  never editable) and how fresh the data is.
- Tabs are VS Code-styled tabs with an optional count.
- The **run bar** is the only place progress appears. It shows the step, done of total, a bar, the
  percent and **Stop**; never a time estimate. When the run ends it turns into the summary line with
  the log path and **Open Log** (opens the log file in an editor tab), and the tab's primary button
  changes to the next action.
- States every tab must design (the style guide defines them): **not checked yet**, **loading**
  (skeleton rows, not a spinner on white), **running**, **success**, **needs attention**, **failed**,
  **not available** (with why and the fix).

### 7.1 The open project has no tab

Setup is about the tooling only (engines, tool and PC settings): its tabs are Engines and Settings.
The open folder is the project and needs no page. Each project choice sits where it is used:

| Choice | Where |
|---|---|
| Add or remove a language (picker with language names, codes shown small) | Audit > Overview, beside the language list; languages found on disk but not in the settings are marked there |
| Keep a word or a text in English | Audit > Problems, a row action |
| Point to the translation files | Audit > Overview, only when detection finds none (VS Code file picker) |
| Save to Project (preview, then write; the owner's approval rules) | A bar that appears only after a change |
| The tool's own build and tests, the list of checked projects, write approval | Setup > Settings, developer only |

### 7.2 Setup > Engines

**Purpose:** is the translation engine ready, is it the best one this PC can run, and which model each
language uses.

**On opening, without a click:** the engine's state as a checklist (engine installed, engine running,
model on this PC, model fits the graphics card); the model in use; the **upgrade card** when a better
measured model exists (section 8); the model table.

**Primary action:** depends on state, one at a time, in this order: **Install Engine** (opens the
engine's download page) · **Start Engine** · **Download Model** · **Upgrade to <model>** · none when
all is well.

**Secondary:** Use This Model (per row) · Use for One Language (per row, opens a language picker) ·
Get License Text (per row; downloads only that text, after the click) · Add or Replace Key (per
online service row; a password field, the key never shown again, only "stored" or "not stored") ·
Delete Key · Remove Model From This PC (per installed row, after an inline confirmation).

The model table (rows are models, never raw tags in the main column):

```
Model                      On this PC  Fits card   Broken*  Good meaning*  License      In use
Index Translate 9B         no          yes 6 GB    5.7%     83% (blind)    Apache 2.0   -      [Download]
Qwen 3.5 9B                yes         yes 6.6 GB  3.7-6.3% 57-65%         Apache 2.0   -      [Use]
Qwen 3 8B                  yes         yes 5.2 GB  not tested 16% wrong    Apache 2.0   all    (current)
Qwen 2.5 7B                yes         yes 4.7 GB  not tested not tested   Apache 2.0   -      [Remove]
* measured on this PC; each number links to its test, date and sample size.
```

States: no engine (checklist with one button); engine installed but not running; model missing
(download button with the size, and a progress bar after the click); "not tested" shown in gray,
never as zero; online check off (a small "Look online for newer models" link instead of a silent
call).

Developer only: the old NLLB engine row (read-only status; no setup or test while the owner's NLLB
rule stands), import quality scores, read licenses from model files on this PC.

### 7.3 Setup > Settings

**Purpose:** the few settings that are choices, with defaults, grouped and searchable. No free-text
"setting path" boxes.

**On opening:** groups as sections with real controls: **Languages for all projects** (checklist) ·
**Words to keep in English** (list editor) · **When translation runs** (schedule picker: now only,
overnight window, idle only) · **Limits** (stop after N texts; stop after N failures) · **Where the tool
keeps its files** (folder pickers, with the measured drive speed beside each) · **This PC** (graphics
card, memory, Python and engine versions, as read-only facts) · **Setup check** (a list of anything
wrong on this PC, each with **Fix** and what the fix changes).

**Primary action:** none until something changes; then **Save Changes** with a one-line summary of
what changes. Each saved change goes into **Change History** (a disclosure at the bottom: who, when,
old, new, reason).

**Secondary:** Test Drive Speed (per folder, writes a test file, so it is a click; shows a small bar per drive) · Fix
(per setup item; administrator-only fixes are shown as instructions with a Copy button).

**Developer only:** background helper status and the power and graphics card signals.

### 7.4 Audit > Overview

**Purpose:** the answer to "are my translations OK?", plus progress over time.

**On opening:** runs the check if the last one is older than the newest translation file change (or
none exists), else shows the last result immediately and says how old it is. Shows:

```
Saropa Translate · Audit · my_app · Checked just now
 8 languages · 1,380 texts each
 162 broken · 312 warnings · 51 missing per language       [Fix 162 Broken Texts]

  (ring) German   (ring) Spanish  (ring) French   (ring) Italian
   96% clean       97% clean       93% clean       95% clean
  (ring) Japanese (ring) Korean   (ring) Portuguese (ring) Chinese
   ...

 Progress over time                                   [30 days v]
   100% |                                  ___----------- total
        |                     ____-----````
    80% |__________-----`````
        +--------------------------------------------------------
         Nov 1                    Nov 15                   Nov 29

 Project settings: 23 notes                                  [Show]
```

Each ring has four segments (clean, warnings, broken, missing) in the style guide's state colors, and
fills with a short animation when shown (no animation under "reduce motion"). Clicking a ring opens
Problems filtered to that language.

**Primary action:** the single most useful next step, chosen in this order: fix broken → translate
missing → review waiting → none ("All clean").

**Secondary:** none for reading: the project settings notes are an expandable section that is
already filled, and the header's Refresh icon rechecks. Developer only: Check Every Project (scans
all projects this PC has checked; slow, so it stays a click).

States: not checked yet (the blue-dot state: a skeleton of rings with "Checking for the first
time..."); running (run bar, rings fill as each language finishes); failed (card with the log path);
all clean (rings full green, headline "All 8 languages are complete and clean").

### 7.5 Audit > Problems

**Purpose:** see and fix what is wrong, row by row or in bulk.

**On opening:** the list, grouped by kind, worst first, filtered to what the user clicked to get here
(a language, a kind), with the filter shown as removable chips.

```
[Broken 162] [Warnings 312] [Missing 408] [Unused 41] [Reported bugs 3]   Search...
German x  |  Group: kind of problem v

v Placeholder changed (95)  The translation lost or renamed a {name} the app fills in.
  [ ] appTitleCount   EN  {count} contacts          DE  {anzahl} Kontakte
                       Fix: {count} Kontakte                          [Fix] [Edit] [...]
  [ ] ...
v English left untranslated (166)   Usually a missed text; sometimes correct (brand, unit).
  [ ] weatherFahrenheit  EN Fahrenheit   DE Fahrenheit     [It's Fine] [Edit] [Remove]
```

**Primary action:** **Fix All <n> With a Safe Fix** when safe fixes exist in the current filter; else
**Fix Selected**.

**Secondary (per row and for a selection):** Fix · Edit · It's Fine (with a reason; also "Always keep
this word in English", which adds it to the project's keep-in-English list) · Remove Translation (the
app shows English) · Remove Unused Text (for the Unused group: removes it from every language file,
after an inline preview) · Show Where Used (opens the source file at the line) · Hide Known Problems
(remember today's problems and show only new ones; the commit check uses the same list) · Forget
Bad Saved Translations (clears the old tool's saved machine translations that fail the checks) ·
Check Meaning (runs a model, so it is a separate, explicit click; developer only until translation
runs are on).

States: no problems (a green "Nothing broken in German" with a link to the other languages);
filtered to nothing ("No problems match. Clear filters"); fixing (rows show a spinner, then animate
out); a write refused (the row turns red with the reason, the rest continue).

### 7.6 Audit > Reports

**Purpose:** share and keep results; the release check.

**On opening:** the **Release readiness** status, worked out by itself from the latest project check
with the strict release rules (nothing broken, nothing missing unless marked "stays English", no
unused texts): either "Ready to release" or a short list of blockers with links into Problems. Below
it, the list of past reports and logs (newest first, with date and numbers).

**Primary action:** **Export Report**.

**Secondary:** format picker for the export (web page, spreadsheet, document, data file; saves into
the project's reports folder by default, choice C7) · Open Report in Browser · Update README Progress
Table (preview, then write) · Check Before Every Commit · All Projects Report (developer only).

States: no reports yet ("Reports appear here after the first check"); release check passed (green,
"Ready to release: 8 languages complete and clean"); blockers (a list with links into Problems).

### 7.7 Run > Translate

**Purpose:** fill in missing and outdated text with the local engine.

**On opening:** an engine-ready checklist when anything is missing (each line one button, all leading
to Setup > Engines); otherwise per-language rows: missing, English changed, model to use, with
checkboxes (all ticked).

```
Engine ready: Qwen 3 8B on this PC                 (!) A better model is available [See Engines]
  [x] German       51 missing   4 English changed   model: Qwen 3 8B
  [x] Japanese     51 missing   0                   model: Qwen 3 8B
  ...
  Also: [ ] Regional English (UK, Australia, ...) by spelling rules, no model
                                                   [Translate 440 Texts]
```

**Primary action:** **Translate <n> Texts**. The click is the go-ahead for this run only; the button
says how many and the line under it says which model.

**Secondary:** Preview (shows the first texts that would be sent, no model) · Regional English (a
no-model action: creates UK, Australian and other English versions by spelling rules, after a
preview) · Update Flutter Text List (Flutter projects only; checks it by itself on opening and shows
"up to date" or **Update**).

States: engine missing (checklist); running (run bar per language, a live "passed / held back"
count, Stop keeps everything already written); finished (summary, **Review 12 Held Back**); stopped
(what was written, what was not).

While translation runs are off in this build, this tab still opens: it shows the counts, the engine
checklist and the no-model actions, and the Translate button shows as off with one line, "Translation
runs are not part of this version."

### 7.8 Run > Review

**Purpose:** a person's eye on what the tool could not decide.

**On opening:** the list described in 5.5, with chips: **Held back** · **English changed** · **Made by
an old engine** · **Redone, not accepted** · **Approved** · **Locked**, each with a count. The default
chip is the largest group that needs action.

**Primary action:** depends on the chip: **Redo <n>** (old engine, English changed) · **Keep All
New** (redone) · **Approve Selected**.

**Secondary:** Keep · Edit · Redo · Restore Old · Approve · Lock · Unlock · Mark English Changed (finding the
texts whose English changed happens by itself; marking them outdated records it, so that is a click) · Import Corrections (a
file of corrected translations; preview, then write) · Export for a Translator (spreadsheet).

States: nothing to review ("Nothing waiting"); old engine records ambiguous (the row says "Qwen,
version unknown"); a redo needs the owner's approval for this project (an inline line with
**Approve Writes to This Project**, owner only).

### 7.9 Run > Benchmark

**Purpose:** measure models on this PC so the Engines tab can show real numbers.

**On opening:** the last results as a chart (broken rate and good-meaning rate per model) with the
test date and sample size; whether each model passed the gate.

**Primary action:** **Run Comparison** (size picker: small, the default, or full). The click is the
go-ahead for that run only.

**Secondary:** Preview Requests (no model) · Make Judging Sheets (model names hidden) · Write Report
· Score Again With the Current Checks · Send Results to Engines (imports the measured scores so the
model table shows them).

Developer only: every option of the comparison (placeholder modes, answer forms, memory window,
server port, wait for the graphics card). Ordinary users see size and models only.

---

## 8. Engines: noticing and upgrading an old model

Owner requirement: the tool must notice an old Qwen version and upgrade it. The full design (why the
current code keeps Qwen 3 8B, the evidence shown, the Upgrade button and its download, switching the
default, keeping or removing the old model, redoing old translations, rollback, and how the list of
recommended models stays current without a silent network call) is in
[PLAN_engine_upgrade.md](engine_upgrade.md).

What this plan fixes for that design on the Engines tab:

- The **upgrade card** is the first thing on Setup > Engines when a better measured model fits this PC,
  above the checklist and the model table, with one primary button, **Upgrade to <model>**, and a
  quiet **Not Now**.
- The card is filled by the automatic engine check (section 4A); finding the better model needs no
  click and no network call.
- The Upgrade click is the go-ahead for that download and switch only. Its progress uses the run bar
  (downloaded of total, percent, Stop), never a time estimate.
- While the card is showing, the Engines entry in the sidebar uses the warning icon color; its tooltip
  says "A better model is available".
- The follow-ups (find texts made by the old model, keep or remove the old model, go back) are links on
  the same card that lead to Run > Review and to the model table; none runs by itself.

---

## 9. Where every function lives

Owner first principle: every function of the command line is reachable from the screens. Developer
functions are reachable only with the Setup gear option "Show tool developer functions". The full
mapping by command is in Appendix A; this is the summary by screen.

| Screen and tab | What it covers |
|---|---|
| Setup > Engines | Engine and model status, model table with licenses and measured quality, model choice per language, license download, service keys, model upgrade; (developer) old NLLB status, quality import, license reading from files |
| Setup > Settings | Shared settings and their history, PC facts and setup check with fixes, drive speed; (developer) background helper status and signals, the tool's own build and tests, the list of checked projects, project write approval |
| Audit > Overview | The project check (runs by itself), progress over time, project settings notes; (developer) check every project |
| Audit > Problems | Every problem list, fixes, edits, removals, unused texts, known-problems list, old saved translations, reported bugs; meaning check (explicit model click) |
| Audit > Reports | Exported reports, release check, README progress table, commit check |
| Run > Translate | Translation run, preview, regional English, Flutter text list |
| Run > Review | Review states, redo of old-engine texts, keep and restore, approve and lock, English-changed detection, import corrections |
| Run > Benchmark | Comparison runs and their offline tools |

### What happens automatically instead of being a button

| Today a button | New behavior |
|---|---|
| Run Audit, Show Status, Check Project Settings, Show Problems, Find (unused text), Check (broken text), coverage per language | One check, run on opening Overview and after translation files change; every list reads its result |
| Check Qwen, Check NLLB, Check This PC, Check Setup, Show Stored Keys, Show Choice, Check If Running | Read when Engines or Settings opens |
| Save PC Details | Saved after each PC check (tool data folder only) |
| Find Changed English | Run when Review opens; marking texts as outdated stays a click |
| Show Projects, Choose Project Folder | Gone for ordinary users: the project is the open folder |
| Read Licenses on This PC | Run when Engines opens (writes only the tool's own model list) |
| Check List (Flutter) | Run when Translate opens, Flutter projects only |

### Merged

- The three "check" families (catalog audit, broken text check, unused text scan) become one check
  with one result.
- Show, Preview and Apply of review levels become row actions with an inline confirmation.
- Remember Known Problems and Drop Fixed Problems become one toggle, "Hide known problems", plus an
  automatic tidy when a known problem is fixed (the tidy writes only the known-problems list).
- Edit One Translation and Delete Translation become inline row actions; the "Text ID", "Language",
  "Translation file" and "Problem number" boxes disappear.

---

## 10. What is wrong today, and why

From the four screenshots the owner rejected, and the code at `464f8e5`. Some items were improved in
the latest commits (no pop-up dialogs, runs with progress and log file, the project never asked); those
are marked "partly fixed" and are not yet verified with screenshots.

| Screen | What is wrong | Why it matters |
|---|---|---|
| All | Every page is a stack of forms that mirror command options, one card per command | The user must know the commands to use the screens; nothing is shown until a button is pressed |
| All | Nine separate pages, not three screens with tabs | The owner ruled three screens; nine tabs crowd the editor |
| All | Buttons of equal weight, many per page; "Tool developers" buttons shown to everyone | No obvious next step; ordinary users see build tools |
| All | Results printed as raw command output (key: value lines, True/False) | Not readable; looks broken (partly fixed: runs now end in a summary and a log file) |
| All | Header line "The first audit adds it to the hub" | Jargon ("audit", "hub"), and describes plumbing instead of the project |
| Project | "Show projects" and "Choose project folder" | The project is the open folder by ruling (partly fixed: no longer asked) |
| Engines | "Model tag", "Provenance", "Endpoint up", "Orphan hosts", "Check Qwen", "Check NLLB" | Engine internals and brand names as labels; no plain answer to "is it ready?" |
| Engines | "Model" text box, "Service keys file", "Country or region" | Asks the user to type what the tool can list |
| Engines | Picks Qwen 3 8B by memory and never mentions the better measured model | The owner's main engine complaint (section 8) |
| Overview | Modal dialog "The first audit of this project changes these files" with registry paths | Pop-up dialogs are banned; the user should never see the tool's bookkeeping (partly fixed: no modal, first check writes no settings into the project) |
| Overview | "Scan all projects" with a "Languages: all" text box on the first screen | Cross-project work and free text where a checklist belongs |
| Overview | "Not in this version: Progress per language" | The most wanted view is listed as missing (partly fixed: progress history and charts exist, not on a sidebar page yet) |
| Problems | Severity, check name and format pickers before any problem is shown | Filtering before seeing; the format picker is an export concern |
| Reports | Ten text fields (audit file, levels file, PC details file, job status file...) | Internal files exposed as options |
| Review | "Text ID", "Language", "Problem number to accept", "Folder for backup copies" | A database form instead of a list of translations |
| Benchmark | Fourteen text fields including server port and memory window | Developer settings shown to every user |
| Sidebar | Gear options mix real choices with logging switches | Options should change what the user sees, not how the tool prints |

---

## 11. Build order

Small steps, each one visible and checkable by the owner. **Each step is checked before the owner sees
it:** the builder takes real screenshots in VS Code (Extension Development Host) of every state the
step adds, in dark, light and one high-contrast theme, at 1280 px and at 380 px wide, scores them with
the style guide's 10/10 sheet, and fixes anything under the bar. The owner receives the screenshots
and the score sheet with the step.

| # | Step | The owner checks |
|---|---|---|
| 1 | Shared screen frame: three editor screens with tabs, header with "Saropa Translate", the run bar, the state components (empty, loading, running, success, attention, failed, not available) | Screenshots of each state on an empty tab |
| 2 | Sidebar: one-word entries, numbers, icon colors, blue dot, gear and overflow menus as in section 6; entries open the right screen and tab | Screenshot of the sidebar in each state; clicking each entry |
| 3 | Audit > Overview: automatic check, headline, rings, primary button, all cards from 4.2 | The first-run journey on a real project, and on a folder with no translation files |
| 4 | Progress over time on Overview (data already recorded) | The chart on a project with several past checks |
| 5 | Audit > Problems: grouped list, filters as chips, row actions for It's Fine, Edit, Remove, with inline confirmation and summary | Fixing three real problems and undoing one |
| 6 | Safe mechanical fixes for broken placeholders (new code, preview first; see the wow plan) | Before-and-after rows on a real project; the check after writing |
| 7 | Setup > Engines, automatic part: checklist, model table from the PC and the measured results, the upgrade card's place | The tab on the owner's PC, opened with no click |
| 8 | Engines actions: Use This Model, per-language choice, keys, license download; the upgrade itself as PLAN_engine_upgrade.md builds it | Choosing a model and setting a key on the owner's PC |
| 9 | Setup > Settings with real controls and change history; the project's language choices on Audit > Overview | Adding a language; changing a limit; the history entry |
| 10 | Run > Review list with chips, redo, keep, restore, approve (code partly built) | Reviewing ten texts made by an old engine |
| 11 | Run > Translate with the engine checklist, counts and the explicit run button (stays off until the owner turns translation runs on) | The off state now; a small run later, on the owner's word |
| 12 | Audit > Reports: release check, export, README table, commit check | The release check on a real project |
| 13 | Run > Benchmark, simplified for ordinary users, full for developers | The last results chart |
| 14 | Remove the old form pages; confirm Appendix A has no function without a control | A test that fails when a command has no control |

---

## 12. Choices with defaults

These are pickers in the product or design choices with a stated default. The default is what gets
built unless the owner says otherwise.

| # | Choice | Default | Alternatives |
|---|---|---|---|
| C1 | Where the tool's Python files come from | **Bundled inside the extension install file**, so a new user needs only Python | A separate copy of the tool chosen with Locate Tool Files (today) |
| C2 | Developer functions | Hidden unless the Setup gear option is ticked; ticked by itself when the open folder is the tool itself | Always shown in a "More" disclosure |
| C3 | Controls in the screens | Plain HTML styled only with VS Code theme colors (no new dependency) | The community VS Code Elements kit |
| C4 | Walkthrough | None opens by itself; an optional four-step "Get Started" walkthrough from the Run overflow menu | No walkthrough at all |
| C5 | When the check runs by itself | On opening Overview when files changed since the last check, and after a translation file is saved (with a short delay) | Only on opening; only on click |
| C6 | Log files for automatic checks | Written only when an automatic check fails; always written for runs the user starts | Every check writes a log |
| C7 | Where exports are saved | The project's `reports` folder, next to the logs | Ask each time with a folder picker |
| C8 | Picking a file (import corrections) | VS Code's own file picker, opened only by the click | A path field only |
| C10 | Looking online for newer models | Off; a link to look now | On when Engines opens |
| C11 | Notification when a run ends | Only when the screen is hidden, one at a time, with **Open** | Never; always |
| C13 | Rechecks on large projects | Re-read only files whose size or time changed since the last check (built in step 3 if the checker needs it) | Re-read everything each time |
| C12 | Section of the Benchmark tab | Kept under Run as ruled. **Argued change (owner to accept or not):** ordinary users rarely compare models; moving Benchmark under Setup as a fourth Engines area would leave Run as Translate and Review. Not built unless accepted | Keep as ruled (default) |

## 13. What truly needs the owner

1. **Approve or change this plan** and the style guide's 10/10 bar.
2. **C1, bundling the tool's Python files into the extension.** It changes what the install file
   contains and is a blast-radius change (new shipped content), so it needs the owner's yes.
3. **Log and export files in the open project's `reports` folder.** The owner ruled the log location;
   the hub's rule is that other projects are changed only after their migration is approved. Confirm
   that writing logs and exports into `reports` is allowed for every project (default assumed: yes,
   logs and exports only, never source or translation files).
4. **The commit check offer** ("Check Before Every Commit") adds a hook to a project. Confirm it
   follows the per-project approval like any other project write (default assumed: yes).

---

## 14. Research notes and sources

Gathered 2026-11-29 from public pages. The fetching tool summarized pages, so exact wording should be
checked before quoting. Items marked UNVERIFIED were seen only in search summaries or not reached.

**VS Code guidelines**

- Sidebars: one view container usually suffices; three to five views at most; do not repeat
  functionality. https://code.visualstudio.com/api/ux-guidelines/sidebars
- Views: few views, short names, an icon each; tree items are not buttons; at most three actions per
  item; welcome content short with few buttons, links preferred.
  https://code.visualstudio.com/api/ux-guidelines/views
- Welcome content shows only on an empty tree view; a command link alone on a line is a button.
  https://code.visualstudio.com/api/references/contribution-points#contributes.viewsWelcome
- Webviews: only when necessary; themeable; accessible; never for promotion or wizards; never opened
  on every window or on update; do not duplicate Settings.
  https://code.visualstudio.com/api/ux-guidelines/webviews
- Webview security (content policy starting from nothing allowed, restricted local folders), state
  (`getState`/`setState`; keeping hidden webviews alive costs much memory), theme variables
  (`--vscode-*`) and the `vscode-reduce-motion` class.
  https://code.visualstudio.com/api/extension-guides/webview
- Notifications: only when necessary, one at a time, no repeats, "do not show again"; modal only for
  immediate, user-started interaction. Progress: show stages, offer cancel, link to details.
  https://code.visualstudio.com/api/ux-guidelines/notifications
- Status bar: short labels, usually one item, a spinning icon for background progress, no custom
  colors. https://code.visualstudio.com/api/ux-guidelines/status-bar
- Walkthroughs: few steps, one action per step, theme-safe images; avoid more than one.
  https://code.visualstudio.com/api/ux-guidelines/walkthroughs
- Settings: defaults and short descriptions; do not build a custom settings page for extension
  settings. https://code.visualstudio.com/api/ux-guidelines/settings (the Settings tab here holds the
  tool's shared translation settings, which live in the tool's own files, not VS Code settings; VS
  Code settings stay in the gear and in VS Code's own Settings editor.)
- Commands: clear names, a shared category, no emoji.
  https://code.visualstudio.com/api/ux-guidelines/command-palette
- Webview control kit archived January 6, 2025, no official replacement.
  https://github.com/microsoft/vscode-webview-ui-toolkit/issues/561 ; community kit:
  https://github.com/vscode-elements/elements
- Spinning icons work only on `sync`, `loading` and `gear`.
  https://code.visualstudio.com/api/references/icons-in-labels
- Accessibility guidelines for VS Code itself: UNVERIFIED (search summary only).
  https://github.com/microsoft/vscode/wiki/Accessibility-Guidelines

**Localization tools**

- i18n Ally: automatic detection of locale folders and framework; "Locales directory not found"
  with a "Config Now" button; progress rows with bar, percent and counts; review through comment
  threads; machine translation as an inline action, optionally saved as candidates.
  https://github.com/lokalise/i18n-ally/wiki/FAQ ,
  https://raw.githubusercontent.com/lokalise/i18n-ally/main/locales/en.json ,
  https://raw.githubusercontent.com/lokalise/i18n-ally/main/src/views/items/ProgressRootItem.ts
- Lokalise dashboard: percent, words, keys, QA issues; per language percent and remaining.
  https://docs.lokalise.com/en/articles/1458324-dashboard ; QA checks set to off, warning or error:
  https://docs.lokalise.com/en/articles/2564656-qa-checks ; time charts UNVERIFIED.
- Crowdin pre-translation: explicit button, scope, skip approved, counts per language before the run,
  added and skipped report after. https://support.crowdin.com/pre-translation/
- Transifex dashboard: stacked progress bar by state, activity graph by day, week or month.
  https://help.transifex.com/en/articles/6303953-transifex-dashboard
- Weblate states include "needs rewriting" when the source changed; automatic translation is explicit
  and labels its output. https://docs.weblate.org/en/latest/workflows.html ,
  https://docs.weblate.org/en/latest/user/translating.html
- Tolgee QA: a diffed suggestion with one-click Correct and a reversible Ignore.
  https://docs.tolgee.io/platform/translation_process/qa_checks ; dashboard UNVERIFIED.
- GitLens: sidebar welcome plus a walkthrough reopened by a command.
  https://help.gitkraken.com/gitlens/home-view/ ; other extensions' first run UNVERIFIED.

**Empty states and progress**

- Explain empty states and give a direct next step.
  https://www.nngroup.com/articles/empty-state-interface-design/
- Progressive disclosure: at most two levels. https://www.nngroup.com/articles/progressive-disclosure/
- Empty state: title, short explanation, one primary action.
  https://primer.style/product/ui-patterns/empty-states/
- Progress indicators for longer work: https://www.nngroup.com/articles/progress-indicators/ (this
  plan shows done of total and percent, never a time estimate, by owner rule).

---

## Appendix A: every command and where it lives

`dev` = shown only with "Show tool developer functions". `auto` = runs by itself. Commands are those
of `scripts/translate.py` and `scripts/build.py` at `464f8e5`.

| Command | Screen > tab | Control |
|---|---|---|
| `audit`, `status`, `doctor`, `scan` (this project), `findings list`, `keyscan scan`, `catalog_check` | Audit > Overview | auto check; lists read its result |
| `status progress` | Audit > Overview | progress chart (auto) |
| `scan` (all projects) | Audit > Overview | Check Every Project (dev) |
| `coverage_report` (show) | Audit > Overview | rings (auto) |
| `coverage_report --readme` | Audit > Reports | Update README Progress Table |
| `verify_locales`, `check_locale_garbage`, `bad_translations --check` | Audit > Problems | folded into the check once they take a project (today they read a target variable) |
| `bad_translations --purge` | Audit > Problems | Forget Bad Saved Translations |
| `semantic_check` | Audit > Problems | Check Meaning (explicit model click) |
| `catalog_check --init-baseline`, `--shrink-baseline` | Audit > Problems | Hide Known Problems toggle; auto tidy |
| `catalog_check --staged` | Audit > Reports | Check Before Every Commit |
| `findings qa` | Audit > Problems | Reported Bugs chip (dev) |
| `keyscan remove` | Audit > Problems | Remove Unused Text |
| `report` | Audit > Reports | Export Report; All Projects Report (dev) |
| `levels list` | Run > Review | the list |
| `levels detect` | Run > Review | auto on opening; Mark English Changed |
| `levels queue`, `approve`, `block`, `unblock`, `clear` | Run > Review | Redo, Approve, Lock, Unlock, Remove Translation |
| `levels reject` | Run > Review | waits on the quality-level decision |
| `set`, `set --remove` | Audit > Problems, Run > Review | Edit, Remove Translation (row actions) |
| `import_overrides` | Run > Review | Import Corrections |
| `redo find`, `attention`, `check`, `preview`, `run`, `review`, `keep`, `restore`, `dismiss` | Run > Review | Made by an Old Engine chip, Redo, Keep New, Restore Old, Keep; Check Old Generator (dev) |
| `run` (alias `translate`), `--dry-run` | Run > Translate | Translate N Texts; Preview |
| `variants` | Run > Translate | Regional English |
| `manifest` | Run > Translate | Flutter text list (auto check; Update) |
| `qwen_status` | Setup > Engines | checklist (auto) |
| `nllb_status` | Setup > Engines | old engine row (dev, status only) |
| `nllb_status --setup`, `--probe` | Setup > Engines | not offered while the owner's NLLB rule stands |
| `models table`, `selection`, `quality` | Setup > Engines | model table (auto) |
| `models choose`, `clear-locale` | Setup > Engines | Use This Model; Use for One Language; Use the Main Choice |
| `models learn` | Setup > Engines | auto on opening |
| `models fetch-license` | Setup > Engines | Get License Text |
| `models quality-import` | Setup > Engines, Run > Benchmark | Send Results to Engines; Import Scores (dev) |
| `keys list`, `set`, `delete` | Setup > Engines | stored or not (auto); Add or Replace Key; Delete Key |
| `llamacpp status`, `install`, `download` | Setup > Engines | Larger model card: status (auto); Install llama.cpp; Download the model files |
| `pc_profile` (check, `--write`, `--show`, `--live`) | Setup > Settings | This PC (auto; saved after each check) |
| `setup check`, `setup fix` | Setup > Settings, Setup > Engines | setup list (auto); Fix |
| `profile_storage` | Setup > Settings | Test Drive Speed |
| `settings show`, `set`, `history` | Setup > Settings | the controls; Save Changes; Change History |
| `daemon status`, `signals` | Setup > Settings | dev |
| `daemon serve` | Run (gear) | starts with "Allow translation runs in the background" |
| `daemon open` | Audit (overflow) | Open Report in Browser (live when the helper runs) |
| `projects add` | none | auto on the first check (tool data folder only) |
| `projects list` | Setup > Settings | dev |
| `projects approve`, `revoke` | Setup > Settings, Run > Review | Approve Writes to This Project (owner only) |
| `bench_run` (`--dry-run`, real) | Run > Benchmark | Preview Requests; Run Comparison |
| `bench_blind_export`, `bench_report`, `bench_rescore` | Run > Benchmark | Make Judging Sheets; Write Report; Score Again |
| `build full`, `check`, `test`, `package` | Setup > Settings | dev |

## Appendix B: code references

1. `scripts/.shared/hub/pc_profile/gaps.py:21`: minimum Python 3.11.
2. `extension/src/pageSpecs.ts`: the current form pages and the function inventory (`FUNCTIONS`) that
   Appendix A replaces.
3. `extension/src/project.ts`, `extension/src/paths.ts`: the project is the open folder; the tool's
   Python files are found in a separate copy of the tool (choice C1).
4. `scripts/.shared/hub/audit/run.py:261-271`: each check writes a dated audit file, which the
   progress history reads.
5. Engine and model code references: [PLAN_engine_upgrade.md](engine_upgrade.md).
