# Saropa Translate UI style guide

**Status: DRAFT, awaiting owner approval.** Written 2026-11-29 with
[plans/PLAN_extension_ux.md](../plans/PLAN_extension_ux.md). Applies to the VS Code sidebar, the three
editor screens, notifications, the status bar and the browser dashboard that shares the same pages.

Every rule below can be checked by looking at a screenshot, reading the strings, or running a test.
A rule that cannot be checked does not belong here.

---

## 1. The 10/10 bar

### 1.1 What 10/10 means

A screen is 10/10 when a developer who has never seen the tool:

- understands what the screen says about their project **without reading any documentation**,
- sees **one obvious next step** and takes it,
- **never waits on a blank screen**, never meets a pop-up dialog, and always knows whether something
  is running, finished or failed,
- and the screen looks like it **belongs in VS Code** in every theme, works with the keyboard alone,
  and moves with purpose.

### 1.2 The score sheet

Each screen and tab is scored from **real screenshots** taken in VS Code (Extension Development Host),
never from mockups. Required screenshots per tab: every state in section 4, in Dark Modern, Light
Modern and High Contrast Dark, at 1280 x 800 and at 380 px wide. The keyboard and screen-reader items
are scored by doing them, with the result written beside the score.

Eleven criteria, each scored **0, 1 or 2**. The tab's score out of 10 is the total times 10 / 22,
rounded down to one decimal.

| # | Criterion | 2 (pass) | 1 (partial) | 0 (fail) |
|---|---|---|---|---|
| 1 | **First use without docs** | A person new to the tool, given only "check this project's translations", reaches the first useful result with no help and no wrong click | Reaches it with one wrong click or one question | Needs help or gives up |
| 2 | **Checks by itself** | Opening the tab shows the last result at once and rechecks by itself with a spinner and what it is checking; ends in a status report with the check time and the next step; no read-only button exists | Checks by itself but shows no last result while rechecking, or the report lacks the time or the next step | A click is needed to see the state |
| 3 | **One obvious action** | Exactly one primary button visible without scrolling at 1280 x 800, and its label says what it does with a number where one applies | One primary button, but a vague label ("Run", "Apply") | Zero or several equal-weight buttons |
| 4 | **Opens with content fast** | Cached content visible within 1 second of opening; skeleton rows (not a blank page) when there is no cache | Content within 3 seconds, or a lone spinner on an empty page | Blank page, or a form before any content |
| 5 | **All states designed** | Every state in section 4 exists, matches its rule, and is screenshotted | One state missing or generic | Two or more missing, or a raw error text |
| 6 | **Plain words** | No word from the banned list (section 3.3); sentences 20 words or fewer; labels as in section 3 | One banned word or one long sentence | Command names, options, file formats or tool internals as labels |
| 7 | **Calm layout** | At most 3 cards above the fold at 1280 x 800; at most 7 controls per card; no input for anything the tool can detect; no horizontal scroll at 380 px | One rule broken | Two or more broken |
| 8 | **Native look** | Only VS Code theme colors and the tokens in section 5; codicons only; VS Code-styled controls; correct in all three themes | One theme shows a contrast or color defect | Browser-default controls, hard-coded colors, or a broken theme |
| 9 | **Accessible** | The tab's main task can be done by keyboard alone; focus always visible; text contrast at least 4.5:1 (3:1 for large text and chart lines); every control and chart has a name a screen reader reads; nothing relies on color alone | One gap | Keyboard dead end, invisible focus or unreadable text |
| 10 | **Feedback and motion** | Every click changes something visible within 100 ms; running work shows step, done of total, percent and Stop; animations follow section 6 and stop under reduce motion | One click without visible response, or motion that loops forever | Silent clicks, or progress without numbers |
| 11 | **Trust** | Changes show a preview or a before-and-after first; the confirmation is inline; a backup or undo exists and is named; model runs and downloads happen only on their own button; the log path and the next action follow every run | One gap | A pop-up dialog, an unannounced write, a silent network call or a model run without its click |

**Pass bar:** 9.0 or more, **and no criterion at 0**, on every tab, before the owner sees it. The
builder attaches the score sheet (scores, one line of evidence each, screenshot file names) to the
screenshots sent to the owner.

### 1.3 Today's UI scored

Scored from the four screenshots the owner rejected (Project, Engines, Overview with the dialog,
Review). The latest commits on `main` changed some of this (no dialogs, runs with progress and a log
file, the project never asked); those changes have no screenshots yet, so they are not scored.

| # | Criterion | Score | Evidence |
|---|---|---|---|
| 1 | First use without docs | 0 | The Overview screen offers Run audit, Show status, Check project settings and Scan with no hint which comes first |
| 2 | Checks by itself | 0 | Every screen waits for a button ("Check Qwen", "Show status", "Show models") |
| 3 | One obvious action | 0 | Equal white buttons in every card; Project shows six buttons, four of them for tool developers |
| 4 | Opens with content fast | 0 | Pages open on forms; Review opens on seven empty text boxes |
| 5 | All states designed | 0 | Results are raw key-value text ("Endpoint up: True"); "Running: Check and test" is the only running state |
| 6 | Plain words | 0 | "Model tag", "Provenance", "Orphan hosts", "Endpoint up", "hub", "audit", "Problem number to accept" |
| 7 | Calm layout | 0 | Review stacks two forms of seven and two fields; Engines asks for a model name in a text box |
| 8 | Native look | 0 | Browser-default white buttons and white inputs on a dark theme |
| 9 | Accessible | 1 | Native HTML controls are keyboard reachable; disabled buttons are low contrast; not tested with a screen reader |
| 10 | Feedback and motion | 1 | A status line ("Done.", "Running: ...") appears; no progress numbers, no motion |
| 11 | Trust | 0 | A modal dialog listing internal file paths before the first audit |

**Total 2 of 22: 0.9 out of 10.** The rebuild in the plan is scored again, tab by tab, with the same
sheet.

---

## 2. Structure rules

1. **Three editor screens, in job order**: Setup (Engine, Languages, Compare Models, Settings, Projects),
   Translate (Translate, Review, Finish), Check (Overview, Problems, Issues, Reports). Languages holds the open
   project's own setup (its languages, file changes, translation files and choices); Settings is tool-wide;
   Projects is the tool-wide list of projects (on/off for background runs and their priority only).
   Compare Models is optional and is the one two-word tab name. Each screen's title is its sidebar section's
   name word for word. One editor tab per screen, reused; opening a sidebar entry switches the screen's
   tab instead of opening a second editor tab.
2. **The sidebar** has three sections, Setup, Translate and Check, each with icon-plus-name entries.
   The only extra text on an entry is a number that asks for attention, and only Translate (texts the
   next run translates), Review (texts waiting), Problems (wrong translations) and Issues (open issues)
   have one; the tooltip names its unit. The blue dot marks the first stage of the job that is not done.
   After a click the row's selection clears, so only the screen shows what is open. No sentences,
   descriptions or paths in the sidebar. Each section header has a gear (checkable options) and an
   overflow menu; Get Started is in Setup's.
3. **The project is the folder open in the window.** No screen asks for, lists for choosing, or lets
   the user change the project. With several folders open, the folder of the active editor wins, then
   the first folder with translation files. The one exception is Setup > Projects (owner ruling): the
   tool-wide list of projects with only "Background runs: On / Off", the priority order and **Open**, which
   opens a project in a new window. A project screen never sets another project's options; every granular
   setting is made inside its own project.
4. **Every screen says "Saropa Translate"** in its header, with the section, the project's folder name
   and the time of the last check.
5. **No pop-up dialogs.** No modal message boxes, no confirmation dialogs. Confirmations are inline
   bars in the screen. The one exception is VS Code's own file or folder picker, opened only by a
   click on a button whose label says it picks a file or folder.
6. **No terminals, no output panel, no extra bottom tabs** for any run. Full logs go to
   `reports\<date_time>_saropa_translate.log` in the open project; the screen shows the summary, the
   path and the next action, with **Open Log**, which opens the file in an editor tab.
7. **No mockup pages.** Designs are text wireframes in plan documents; screens are built in the
   extension and judged from real screenshots.
8. **Developer functions** (the tool's own build and tests, benchmark internals, background helper
   signals, all-projects tools) are shown only when the Setup gear option "Show tool developer
   functions" is ticked.
9. **Settings is tool-wide.** Setup > Settings opens on the open project's assistant choices ("This project:
   {name}", with Allow Changes only while the project blocks them), then "Background and idle runs". The
   project's languages, its Allowed / Not allowed switch and its translation choices are on Setup > Languages.
   Every app-wide setting sits in one "App-wide settings" section below them, closed by default. Closed, its header shows the worst status inside
   it and names the sections that need attention. Opened, the marker moves to those sections, which open too.

## 3. Words

### 3.1 Labels

- Buttons: **verb first, Title Case, at most four words plus a number**: "Fix 12 Broken Texts",
  "Translate 408 Texts", "Upgrade to Qwen 3.5 9B". Never "OK", "Submit", "Run", "Apply" alone.
- Tabs and sidebar entries: one noun.
- Section and card titles: sentence case, at most five words.
- Numbers: digits with thousands separators ("1,380"); percents with no decimals on screens unless the
  value is between 99 and 100 ("99.6%"); a share is only 100% when nothing is missing or broken.
- Times: "just now", "2 min ago", "2 hours ago", "yesterday", then the date. Clock times on the 12-hour
  clock ("2:03 PM"). Time estimates only where 6.2 allows them (a running translation's expected end,
  as a clock time); nowhere else, and never a vague "about N minutes".
- Languages by name ("German"), with the code small and gray beside it where space allows ("de").

### 3.2 Sentences

- At most 20 words. One idea per sentence.
- No first person ("I", "we", "our"). Address the user only when giving an instruction.
- Every status report has three parts: **what happened**, **when**, **what to do next**.
- Errors say what failed in plain words, then the fix, then the log path. Never a stack trace or a
  raw exit code on a screen.
- A failed or empty run names its cause and fix (`docs/analysis/run_failure_causes.md`). With no named
  cause, show the tool's error as one cleaned line. A log path alone is never the report.

### 3.3 Banned on screens (and their plain replacements)

| Banned | Say instead |
|---|---|
| audit, scan, doctor | check |
| hub, registry, register, registered | (nothing: the user never sees the tool's bookkeeping) |
| locale, locale tag | language |
| key, text ID | text (show the text's English, with the ID small and gray) |
| catalog, resource, ARB file, bundle | translation file |
| finding, severity, hard, soft | problem; broken, warning |
| baseline | known problems |
| provenance | made by |
| model tag, quant, Q4_K_M | the model's name and size ("Qwen 3.5 9B, 6.6 GB") |
| endpoint, port, daemon, orphan host | engine running; background helper (developer view only) |
| dry run | preview |
| purge | remove |
| levels, blind_approved, native_approved | review state: approved by a model, approved by a person |
| VRAM | graphics card memory |
| CLI terms: flags, options, arguments, exit code, stdout | (never shown) |

A unit test scans the string bundle for the banned words (whole-word, case-insensitive), with an
allow-list for the developer-only screens.

### 3.4 Translation-ready

Every visible string comes from the string bundle (`l10n` in the extension, the string catalog in the
dashboard). No text is built by joining fragments; placeholders are named (`{count} texts`) and plural
forms use the bundle's plural support.

## 4. States

Every tab designs all seven states. Each has a fixed look:

| State | Look | Must show |
|---|---|---|
| Not checked yet | Skeleton rows in the result's shape, gray and gently pulsing (static under reduce motion) | "Checking for the first time..." with what is being read |
| Rechecking | The last result at full strength; a small spinner and the activity line in the header: "Checking: <step> (<done> of <total>) · <time spent>". The status bar says the same line while no screen is on view | The last result's time; never a time estimate |
| Running (a user action) | The run bar under the header: spinner, step, done of total, bar, percent, **Stop** (a translation run also **Pause**, words a minute and the expected end) | No speed or end until measured ("Measuring speed...") |
| Paused (a translation run) | Its own bar in the same card: pause icon, attention border, "Paused: <run>", done of total, working time, **Resume**, **Stop** | That the texts already written are kept; a refused Resume says why there |
| Success | Green check icon, a one-line summary, the time; numbers that changed animate to their new value | The next action as the primary button, or "Nothing to do" |
| Needs attention | Warning icon and color on the headline; the primary button names the fix | Counts and where they are |
| Failed | Red error icon, one plain line, the log path, **Open Log**; the last good result stays visible below, marked "Last good check". The header line ends "Check failed: <check>" with the time and its fix | The fix if one is known; else **Try Again** |
| Not available | A card: title, one line why, one button to fix it | Never a disabled screen with no reason |

Empty lists say why they are empty and offer the way out ("No problems match. Clear Filters").
"Not tested" and "unknown" are shown in gray text, never as 0.

## 5. Look

### 5.1 Colors

Only VS Code theme variables, through the tokens in `dashboard/css/tokens.css`. A raw color value
anywhere else is a defect. State tokens:

| Token | Meaning | VS Code variable it maps to |
|---|---|---|
| `--state-ok` | clean, passed, done | `--vscode-testing-iconPassed` |
| `--state-warn` | warning, needs attention | `--vscode-editorWarning-foreground` |
| `--state-bad` | broken, failed | `--vscode-editorError-foreground` |
| `--state-missing` | not translated | `--vscode-disabledForeground` |
| `--state-info` | running, informational | `--vscode-progressBar-background` |
| `--accent` | primary button | `--vscode-button-background` |

Color is never the only signal: each state also has an icon (codicons `pass`, `warning`, `error`,
`circle-outline`, `sync~spin`) or a text label.

### 5.2 Controls

- Buttons have three looks, each from ONE shared rule in `dashboard/css/buttons.css`, loaded by the screens AND
  the standalone dashboard page (no second copy anywhere; inside VS Code the colors are the `--vscode-button-*`
  variables through `tokens.css`):
  - Primary (`.btn`, blue): the one action that moves the task forward, one per card or prompt: Save, Run,
    Install, Start. `--accent` (`--vscode-button-background`), `--accent-fg`, hover `--accent-hover`, focus
    ring `--vscode-focusBorder`, disabled at reduced opacity. Destructive actions use it too and are guarded
    by their inline confirmation (7.x), not by color. Code: kit kind `primary` (adds the `.btn-primary` marker
    the host counts, one per tab) or kind `action` (the same blue, no marker, for a card's forward step on a
    tab that already has its marked primary). A card with two blue actions makes the lesser one secondary.
  - **The safe button that clears a warning is blue** (owner ruling): kind `action`, beside the warning, in
    the same card. Safe means no model run, no download, and nothing written without its inline confirm.
    `kit.fixButton` (the fix of a failure cause) is always this kind.
  - **Allow Changes** is blue only where a write is blocked: inline in the card whose action it holds back
    (`kit.allowButton`), or the line beside a blocked action bar. No screen header draws an allow/disallow
    line once changes are allowed (`kit.approvalLine` returns nothing then). **Disallow** is never a header
    button: taking the approval back is the native switch on Setup > Languages ("Changes to this project's files").
  - Secondary (`.btn-secondary`, gray): every other standalone choice: Cancel, Dismiss, Back, Skip, Keep, Open
    log, Clear, Undo. `--vscode-button-secondaryBackground`, `-secondaryForeground`,
    `-secondaryHoverBackground`; kit kind `secondary` (the default). Cancel, Dismiss, Back, Skip and Keep are
    always this look; a test fails otherwise.
  - Link (`.btn-link`, text only): ONLY an inline Show details / Show more / Learn more toggle inside a
    sentence or row, or an inline count or name inside a sentence or row that opens the place it names (UI
    plan 4.6: Overview's cause counts "Formatting broken: 126", and the headline's language count that opens
    Setup > Languages). No fill, no edge, `--vscode-textLink-foreground` (hover `-activeForeground`,
    underlined); kit kind `link`. Never a standalone choice: a link-kind button whose label is not one of
    these fails the guard test. There is no outlined or ghost button.
  - Icon-only buttons ("…", (i), ×, Refresh) are NOT blue: they are `.tool-btn`, VS Code's toolbar icon look.
    No fill, the icon in `--vscode-icon-foreground`, hover `--vscode-toolbar-hoverBackground`, press
    `--vscode-toolbar-activeBackground` (tokens `--toolbar-icon-fg`, `--toolbar-hover-bg`,
    `--toolbar-active-bg`), an `aria-label` and tooltip. Code: `kit.iconButton`. A filled square at the end of
    a row reads as an alert badge, so an icon button never takes the `.btn` fill.
  - List-like and selection controls are NOT buttons: they use VS Code's native list and option tokens and
    never the blue fill. A toggle-like choice (filter chip, Translate segment, progress legend key) is
    `.pick`: transparent with `--vscode-input-border` when off, `--vscode-inputOption-activeBackground`,
    `-activeBorder` and `-activeForeground` when on (`aria-pressed` or `aria-current` stays). A list item
    (issue row, group disclosure toggle, filter remove x) is `.list-btn`: transparent, hover
    `--vscode-list-hoverBackground`, picked `--vscode-list-activeSelectionBackground` and
    `-activeSelectionForeground`, focus `--vscode-focusBorder`. A clickable progress ring has no chrome at
    all: transparent, native focus ring only.
  - Classes such as `.kit-chip` or `.is-row` only lay a control out; they never set background, color or
    border. Tabs (`role` tab), switches, menu items and plain text links (`<a href>`) keep their own native
    look. `style.guards.test.ts` fails on a fourth `.btn` look in any stylesheet, a second rule for one look, a
    raw color, a filled `.tool-btn`, or a `<button>` on the wrong base class (`btn`, `pick`, `list-btn` or
    `tool-btn`). Action height 26 px, padding 4 px 14 px, radius 2 px, as
    VS Code's own.
- Inputs, selects and checkboxes: `--vscode-input-*`, `--vscode-dropdown-*`, `--vscode-checkbox-*`.
- Focus: `--vscode-focusBorder`, 1 px outline, always visible, never removed.
- Tabs: VS Code panel-tab look (`--vscode-panelTitle-*`), count in a badge
  (`--vscode-badge-*`).
- Icons: codicons only, 16 px. No emoji, no images as icons.
- Fonts: `--vscode-font-family` and `--vscode-font-size`; code and file paths in
  `--vscode-editor-font-family`. Headline 20 px, card title 14 px semibold, body 13 px.

### 5.3 Layout

- Content column at most 960 px wide, 20 px side padding (16 px under 600 px).
- At most three cards above the fold at 1280 x 800; at most seven controls in a card.
- Works at 380 px wide: cards stack, tables become lists with the main column first, no horizontal
  page scroll (a wide table scrolls inside its own box).
- Spacing on a 4 px grid: 4, 8, 12, 16, 24, 32.

### 5.4 Status: one marker per fact

Every status is green, yellow or red, shown by an icon **and** a word (or the word as tooltip and accessible
name), so color is never the only signal. One fact is marked **once**, on the outermost element that carries it:

- **The screen's level** is shown once: the headline's colored left edge plus one icon and word in the headline.
- **The tab badge** is VS Code's plain count badge, with no color, edge or icon. The level word is in its
  tooltip and accessible name; the headline carries the level.
- **Rows and section headers** show a plain colored icon and word, and their fix button. No pill (a status has
  no border or pill shape), no colored name or title, no colored edge inside a colored card
  (`kit.settleMarkers` quiets the repeats).
- **Red** means broken and a person must act. It is never shown for a state nothing on screen can fix.
- **Neutral gray** for "not recorded", "not available yet" and "unknown".
- **Green** only for something checked and fine. Never for a disabled or unavailable feature, an option turned
  off, or a choice not set.

| Level | Color token | Icon | Word |
|---|---|---|---|
| `ok` | `--status-ok` | `pass` | OK |
| `attention` | `--status-attention` | `warning` | Needs attention |
| `problem` | `--status-problem` | `error` | Problem |
| `checking` | `--status-checking` (neutral) | spinner | Checking |

Use `SaropaKit.status` (icon and word) and `SaropaKit.statusFrame` (the left edge of a card or headline); never
draw a status by hand. The sidebar and status bar cannot draw borders: they use the matching colored codicon
(`extension/src/screens/status.ts`) with the word in the tooltip.

The screen header's **Expand All** button opens every closed section of the shown tab (it was "Open
Warnings"); it is hidden when nothing is closed.

## 6. Motion and charts

### 6.1 Motion

- Durations: 150 ms for hover and press, 200 to 300 ms for content appearing and numbers changing,
  at most 800 ms for a chart drawing in. Ease-out for entering, ease-in for leaving.
- Motion explains a change: a row leaving after a fix slides and fades; a count rolls to its new
  value; a ring fills from its old value to its new one. No motion for decoration, no looping
  animation except a spinner while work runs.
- Under `prefers-reduced-motion` or VS Code's `vscode-reduce-motion` class: no movement, values
  change at once; spinners become a static "working" icon.

### 6.2 Progress

- Progress bars show **done of total and percent** beside the bar; an unknown total shows an
  indeterminate bar plus the step name, never a fake percent.
- **Time estimates** (owner ruling: an ETA is wanted on a running translation): a translation run shows
  its measured speed in words a minute and its expected end as a 12-hour clock time ("240 words a minute
  · ends about 4:12 PM"). Both come only from measured work, counted from the first finished text, after
  at least 3 texts and 10 seconds; before that the bar says "Measuring speed...". A paused or pausing
  run shows neither. Elapsed is working time: a resumed run counts its earlier parts, never the pause.
  No other screen shows a time estimate.
- A translation run offers **Pause** beside **Stop**. Pause keeps every text already written and ends
  the run cleanly; the paused bar offers **Resume**, also after the editor restarts.
- A long run shows the current item ("German: appTitleCount") so the user sees it is alive.

### 6.3 Charts

- **Ring (donut) per language**: segments clean, warnings, broken, missing, in the state tokens, in
  that fixed order clockwise from the top; the center shows the clean percent. Animated fill on first
  show and on change.
- **Line chart over time**: x is the date, y is percent clean and complete (0 to 100, axis always
  starts at 0); one line per language at 1.5 px, the total at 2.5 px; at most eight language lines
  shown, the rest under "Other languages" with a picker. Points on hover show the date and values;
  the line draws in once from left to right.
- Every chart has a text alternative (a table behind a "Show as table" link) and an `aria-label`
  summary ("German: 96% clean, up from 81% on Nov 1").
- Chart colors come from the state tokens or VS Code's chart variables (`--vscode-charts-*`); no
  palette of its own. Lines are told apart by label at the line end as well as color.

## 7. Behavior rules

1. **Checks run by themselves.** Read-only checks run on opening and on file changes, show a spinner
   with what is being checked, and end in a status report with the time and the next step. No
   "Check ..." or "Show ..." buttons; one quiet Refresh icon per screen header.
2. **Buttons only change, download or run a model.** Each such button runs only on its own click; it
   is never triggered by a check, a timer or another button.
3. **Preview before change.** A write shows what changes (a count and a before-and-after for single
   texts) in an inline confirmation bar with the action's own label ("Write 12 Fixes") and **Cancel**.
   The bar names the backup that will be kept.
4. **Model runs and downloads** are separate buttons whose labels say so ("Translate 408 Texts",
   "Download Model, 6.6 GB"). The click is the go-ahead for that one run or download only.
5. **No silent network calls.** Anything that goes online says so on its button or option.
6. **Notifications**: only for something new and serious while no Saropa screen is visible, or a run
   ending while its screen is hidden; one at a time, with **Open** (or a named Show button); never for
   routine results. "Do not show again" is offered only where missing the notice is harmless (a
   successful run's end): never on a problem alert or a failure, since one click would silence it for
   good. Any alert that is off is marked beside its switch on Setup > Settings and in the status menu
   (Turn Alerts Back On). A problem notice says what found it, since when and what changed. One accepted exception: the store rating request, shown after successful runs
   (even with a screen visible), with its own buttons ("Rate on Marketplace", "Rate on Open VSX",
   "Not now", "Don’t ask again"); it can appear beside a run-ended notification. Its opening words
   "Finding Saropa Translate helpful?" are also let through the banned-word check (3.3): the verb,
   not a check result.
7. **Status bar**: at most one item, only while something runs or needs attention, no custom colors.
8. **Sidebar counts and icon colors** update after every check, even when no screen is open.
9. **Every click responds within 100 ms** with a visible change (pressed state, spinner, row change).
10. **Nothing is written into the project by a check.** Checks write only into the tool's own data
    folder.
11. **No warning without its fix.** Any warning, "needs attention", "not running", "not allowed" or
    "not set" state (icon, badge, pill, header note or group note) must show, in the same card, the one
    action that clears it: a button named for the act ("Start Background Helper", "Allow Changes", "Choose
    Folder…") or, where no button can do it, one plain sentence saying exactly what to do and where. A bare
    "Not running" or "Some projects do not allow changes" is a defect. If nothing on screen or outside it
    can clear the state, it is neutral info (gray, no warning icon, no count in badges). Before adding any
    attention-level status, name what clears it and draw that control next to it. Related: 4 (Needs
    attention), 5.4, memory rule "one warning level".
    A project other than the open one that does not allow changes is neutral info everywhere (no warning
    icon, count or yellow status), with Allow Changes as an option where it can work. Only the open
    project's section, or the card of an action that needs that project, flags it.
12. **A click's success is not repeated.** After a one-click action whose result the screen already shows
    (Allow Changes turning the row to "allowed"), no green result box follows: the changed row is the
    answer. Only a refusal gets a result line. The button itself says what is happening ("Allowing...")
    at the click, and the screen takes the new state when the write succeeds, not after the re-check. A
    status-framed card keeps only its colored left edge; a row inside it uses a plain icon, not a pill.

## 8. Checklist before a screen goes to the owner

- [ ] Screenshots of all seven states, three themes, two widths, from a real VS Code window
- [ ] Score sheet filled, 9.0 or more, no criterion at 0
- [ ] Banned-word test passes on the string bundle
- [ ] Keyboard-only run of the tab's main task, written down
- [ ] Reduce-motion screenshots show no animation
- [ ] No raw color value outside the token file (a test greps the CSS)
- [ ] No pop-up dialog, terminal or output panel opened by any path (a test checks the calls)
- [ ] Every command-line function on the tab has its control (the inventory test)
- [ ] Every warning on the tab names its fix and has the control inline (7.11); list each warning and its fix in the hand-over
