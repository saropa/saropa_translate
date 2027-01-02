# Saropa Translate UI style guide

Applies to the VS Code sidebar, the editor screens, notifications, the status bar and the browser dashboard
that shares the same pages. **The target: a screen is indistinguishable from VS Code's own UI** (the
Settings editor, the Problems panel, tree views). When in doubt, do what VS Code does there.

Every rule below can be checked by looking at a screen, reading the strings or running a test
(`extension/test/unit/style.guards.test.ts`, `markers.guards.test.ts`).

---

## 1. What a good screen does

- Says what it found about the project without documentation, and shows **one obvious next step**.
- Never waits on a blank screen and never opens a pop-up; always shows whether something runs, finished or failed.
- Looks like VS Code: flat, quiet, aligned, the editor's own font. Color only where a status is.

## 2. Structure rules

1. **Four sidebar sections, translation first**: Translate (Status, Translate, Activity, Review, Commit), Check (Problems, Reports,
   Logs; the Issues record is Problems' History view), Setup (Languages, After Translating, Project Settings), This PC
   (Engine, Models, Projects, Background Helper, PC Settings). Tab ids: `projectSettings`, `helper`, `settings`;
   Models is `benchmark`. Translate's first tab is the home: the Translate button or the steps that block it, the
   run's one line (4), and the language table. Status is every project's list: one row each, the open one first,
   with a status, one percent, a warning count and links, no detail, except that the open project's row holds **Finish**
   with its step, done of total, failure and Undo lines; Progress over time sits under it, closed
   (Overview is no tab; its repair cards are on Problems, its project notes
   on Setup > Languages, its export and Check Every Project on Reports). In its healthy default state the home shows the
   Finish button and closed section headers only (This run: languages, model, Background, Preview Texts and model details; Languages: the table, whose header carries the worst status and says where to look; Regional English; Flutter text list); the waiting count stands on the button only. Commit commits the translation files (the tab once named Finish).
   Setup holds the open project's own setup: Languages (the project's languages and a model row per language), After
   Translating (the steps the project runs after a run, publishing and code generation: three visible lines per step,
   one Details toggle, at most six controls before any toggle opens) and Project Settings (the open project's
   assistant choices and background runs). This PC holds what belongs to the machine, not the project: Engine (how
   models run), Models (the one-line runtime status with Open Engine, and the model choice for the open project's
   languages), Projects (the tool-wide list of projects: Background on or off, priority, Open Project), Background Helper
   and PC Settings (tool-wide). The user meets Setup through the home's fix buttons.
   Each screen's title is its sidebar section's name. One editor tab per screen, reused.
   Finish is the only bulk fix button on any screen. It is also the blue button of the Translate home while no single
   language was handed over (owner, 2027-01-02: one button does the whole job); Translate alone is then in the menu. A warning about leftover texts carries `kit.finishLink`, which opens
   the Status row (for one language where the warning names one). Fixes of one text stay on that text.
2. **The sidebar** has four sections in the same order, Translate, Check, Setup, This PC; Setup and This PC are
   collapsed by default. Entries are icon plus name. The only extra text is:
   - a count that asks for attention (Translate, Commit, Problems; never Review), with its unit in the
     tooltip (Commit counts the translation files changed since the last commit; Problems has the error icon);
   - plain information, never a warning: the Projects entry's count of registered projects (tool-wide, shown with no folder open);
   - on a blocked Translate row, the first step in two to four words ("Start Ollama first"), the whole
     sentence in the tooltip; the click opens the home, where the fix button is;
   - the **Activity** entry right after Translate in the Translate section (the same order as the screen's tabs), which opens Translate > Activity (the one
     place for every job's progress and controls, 4). Its icon spins while any job of this project runs; it
     carries no count, percent or job name.
   - one view badge, plain information (never a warning, so no fix is attached): the problem count on Check (VS
     Code also shows it on the Saropa Translate activity-bar icon). No badge counts or measures a run.

   No other sentences or paths, and no next-step dot: the home says the next step. The Translate row's play
   icon shows only when nothing blocks (and hides while this window's translation runs); it starts the same run
   as the home's button and opens the home. Pause, Resume, Stop and reorder are on Activity only, not in the
   sidebar or its "..." menu.
3. **The project is the folder open in the window.** No screen asks for or switches the project. Models uses the
   open project only (its languages and their models); This PC > Projects is the one tool-wide list.
4. **Every screen header** reads "Saropa Translate · Section", then "This PC" on machine-wide screens (the This PC
   section) or the project name on project screens (Translate, Check, Setup), then the project folder, the last check time, a
   Refresh button (icon and word) and an Expand All icon (hidden when nothing is closed). That is the only "Checked {time}" on the
   screen: no headline or card repeats it. It is the time of the check behind the tab's numbers. Only an older
   result shown under a failure carries its own "Last good check" time.
5. **No pop-up dialogs.** Confirmations are inline bars. The only exception is VS Code's own file or folder
   picker, opened by a button that says it picks one.
6. **No terminals or extra bottom tabs.** Logs go to `reports\YYYYMMDD\YYYYMMDD_HHMMSS_<what>.log` (the project's,
   or the hub data folder's for tool work and protected projects), opened when the work starts and written live; the
   screen shows the summary and **Open Log**, and Check > Logs lists them. One Output panel log channel, "Saropa
   Translate", takes the extension's diagnostics and every run's live output (owner ruling: "No output window"); it
   is never opened by itself and never replaces Open Log on a screen.
7. **No mockups.** Screens are built in the extension and judged from real screenshots.
8. **Developer functions** show only with the This PC gear option "Show tool developer functions".
9. **Scope areas.** Project Settings (Setup) is the open project's: its assistant choices first, then background
   runs. PC Settings (This PC) is tool-wide: one "Settings for all projects" area plus the catalog of checked
   projects. The This PC gear holds Developer functions and the daily online check. All sections are closed by
   default (a section that needs attention opens itself, so its fix is on screen). A closed header says what is
   inside, or the worst status inside it. The healthy default is a search box, the attention box and three headers
   (at most 6 controls). Inside the tool-wide section the groups sit under plain task headings (Translating,
   Messages and screens, Folders and helper, AI assistants, This PC). A tool term a new person does not know
   (translation memory) shows in plain words, with the tool's name and its meaning in an (i) tooltip beside it, and
   the old name still finds the row in the search.

## 3. Words

### 3.1 Labels

- Buttons: verb first, Title Case, at most four words plus a number ("Fix 12 Broken Texts"). Never "OK",
  "Submit", "Run" or "Apply" alone.
- **Menu items ("..." and view menus) name their object**, so each reads on its own: the model's or language's
  name ("Copy Download Command for Qwen 3.5 9B", "Export German Report"), or "This Translation" / "This Text"
  where the object is a text. "…" ends an item that asks for more input. The four-word limit does not apply.
  The "..." button sits on its object's title line, and its accessible name names the object.
- Tabs and sidebar entries: one noun. Section titles: sentence case, at most five words.
- Numbers with thousands separators ("1,380"); percents without decimals unless between 99 and 100 ("99.6%").
- Times: "just now", "2 min ago", "yesterday", then the date; clock times on the 12-hour clock ("2:03 PM").
- Languages by name ("German"), the code small and gray beside it ("de").

### 3.2 Sentences

- At most 20 words, one idea each, no first person ("I", "we", "our").
- A status report says what happened, when, and what to do next.
- Errors say what failed, why and what to do (7.15).

### 3.3 Banned on screens

| Banned | Say instead |
|---|---|
| audit, scan, doctor | check |
| hub, registry, register, registered | (nothing: the user never sees the tool's bookkeeping) |
| locale, locale tag | language |
| key, text ID | text (its English, the ID small and gray) |
| catalog, resource, ARB file, bundle | translation file |
| finding, severity, hard, soft | problem; broken, warning |
| baseline | known problems |
| provenance | made by |
| model tag, quant, Q4_K_M | the model's name and size ("Qwen 3.5 9B, 6.6 GB") |
| endpoint, port, daemon, orphan host | engine running; background helper (developer view only) |
| dry run | preview |
| purge | remove |
| levels, blind_approved, native_approved | approved by a model, approved by a person |
| VRAM | graphics card memory |
| CLI terms: flags, options, arguments, exit code, stdout | (never shown) |
| command IDs, job action IDs, setup item IDs, request names, error codes | the thing's name in words |

A unit test scans the string bundles for these words. The store rating prompt's "Finding Saropa Translate
helpful?" is the one allowed use of "finding".

### 3.4 Translation-ready

Every visible string comes from a string bundle. No text is built from fragments; placeholders are named
(`{count} texts`) and plurals use the bundle's plural support.

### 3.5 Review is optional

Review is optional everywhere. No warning, attention color, badge, pill, note, prompt or blocker says texts need or
wait for review. Nothing (commit, push, publish, completion state) waits on it. A count inside Review is neutral.

---

## 4. States

| State | Look | Must show |
|---|---|---|
| Not checked yet | Gray skeleton rows in the result's shape | "Checking for the first time..." and what is read |
| Rechecking | The last result at full strength; a spinner and "<step> (<done> of <total>) · <time spent>" in the header, in place of "Checked {time}". Done and total count the same unit; a language is named, never shown as its code | What is being done, once |
| Running | On the card that started it: one line, "{label}: running." with **Show in Activity**. On Activity: the job's row with spinner, step, done of total, bar, percent, words a minute, expected end, **Pause**, **Stop** | "Measuring speed..." until measured (Activity) |
| Paused | On the card: "{label}: paused. Resume it on Activity." with **Show in Activity**. On Activity: the row with a pause icon, done of total, **Resume**, **Stop** | That written texts are kept |
| Success | Green check icon and a one-line headline; the time is the header's "Checked {time}" only | The next action as the primary button, or "Nothing to do" |
| Run finished | Check icon, what was translated, when it ended and how long it took | The verdict and next step as the primary (**Commit 23 Files**; **Show 24 Held-Back Texts** beside it when checks held texts back), **Undo This Run** beside it, the log folded |
| Needs attention | Warning icon on the headline; the primary button names the fix | Counts and where they are |
| Failed | Error icon, one plain line, the log path as a link, **Open Log**; the last good result below it | The fix if known, else **Try Again** |
| Not available | Title, one line why, one button to fix it | Never a disabled screen without a reason |

**Activity is the one place for progress** (`plans/history/2026.12/2026.12.13/activity_page_and_queue.md`). Every job (a translation, a
Redo, the background helper's jobs, compare runs, downloads, checks that take a while) is one row on Translate >
Activity, in queue order, with its bar, done of total, pace, expected end and its controls (**Pause**, **Resume**,
**Stop**, move up or down, **Open Log**), and after a restart or a helper crash one **Resume** for the whole line.
Status > Finish is the one exception: its row names the step of nine and that step's done of total in words, with
Stop (no bar, pace or expected end). No other surface draws a job's progress or its controls: the card that started a job shows one line in its own
slot, "{label}: running." or "{label}: paused. Resume it on Activity.", with **Show in Activity**; once the job ends,
the same slot shows its summary, its fix and **Open Log**. The Translate home keeps **Undo This Run** and the ended
run's summary. The status bar (7.7) and the sidebar's Activity entry (2.2) are plain links to it. A guard test in
`style.guards.test.ts` ("one place for a run's progress") fails when a screen draws a bar, pace or job control
again. The browser dashboard's Activity page (once Jobs) lists the same jobs in the same order.

Empty lists say why they are empty and offer the way out ("No problems match. Clear Filters").
"Not tested" and "unknown" are gray text, never 0.

## 5. Look

### 5.1 Colors

Only VS Code theme variables, through the tokens in `dashboard/css/tokens.css`; a raw color anywhere else
fails a test. Text is `--vscode-foreground`, secondary text `--vscode-descriptionForeground`, lines
`--vscode-widget-border`. Color is used for **status icons, links, the primary button and chart data,
nothing else**:

| Token | Meaning | VS Code variable |
|---|---|---|
| `--state-ok` | clean, passed, done | `--vscode-testing-iconPassed` |
| `--state-warn` | needs attention | `--vscode-editorWarning-foreground` |
| `--state-bad` | broken, failed | `--vscode-editorError-foreground` |
| `--state-missing` | not translated | `--vscode-disabledForeground` |
| `--state-info` | running | `--vscode-progressBar-background` |
| `--accent` | primary button | `--vscode-button-background` |

### 5.2 Type, size and controls

One scale, defined once in `tokens.css`; tab sheets use the tokens, never a raw size (a test checks):

| Token | Value | Use |
|---|---|---|
| `--text-label` | 11 px | panel tabs, count badges |
| `--text-small` | 12 px | times, codes, secondary lines |
| `--text-body` | the editor's font size (13 px) | everything else, **semibold** for titles |
| `--text-title` | 16 px | the tab's one headline, nothing else |
| `--space-1` to `--space-5` | 4, 8, 12, 16, 24 px | every gap, margin and padding |
| `--control-height` | 26 px | buttons, text boxes, drop-downs |
| `--row-height` | 22 px | list rows, section headers, chips |

Font: `--vscode-font-family`; code and paths `--vscode-editor-font-family`. Icons: codicons only, 16 px.

**One button hierarchy** (`dashboard/css/buttons.css`, the one copy for both pages):

1. **Primary** (`.btn`, kit kind `primary`): blue, **one blue button per tab**, the step that moves the task
   forward. Kind `action` draws the same blue without the primary marker; use it only when the tab shows no
   other blue button, never as a second blue one. In a list of steps (7.11) only the first unmet step's fix
   is blue; later steps' fixes are secondary or text. The fix beside a warning (`kit.fixButton`, and
   `kit.allowButton` beside the tab's primary) is secondary unless it is that one blue step; it keeps its
   button (7.11). The host warns, and the screen tests fail, when a tab shows a second blue button.
2. **Secondary** (`.btn-secondary`, the default kind): VS Code's gray secondary button, for every other
   standalone choice. Cancel, Dismiss, Back, Skip and Keep are always secondary.
3. **Text and icon actions**:
   - **Inside a list row, a group header, a language row or the header's status line, every button that is not
     the tab's primary and is not a link is a quiet button**: no fill and no edge at rest, text in
     `--screen-fg`, a 16 px icon in `--toolbar-icon-fg`, `--toolbar-hover-bg` on hover, `--toolbar-active-bg`
     on press, height `--row-height`, padding `0 var(--space-2)`, the usual focus ring. It is the existing row
     rule in `buttons.css`, not a new class. Rows never carry boxed buttons, and every quiet button carries
     an icon (Open Log `go-to-file`, Pause `debug-pause`, Stop `debug-stop`, Resume `debug-continue`, Show in
     Folder `folder-opened`, Copy Path `copy`).
   - Rules for links versus quiet buttons: (1) a link stays for a disclosure toggle, a lone navigation link
     on its own line, and any link inside running prose; (2) an action that sits in a row or in a group of
     two or more adjacent controls is a quiet button; (3) standalone card actions outside rows stay gray
     secondary; (4) two or more adjacent links in one container are never allowed, so convert the group to
     quiet buttons; (5) an action that runs something is never a link, and a button that opens a file in
     the editor carries `go-to-file` while one that opens a tab keeps `arrow-right`.
   - Open + Copy Path is one paired group (`.kit-copy-pair`, flex, no gap): the opener with icon and label,
     then Copy Path as an icon-only quiet button whose title and accessible name are "Copy Path"; after a
     click its icon turns to a check and a live region says "Copied" or "Not copied".
   - Link (`.btn-link`, kind `link`): only an inline Show / Hide / More toggle, an inline count that opens
     the place it names, or a step that only opens another tab or editor (Translate These, Fix {n} Texts in
     Problems). A navigation link carries the `arrow-right` icon and runs nothing on click
     (`busyOnClick: false`); it is never the tab's blue button, which acts on the tab's own list.
   - Text action (`.btn-text-action`, kind `text-action`): the same text-only look for a button that RUNS an op in a
     list row (Use This Size). It never carries the `arrow-right` icon and keeps its busy state. Naming the
     kind `link` to pass the guard is a defect: the guard fails a constant that holds `"link"` used as a kind.
   - Icon-only (`.tool-btn`, `kit.iconButton`): VS Code's toolbar icon, no fill; "...", x,
     Expand All. Never a filled square. The header's Refresh has the same quiet look with its word beside the icon.
   - Info mark (an (i) icon, a tooltip and the same words as its accessible name): holds a sentence that explains a
     section or row and opens nothing; it is not a control. **A sentence that explains what a section is, how it counts
     or where a value is kept goes here** (`kit.about(text)`), never in a paragraph. Write it where the paragraph would
     stand: as the first thing in a section it moves to the section's header, after a heading it moves onto the heading,
     and anywhere else it ends the line it is about. A result, a warning, a reason a control is off and the next step stay
     in words. **A screen says each thing once**: a reason that several rows share is in words on the first and behind an
     (i) on the others, and a header does not repeat the list beside it. Anything that expands uses a fold or **Explain**, never (i).
   - Explanation of a setting (`kit.explain`): a link toggle with a chevron and the word **Explain**, opening
     the paragraph inline. **No (i) icon** for something that expands, and no tooltip or label built as a
     sentence around a setting's name; the name reaches a screen reader through `aria-describedby`.
   - A choice with nothing to choose from is not drawn (no title, empty list or empty drop-down): one muted
     sentence says what happens, and what to do if anything can change it.

Toggles and lists are not buttons: a filter chip or segment is `.pick` (plain text when off; VS Code's
option fill and edge when on); a list item is `.list-btn` (hover and selection fill). Text boxes and
drop-downs share one rule at 26 px with the input and dropdown colors. Focus is the 1 px
`--vscode-focusBorder`, always visible. Tabs are VS Code panel tabs with the count in its badge.

### 5.3 Layout

- **Flat. No boxes.** A section is a semibold title plus space; sibling sections are parted by 16 px and one
  hairline (`--screen-border`), as in the Settings editor and view panes. A card (`.kit-card`) has no edge and
  no fill. The only boxed things are the run bar, the inline confirmation and an edit field's preview.
- **Lists are lists**: rows at the row height with a hairline between them and the list hover fill, as a tree
  or the Problems panel. Columns line up row to row (name, bar, percent, status, then actions at the end).
- **Collapsible sections** (`kit.fold`): a hairline above, a 22 px header with chevron, title, count and
  status icon. No colored edge.
- **Density limit on a section's first level**: an opened section shows about six controls. What does not fit
  stays in the section as a labeled expander (`kit.fold`, class `engines-more` on Setup > Engine) whose header says
  what is inside, with a count where there is one. This is the one allowed fold inside a fold, and nothing is
  removed to make room. An expander starts open while its content holds a warning, a question or a running step.
- **Density limit on a whole screen**: a tab shows only the actions of the workflow (translate, clean up, hand over by file
  path, report, commit). Owner ruling (2027-01-02): every button that is not critical is behind a hamburger menu. The
  screen's one menu is in the header beside Refresh: `kit.tuck(button)` puts a button in it, and each section of the tab's
  `kit.more` is listed in it by name and opens on the page when chosen. A list row's extra buttons go in its "..." menu
  (`kit.rowMenu`). A warning in a section that is not on the page puts a dot on the menu. The next step is never only in a menu.
  `extension/test/unit/densityBudget.ts` holds each screen's limit (controls, sections, controls on a row) and checks every
  state a screen test draws. A full screen takes a new control only when another one moves or goes; never raise a limit to
  make room. Why: `bugs/SCREEN_DENSITY_REVIEW.md`.
- **A number on a summary screen opens exactly what it counts.** Filter the list it opens by the same rule that made the
  number. A number with no such list stays plain text.
- **A chevron means "opens and closes", nothing else.** Never draw one as a separator or a "then" arrow
  between steps or cards; numbered steps say their own order.
- **A card's values are body text.** A version, model name or count inside a step, card or tile uses
  `--text-body`, never `--text-title`.
- Content column at most 1200 px, 20 px sides (16 px under 600 px). Works at 380 px: rows wrap, no
  sideways page scroll.
- At most three sections above the fold at 1280 x 800; no input for anything the tool can detect.
- Flags are small marks (16 x 12, no frame) beside a language name. Text IDs are muted monospace text, not chips.

### 5.4 Status: one icon per fact

Every status is green, yellow or red, shown by **one colored codicon** with its word as tooltip and
accessible name, as the Problems panel does. A status with its own word ("Out of date", "Not installed")
shows that word in muted text beside the icon.

- **No colored edges, no pills, no tinted boxes, no colored titles.** A headline or section takes its level
  from its one icon; the title stays the text color.
- One fact is marked **once**, on the outermost element that carries it; `kit.settleMarkers` hides repeats
  inside it (a yellow row inside a yellow section shows no second icon).
- The tab badge is VS Code's plain count badge with no color or icon.
- **Red** means broken and a person must act. **Neutral gray** for "not recorded", "not available yet",
  "unknown". **Green** only for something checked and fine, never for a feature that is off.

| Level | Token | Icon | Word |
|---|---|---|---|
| `ok` | `--status-ok` | `pass` | OK |
| `attention` | `--status-attention` | `warning` | Needs attention |
| `problem` | `--status-problem` | `error` | Problem |
| `checking` | `--status-checking` | spinner | Checking |

Use `SaropaKit.status` (and `SaropaKit.statusFrame` to name the element that carries it); never draw a
status by hand. The sidebar and status bar use the matching colored codicon (`extension/src/screens/status.ts`).

## 6. Motion, progress and charts

### 6.1 Motion

150 ms for hover and press, 200 to 300 ms for content appearing, at most 800 ms for a chart drawing in.
Motion explains a change (a fixed row slides out, a count rolls); no decoration and no looping animation
except a spinner. Under reduce motion nothing moves.

### 6.2 Progress

- Progress bars are 4 px and show **done of total and percent**; an unknown total is an indeterminate bar
  with the step name. A job's bar is drawn on Activity only (4).
- A running translation shows its measured speed and expected end as a 12-hour clock time, on its Activity row,
  from the one pace the background helper works out (`jobs.v2` progress), "Measuring speed..." until it has one.
  Status says the same end time in one line of the open project's row; no other screen shows a time estimate.
- A translation offers **Pause** and **Pause After {language}** beside **Stop** on Activity; it waits in the
  helper's line, so Resume works after an editor reload or a restart (Resume Line after a helper stop). A Redo is
  a translation and shows the same.
- A long run shows the current item ("German: appTitleCount").

### 6.3 Charts

- Ring per language: clean, warnings, broken, missing, in the state tokens, clockwise from the top.
- Line chart over time: percent clean and complete, axis from 0; at most eight language lines.
- Every chart has a "Show as table" alternative and an `aria-label` summary. Colors from the state tokens or
  `--vscode-charts-*` only.

## 7. Behavior rules

1. **Checks run by themselves** on opening and on file changes, with a spinner and what is checked. No
   "Check ..." or "Show ..." buttons; one Refresh button per header.
2. **Buttons only change, download or run a model**, each only on its own click.
3. **One click, then Undo**: a reversible write, a translation run included, acts on its one click and keeps
   a backup; the result offers **Undo** (**Undo This Run** for a run). The line under the button says so
   ("Starts on this click. A backup is kept, and Undo This Run takes the run back."). The inline question (a
   bar with the action's own label, **Cancel** and the backup that will be kept) remains only for
   irreversible acts and, for every file change, behind the gear option "Ask before every file change".
4. **Model runs and downloads** are separate buttons whose labels say so ("Download Model, 6.6 GB").
5. **No silent network calls.** Anything that goes online says so on its button or option.
6. **Notifications** only for something new and serious while no Saropa screen is visible, or a run ending
   while its screen is hidden; one at a time, with **Open**. "Do not show again" only on harmless notices.
   The store rating request is the one exception, with its own buttons. A translation run or Redo of this window
   that finished and wrote is the other: since only Activity draws the run, it always says "Translation finished: 340
   texts translated." with **Show Details** and **Do not show again** (neutral info, once per run,
   never for a pause, a stop, a failure or a helper job; off with the run-end option, whose label names it). A run
   that ended with a notice of its own (languages skipped, plural texts held) has that notice after the count, with
   its button first (or Open Translate when its button cannot go in a notification). The count is the texts written
   over every part of a resumed run (each text's outcome as it finishes, corrected by the tool's `run_tally` lines),
   never the texts processed. Show Details opens a native Quick Pick, not a modal, with one row per language: "N
   translated, N held back, N failed". A row about held or failed texts has the warning icon on its label and its fix
   in its detail line. Held texts open the Problems page for that language. Failed texts open the run's log, which
   holds their reasons; with no log, the fix is to translate the language again on Translate. A language with both
   gets one row per fix, and a row with every text written opens Review. It replaces the run-ending notice for that
   run; a finished run that wrote nothing gets the run-ending notice instead. The finish notice is shown beside the one-at-a-time
   queue, like the rating request, so it never holds back a failure's notice.
7. **Status bar**: at most one item, only while something runs or needs attention. While a job runs it is a plain
   link, a spinner and "Activity", with no count, percent or expected end (those are on Activity); its tooltip
   names the job and its click opens Translate > Activity. A paused job reads "Saropa: a translation is paused"
   and its click opens Activity, where **Resume** is. A more urgent item (a failed check) wins the one slot.
8. **Sidebar counts and icon colors** update after every check, even with no screen open.
9. **Every click responds within 100 ms** (pressed state, spinner, row change).
10. **A check writes nothing into the project.**
11. **No warning without its fix.** Any warning, "needs attention", "not running", "not allowed" or "not set"
    state shows, in the same section, the one action that clears it: a button named for the act ("Start
    Background Helper", "Allow Changes", "Choose Folder...") or one plain sentence saying what to do and
    where. If nothing can clear it, it is neutral gray info with no warning icon and no count in badges.
    Another project that does not allow changes is neutral info everywhere.
    When several things block one action, they are **one numbered list in one card**, in the place of the
    button they block (the Translate home's steps: Ollama installed and running, model chosen, downloaded
    and fitting the graphics card, languages chosen, changes allowed). Only the first unmet step carries the
    blue fix; a later step says what it waits for ("Waits for step 2"), neutral, or offers its fix as text.
    Each fix runs in place, shows its progress in its row, and the list checks itself again after it; the
    button returns when the last step clears. This adds to the rule above and weakens none of it.
12. **A click's success is not repeated.** When the screen already shows the result (a row turning to
    "allowed"), no result box follows; only a refusal gets a line. The button says what is happening
    ("Allowing...") at the click.
13. **One model run at a time, through the one line.** A model run a person clicks (a translation or model preview,
    a Redo, Models, the speed test, a trial, the meaning check) is added to the background helper's line,
    never refused: the card says "{label}: added to the line." with **Show in Activity** until the helper starts it,
    then "{label}: running.", and its result when it ends. Only regional English adapted by the model still runs
    in the window, and is refused while another model run goes, on the clicked card's own line: "A translation is
    running." with **Show It**, which opens Translate > Activity on every tab (this window's runs and the background
    helper's jobs are all listed there). The status bar's click on a running
    or paused job and the status menu's **Open Activity** open the same tab.
14. **Progress, results and errors open where the click was.** The run bar, question, result line, error and Undo of
    a button show in that button's own card or step, directly under it: never at the top of the screen, in a banner or
    in another block. A card keeps its slot while the screen redraws; a card that left the screen hands its line to the
    nearest list of actions. While a job runs or waits paused, that line is "{label}: running." or "paused" with
    **Show in Activity** ("added to the line" while it waits its turn); its progress and controls are on Activity
    (4). The steps after translation that the owner set to run by themselves join the line after the run that wrote,
    with no line of their own on the clicked card; their result is on Setup > After Translating and on Activity. The
    automatic commit after a run stays in the editor. A link or **Open Log** that finds nothing to open says
    so in its own card too. An action with no card (a Command Palette or status menu pick) answers in a notification.
15. **Every error and offer explains itself**, on screens, in notifications, in tooltips and in the tool's own output:
    - An error says in plain words what failed, why, and what to do. No command IDs, exit codes or raw paths as
      prose: a path is named only so it can be opened, and a shell command goes on a **Copy Command** button or its own
      code line, never inside the sentence of a failure.
    - Every file, folder and log it mentions is clickable: a file opens, a folder is shown in the file manager. On
      screens this is automatic (`extension/src/pathLinks.ts` finds the paths in every state sent, `kit.linkPaths`
      draws the links), so a card only has to put the path in its words. In a notification, pass the sentence through
      `linkNotification`.
    - Anything offered (an update, an install, a download) says in the same card what it is and why it is offered
      ("llama.cpp, the program that runs this model, is not installed"), not only its name and a button.
16. **Nothing moves by itself.** A job starting, waiting, ending or failing, or a check finishing, never changes what
    the person looks at (`plans/history/2026.12/2026.12.13/activity_page_and_queue.md` section 4; guard tests in `style.guards.test.ts`):
    - A screen, tab, panel, log or output channel opens, switches or takes focus only from a click, a command the
      person runs, or a notice button the person clicks. A call that does not carry the person's click (the public
      `openScreen` command called by another extension, a deep link) shows the screen with `preserveFocus`.
    - Progress and check results change the text and attributes of nodes already drawn. A tab's `frame` handler never
      rebuilds a list (`replaceChildren`), inserts above content or scrolls; a new list is drawn only from a new state.
    - A card's line under its button keeps its height while its job waits or runs, so nothing below it moves.
    - Only a log box scrolls itself, and only while already scrolled to its end. Pages never scroll themselves. The
      browser dashboard keeps the old page on screen until the new one is ready.
    - Notices: only a job ending or failing (7.6). No notice for a job starting and no progress notices.
17. **Every collapsible section shows a count pill in its header.** The count of what is inside (0 included), drawn by
    `kit.fold` and the grouped list's collapsed groups only; no screen draws its own pill and none uses a raw
    `<details>`. A section whose content cannot be counted (a form, free text, buttons) passes `fact` instead, its one key fact,
    which marks it countless and is the pill's words. `extension/test/unit/screens.collapsible.test.ts` fails on a header
    without a pill and on a fold built outside `kit.fold`.

18. **No orphan controls.** A control never appears without the value it acts on beside it, in the same row or line:
    no Change Folder without the folder's path, no Use This Size without the size, no Move to without the folder the
    files leave. A control whose value cannot be shown is not drawn.
19. **One click for a reversible action; confirm only the irreversible.** A reversible action (download, allow, turn
    on, run a step, add or remove a check, set a folder) starts on the first click with progress and Stop in its own
    card and offers Undo; no second "are you sure" card and no sibling button grayed by another card's question
    (7.3). The inline question stays for deletes, data moves and the gear option "Ask before every file change". What a
    widening switch allows is a visible line in its own row, read before the click.
20. **No instruction to do what a button can do.** A sentence never tells the person to refresh, check again, try
    again, press the same button, or go to another screen when the card can carry that button (Check Again, Try Again,
    Open Settings, Open Problems). Prose is only for acts no button can do, and says what and where.
21. **A failure is shown where the action happened, plus a toast.** The card of the clicked control shows what failed,
    why and what to do, with its fix button (7.14, 7.15), and one notification repeats the sentence with **Show It**,
    which opens the screen holding the failure. Never a banner at the top of the screen and never only on Activity
    (Activity is history). Every failure is also written to the Saropa Translate Output channel and the error log.
22. **No header that hides its reason.** A closed section whose content warns shows the reason and its fix button
    (or its one plain sentence) on the header, through `kit.fold` `fixes`; "Open this section for the fix", a bare
    warning icon and a bare number beside a name are forbidden. A header count is a pill named by what it counts
    ("4 models") (7.17). Pressing a header fix opens its section, so the run is seen; `kit.fold` does both, so a tab
    never redraws header fixes on a toggle.
23. **A message that names a place links to the exact section.** Link markup: `[words](tab:ID)` opens a screen,
    `[words](tab:ID#section)` opens it with that collapsed section open, and `?project=NAME` comes before `#`. A
    section is a `kit.fold` whose id is `ID.section`, or one listing the name in `data-section`. A button passes the
    same as `openScreen` arguments: `["languages", { section: "files" }]`. On a translated `ctx.t` sentence add the
    section with `atSection`, so the string does not change. Setup > Languages: `languages` (both language
    sections), `selected`, `add`, `fixes`, `model`, `files` (also `git`), `wording`. The Save to Project bar is
    outside every section, so a sentence about saving names none. A section that is not drawn is dropped, never
    opened later.

## 8. Before a screen goes to the owner

- [ ] Dark Modern screenshot at 1280 x 800 from a real VS Code window (`scripts/build.py screens --themes dark`)
- [ ] One primary button; no boxed buttons in rows; no colored edges, pills or boxes around sections
- [ ] Text sizes and spacing from the scale tokens only; controls 26 px, rows 22 px
- [ ] Banned-word, raw-color, button-look and marker guard tests pass
- [ ] Every warning on the tab names its fix inline (7.11); list each warning and its fix in the hand-over
- [ ] Every error is in its card, in plain words, with its paths clickable; every offer says what and why (7.14, 7.15)
- [ ] No control without its value beside it, no collapsed section without a pill, no header without its reason (7.17, 7.18, 7.22)
- [ ] Reversible actions run on one click with Undo; each failure is in the clicked card and in one toast (7.19, 7.21)
