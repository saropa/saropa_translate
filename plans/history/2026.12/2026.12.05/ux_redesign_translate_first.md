# UX redesign: translate first

> **Archived 2026-12-13.** A plan, not an analysis snapshot, so it moved from `docs/analysis/`. Built; finish report `translate_first_redesign_finish.md` in this folder.

Date: 2026-12-04. Scope: the installed 0.5.0 extension (sidebar, editor screens, status bar). Design only; no
code was changed. Replaces the screen split of `plans/history/2026.12/2026.12.04/ui_reorganization_plan.md` where the two
disagree.

Owner's verdict on 0.5.0: no way to find the button that starts a translation, no way to see what is
translating, every screen bad, the workflow a disaster. This document checks that verdict against the code
and the owner's own run logs, then designs the replacement.

---

## 0. Short answers

1. **On contacts, the Translate button cannot be pressed at all.** The count behind the Translate tab prints
   more than 50,000,000 characters and is killed, so the tab shows "The texts to translate could not be
   counted", the button reads "Count the texts again to translate", and Count Again runs the same failing
   command (section 2, B1). This is the first thing the owner hit, and it is a bug, not a layout problem.
2. **When something blocks a run, the fix sits at the bottom of the page.** The engine checklist is the last
   block of the Translate tab, below four folds; the disabled button at the top says only "Finish the engine
   checklist first." (B4).
3. **A running translation is visible in one place only**: the Translate tab of the Translate editor. Switch
   to Review, or close the editor, and what is left is a spinning sidebar icon and a status bar icon whose
   click opens Overview, not the run (B2, B3).
4. **The sidebar starts with five setup rows.** Translate is the sixth row, in the second section; there is
   no live progress text anywhere in the sidebar; "What is running" is a hover-only title icon that opens a
   passing quick pick (section 3.1).
5. **One bad text ends the whole run.** The owner's Redo of 7,219 texts on contacts stopped at 1,076 because
   Ollama refused one text ("token repeat limit reached") (B5).

The new design has one front door: **the Translate home**, opened from the first row of the sidebar. It
starts the run, shows every blocking step with its fix in place, and shows the run itself (X of N, percent,
words a minute, expected end) for as long as it lasts, with the sidebar and status bar saying the same in
one line. Setup becomes a collapsed section reached mostly through the home's fix buttons.

---

## 1. How the product was walked

- Source read: `extension/package.json`, `extension/src/sidebarModel.ts`, `extension/src/statusBar.ts`,
  `extension/src/extension.ts` (view and status bar wiring), `extension/src/running.ts`,
  `extension/src/pageGate.ts`, `extension/src/screens/runService.ts`, `extension/src/checks/scheduler.ts`,
  `extension/src/checks/kinds/flutter.ts`, `extension/src/screens/tabs/translate.ts`,
  `dashboard/js/screens/tabs/translate.js`, `dashboard/js/screens/frame.js`, the run command
  `scripts/.shared/hub/cli/run.py`, `scripts/.shared/hub/engines/ollama.py`,
  `scripts/.shared/hub/translate/ladder.py`. The other ten tabs were inventoried from their `.ts` and `.js`
  files and their English string files (`dashboard/strings/*.en.json`).
- Evidence of real use: the tool's own logs in `D:\src\contacts\reports\` from today (4:30 PM to 6:55 PM),
  and the project list at `%LOCALAPPDATA%\saropa-translate\registry.yaml` (contacts allows changes).
- Dark renders already on disk (`D:\tmp\look\after\`, 1280 x 800, fixture data): Translate ready, Overview
  attention. No new renders were made; no light or high-contrast pass.
- Nothing was run: no translation, model, download, test or build.
- **Unverified**: nothing here was seen in a live VS Code window. The fixes in section 9 are designs; none is
  tested.

---

## 2. Broken paths (start and watch)

Each was checked in code; B1 and B5 also in the owner's logs.

| # | Path | What breaks | Evidence |
|---|---|---|---|
| B1 | **Start, large project** | The Translate tab counts texts with `translate.py run <project> --dry-run --json`, which prints every planned request in full (prompt mode, context size, per-kind modes). On contacts that passes the 50,000,000-character cap for check output, the check is killed, and the tab has no counts. The Translate button is disabled ("Count the texts again to translate."), the failure card's **Count Again** runs the same command again, and the sidebar Translate row has no number. There is no way to start a translation of contacts from the Translate tab. | `scripts/.shared/hub/cli/run.py:236-245` (prints `plan.request_list()` whole); `extension/src/checks/scheduler.ts:34` (`MAX_CHECK_OUTPUT = 50_000_000`) and `:117`; `extension/src/checks/kinds/flutter.ts:377`; `dashboard/js/screens/tabs/translate.js` `blockedReason` (`translate.go.uncounted`) and `countAgain`; `D:\src\contacts\reports\20261204_163350_saropa_translate.log` ("The command printed more than 50000000 characters and was stopped."); the 9:40 AM log of the same check is 50,000,083 bytes |
| B2 | **Watch, from the status bar** | While a run goes, the status bar item's click opens **Overview**, not the run. While any Saropa screen is visible the item is a bare spinner icon (no count); it never shows words a minute or the expected end. | `extension/src/statusBar.ts:457-462` (`item("checking", text, t("Click to open Overview."))`, default click `"overview"`); `extension/src/extension.ts:803-810`; `statusBar.ts:453-455` (`screenOpen ? shown.text : ...`) |
| B3 | **Watch, from another tab** | The run bar is moved into a slot inside the Translate tab's own panel. Switching to Review or Finish (same editor) hides it; the Setup and Check editors never show it. Language rows show only a "Translating" badge on the current language, no per-language count. | `dashboard/js/screens/frame.js:487-575` (`slotOf`, `placeRun`); `extension/src/screens/tabs/translate.ts:1219-1224` (anchor `"translate"`); `translate.js` `fillRow` |
| B4 | **Start, engine not ready** | The engine checklist (with Start Ollama and Open Engine) is the last block of the tab: body order `failure, headline, actions, runSlot, summary, focusNote, result, confirm, preview, languages, regional, differences, textList, engine`. The button at the top is disabled with "Finish the engine checklist first." The fix is out of view at 1280 x 800 below the folds. | `translate.js` `mount` (`view.body` order), `drawActions`, `drawEngine` |
| B5 | **Run survives a bad text** | Any Ollama answer with status 500 is treated as a passing server fault (`Transient("server_error")`), which stops the model's whole batch. Ollama's "prediction aborted, token repeat limit reached" is one runaway text, not a server fault. The owner's Redo of 7,219 texts stopped at 1,076 (523 written, 6,143 left). | `scripts/.shared/hub/engines/ollama.py:647-651`; `scripts/.shared/hub/translate/ladder.py:155-159` (runaways already park as `REASON_RUNAWAY`); `scripts/.shared/hub/cli/run.py:851-865`; `D:\src\contacts\reports\20261204_174502_saropa_translate.log` (last lines: `saropa-cause ... ollama_server_error ... token repeat limit reached`) |
| B6 | **Watch a Redo** | A Review Redo is a model run, but only `run`/`translate` count as pausable, so a Redo shows no words a minute, no expected end and no Pause. `redo.py` takes no `--pause-file`. The progress lines already carry `words` and `languages`. | `extension/src/screens/runService.ts:377-380` (`isPausable`); `scripts/.shared/hub/cli/redo.py:426`; the 5:45 PM log shows `words` in every progress line |
| B7 | **Two model runs at once** | The run service allows one run per editor, not one per window: a Translate run, a Review Redo and a Problems "Translate Again" can all load models at the same time on one 8 GB card. | `runService.ts:1012-1014` ("One run per screen") |
| B8 | **Watch a background run** | Background helper jobs appear only in the status menu and the What Is Running quick pick, as "Translating: 40 of 300 texts", with no speed or end, and no screen. | `extension/src/running.ts:130-140`; `statusBar.ts:187` |

What works, checked in code: the confirm click hands the owner go-ahead to the child
(`pageGate.ts:148-189`, `runService.ts:1351`); a real `run` emits done, total, words and languages
(`run.py:580-618`); the run bar computes words a minute and the expected end (`kit.js:330-341`,
`frame.js:625-645`); Pause, Pause After This Language and Resume (also after a restart) are wired
(`runService.ts` header, `frame.js:111-207`). The machinery for watching exists; it is shown in the wrong
places, and on contacts it never gets to start.

---

## 3. What is wrong with each current screen

### 3.1 Sidebar (`extension/package.json` views, `extension/src/sidebarModel.ts:40-67`)

| Problem | Where |
|---|---|
| Setup is the first section and holds five rows (Engine, Languages, Compare Models, Settings, Projects). The only entry that starts a translation is row six, in the second section. A returning user never needs Setup first. | `package.json` views order `setup, run, audit`; `sidebarModel.ts:42-59` |
| No progress text. A run turns the Translate row's icon into a spinner and nothing else; the row's number is the count before the run. | `sidebarModel.ts:388-389` |
| "What Is Running" is a title-bar icon that VS Code shows only while the pointer is over the section, and it opens a quick pick that closes on the next click. | `package.json` `view/title` `showRunning` `navigation@0`; `extension/src/services/runningView.ts` |
| Stop, Pause, Pause After This Language, Resume and Open Last Log are in the Translate section's "..." menu, listed whether or not anything runs. | `package.json` `view/title` `1_actions@2..7` (no `when` on stop, pause, resume) |
| Three signals compete on one list: colored status icons, numbers, and a blue "next step" dot. | `sidebarModel.ts:327-348`, `:396-414` |
| Rows have no actions of their own; every action needs an editor open first. | `package.json` has no `view/item/context` menu |
| The Translate number disappears when the count fails (B1), so the one number that matters is missing on the largest project. | `sidebarModel.ts:258-263`, `:364` |

### 3.2 Translate > Translate (`extension/src/screens/tabs/translate.ts`, `dashboard/js/screens/tabs/translate.js`)

The best screen of the set when it works (render `translate_ready_dark_1280.png`: headline, one blue button,
four folds). Its faults:

- B1, B3, B4 above.
- Two clicks to start: **Translate 1,204 Texts** opens an inline question, whose own **Translate 1,204
  Texts** starts the run (`translate.ts:826-869`, `:1355-1398`). The owner's ruling is Undo, not confirm, for
  reversible writes; a run keeps a backup of every value it writes.
- No way to translate one language from this tab: the per-language ticks were removed (`translate.js`
  `makeRow` comment); one language comes only as a hand-over from Problems or Overview.
- The summary line "Background runs: This project is not included. Change in Projects" is bookkeeping on the
  front door (`translate.js` `drawSummary`).
- Two folds with yellow icons ("Regional English 2", "Flutter text list 2 Out of date") compete with the one
  headline for attention (render).
- The result of a run is a card under the button; the log path is behind Open Log (good), but a run that
  failed names no resume (`translate.js` `drawResult`).

### 3.3 Translate > Review (`review.ts`, `reviewModel.ts`, `review.js`)

- Redo is a full model run (B5, B6) started from a review list: the owner's 7,219-text Redo ran from here.
- Seven chips, four folds, up to 200 rows per chip (`reviewModel.ts:35`); the headline's primary changes with
  the chip.
- Its run bar lives in its own card; nothing else shows that Redo is running.

### 3.4 Translate > Finish (`finish.ts`, `commitCheck.ts`, `finish.js`)

- The name does not say what it does (commit translation files). After-translation steps live on Setup >
  Languages, not here (`languages.ts:34`), though "finish" suggests them.
- Two buttons can both be blue (Commit and Push) when only history files are ticked (`finish.js:168`).

### 3.5 Check > Overview (`overview.ts`, `overview.js`)

- It holds the clearest per-language picture in the product (render `overview_attention_dark_1280.png`:
  flag, name, completeness bar, state, one action per row), but it sits in Check, away from the Translate
  button.
- Its headline primary only navigates ("Fix 9 Wrong Translations in Problems", "Translate {n} Missing", "Open
  Finish: Commit Check", `overview.ts:509-531`); its rows' "Translate 6 Texts" opens another editor.
- It waits for the full project check (about 8 minutes on contacts, handover of 2026-12-04) before any number.
- Broken counts repeat on Problems, Issues and Reports.

### 3.6 Check > Problems (`problems.ts`, `problemsModel.ts`, `problems.js`)

- About twelve stacked regions (`problems.js:286-287`): guided path, totals, plural block, action bar,
  toolbar, four chips, missing view, bad-translations fold, list. Correct but the densest screen.
- "Translate These" and "Translate {n} Texts" hand off to Translate; "Translate Again" starts its own model
  run with its own bar (`problems.ts:1751`), a second place a model runs (B7).

### 3.7 Check > Issues (`issues.ts`, `issuesModel.ts`, `issues.js`)

- Its lead primary routes to Problems or Translate; most issue fixes are "Fix in Problems". It is a second
  list of the same defects with its own states (open, back again, fixed, ignored).

### 3.8 Check > Reports (`reports.ts`, `reportsInclude.ts`, `reports.js`)

- Release blockers are rows without buttons; the primary routes to another tab (`reports.ts:551-560`). Fine
  as an export page; it should not be a place to start work.

### 3.9 Setup > Engine (`engines.ts` and four helpers, `engines.js`, 1,774 lines of JS)

- The steps (Ollama, Model, Translation files) and their fixes are right, but they are on a page the owner
  must find first. Its "done" primary is **Choose Languages** (`engines.js:355`), which leads to another
  page, not to translating.
- Missing tool files have no button (`engines.js:1500-1507`); "no files" offers Open Overview, a Check page.

### 3.10 Setup > Languages (`languages.ts`, `projectSettings.ts`, `languages.js`)

- Eight cards: languages, changes allowed, translation files, regional English, how the project is
  translated, Git, after-translation steps. Its primary **Translate {n} Texts** navigates without checking
  the engine or approval (`languages.js:104`).

### 3.11 Setup > Compare Models (`benchmark*.ts`, `benchmark.js`)

- Optional, yet the third Setup row, between Languages and Settings; its being optional is said only in a
  tooltip (`sidebarModel.ts:47-48`).

### 3.12 Setup > Settings (`settings.ts`, `settings.js`)

- Up to 16 sections, 24 for developers. "This project" repeats Allow Changes from Languages. The background
  helper, needed for background runs, is started here, far from where runs are watched.

### 3.13 Setup > Projects (`projects.ts`, `projects.js`)

- Matches the owner's ruling (background on/off and priority). Only fault: "Translate when the PC is idle is
  off" is neutral but its fix is on another page (Open Settings).

### 3.14 Status bar (`statusBar.ts`, `extension.ts:716-812`)

- B2. Also: a paused run's Resume is a click into the screen, which is right; the running run's click is not.

---

## 4. Why the previous plan produced this

1. **Screens were split by stage of the job (set up, translate, check), and the sidebar was ordered the
   same way.** That order is right for a first install and wrong every day after: the daily task (translate,
   watch) sits second, under five rows of one-time setup.
2. **Every screen got its own headline and one blue button, and most of those buttons only open another
   screen** (Overview, Issues, Reports, Engine, Languages). A user follows arrows between twelve tabs instead
   of acting.
3. **Blockers were treated as warnings needing a fix button (7.11) rather than as steps standing between the
   user and the run.** Each screen shows its own warnings with their fixes; no screen lists what stands
   between this project and its next run, in order.
4. **The run was designed as a bar inside the card that started it.** Good for a two-second write, wrong for
   a forty-minute translation, which needs a place of its own that is always one click away.
5. **The large real project was never walked.** Every render uses a fixture of 114 texts; the count overflow
   (B1) shows only on contacts.

---

## 5. Style guide: what is wrong and the change

| Rule in `docs/UI_STYLE_GUIDE.md` | Verdict | Change |
|---|---|---|
| 2.1 "Three editor screens, in job order: Setup, Translate, Check" | Wrong order | Translate, Check, Setup. Translate's first tab is the home (section 7.2). Overview merges into it. |
| 2.2 Sidebar: "The only extra text is a count" | Wrong while a run goes | A row that stands for a running or paused run shows its progress in words ("German · 340 of 1,204"). Counts stay the only text otherwise. |
| 2.2 Blue next-step dot | Third signal | Removed. The home says the next step; the sidebar keeps icon and count. |
| 4 "Running" state and 6.2 progress | Right, but placed in a card | The run panel is part of the home and is mirrored, one line each, in the sidebar row and the status bar. |
| 5.2 "Kind `action` is the same blue" | Gives screens several blue buttons | One blue button per screen. Fixes beside a step are blue only for the first unmet step; the others are secondary or text. |
| 7.3 "Preview before change: an inline bar ... Cancel" | Conflicts with the Undo ruling | Reversible writes, translation runs included, act on one click and offer Undo. The inline question remains only behind the gear option "Ask before every file change" and for irreversible acts. |
| 7.7 Status bar "at most one item, only while something runs or needs attention" | Right | Add: while a run goes the item always shows its words, and its click opens the run. |
| 7.11 "No warning without its fix" | Right | Add: when several things block one action, they are one numbered list in one card; only the first unmet step carries the blue fix; later steps say what they wait for, neutral. |

---

## 6. The new workflow

**Translate a project** (folder open in VS Code):

1. Click **Translate** at the top of the Saropa sidebar (or the play icon on that row).
2. The home opens. If nothing blocks, its one blue button reads **Translate 1,204 Texts**. One click starts
   the run. If something blocks, the button's place holds the numbered steps; the first one has its fix
   (**Start Ollama**, **Download Qwen 3.5 9B, 6.6 GB**, **Allow Changes**, **Choose Languages**...). Each fix
   runs in place and the list ticks itself off; when the last step clears, the Translate button returns.
3. The run panel replaces the button: bar, X of N, percent, words a minute, expected end (12-hour clock),
   the current text, Pause, Pause After German, Stop. The language list under it fills language by language.
4. When it ends, the panel says the verdict and the next step: **Review 24 Texts** when checks held texts
   back, else **Commit 23 Files**; **Undo This Run** beside it; the log folded.

**See what is translating right now**, from anywhere:

- Sidebar, first section: a row per running or paused run (this window and the background helper), each
  with its progress in words and Pause / Stop / Resume icons on the row.
- Status bar: "Translating 340 of 1,204 · ends about 9:40 PM"; click opens the home.
- The home's run panel lists every run of the open project, the background helper's included.

Setup, Check and the rest stay reachable, but the user meets Setup through the home's fix buttons, not as
the first thing on the screen.

---

## 7. New screens

Conventions: `[ Label ]` is the one blue button; `( Label )` a gray secondary button; `Label` alone at a row's
end is a text action; `v` / `>` an open or closed fold; icons are codicons named in words (check, warning,
error, spinner, pause). Numbers and names are from contacts as examples. All copy follows the style guide:
no first person, American English, 12-hour times.

### 7.1 Sidebar

One view container, three sections in this order: **Translate** (open), **Check** (open), **Setup**
(collapsed by default, `"visibility": "collapsed"` in `package.json`).

Idle, ready:

```
SAROPA TRANSLATE
v TRANSLATE
    (globe)      Translate        1,204      [play]        <- inline: Translate 1,204 Texts
    (checklist)  Review              24
    (git-commit) Commit               3
v CHECK
    (error)      Problems             9
    (issues)     Issues               4
    (file)       Reports
> SETUP
```

Setup, expanded: Engine, Languages, Settings, Projects, Compare Models (optional, last).

Blocked (the row says the first step in two to four words; the tooltip says the whole sentence; the click
opens the home, where the fix button is):

```
v TRANSLATE
    (warning)    Translate        Start Ollama first
```

Running (one row per run; the parent row's description is the run's line; one child row carries the pace):

```
v TRANSLATE
    (spinner)    Translating      German · 340 of 1,204   [pause] [stop]
                   212 words a minute · ends about 9:40 PM
    (spinner)    Background       jupiter-tablet · French · 40 of 300   [pause] [stop]
    (checklist)  Review              24
    (git-commit) Commit               3
```

Paused:

```
    (pause)      Paused           340 of 1,204 written     [play] [stop]   <- inline: Resume, Stop
```

Rules: the Translate row's play icon appears only when nothing blocks; it starts the same run as the home's
button and opens the home. Pause, Stop and Resume on a row act on that run. The title-bar "What is running"
icon goes; its quick pick stays in the Command Palette. Stop, Pause and Resume leave the "..." menu (they are
on the rows). Tooltips keep the unit lines of today (`sidebarModel.ts` `unitLine`).

### 7.2 Translate home (Translate editor, first tab)

Header (unchanged pattern): `Saropa Translate · Translate`, project, check time, Refresh. Tabs: **Translate**
· **Review 24** · **Commit 3**.

#### Ready

```
Saropa Translate · Translate                               contacts · Checked 2:03 PM  (refresh)
TRANSLATE   REVIEW 24   COMMIT 3
-------------------------------------------------------------------------------------------------
(warning) 1,204 texts to translate in 23 languages

[ Translate 1,204 Texts ]   ( Preview Texts )

Languages   Arabic, Bengali and 21 more                                     Change Languages
Model       Qwen 3.5 9B                                                     Change Model
-------------------------------------------------------------------------------------------------
Languages  23                                                           A to Z | Least Done
  Arabic      ar   ||||||||||||||||||....  96%   134 to translate        Translate Only Arabic
  Bengali     bn   |||||||||||||||||||...  97%    27 to translate        Translate Only Bengali
  French      fr   ||||||||||||||||||||..  99%   (error) 3 broken        Fix 3 in Problems
  German      de   ||||||||||||||||||||||  100%  (check)
  ...
-------------------------------------------------------------------------------------------------
> Progress over time
> Regional versions  2       en-GB and en-AU follow English by spelling rules.      Update 2 Files
> Flutter text list          The list is out of date for 5 languages.             Update Text List
```

- "Translate Only Arabic" starts a run of that language alone (same one-click rule); it replaces the
  hand-over from other tabs.
- Preview Texts opens the first 50 texts with ticks, as today.
- The language table is Overview's, moved here (sections 8 and 9, W9).
- The regional and text-list folds have no warning icon in their headers: they say a fact and carry the act
  that clears it; when both are current, they show nothing but their title.

#### First run: blocked steps (replaces the button, in the same place)

```
(warning) 1,204 texts to translate in 23 languages · 2 steps before the first run

  1  (check)    Ollama is installed
  2  (error)    Ollama is not running                                [ Start Ollama ]
  3  (circle)   Qwen 3.5 9B is downloaded                            Waits for step 2
  4  (check)    23 languages are chosen                              Change Languages
  5  (check)    Changes to contacts are allowed                      Not Allowed
```

Only the first unmet step has the blue button. A step's fix runs in place; its progress shows in that row;
the list re-checks itself after each fix. Every blocked state, with its row text and fix:

| State | Row text | Fix (button label) | Notes |
|---|---|---|---|
| No folder open | "Open your app's folder to translate it." | **Open Folder...** | VS Code's own picker |
| Python missing or too old | "Python is needed." or "A newer Python is needed." (today's sentences, `sidebarModel.ts:208-209`) | **Get Python** (web), then **Check Again** (text) ; or **Use This Python** when one is found | |
| Tool files missing | "The tool's files were not found." | **Choose Tool Folder...** | today: no button (`engines.js:1500-1507`) |
| No translation files | "No translation files were found in contacts." | **Choose English File...** | |
| Only English, no language chosen | "No language is chosen to translate into." | **Choose Languages** | opens Setup > Languages (one language page, owner ruling); that page's primary returns here |
| Ollama not installed | "Ollama runs the model on this PC." | **Install Ollama** (or **Get Ollama** when it cannot install itself, then **Check Again**) | |
| Ollama not running | "Ollama is not running." | **Start Ollama** | exists in place today (`translate.js` `drawEngine`) |
| No model chosen | "No model is chosen. Qwen 3.5 9B fits this graphics card." | **Use Qwen 3.5 9B** ; text action **Other Models...** opens Setup > Engine | new in place; today it opens Engine |
| Model not downloaded | "Qwen 3.5 9B is not on this PC." | **Download Qwen 3.5 9B, 6.6 GB** | the click is the go-ahead for that download (R30); progress "2.1 of 6.6 GB · 32%" and **Stop** in the row |
| Model too big for the card | "Qwen 3.5 9B needs 7.1 GB of graphics card memory; this PC has 6 GB." | **Use Qwen 3.5 4B Instead** | |
| Graphics memory short now | "1.2 GB of graphics card memory is in use by Chrome." | sentence: "Close Chrome, then press Check Again." ; text action **Check Again** | no button can clear it |
| Changes not allowed | "Changes to contacts are not allowed." | **Allow Changes** | one click, then the row reads "Changes to contacts are allowed" with **Undo** |
| Project never changed (read-only) | "Saropa Translate never changes saropa_lints." | none | neutral gray, no icon, no count; no Translate button |
| Count failed | "The texts could not be counted." | **Count Again** ; **Open Log** (text) | after W1 this is a real failure, not the overflow. Owner ruling (2026-12-05): the count is information only and never blocks. **Translate Texts** stays on and blue (no number), the run works out its own texts, and each language row with texts not translated yet keeps **Translate Only {language}** beside **Fix {n} in Problems** |
| Background helper translating this project | the run panel shows that job (below) | **Pause** / **Stop** on the panel | the Translate button returns when it ends |

#### Counting (first open, or after files change)

```
(spinner) Counting texts to translate · Reading German (9 of 23)
          ||||||||||.................
```

The last good count stays at full strength under it once there is one (style guide 4, Rechecking).

Owner ruling (2026-12-05, contacts report): counting never blocks. While the first count runs, the home is drawn as soon
as the project's languages are known, with **Translate Texts** on (no number) and a plain line "Counting the texts to
translate. Translate does not wait for the count." A click then runs every language (or the handed-over one) and the
tool plans its own texts; the result card says how many texts still wait once the count is back.

#### Running

```
(spinner) Translating 1,204 texts in 23 languages
          ||||||||||||..............................  340 of 1,204 · 28%
          212 words a minute · ends about 9:40 PM · started 8:58 PM
          Now: German · contactStatusRemoveBioLockedBody

          [ Pause ]   ( Pause After German )   ( Stop )
          Pause and Stop keep every text already written.
-------------------------------------------------------------------------------------------------
Languages  23
  Arabic      ar   (check)    134 of 134   done 9:04 PM
  Bengali     bn   (check)     27 of 27    done 9:06 PM
  German      de   (spinner)   40 of 172
  French      fr               0 of 98     waiting
  ...
-------------------------------------------------------------------------------------------------
Also running
  jupiter-tablet · French · 40 of 300 · background                       Pause   Stop   Open
```

- "Measuring speed..." replaces the pace line until 3 texts and 10 seconds (style guide 6.2).
- The panel is not a box inside a card: it is the top section of the home, so it is in view whichever fold
  is open. It stays while the user moves to Review or Commit as one line in the screen header:
  "Translating · 340 of 1,204 · ends about 9:40 PM" with **Show** (back to the home).
- "Also running" lists other runs on this PC (this window's other editors, the background helper), from the
  data What Is Running reads today (`running.ts`).

#### Paused

```
(pause) Paused · 340 of 1,204 texts written · 28%
        The 340 texts are saved. Resume continues with the 864 left.
        [ Resume ]   ( Stop )
```

Survives a restart (exists today).

#### Finished

```
(check) 1,180 texts translated in 23 languages · ended 9:41 PM, 43 min
        24 texts were held back by checks and wait in Review.
        [ Review 24 Texts ]   ( Undo This Run )
> Log
```

With nothing held back the blue button is **Commit 23 Files** (opens the Commit tab with the files ticked).
With nothing changed: "Nothing was translated: every text was already done." and no button.

#### Failed or stopped by a fault

```
(error) The run stopped at 1,076 of 7,219 texts: Ollama stopped answering.
        523 texts are written and kept.
        [ Start Ollama ]   ( Resume )
> Log    reports\20261204_174502_saropa_translate.log                         Open Log
```

The cause sentence and the fix come from the existing cause table (`docs/analysis/run_failure_causes.md`,
`extension/src/causes.ts`). Resume reruns the same plan; only the texts left are sent.

#### Nothing to translate

```
(check) Every language is translated · Checked 2:03 PM
        3 translation files changed since the last commit.
        [ Commit 3 Files ]
```

### 7.3 Review (Translate editor, second tab)

Kept as built (`review.js`), with two changes: a Redo runs through the same run panel as a translation (it
moves to the home's panel and the sidebar row, with Pause and the pace; W5, W7), and a held-back text's row
action **Translate Again** replaces Problems' copy of that action.

### 7.4 Commit (Translate editor, third tab; today "Finish")

Kept as built (`finish.js`). Renamed so the label says the act (owner decision D4). Push is blue only when
nothing is left to commit (fixes `finish.js:168`).

### 7.5 Check editor: Problems, Issues, Reports

- Overview leaves (merged into the home).
- Headline primaries that only open another editor become text links ("Translate These" becomes the home's
  "Translate Only {language}"); each tab keeps one blue button that acts on its own list.
- Problems' **Translate Again** and Review's **Redo** start runs through the shared run panel; while one model
  run goes, a second is refused with "A translation is running. Show It" (W6).

### 7.6 Setup editor: Engine, Languages, Settings, Projects, Compare Models

- Order: Engine, Languages, Settings, Projects, Compare Models (optional last).
- Engine's "done" primary becomes **Open Translate**; "no files" offers **Choose English File...** in place
  of Open Overview.
- Languages' **Translate {n} Texts** opens the home (which shows the blocked steps if any) instead of the
  old tab.
- Settings keeps the background helper; the home's "Also running" names a stopped helper only when a
  background job waits for it, with **Start Background Helper** there too (one action, two entry points).
- Projects unchanged (owner ruling).

---

## 8. Where every existing feature goes

Nothing is dropped. "Stays" means the same tab in the new editor.

| Today | Feature (control `fn` from each tab's `controls` list) | New place |
|---|---|---|
| Sidebar Setup section, first | Engine, Languages, Compare Models, Settings, Projects rows | Setup section, third and collapsed; Compare Models last |
| Sidebar Translate section | Translate, Review, Finish rows | Translate section, first; Finish renamed Commit (D4) |
| Sidebar Check section | Overview, Problems, Issues, Reports rows | Check section; Overview row removed, its tab merged into the Translate home |
| Sidebar title icon | What Is Running (`showRunning`) | Run rows in the Translate section; the quick pick stays in the Command Palette |
| Sidebar "..." menus | Stop, Pause, Pause After Language, Keep Going, Resume, Open Last Log | Inline icons on run rows; Keep Going and Open Last Log on the home's run panel; all stay in the Command Palette |
| Sidebar "..." menus | Refresh, Open Log Folder, Open Data Folder, Set Tool Location, Get Started, Open Report in Browser | Stay in the section menus (Setup keeps the tool ones, Check keeps the report ones) |
| Sidebar gear options | developer functions, online model check, only attention, settings check, problem badge, warnings as problems, notify on end, ask before every change, idle translation | Stay; "Ask before every file change" also brings back the inline question before a run (D1) |
| Translate tab | `run.real` Translate Texts, `run.dry_run` Preview Texts, `engines.status` checklist, `projects.approve` Allow Changes | Home: button, preview, numbered steps, Allow Changes step |
| Translate tab | `variants` Create Regional Varieties, `variety_preview`, `manifest.check`, `manifest.dry_run`, `manifest.write` | Home, folds under the language table |
| Translate tab | Background runs line (read-only) | Removed from the home; the switch stays on Setup > Projects |
| Overview tab | `health` project check, `projconf.show` languages, per-language rows and actions | Home language table |
| Overview tab | `status.progress` Progress over time | Home fold |
| Overview tab | `repair.preview` / `repair.apply` Write Safe Fixes, `run.real` Retranslate Wrong Translations, `bad_translations.check` / `.purge` Remove Bad Translations | Problems (they act on broken texts); the home's row action "Fix {n} in Problems" leads there |
| Overview tab | `doctor` project settings notes, `projconf.change` / `.save` Add Language and Save to Project, `projconf.manifest_text` Fix Literal Text, `projects.set_locales` | Setup > Languages (the project's own setup) |
| Overview tab | `report` Export, `scan.all` Check Every Project, `daemon.open` Open report in browser | Reports |
| Review tab | every `redo.*`, `levels.*`, `set.value`, `import_overrides`, `restore`, `projconf.change` glossary | Stays; Redo runs show in the shared run panel |
| Finish tab | commit, push, Undo Commit, `guard.*`, `catalog_check.staged` | Commit tab, unchanged |
| Problems tab | all its controls (`repair.apply`, `restore`, `set.*`, `findings.*`, `keyscan.remove`, glossary and keep-English changes, `catalog_check.init_baseline`, `bad_translations.purge`, `semantic_check`, `plural_forms.apply`, `run.real` Translate Again, `problems_export`, `import_overrides`) | Stays; gains Overview's repair and cleanup cards |
| Issues tab | all `issues.*`, `findings.qa`, `findings.qa_close` | Stays |
| Reports tab | `report`, `report.all`, include options, `catalog_check.fail_on*`, `coverage_report.readme` | Stays; gains Export and Check Every Project from Overview |
| Engine tab | all `engines.*`, `models.*`, `keys.*`, engine `settings.set` | Stays; Use, Download and Start are also offered in place by the home's steps (same operations) |
| Languages tab | `projconf.change` / `.save`, approve and revoke, project `settings.set`, `projects.set_locales`, `after_run` | Stays; gains Overview's project notes |
| Compare Models tab | all `bench_*`, `models.quality_import`, `engines.make_default`, `engines.trial`, trial `run.real`, `restore` | Stays, last in Setup |
| Settings tab | all `settings.*`, `pc_profile.*`, `setup.*`, `profile_storage.measure`, `daemon.*`, `projects.list`, `build.*`, `publish.dry_run` | Stays; Start Background Helper also offered from the home's run panel when a job waits |
| Projects tab | `projects.set_active`, `projects.move` | Stays |
| Status menu and palette only | Run a job now, Pause / Resume / Cancel a job, Set a job's priority, Move a job in the queue | Home run panel's "Also running" rows: Pause, Resume, Stop, Run Next; priority stays on Projects; all stay in the palette |
| Palette only | Snooze notifications, Turn alerts back on | Settings > Notifications (switch) and palette |
| Palette only | Check translation setup, Fix a setup item | Settings > Setup check (exists) and palette |
| Palette only | Review agent proposals | Review tab, fold "Agent proposals" |
| Palette only | Open a Translation Problem, Open a Translation Project, Prepare a Translation Run | Stay in the palette (assistant entry points) |

---

## 9. Work items, in order

Sizes: **S** one to three files and focused tests; **M** four to eight files; **L** a screen merge or more.
Every item: focused tests by path only; Python tests under `scripts/.shared/i18n/tests` import `_isolation`;
no item runs a model. UI items follow `docs/UI_STYLE_GUIDE.md` with the amendments of section 5.

### W1 (S): the owner can start and watch a translation on contacts

The smallest change that lets the owner start a translation of contacts and watch it from anywhere.

1. `run --dry-run --json --summary`: the same `run-dry.v1` document with `requests` cut to the first 50 and a
   new `requests_total`, plus per-language counts (`by_locale`: missing, changed, broken, model), `held` cut
   to 50 with `held_total`. Without `--summary` the output is unchanged.
   Files: `scripts/.shared/hub/cli/run.py`, `docs/contracts/run-dry.v1.md`; test
   `scripts/.shared/hub/tests/test_engine_run.py`.
2. The count check passes `--summary` and reads the per-language counts; the preview uses the 50 rows.
   Files: `extension/src/checks/kinds/flutter.ts`, `extension/src/screens/tabs/translate.ts`
   (`languageRows`, `previewRows`); tests `extension/test/unit/translate.controller.test.ts`.
3. Status bar while a run goes: the click opens the run's own tab; the words always show, with the expected
   end when known ("Translating 340 of 1,204 · ends about 9:40 PM").
   Files: `extension/src/statusBar.ts`, `extension/src/extension.ts` (`paintStatusItem`); test
   `extension/test/unit/statusBar.test.ts`.

After W1 the existing Translate tab works on contacts: button, inline question, run bar with pace and Pause.

### W2 (S): one bad text no longer ends a run

An Ollama 500 whose message is a runaway ("token repeat limit reached") parks that text as a runaway
(`REASON_RUNAWAY`, as the ladder already does for long output) and the run goes on; other 500s still stop
the run, after three in a row instead of one. Files: `scripts/.shared/hub/engines/ollama.py`,
`scripts/.shared/hub/translate/ladder.py`; tests in `scripts/.shared/hub/tests/` for the Ollama backend and
the ladder (by path).

### W3 (M): blocked steps where the button is

Move the engine checklist above the button as the numbered step list of 7.2, add the prerequisite, language
and approval steps, one blue fix for the first unmet step, and three in-place fixes: **Use {model}**,
**Download {model}, {size}** (progress in the row), **Use {smaller model} Instead**, reusing the Engine tab's
operations. Files: `extension/src/screens/tabs/translate.ts` (`engineReadiness`, new step list),
`dashboard/js/screens/tabs/translate.js` (`drawEngine`, body order), `dashboard/strings/translate.en.json`,
`extension/l10n/bundle.l10n.json`, `dashboard/css/tabs/translate.css`; tests
`extension/test/unit/translate.screen.test.ts`, `translate.controller.test.ts`.

### W4 (M): the sidebar is the front door

Section order Translate, Check, Setup (Setup collapsed); run rows with progress words and a pace child row;
inline Translate, Pause, Stop and Resume icons (`view/item/context`, group `inline`, `viewItem` contexts);
the blue dot and the title-bar What Is Running icon removed; Stop, Pause and Resume out of the "..." menu.
Files: `extension/package.json`, `extension/package.nls.json`, `extension/src/sidebar.ts`,
`extension/src/sidebarModel.ts`, `extension/src/running.ts`, `extension/src/extension.ts`; tests
`extension/test/unit/sidebar.test.ts` and the sidebar model's test file.

### W5 (S): a Redo is a translation run on screen

`redo run` takes `--pause-file`; the run service counts `redo run` as pausable, so Redo gets the pace, the
expected end, Pause and Resume. Files: `scripts/.shared/hub/cli/redo.py`,
`extension/src/screens/runService.ts`; tests `extension/test/unit/runService.pause.test.ts` and the redo CLI
test by path.

### W6 (M): one model run at a time

The run service refuses a second model run in the window (any editor) and while the background helper
translates the same project, with the line "A translation is running." and **Show It**, which opens the home.
Files: `extension/src/screens/runService.ts`, `extension/src/screens/tab.ts`, the three callers'
refusal lines (`translate.ts`, `review.ts`, `problems.ts`); tests by path.

### W7 (M): the run panel

The run panel of 7.2: the top section of the home, not a card slot; per-language done counts (from the
progress lines' `item`); the one-line header copy on Review and Commit; "Also running" with the background
helper's jobs and Pause, Resume, Stop and Run Next (the job commands get their UI, R34); the finished card's
verdict and next action. Files: `extension/src/screens/runService.ts`, `extension/src/screens/protocol.ts`
(`RunState` per-language counts), `extension/src/screens/tabs/translate.ts`,
`dashboard/js/screens/tabs/translate.js`, `dashboard/js/screens/frame.js`, `extension/src/running.ts`,
`extension/src/daemonClient.ts`; tests by path.

### W8 (M): one click starts, Undo after (needs D1)

The Translate button acts on its first click (the one-click token path that Allow Changes uses, so the
go-ahead still comes only from a click); a real run reports its backup run ids on a progress-protocol line;
the finished card offers **Undo This Run** (`restore --run` for each part, resumed parts included); the gear
option "Ask before every file change" keeps the inline question. Files: `scripts/.shared/hub/cli/run.py`,
`extension/src/progressLine.ts`, `extension/src/screens/runService.ts`,
`extension/src/screens/tabs/translate.ts`, `dashboard/js/screens/tabs/translate.js`,
`extension/src/screens/undo.ts`, `docs/contracts/saropa-progress.md`; tests by path.

### W9 (L): Overview merges into the home (needs D3)

The language table, its sort, per-language actions and Progress over time move to the home; Overview's
repair and cleanup cards to Problems; project notes and language saves to Setup > Languages; Export, Check
Every Project and the browser report to Reports. `openScreen("overview")` and old links open the home
(`sidebarModel.ts` `tabOfPage`). Files: `extension/src/screens/tabs/overview.ts`,
`dashboard/js/screens/tabs/overview.js`, `translate.ts`, `translate.js`, `problems.ts`, `problems.js`,
`languages.ts`, `languages.js`, `reports.ts`, `reports.js`, `extension/src/screens/protocol.ts`,
`extension/src/sidebarModel.ts`, string files; tests `overview.screen.test.ts` (retired or moved),
`translate.*`, `problems.*`, `languages.tab.test.ts` by path.

### W10 (S): labels and leftovers

Finish renamed Commit (D4); Engine's done primary **Open Translate**; Languages' Translate button opens the
home; Compare Models moved last in Setup; navigation-only headline primaries on Problems, Issues and Reports
become text links; Push not blue while files wait. Files: `sidebarModel.ts`, `protocol.ts`, `engines.js`,
`languages.js`, `problems.js`, `issues.js`, `reports.js`, `finish.js`, string files; tests by path.

### W11 (S): style guide

Apply section 5 to `docs/UI_STYLE_GUIDE.md` (2.1, 2.2, 5.2, 7.3, 7.7, 7.11).

---

## 10. Decisions only the owner can make

| # | Decision | Recommendation |
|---|---|---|
| D1 | A translation starts on one click of **Translate 1,204 Texts**, with **Undo This Run** after, instead of a second click on an inline question. The click stays the go-ahead for that run; the gear option "Ask before every file change" brings the question back. | Yes. It matches the Undo ruling, and a run keeps a backup of every value it writes. |
| D2 | Sidebar order Translate, Check, Setup, with Setup collapsed by default. | Yes. Setup is a one-time job; the home's steps lead into it when needed. |
| D3 | Overview stops being a tab; its language table becomes the home's, under the Translate button. | Yes. It is the best status view in the product and belongs beside the action it explains. |
| D4 | "Finish" renamed **Commit**. | Yes. The tab commits translation files; after-translation steps stay on Setup > Languages. |
| D5 | The play icon on the sidebar's Translate row starts the run directly (and opens the home), shown only when nothing blocks. | Yes. The row's tooltip names the count and languages, like the button. |
| D6 | The home offers **Use Qwen 3.5 9B** and **Download Qwen 3.5 9B, 6.6 GB** in place; the click is the go-ahead for that download (R30). | Yes. |
| D7 | A second model run while one goes is refused with **Show It**, rather than queued. | Refuse now; a queue can follow once the background helper's queue is on the home. |
| D8 | Sidebar rows may show progress words while a run goes (style guide 2.2 amended). | Yes. "What is translating" is answered without opening anything. |

---

## 11. Not verified

- Nothing was seen in a live VS Code window; all findings are from code, string files, two fixture renders
  and the owner's run logs.
- How long the summary count (W1) takes on contacts is unmeasured; building the plan itself may be slow even
  when the output is small.
- Whether VS Code applies a changed section order to a user who already has a saved sidebar layout is
  unverified; the section ids stay the same.
- Ollama's exact message for other per-text 500s is unknown; W2 matches only the runaway message seen in the
  log.
