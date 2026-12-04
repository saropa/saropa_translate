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

1. **Three editor screens, in job order**: Setup (Engine, Languages, Compare Models, Settings, Projects),
   Translate (Translate, Review, Finish), Check (Overview, Problems, Issues, Reports). Languages holds the open
   project's own setup; Settings is tool-wide; Projects is the tool-wide list of projects (background runs on
   or off, priority, Open). Each screen's title is its sidebar section's name. One editor tab per screen, reused.
2. **The sidebar** has three sections with icon-plus-name entries. The only extra text is a count that asks for
   attention (Translate, Review, Problems, Issues), with its unit in the tooltip. No sentences or paths.
3. **The project is the folder open in the window.** No screen asks for or switches the project. Setup >
   Projects is the one tool-wide list.
4. **Every screen header** reads "Saropa Translate · Section", then the project folder, the last check time, a
   Refresh icon and an Expand All icon (hidden when nothing is closed).
5. **No pop-up dialogs.** Confirmations are inline bars. The only exception is VS Code's own file or folder
   picker, opened by a button that says it picks one.
6. **No terminals, output panels or extra bottom tabs.** Logs go to
   `reports\<date_time>_saropa_translate.log`; the screen shows the summary, the path and **Open Log**.
7. **No mockups.** Screens are built in the extension and judged from real screenshots.
8. **Developer functions** show only with the Setup gear option "Show tool developer functions".
9. **Settings is tool-wide**: the open project's assistant choices first, then background runs, then one
   "App-wide settings" section, closed by default, whose header shows the worst status inside it.

## 3. Words

### 3.1 Labels

- Buttons: verb first, Title Case, at most four words plus a number ("Fix 12 Broken Texts"). Never "OK",
  "Submit", "Run" or "Apply" alone.
- Tabs and sidebar entries: one noun. Section titles: sentence case, at most five words.
- Numbers with thousands separators ("1,380"); percents without decimals unless between 99 and 100 ("99.6%").
- Times: "just now", "2 min ago", "yesterday", then the date; clock times on the 12-hour clock ("2:03 PM").
- Languages by name ("German"), the code small and gray beside it ("de").

### 3.2 Sentences

- At most 20 words, one idea each, no first person ("I", "we", "our").
- A status report says what happened, when, and what to do next.
- Errors say what failed in plain words, then the fix, then the log path. Never a stack trace or exit code.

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

A unit test scans the string bundles for these words. The store rating prompt's "Finding Saropa Translate
helpful?" is the one allowed use of "finding".

### 3.4 Translation-ready

Every visible string comes from a string bundle. No text is built from fragments; placeholders are named
(`{count} texts`) and plurals use the bundle's plural support.

## 4. States

| State | Look | Must show |
|---|---|---|
| Not checked yet | Gray skeleton rows in the result's shape | "Checking for the first time..." and what is read |
| Rechecking | The last result at full strength; a spinner and "Checking: <step> (<done> of <total>)" in the header | The last result's time |
| Running | The run bar: spinner, step, done of total, bar, percent, **Stop** (translation also **Pause**, words a minute, expected end) | "Measuring speed..." until measured |
| Paused | The run bar with a pause icon, done of total, **Resume**, **Stop** | That written texts are kept |
| Success | Green check icon and a one-line headline with the time | The next action as the primary button, or "Nothing to do" |
| Needs attention | Warning icon on the headline; the primary button names the fix | Counts and where they are |
| Failed | Error icon, one plain line, the log path, **Open Log**; the last good result below it | The fix if known, else **Try Again** |
| Not available | Title, one line why, one button to fix it | Never a disabled screen without a reason |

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

1. **Primary** (`.btn`, kit kind `primary`): blue, **one per tab**, the step that moves the task forward.
   Kind `action` is the same blue for a card's own forward step or the safe fix beside a warning
   (`kit.fixButton`), never two in one button row.
2. **Secondary** (`.btn-secondary`, the default kind): VS Code's gray secondary button, for every other
   standalone choice. Cancel, Dismiss, Back, Skip and Keep are always secondary.
3. **Text and icon actions**:
   - **Inside a list row, a group header or a language row, every button that is not the tab's primary is
     drawn as text** (link color, no fill, no edge, underlined on hover). Rows never carry boxed buttons.
   - Link (`.btn-link`, kind `link`): only an inline Show / Hide / More toggle or an inline count that opens
     the place it names.
   - Icon-only (`.tool-btn`, `kit.iconButton`): VS Code's toolbar icon, no fill; "...", (i), x, Refresh,
     Expand All. Never a filled square.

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
- A translation run offers **Pause** beside **Stop**; Resume works after a restart.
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
3. **Preview before change**: an inline bar with the action's own label ("Write 12 Fixes"), **Cancel**, and
   the backup that will be kept.
4. **Model runs and downloads** are separate buttons whose labels say so ("Download Model, 6.6 GB").
5. **No silent network calls.** Anything that goes online says so on its button or option.
6. **Notifications** only for something new and serious while no Saropa screen is visible, or a run ending
   while its screen is hidden; one at a time, with **Open**. "Do not show again" only on harmless notices.
   The store rating request is the one exception, with its own buttons.
7. **Status bar**: at most one item, only while something runs or needs attention.
8. **Sidebar counts and icon colors** update after every check, even with no screen open.
9. **Every click responds within 100 ms** (pressed state, spinner, row change).
10. **A check writes nothing into the project.**
11. **No warning without its fix.** Any warning, "needs attention", "not running", "not allowed" or "not set"
    state shows, in the same section, the one action that clears it: a button named for the act ("Start
    Background Helper", "Allow Changes", "Choose Folder...") or one plain sentence saying what to do and
    where. If nothing can clear it, it is neutral gray info with no warning icon and no count in badges.
    Another project that does not allow changes is neutral info everywhere.
12. **A click's success is not repeated.** When the screen already shows the result (a row turning to
    "allowed"), no result box follows; only a refusal gets a line. The button says what is happening
    ("Allowing...") at the click.

## 8. Before a screen goes to the owner

- [ ] Dark Modern screenshot at 1280 x 800 from a real VS Code window (`scripts/build.py screens --themes dark`)
- [ ] One primary button; no boxed buttons in rows; no colored edges, pills or boxes around sections
- [ ] Text sizes and spacing from the scale tokens only; controls 26 px, rows 22 px
- [ ] Banned-word, raw-color, button-look and marker guard tests pass
- [ ] Every warning on the tab names its fix inline (7.11); list each warning and its fix in the hand-over
