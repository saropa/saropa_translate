# UI density audit: extension and dashboard

Read-only audit of every editor tab, the sidebar, the status bar, notifications and the Command Palette. Basis: `docs/UI_STYLE_GUIDE.md`, the render code in `dashboard/js/screens/tabs/*.js` (drawn with `dashboard/js/screens/kit.js`), the state builders in `extension/src/screens/tabs/*.ts`, and the string bundles in `dashboard/strings/*.en.json`.

Counts come from reading the code, not from rendered screens. A closed fold counts as 1 control (its header). "N" is the number of languages. "Unverified" marks anything the audit could not read. Every tab also carries the screen header (title, project, check time, Refresh, Expand All), not counted below.

## 1. Why a new user is lost

- **Twelve tabs in three sections.** Translate (Translate, Review, Commit), Check (Problems, Issues, Reports, Logs), Setup (Engine, Languages, Settings, Projects, Compare Models). Nothing says which to open first beyond the blocked Translate row.
- **One fact is stated three or four times per screen.** Translate shows the waiting count in the headline, the button, the row and the row's button. Problems states the broken count in the block, totals, chips and group headers. Review states group counts in the headline, steps list and chips.
- **Several tabs hold a second job.** Commit holds a commit-check setup card. Reports holds README and release-rule settings. Languages holds automation steps. Engine holds disk cleanup and service keys. Settings holds machine facts.
- **Two tabs overlap.** Issues links to Problems for the fix of every text issue. Reports lists logs that Logs lists. Three words mean "broken": "Must Fix", "translated wrongly", "Needs repair".
- **Buttons that guide 7.1 bans still exist:** "Refresh List" (`problems.js:2294`), "Check Again" in 4 places (`reports.js` `recheckButton`, uses at :113, :337, :434).

## 2. Screen-by-screen table (default state)

"Healthy" is the normal working state. Controls = buttons + links + inputs + toggles.

| Screen | Controls, healthy default | Controls, blocked or not set up | Text blocks | Status marks | Named containers / max depth | Opened-everything controls |
|---|---|---|---|---|---|---|
| Translate | 14 + 3N (N=3: 23; N=10: 44) | 3-8 step buttons + 5 chips + 3N | 8 + 3N | 4 + N | 6 / 2 visible, 7 in DOM | 14 + 3N + 2 per regional language + 1 per text |
| Review | about 17 (primary, 1 link, 2 chips, show-empty, 2 groups x 3, 5 fold headers, 1 dropdown) | 1-2 | about 8 | 6 | 8 / 3 | adds about 12 inside folds, +4 per opened row |
| Commit | 7 buttons + 3 checkboxes + 1 textarea = 11 (+2 with a last commit) | 3-4 | about 11 | 1-3 | 4-6 / 3 | +history list |
| Problems, nothing wrong | 1 | 1 | 3 | 1 | 1 / 4 | |
| Problems, problems found | about 25-35 (9-12 buttons, 6-9 links, 10-14 inputs) | | 35-55 | 6-12 | 4-7 / 6+ | +per group rows |
| Issues, needs attention | about 14-18 (6-9 buttons, 5 chips, 2 dropdowns, 1 search) | 1 | 15-20 | 2-3 | 4 / about 12 | +2-5 buttons, 1 textarea per opened issue |
| Reports | 2 buttons + 4 fold headers + 1 dropdown = 7 | 8 | 8 | 3 | 3 / 3 | about 14 (3 + 3 checkboxes, language dropdown, README button) |
| Logs | N rows (up to 50) | 0 | 2 + 4 per row | N | 1 / 8 | +3 buttons, 1 link with a log open |
| Engine | 6 (1 button + 5 fold headers) | 5 + blue fix + 0-2 per step | about 14 (blocked: 18-22) | 4 | 3 / 4 | about 40 + 1-3 per model; 120+ text blocks; depth 8 |
| Languages | 15-22 (10 buttons minimum, up to 17; 5 inputs) | about 12 | 25-30 | 0-3 | 8-10 / 4 | about 85 (45+ buttons, about 40 inputs); depth 8 |
| Settings | 19 (6 buttons, 13 inputs) | up to 26 | about 10 | 0-3 | 5 / 5 | about 75+ buttons + about 56 inputs; 120 text blocks; depth 7 |
| Projects, 1 project | 3 (1 switch, 2 disabled move icons) | 1 | about 9 | 1 | 4 / 7 elements | +5 per extra project |
| Compare Models | 11 (6 buttons, 5 inputs) | 1 | about 21 | 0-N | 4 / 7 elements | +9-13 in Advanced, +about 6 developer |
| Sidebar | 12 rows, up to 5 counts, 2 badges | | | 12 | | 9 menu items, 8 gear checkboxes |
| Status bar | 1 item, about 14 possible states; menu of 5-12 entries | | | | | |

Notes:
- Translate and Languages share builders from `overview.js` and `translate.js`, so cuts there reach both.
- Settings opened: 43 app-wide rows (Languages and words 3, When translation runs 6, Limits 3, Notifications 11, Folders 7, Ollama 1, Assistants 2, Screens and checks 7, Updates and developer tools 3) plus 43 Explain toggles.
- Max depth for Engine and Languages is 8, which breaks the "no box inside a box" rule (guide 5.3); `engines.js:2047` says no fold inside a fold, yet the larger-model card holds an Advanced fold.

## 3. Per screen: main job, next step, cuts

### Translate
- **Job:** translate the texts that are waiting in the chosen languages.
- **Next step obvious:** no for a new user. Healthy: the Translate button is the 4th of about 10 blocks. Blocked: three markers say the same thing (headline "N steps before the first run", the step list, the Engine fold badge "Not ready").
- **Cut:** the waiting count repeated four times (keep headline and button). The "Run settings" block (3 label/value/button lines, `translate.js:388-429`): replace with one sentence "French, German with Qwen 3.5 9B" and one Change link. The "Background runs" line (`translate.js:409`, read-only; the switch is on Projects). The Engine fold (repeats the model line; show only with a memory warning, `translate.js:283`). Preview Texts (`translate.js:663`).
- **Merge:** Regional English, Regional Varieties and Regional differences (`translate.js:985, 1173`) into one fold "Regional versions", hidden when the project has none.
- **Move:** "Progress over time" fold (`overview.js:1740`) to Reports. The Flutter text list card (two path pickers, `translate.js:1269-1280`) to Languages.
- **Rename:** "Run settings" to "This run"; "Model details" to "Model"; "Regional Varieties" to "Regional versions"; "View N Errors" (`overview.en.json:123`) to "See N wrong texts"; "Check N Warnings" (:129) to "See N doubtful texts".

### Review
- **Job:** decide each translation that a check stopped or that changed.
- **Next step obvious:** partly. One group: yes. Two or more: the same counts appear in headline, steps list and chips (`review.js:1046`).
- **Cut:** the steps list (`review.js:1046-1067`); the chip hint line (`review.js:985`); 7 chips down to 4 (merge Approved and Locked into "Decided"; merge old-engine groups).
- **Merge:** the 5 folds (Narrow the list, Settings for Redo, Translator files and more, Restore From Backup, Earlier redos) into one "Tools" fold.
- **Move:** Edit into the row menu (keep Keep and Redo inline). "Add to Glossary" off every row, to Setup. Narrow filters into one "Filter" dropdown.
- **Rename:** "Held back" to "Stopped by a check"; "Redone, not accepted" to "New version waiting"; "Made by an old engine" to "Made by an older model"; "Fails a newer check" to "New check failed"; "Narrow the list" to "Filter"; "Settings for Redo" to "Redo options"; "Translator files and more" to "Import and export".

### Commit
- **Job:** commit (and push) the changed translation files.
- **Next step obvious:** yes with changed files (one blue Commit, message prefilled). No when nothing changed: "No translation files to commit" plus two setup cards.
- **Move:** "Check before every commit" (`finish.js:377-420`, a guard card with a diff preview) to Setup.
- **Cut:** "Automatic Git steps" (`finish.js:333`, read-only On/Off) down to one muted sentence; "Open Source Control" beside Commit (`finish.js:257`); the line "Only the ticked files are committed" (`finish.en.json:43`), fold into the label.
- **Merge:** the Last commit card (Push, Undo) into the files card.
- **Rename:** "Saropa Translate's record files" to "History files"; "Check before every commit" to "Block bad commits"; "Automatic Git steps" to "Automatic commit".

### Problems
- **Job:** list wrong, doubtful, missing and unused translations and fix them.
- **Next step obvious:** no when problems exist. One blue button exists, but the repairs card, totals, chips and group buttons offer 8+ competing actions on the same texts, and the same count appears 3-4 times.
- **Cut:** the totals lines (`drawTotals` 1093-1127); "Refresh List" (`problems.js:2294`); the "After step N" line (`afterLine` 788) and per-step hints; Open Last Repair Log (`drawActions` 2627).
- **Merge:** the Repairs card (`drawRepairs` 1371) into the block steps (its Fix Texts and View Suggestions duplicate steps 1 and 2); Doubled plurals (`drawPlurals` 1426) into the group list.
- **Move behind one toggle:** search and Group-by (`problems.js:362`) behind "Filter". Export for AI, Import Corrections and Hide Current Problems into one "..." menu on the list title.
- **Rename:** pick one word for "broken" (chip "Must Fix" `problems.en.json:3`, "translated wrongly" :88, "broken texts must be fixed" :22, Issues "Needs repair"). "Fix by Rule" (:35, :290) to "Fix Automatically".

### Issues
- **Job:** keep numbered records of project-level problems; ignore, note or close them.
- **Next step obvious:** no. The blue lead button opens another tab ("Fix 12 Texts in Problems", `issues.js:546`). "Issue #4" means nothing to a new user.
- **Merge:** text-based issues (`texts`, `unused`, `saved`, `extra`) into Problems (`issues.js:544, 962`). Keep Issues for project-file issues, manually reported issues, notes, ignores and history, and rename it "Project issues".
- **Cut:** the trend bar chart (`drawTrend` 715); chips "All" and "Back Again" (keep Open, Fixed, Ignored); the language and kind dropdowns (keep search).
- **Move:** "Report an Issue" form (`buildForm` 1156, 5 fields) behind a "..." menu or to Setup.
- **Merge buttons:** "Fix N Issues Automatically" (`fixAllPart` 623) into the lead button.

### Reports
- **Job:** tell whether the project is ready to release and export a report.
- **Next step obvious:** mostly yes in the healthy case (one blue Export Report). When blocked, the blocker list is clear but 4 closed folds of unrelated settings sit under it.
- **Cut:** logs from "Past reports and logs" (`reports.ts:139`, duplicates Logs); rename the fold "Past reports". All 4 "Check Again" buttons. Fold "Open Report in Browser" into Export Report.
- **Move:** the README progress table and release-check rules to Setup (a project write and a setting, not reports). The Include fold plus the format dropdown into one "Report options" fold.
- **Rename:** the tab or its first section ("Release readiness" is a verdict, not a report): "Release check". "Data file" to "JSON file". "Same as the tool" to "Same language as the app".

### Logs
- **Job:** read a run's log to see why something failed.
- **Next step obvious:** yes (newest first, a failed row shows its cause).
- **Cut:** the size column (`size()` 44); "Close Log" (selecting the row again toggles it off); the intro duplicating the heading.
- **Rename:** replace raw file-name fallback labels with "German translation", "Check", "Engine start" (`logFile.ts:400`, unverified whether the fallback shows).
- **Move:** the reader below its list, not above it (`scrollIntoView` 224).

### Engine
- **Job:** get a working local engine (Ollama and a model that fits) so Translate can run.
- **Next step obvious:** yes (one blue step button in the headline). The 5 folds below hold a second, optional screen.
- **Cut:** the Translation files step (duplicates Translate's steps and Languages). Read Model Licenses and "Model list dated..." (not setup acts). The 5-stat cell per model row (keep name, size, fit, one status; rest in the row "..." menu).
- **Merge:** Older models and Too big groups into one "More models" fold. Start Ollama at sign-in into one switch row inside the Ollama step. Online engines and service keys into one "Add a service key" form.
- **Move behind one toggle:** the 7 blocks of "Folders and disk" (`engines.js:1188`) behind one "Advanced" toggle that shows only the block with a warning.
- **Fix nesting:** the larger-model card holds an Advanced fold (depth 8): replace with one model-size dropdown in the model row.
- **Rename:** "Larger model" to the model's own name; "Split between graphics card and memory (llama.cpp)" to "Run partly from system memory"; "Online engines and service keys" to "Online services".

### Languages
- **Job:** choose this project's languages and its project-level choices.
- **Next step obvious:** partly. No language: the blue Add. With languages: the blue Translate. But 6-10 stacked cards mix unrelated jobs.
- **Move:** "After translation finishes" (`afterRunPart`, about 25 controls open) to its own closed fold, shown only when a step exists. Background runs (`languages.js:359` already links to Projects) to Projects.
- **Merge:** Git card plus "Changes to this project's files" into one "Saving and committing" card. Regional English fold plus Names kept in English into one fixed-texts fold. Notes fold into Translation files, shown only when a note exists.
- **Cut:** the per-row "% translated" line and checks line (keep percent).
- **Fix nesting:** reuse-per-language fold inside Run fold (`translate.js:1614`).
- **Rename:** "How this project is translated" to "Tone and wording"; "After translation finishes" to "Extra steps".

### Settings
- **Job:** change tool-wide preferences and the open project's assistant access.
- **Next step obvious:** no, and none is needed. There is no primary action. The first thing shown is a search box and one project row; 43 settings sit behind "App-wide settings", whose header shows only the worst status.
- **Move out:** This PC and Setup check to Engine (it already states the graphics card). Change History to a log link. Default languages, Glossary and Words to keep in English to Languages.
- **Merge:** Notifications 11 rows into 3 choices (A5, A6, A7, A8, A18, A21 together; B30-B34 under one "Job notifications" toggle). Screens and checks plus Updates and developer tools into one "Display and updates" group. B28 (read-only repeat of B17) removed.
- **Move behind one toggle:** translation memory folder, file and export repo (B56, B57) under "Advanced".
- **Rename:** "Set on this PC" to "Overridden on this PC"; "Assistants and other Saropa tools" to "AI assistants"; "Setup check" to "Problems on this PC".

### Projects
- **Job:** switch background translation on or off per project and set their order.
- **Next step obvious:** no. The screen never says the switch is the action; "Background runs" is the only cue.
- **Cut:** the headline h2 (repeats the tab name); the "Background runs" label on every row (put it once in the headline, label the switch "Translate when idle"); the folder path (show on hover); the rank number for one project.
- **Hide:** move arrows when only one project exists (2 disabled controls).

### Compare Models
- **Job:** pick which downloaded model translates best (optional).
- **Next step obvious:** yes, one blue Compare. Blurred by results sitting under the button before any run and a disabled button with a muted reason.
- **Cut:** "Use This Model" in 3 places (keep the results table). "Try on 20 Texts" (duplicates Compare; make it a size option). "All numbers" table (repeats the results table). Variants and Full-size test unless developer mode is on. The raw model tag in the row tooltip (`title: m.tag`, `benchmark.js:181`).
- **Move:** "Rate meaning and share results" (Make Judging Sheets, Write Report, Score Results Again, Show Scores on Engine, 2 Open buttons) behind one "Judge results" toggle or into Reports.
- **Rename:** "Preview Requests" to "Count Requests"; "Quality checks" to "Result"; "Score Results Again" to "Re-check Results"; "Show Scores on Engine" to "Use Scores on Engine tab".

### Sidebar
- 12 rows, 9 "..." items, 8 gear checkboxes, up to 6 child rows per run row.
- **Cut:** all 9 "..." items. "Open log folder" appears in both Setup and Check; "Open report in browser" duplicates Reports; three "Refresh ..." commands duplicate the header Refresh icon. Move Get Started to the top row of Translate when no project is set up.
- **Shorten:** gear labels ("Notify when a translation finishes or a run ends while its screen is hidden" `sidebarModel.ts` L617).

### Status bar and menu
- One item (meets guide 7.7), about 14 states. Whether helper idle, waiting and not-running states are hidden is unverified (`statusBar.ts` L170, L204).
- **Cut:** 6 of 12 menu entries are job-queue controls (Run, Pause, Resume, Cancel, Set priority, Move in queue); they duplicate the status menu's other entries and the run rows.

### Screen frame and legacy dashboard
- The frame still builds a run bar and paused bar (up to 7 buttons: Pause, Pause After This Language, Keep Going, Stop, fix, Open Log, Dismiss) although guide section 4 puts the run in the sidebar. Verify this is not shown at the same time as the sidebar row.
- The h1 repeats the brand ("Saropa Translate · Setup"); the editor tab and sidebar already say it.
- Legacy `dashboard/index.html` plus `js/pages.js` (10 nav pages, 12 routes) are reached only by "Open the dashboard in the browser" and use banned words (`dashboard/strings.en.json` L254-L264: "Findings", "Key scan", "Quality levels", "Configuration", "Jobs and alerts", "PC profile"). Whether the daemon still serves it is unverified.

### Notifications
- Needed: new wrong text while no screen is visible; translation finished (with Open Review, Show Details, Do not show again); run ended while hidden; job failed; "Model run is busy"; store rating request.
- Cut: daemon job started and progress milestones 25%, 50%, 75% (`toast.jobs` defaults to true; guide 7.6 allows neither). Daemon job finished when it repeats the finish notice.
- Unverified: daemon severity alerts (limit 3 per hour).

### Command Palette
- 44 commands; 7 hidden; 37 visible (25 unconditional, 12 conditional).
- Hide: Open page, Open screen, Setup options, Check options, Translate options, Refresh screen, Refresh, Status menu, Turn alerts back on, Open dashboard, Show findings.
- Cut: 6 job-queue commands (Run, Pause, Resume, Cancel, Set priority, Move in queue); they duplicate the status menu.
- Rename: "Show findings", "Fix a setup item", "Review agent proposals", "Open Captured Log", "Open last repair log", "Open the tool's data folder", "Set the translation tool location".

## 4. Budget proposal

Applies to the default state, folds closed. A fold header counts as 1 control. Hairline-separated sections, no boxes.

| Rule | Budget |
|---|---|
| Primary action | Exactly 1 blue button; it names the next step |
| Controls above the fold | at most 8 |
| Controls in the default state (all) | at most 12, not counting list rows |
| Text blocks | at most 6 (1 headline, 1 detail line, section titles) |
| Status marks | 1 per fact, at most 1 + 1 per list row |
| Folds | at most 3 per tab, no fold inside a fold |
| Nesting | 3 named containers deep |
| Repeats | a count or fact appears once per screen |
| Settings or setup content on a task tab | none; it lives on Setup |
| Tabs per section | at most 4; Setup at most 4 (move Projects switch into Languages, or fold Compare Models under Engine) |
| Sidebar overflow menus | 0 |
| Palette commands | at most 15 visible |
| Per-row inline buttons | 1 plus a "..." menu |
| Unrequested notification kinds | 0 |

Proposed per-tab budget:

| Tab | Primary action | Max controls | Max text blocks |
|---|---|---|---|
| Translate | Translate N Texts, or the first unmet step | 8 + 1 per language row | 5 |
| Review | Keep or Review the first group | 8 | 5 |
| Commit | Commit N Files | 6 | 5 |
| Problems | Fix N Texts | 10 | 6 |
| Issues | Open the first issue | 6 | 5 |
| Reports | Export Report | 5 | 4 |
| Logs | none (list) | 2 + list | 2 |
| Engine | first unmet step | 6 | 8 |
| Languages | Translate N Texts, or Add Language | 10 | 8 |
| Settings | none | 12 | 6 |
| Projects | none | 1 per project + 1 | 3 |
| Compare Models | Compare | 6 | 6 |

## 5. Ten worst screens, ranked, with one simplification each

Ranked by default-state controls first, then text blocks, then depth. Opened-state numbers in parentheses.

1. **Problems, problems found** (25-35 controls, 35-55 text blocks, depth 6+). Show chips, one blue "Fix N Texts" and the grouped list. Fold totals, repairs card, plurals card, search, group-by and export or import into the list's groups and one "..." menu.
2. **Translate** (14 + 3N controls; N=10: 44). Show headline plus Translate (or the steps), the language table, and one "More" fold holding Regional, Text list, Engine and Progress. Delete the Run settings block.
3. **Languages** (15-22; about 85 opened; depth 8). Three things on the page: the language list with Add, the translation files, and one closed "More choices" fold for tone, app description, regional English, Git and extra steps.
4. **Settings** (19; about 130 controls and 120 text blocks opened). Keep the project row and the Background card; at most 4 closed groups (Notifications, Folders, Display and updates, Advanced) of about 20 rows total. Move This PC, Setup check, Change History and the language and word lists to Engine and Languages.
5. **Review** (about 17). Headline, 4 chips, grouped list with one fix per group, one "Tools" fold in place of 5.
6. **Issues, needs attention** (14-18). Make it "Project issues": project-file issues only, search plus 3 chips; send text issues to Problems; drop the trend chart and the report form.
7. **Engine** (6 default; about 40 and 120+ text blocks opened; depth 8). Two steps (Ollama, Model) with one blue fix and one status per row; one closed "Advanced" fold for sign-in start, service keys, folders and cleanup.
8. **Commit** (11). One card: changed files, message, Commit, then Push or Undo. Setup items (commit check, Git choices) move to Setup.
9. **Compare Models** (11; about 25-30 with results and Advanced). Models, Compare, one result row per model with Use This Model; everything else in Advanced.
10. **Reports** (7; 14 opened, one fold-in-fold). Verdict headline, format dropdown, Export Report, Past reports list. Move Include, README table and release rules to Setup; drop logs from the file list.

Honorable mention: Projects (3 controls but no stated purpose) and the status menu (12 entries, half are job-queue controls).

## 6. Jargon in user-visible text (file:line)

Banned by guide 3.3 where marked (B).

Translate (`dashboard/strings/translate.en.json`)
- :6, :8 "Saropa Translate: Python Path" (settings name)
- :52 "Ollama is not installed. It runs the model on this PC."; :66 "Start Ollama"; :186 "Quit Ollama and start it again"
- :107 "Background runs:"
- :205 "made by spelling rules. No model runs."
- :221, :229 "Flutter text list" / "Update Flutter Text List"
- :222 "The file manifest.json tells the app which languages it has..."
- :230-239 "Texts waiting to be saved", "Set Aside and Start Fresh"
- :275-304 "Regional Varieties", "Adapt with the Model", "Remake with Rules", "Convert Old Name", "Replace With Rules"; :283 "variety"; :288 "translated by an engine"; :289 "no record of who made them"; :291 "an old variety name"; :292 "hand-written name that requests no longer use"
- :308-331 "Regional differences", "adapted by the model", "Model text", "Uses the base text"
- `overview.en.json:96-97, 101-104, 123, 129, 135-136, 141, 143, 42`: "Found on disk, not in the project's languages", "Listed, no translation file yet", "Needs repair", "May be wrong", "Not in project", "View N Errors", "Check N Warnings", "Repair returns after Reload Window", "Write Safe Fixes", "Remove All Bad Translations", "Progress over time"

Review (`dashboard/strings/review.en.json`)
- :3, :23 "Held back"; :5 "Made by an old engine"; :6 "Redone, not accepted"; :129-130 "Fails a newer check"
- :74-77 "Qwen, version unknown", "NLLB", "Google Translate", "nobody (left in English)"
- :111, :116, :119 "Add This Text to the Glossary...", "Glossary: fixed translations"
- :113 "Keep {names} from the English: the app fills it in." (placeholder)
- :138 "Developer note: this project's own script can overwrite texts..."
- :145 "Translator files and more"; :148, :151, :152 "Saropa Translate's records", "An old saved file"
- :189-194 "Only checks added after version", "Only this check"
- :211-214 "Settings for Redo", "In the Approved and Locked groups"
- :215 "{problem} ({id})" (check IDs shown to the user)
- :177 and `review.js:1374` raw text key on every row (B: key)

Commit (`dashboard/strings/finish.en.json`)
- :5-6 "On branch {branch}", "No branch is checked out"; :12-14 "settings file", "Line {line}, column {column}"
- :37 "Records of approvals and of which engine made each text"; :43 "Anything else staged"
- :44 "Open Source Control"; :45, :47 "The automatic commit waits for review"
- :52 "Run Now on the step"; :55 "commit {sha}"; :63, :65 "Push to {target}", "not on the remote yet"
- :77-79 "A newer commit sits on top", "Revert it"; :91-92 "Git repository", "Initialize Repository"
- :101-103, :107, :116, `finish.js:410` "Check before every commit... Git stops any commit", "These lines are added to {file}:" with a raw code preview

Problems (`dashboard/strings/problems.en.json`)
- :133 "Placeholder changed"; :134 "Plural forms broken"; :111 "Doubled plural forms"; :36 "Check suggested plural words"; :260 "Check {count} Plural Suggestion"; :146 "A form for one, a few or many items"
- :215, :245, :253, :256 "Glossary"
- :157 "Saropa Lints found these texts written in code..."
- :69 "Search the English, the translation or the ID" (B: ID)
- :35, :290 "Fix by rule"; :179-186 "the model", "put a fixed number into a plural form"; :170 "Held answer"; :241 "Translate Again"; :243 "Accept as Is"
- :194 "text names built while it runs"; :154 "a name pattern the check cannot follow"
- :271 "Export for AI"; :279 "Import Corrections..."
- :125-127 "saved translations, kept for reuse" (translation memory by description)
- `problems.ts:967`, `:1206` render "{key} in {language}" (B: key; value shown is the raw key, for example "appTitle in German")
- `overview.en.json:58, 60` "Retranslate Texts", "Write Safe Fixes"

Issues (`dashboard/strings/issues.en.json`)
- :182 "lib/l10n/app_de.arb"; `issues.ts:467` same (B: ARB)
- :183-184 "Text name", "As the translation file names it, for example appTitle" (B: key)
- :90 "Language codes in this project:" (B: locale)
- :88-89 "Set in this project's files, not in a Saropa Translate setting"
- :162 "Added to Saropa Translate's copy of the settings... press Save to Project"
- :175-176 "held back from the run: recorded as failed or blocked"
- :192-212 "Reported bugs (developer)", "Checks pass", "Still found" (B: finding)
- :107 "Add to Settings"

Reports (`dashboard/strings/reports.en.json`)
- :27 "Changed placeholders"; :28 "Broken plural forms"
- :76, :84 "README progress table", "Update README Progress Table"
- :101, :113-114 "README table and release rules", "Release check rules", "The commit check always uses the standard rules"
- :115-117 "Count known problems too" (B: baseline by description), "Missing texts block", "Extra texts block" ("block" as a verb)
- :130 "{failing} translated wrongly, ... {repeated} repeated"
- :105-107 "Review state of each text", "Details of this PC", "Setup status"
- :41 "Data file"; :104 "Extra pages for the web page and data file formats"; :109 "Same as the tool"; :110 "no PC details are saved"; :131 "Checks every project on this PC."

Logs (`dashboard/strings/logs.en.json`)
- :24 "Engine logs never record one"; :9-10 "Ended without a result", "No result recorded"; :4 "when a translation, check or engine runs"

Engine (`dashboard/strings/engines.en.json`)
- :19 "ollama serve"; :72, :80 "pythonw.exe was not found"; :86-88 "services.msc", "Task Scheduler"
- :132-134, :175, :191, :213-214 "Add or Replace Key", "Store Service Key", "Delete Key", "Online engines and service keys", "Paste the service key" (B: key)
- :195-199 "Old engine", "No NLLB model found"; `engines.ts:1634` "Choose the folder that holds the NLLB model"
- :34, :63 "Newer build", "its publisher changed the model"; :245, :473-475 "build {build}", "llama.cpp build {build} (needs {min} or newer)"
- :443-444, :465-466, :522-523 "needs the free program llama.cpp first", "Split means it runs across the graphics card, system memory and disk", "Install llama.cpp"
- :498-499 "The model folder's drive is not NVMe", "spinning disk"
- :231, :292-293 "OLLAMA_MODELS variable", "Copy Variable Name", "environment variables"
- :250, :254-255 "needs {gb} GB ({source})", "measured", "approximate"
- :354, :373 "Remove {tag}", "Select {tag}" (B: model tag)
- :311-316 "Find Unused Ollama Files"; :326, :329 "No installed model refers to them"; :346 "ARE YOU SURE"

Languages (`dashboard/strings/languages.en.json`)
- :22-26 "Plural forms and ordinals (1st, 2nd) are checked", "no rule for this language yet"
- :37-38, :45 "Flutter app texts", "Update Flutter Text List", "Find Both Automatically"
- :59 "Regional English and varieties"; :71 "record files are never committed by themselves"
- :66-68 "Git", "Push after committing"
- :77, :82-85 "Allow Step"; :116, :118, :129-137 "a command line, or a Python script", "Command line", "Values given to the script, one per line", "Python version it needs", ">=3.10", "Working folder inside the project"
- :119 "(ask with a note before each run)"; :140-148 "Before a commit (cleanup the commit check needs)", "Review redo or regional write", "Not after idle runs"
- :154-166 "The app's copy of the translation files", "{folder} fits more than one folder of translation files"
- `overview.en.json:160` "package.nls file"; :235, :261 "Text names or patterns, such as brand_*", "always match the base"; :263-291 "Base variety", "Switch Base", "Convert Old Name", "Regional files", "Full copies / Only differences"
- `after_run.json:58-72` preset names ("Saropa Contacts: upload translations", "R2 bucket saropa-contacts-l10n", "lib/l10n", "assets/l10n", "Build Language Pages"); the code identifiers `after_run` and `preset` surface through these
- `afterRunSteps.ts:732` "named like the translation files (app_de.arb)"

Settings (`dashboard/strings/settings.en.json`; catalog `scripts/.shared/hub/l10n/locales/en/settings.json`)
- settings.en.json:96 "Setup check"; :118-119 "The model folder {path} exists", "Ollama is not using"; :123 "accepts connections from other machines on the network"; :131-132 "nvidia-smi was not found"; :138-142 "model folder variable", "leftover model folder setting", "memory fallback setting"; :186-189 "environment variables"; :217 "OLLAMA_MODELS"; :278, :299 "The Saropa Translate tool files", "started from an AI agent's terminal"; :279-314 "Background helper" (about 20 strings); :36 "Translation jobs queued for overnight"
- settings.json:94, :100 "Default languages for new projects", "Glossary: fixed translations"; :122, :202, :204 "Translation memory folder", "Translation memory file", "Share translation memory through" (the exact term TM); :123, :205 "A git folder where translation memory is exported"; :207 "service access codes from environment variables", "encrypted store"; :208 "What assistants in VS Code may do"; :89 "Share broken texts with other Saropa extensions"; :75 "Include the project settings check"; :262 "Texts that keep US spelling"; :169 "Placeholder handling"; :96-98 "Engine tuning", "Seed", "Temperature", "Context size"

Projects (`dashboard/strings/projects.en.json`)
- :3, :12, :15 "Background runs"; :14 "Translate when the PC is idle"; :38 "Python is not installed"; :40 "The Saropa Translate tool files are not on this PC"

Compare Models (`dashboard/strings/benchmark.en.json`)
- :117, :168-172, :187 "llama.cpp is needed", "Install llama.cpp", "Update llama.cpp", "Needs llama.cpp first", "program"
- :170, :192, :5 "{count} requests will be sent to the models" (request)
- :66-67 "Damaged plural forms", "Instructions copied into translations"; :62 "Meaning is worse than the earlier model in {value}"
- :12, :50 "Judging sheets"; :52 "Ratings filled in"; :16 "Show Scores on Engine"; :33 "Quality checks"
- :114 "Texts"; :170 "Other settings"; :175 "Try one model against the one in use"
- Developer only: "Placeholder modes", "Answer forms", "Parts to run", "Requests at once", "Round", "Standard", "Full-set method for {id}", "Sample requests in the preview", "Model server port", "Memory window"
- Model names "Hy-MT2", "Index-Translate", "TranslateGemma"; tooltip shows the raw tag (`benchmark.js:181`)
- `benchParts.js` "OLLAMA_NUM_PARALLEL", "Windows variable"

Sidebar, status bar, palette
- `sidebarModel.ts` gear labels: "Include the project settings check", "Count warnings as problems", "Show tool developer functions", "Open the tool's data folder", "Set the translation tool location", "Check the engine"
- `statusMenu.ts`: "helper", "waiting ({reason})", "Saropa: idle", "Model: {model}", "a job", "the queue"; L118 "Git lock left over. If git is not running, delete .git/index.lock."; L101 "agent access"; L43 "Stop Background Helper"
- `package.json` command titles: "Show findings" (B: finding), "Fix a setup item", "Run a job now", "Pause a job", "Resume a job", "Cancel a job", "Set a job's priority", "Move a job in the queue", "Review agent proposals", "Open Captured Log", "Open last repair log"
- Legacy dashboard `dashboard/strings.en.json:254-264`: "Findings", "Key scan", "Quality levels", "Configuration", "Jobs and alerts", "PC profile" (B)

Terms the owner named, and where they surface
- after_run / after-run: the Languages card (`languages.js` `afterRunPart` :707), `afterRunSteps.ts`, preset names in `after_run.json`. The user-visible label is "After translation finishes"; "preset" appears as the choice of templates (P=2) offered there.
- preset, resource, provenance: not found as visible strings in the bundles read. Provenance is rendered as "made by" (compliant). Review's "Made by an old engine" and Reports' "Records of approvals and of which engine made each text" (`finish.en.json:37`) describe it without the term.
- TM: "translation memory" appears in Settings only (`settings.json:122, 202, 204, 123, 205`) and by description in Problems (:125-127).
- DNT: surfaces as "Names kept in English" and "Words to keep in English" (Languages, Settings); no "DNT" string found.

## 7. Cross-screen defects to fix first

1. One word for broken across Problems, Issues, Overview rows and Reports.
2. Remove "Refresh List" and the 4 "Check Again" buttons (guide 7.1).
3. Remove nested folds (Engine larger-model, Languages reuse, Reports README) and depth 8 areas (guide 5.3).
4. Stop listing logs in Reports; Logs owns them.
5. Merge Issues text-issues into Problems.
6. Move non-task cards off task tabs: Commit guard and Git choices, Reports README and release rules, Languages automation, Settings machine facts.
7. Stop showing each count more than once per tab.
8. Cut job started and progress notifications; cut the 6 job-queue palette commands and the same 6 status-menu entries.

## 8. Limits of this audit

- Counts are from code, not screenshots (`scripts/build.py screens` was not run). Treat as plus or minus 2.
- Not read line by line: `translate.ts`, `translateVarieties.ts`, `translateHolding.ts`, `review.ts`, `reviewModel.ts`, `reviewFilters.ts`, `textDiff.ts`, `commitCheck.ts`, `problems.js` `rowContent` (2069-2250), `kit.chips` internals (`kit.js:497`). Their user-visible literals beyond the string bundles are unverified.
- Engine's Speed test section is drawn by `benchParts.js`; only its header is counted.
- Model-list sizes, preset counts, service counts and Past-reports row cap are unverified.
- Unverified: whether warnings inside Languages' `regionalPart` and `makeChoices` each have a fix button; Settings' "assistants act on their own" note has no fix button (guide 7.11 defect).
