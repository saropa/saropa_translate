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

1. **Three editor screens, translation first**: Translate (Translate, Review, Commit), Check (Problems, Reports,
   Logs; the Issues record is Problems' History view), Setup (Engine, Languages, After Translating, Settings, Projects, then the optional Compare Models). Translate's first
   tab is the home: the Translate button or the steps that block it, the run panel, and the language table
   (Overview is no tab; its repair cards are on Problems, its project notes on Setup > Languages, its export
   and Check Every Project on Reports). In its healthy default state the home shows the Translate button and closed section headers only (This run: languages, model, background runs, Preview Texts and model details; Languages: the table, whose header carries the worst status and says where to look; Regional English; Flutter text list); the waiting count stands on the button only. Commit commits the translation files (the tab once named Finish).
   Languages holds the open project's own setup; After Translating holds the steps the project runs after a run (publishing, code generation): three visible lines per step, one Details toggle, at most six controls before any toggle opens; Settings is tool-wide; Projects is the tool-wide list of
   projects (background runs on or off, priority, Open). The user meets Setup through the home's fix buttons.
   Each screen's title is its sidebar section's name. One editor tab per screen, reused.
2. **The sidebar** has three sections in the same order, Translate, Check, Setup; Setup is collapsed by
   default. Entries are icon plus name. The only extra text is:
   - a count that asks for attention (Translate, Review, Commit, Problems), with its unit in the
     tooltip (Commit counts the translation files changed since the last commit; Problems has the error icon);
   - on a blocked Translate row, the first step in two to four words ("Start Ollama first"), the whole
     sentence in the tooltip; the click opens the home, where the fix button is;
   - while a translation runs or is paused, one row per run at the top of the Translate section (this
     window's runs and the background helper's jobs): the task name, its progress in words ("German · 340 of
     1,204"), and child rows stacked for the narrow sidebar: a text bar with the percent, "Started 9:18 AM ·
     Elapsed 3:14", the pace ("Measuring speed..." until measured, then "212 words a minute · ends about 9:40
     PM", "Pausing..." once asked), the text just translated ("Now: German, appTitle") and, when paused, what is
     kept or why Resume was refused, with that refusal's fix on its own row named for the button (never a
     description beside the long note, which a narrow sidebar clips). Inline
     Pause, Pause After This Language, Keep Going, Stop and Resume icons act on that run. With no run, a neutral
     "No translation running" line holds the spot.
   - two view badges, both plain information (never a warning, so no fix is attached): the problem count on
     Check, and while this window's translation runs or is paused, its whole percent done on Translate (VS Code
     also shows it on the Saropa Translate activity-bar icon). The run badge's tooltip names the task, the percent
     and the count ("Paused: ..." when paused); it is unset below 1% (VS Code draws no 0) and clears when the run
     ends. VS Code adds the view badges of one container on the icon, so while the run badge shows, Check's badge
     is cleared (the Problems row keeps its count) and it returns when the run badge clears.

   No other sentences or paths, and no next-step dot: the home says the next step. The Translate row's play
   icon shows only when nothing blocks; it starts the same run as the home's button and opens the home.
   Stop, Pause and Resume are on the run rows, not in the "..." menu; What Is Running stays in the Command
   Palette.
3. **The project is the folder open in the window.** No screen asks for or switches the project. Setup >
   Projects is the one tool-wide list.
4. **Every screen header** reads "Saropa Translate · Section", then the project folder, the last check time, a
   Refresh icon and an Expand All icon (hidden when nothing is closed). That is the only "Checked {time}" on the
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
8. **Developer functions** show only with the Setup gear option "Show tool developer functions".
9. **Settings is tool-wide**: the open project's assistant choices first, then background runs, then one
   "Settings for all projects" section, all closed by default (a section that needs attention opens itself, so its
   fix is on screen). A closed header says what is inside, or the worst status inside it. The healthy default is a
   search box, the attention box and three headers (at most 6 controls). Inside the last section the groups sit
   under plain task headings (Translating, Messages and screens, Folders and helper, AI assistants, This PC).
   A tool term a new person does not know (translation memory) shows in plain words, with the tool's name and its
   meaning in an (i) tooltip beside it, and the old name still finds the row in the search.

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

## 4. States

| State | Look | Must show |
|---|---|---|
| Not checked yet | Gray skeleton rows in the result's shape | "Checking for the first time..." and what is read |
| Rechecking | The last result at full strength; a spinner and "<step> (<done> of <total>) · <time spent>" in the header, in place of "Checked {time}". Done and total count the same unit; a language is named, never shown as its code | What is being done, once |
| Running | The run bar: spinner, step, done of total, bar, percent, **Stop** (translation also **Pause**, words a minute, expected end; shown by the sidebar run row, see the run panel below) | "Measuring speed..." until measured |
| Paused | The run bar with a pause icon, done of total, **Resume**, **Stop** (a translation: the sidebar run row) | That written texts are kept |
| Success | Green check icon and a one-line headline; the time is the header's "Checked {time}" only | The next action as the primary button, or "Nothing to do" |
| Run finished | Check icon, what was translated, when it ended and how long it took | The verdict and next step as the primary (**Review 24 Texts** when checks held texts back, else **Commit 23 Files**), **Undo This Run** beside it, the log folded |
| Needs attention | Warning icon on the headline; the primary button names the fix | Counts and where they are |
| Failed | Error icon, one plain line, the log path as a link, **Open Log**; the last good result below it | The fix if known, else **Try Again** |
| Not available | Title, one line why, one button to fix it | Never a disabled screen without a reason |

**The run panel.** A translation run (or a Redo, whichever tab started it) is shown, while it runs or waits
paused, by its run row in the sidebar's Translate section (2.2), in view at all times: bar, done of total,
percent, start time, elapsed, words a minute, expected end, **Pause**, **Pause After {language}**, **Keep
Going**, **Stop** and **Resume**. The page draws no run bar or paused bar for it, so the page does not shift as
a run starts, pauses or ends; the line under the Translate button says where the controls are. The home's top
section keeps a line per language, "Also running" for the background helper's other jobs (Pause, Resume, Stop,
Run Next), Open Last Log, and the ended run's summary with its fix. The status bar item (7.7) also shows the run.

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
   - **Inside a list row, a group header or a language row, every button that is not the tab's primary is
     drawn as text** (link color, no fill, no edge, underlined on hover). Rows never carry boxed buttons.
   - Link (`.btn-link`, kind `link`): only an inline Show / Hide / More toggle, an inline count that opens
     the place it names, or a step that only opens another tab or editor (Translate These, Fix {n} Texts in
     Problems). A navigation link carries the `arrow-right` icon and runs nothing on click
     (`busyOnClick: false`); it is never the tab's blue button, which acts on the tab's own list.
   - Icon-only (`.tool-btn`, `kit.iconButton`): VS Code's toolbar icon, no fill; "...", x, Refresh,
     Expand All. Never a filled square.
   - Info mark (an (i) icon, a tooltip and the same words as its accessible name): holds a sentence that explains a
     section or row and opens nothing; it is not a control. Setup > Languages uses it so a section's explanation
     leaves the surface without leaving the page. Anything that expands uses a fold or **Explain**, never (i).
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
  with the step name.
- A running translation shows its measured speed (words a minute) and expected end as a 12-hour clock time,
  only after 3 texts and 10 seconds ("Measuring speed..." before). No other screen shows a time estimate.
- A translation run offers **Pause** and **Pause After {language}** beside **Stop**; Resume works after a
  restart. A Redo is a translation run and shows the same.
- A long run shows the current item ("German: appTitleCount").

### 6.3 Charts

- Ring per language: clean, warnings, broken, missing, in the state tokens, clockwise from the top.
- Line chart over time: percent clean and complete, axis from 0; at most eight language lines.
- Every chart has a "Show as table" alternative and an `aria-label` summary. Colors from the state tokens or
  `--vscode-charts-*` only.

## 7. Behavior rules

1. **Checks run by themselves** on opening and on file changes, with a spinner and what is checked. No
   "Check ..." or "Show ..." buttons; one Refresh icon per header.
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
   that finished and wrote is the other: since no page draws the run, it always says "Translation finished: 340
   texts translated." with **Open Review**, **Show Details** and **Do not show again** (neutral info, once per run,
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
7. **Status bar**: at most one item, only while something runs or needs attention. While a run goes the item
   always shows its words, with the expected end once measured ("Translating 340 of 1,204 · ends about 9:40 PM"),
   also with a Saropa screen open; its click opens the run.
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
13. **One model run at a time.** While a model run goes in this window (any screen) or the background helper
    translates the open project, a second model run is refused, not queued, on the clicked card's own line:
    "A translation is running." with **Show It**, which goes where the run is shown: for this window's translation
    or Redo, its own row in the sidebar's Translate section is revealed and selected (on every tab, and from a
    paused run's row too), the Translate home for a background helper job (never What Is Running), else the run's
    own tab. Resume from the Command Palette or status menu, the status bar's click on a running or paused
    translation, and its pick in What Is Running select that run's sidebar row the same way. The run row's own click
    opens the Translate page, and its tooltip says so.
14. **Progress, results and errors open where the click was.** The run bar, question, result line, error and Undo of
    a button show in that button's own card or step, directly under it: never at the top of the screen, in a banner or
    in another block. A card keeps its slot while the screen redraws; a card that left the screen hands its line to the
    nearest list of actions. While a tab says a run's result itself, the run bar shows only the progress. The one
    exception is a translation run, drawn in the run panel (4). A link or **Open Log** that finds nothing to open says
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
    the person looks at (`plans/activity_page_and_queue.md` section 4; guard tests in `style.guards.test.ts`):
    - A screen, tab, panel, log or output channel opens, switches or takes focus only from a click, a command the
      person runs, or a notice button the person clicks. A call that does not carry the person's click (the public
      `openScreen` command called by another extension, a deep link) shows the screen with `preserveFocus`.
    - Progress and check results change the text and attributes of nodes already drawn. A tab's `frame` handler never
      rebuilds a list (`replaceChildren`), inserts above content or scrolls; a new list is drawn only from a new state.
    - A card's line under its button keeps its height while its job waits or runs, so nothing below it moves.
    - Only a log box scrolls itself, and only while already scrolled to its end. Pages never scroll themselves. The
      browser dashboard keeps the old page on screen until the new one is ready.
    - Notices: only a job ending or failing (7.6). No notice for a job starting and no progress notices.

## 8. Before a screen goes to the owner

- [ ] Dark Modern screenshot at 1280 x 800 from a real VS Code window (`scripts/build.py screens --themes dark`)
- [ ] One primary button; no boxed buttons in rows; no colored edges, pills or boxes around sections
- [ ] Text sizes and spacing from the scale tokens only; controls 26 px, rows 22 px
- [ ] Banned-word, raw-color, button-look and marker guard tests pass
- [ ] Every warning on the tab names its fix inline (7.11); list each warning and its fix in the hand-over
- [ ] Every error is in its card, in plain words, with its paths clickable; every offer says what and why (7.14, 7.15)
