# New-user walk: Engine, Translate, Overview, Problems, Issues, Reports, Projects

Date: 2026-12-04. Method: each screen read as a first-time user from its source (`dashboard/js/screens/tabs/<tab>.js`,
`dashboard/strings/<tab>.en.json`, `extension/src/screens/tabs/<tab>.ts`) and its fixtures
(`extension/test/fixtures/screens/`). For every state: what the screen is, the next step (one primary), what each
button does, and every warning with its fix (style guide 7.11). Nothing was viewed in a VS Code window; no theme
screenshots (owner ruling). The Review keyboard focus fix was checked in headless Edge and Chrome (last section).

Rules checked: `docs/UI_STYLE_GUIDE.md`, `docs/analysis/ui_reorganization_plan.md` (sections 4, 5, 6).

## What was broken or confusing, and what changed

### Setup > Engine

| Found | Change |
|---|---|
| "Open Review" opened Overview (no target sent) | Opens Review |
| Service keys "Check failed" row re-checked the engine, not the keys, and kept "Checking..." | Re-reads the keys; own failed line |
| Failed check with no earlier result said "The last good result is below" | Variant without it; Try Again in the card |
| No folder open: headline offered Choose Languages | Open Folder is the primary |
| Blocking step with no next step (model too big, files missing, Ollama stopped without a command): no primary | The step's own fix is the headline primary |
| Optional upgrade replaced Choose Languages as primary when ready | Choose Languages stays primary; upgrade is secondary |
| "Download" headline without name or size | "Download {version}, {size}"; rows "Download, {size}" |
| Pinned-model fix sentence drawn as a command to copy | Plain sentence, says to restart VS Code, Copy Variable Name |
| Scroll and VS Code command buttons stayed spinning | Not busy on click |
| Remove from a model row asked inside a closed fold | Asks in Models |
| Copy Download Command gave no feedback | "Copied", or a selectable command |
| Closed sign-in line ignored a failed last start | Shows the failed start |
| Closed "Change Folder" only opened the fold | "Show Folder Steps" |
| Outcome with its own fix followed by a second retry line; "open the log" with no log | One line; log named only when written |
| Two buttons for one act on a refused folder | Only Choose Another Folder |
| Store Service Key with an empty field did nothing visible | "Paste the service key first." |
| Banned word "scan" ("Scanned", "Scanning") | "Checked", "Looking for unused Ollama files"; guard test catches the forms |
| "Recheck" and "Re-check" both used | "Check Again" |

### Translate > Translate

| Found | Change |
|---|---|
| "Change in Projects" was dead (cross-screen tab switch dropped) | Opens Setup > Projects |
| "Open Overview once" (detour to Check, tool bookkeeping words) | "Click Refresh at the top of this screen"; the line also requests the project check |
| "Press Allow Changes at the top of this tab" where no such button is | Names Allow Changes on this screen or the switch on Setup > Languages |
| Read-only project or translation off: yellow headline and sidebar with no fix | Neutral; no engine button promoted |
| Failed recount after a stopped run read "Nothing ran." | "Could not be counted" with Count Again; refusals lose the contradicting retry hint |
| Translate label ignored ticked preview texts | Counts the ticked texts |
| Regional "Translate {language}" with the engine down did nothing visible | Reason and engine fix in the regional card |
| Finished single-language run left a disabled primary | Translate All Languages is primary |
| Engine still being checked: "Finish the engine checklist first." | "The engine is being checked." |
| Paused run: Translate primary beside Resume | Resume is the primary; the confirm says a new run replaces the paused one |
| Failed count with old numbers kept Translate enabled; run slot hidden with no data | Disabled with reason, rows labeled last good check; run slot always drawn |
| First-check step text frozen; Create Regional and Update Text List re-enabled by frame updates | Fixed |
| Clean run: no primary, "Nothing to do here." beside a waiting Finish step | "See Changes in {n} Files" is primary |
| Python / tool cards: bare "Open Settings" | Sentence names the setting; "Open VS Code Settings" |
| "No language is ticked." (ticks removed) | "Nothing is left to translate in the chosen languages." |
| Labels not verb-first or vague; "Review" used for Finish | "Mark as {name}", "Review These Texts", "See Changes in {n} Files", "See Better Model", "Convert Old Name" |
| "Adapt with the Model" twice in one card; "Regional English" for varieties | Once; right name |
| "1 languages", "1 chosen texts" | Plural forms |
| Better model offer drawn yellow | Neutral |
| Engine unreadable: only Open Engine | Check Again added |

### Check > Overview

| Found | Change |
|---|---|
| Headline primary dropped whenever the closed "finish" card existed | Always drawn |
| Clean-state primary opened Reports (commit check moved) | "Open Finish: Commit Check" opens Translate > Finish |
| "Review Waiting Texts" lost the language | Review opens the group holding most of that language's texts (no language filter exists; see open items) |
| Read-only rows red with nothing to press | Neutral, edit-by-hand sentence on the closed row |
| Rows with only doubtful texts had no fix while closed; "Needs review" word | "Show {n} Doubtful Texts"; word "May be wrong" |
| Notes "Add to Settings" result went to an undrawn slot | Shown in the notes card |
| No save bar on the no-files screen | Added (also on a failed first check) |
| Translation runs off: Translate primary and warning | Neither |
| Python / tool cards opened all Settings | Sentence names the setting; "Change Python Path", "Change Tool Location" |
| Failure card without retry | Check Again |
| Two primaries while a question is open | Headline button gray during a question |
| Finish-card button left the tab without saying so | "Open Translate: {n} Texts" |
| Notes sentence 24 words, named a file not shown | Split; variant without a file |
| Partly refused fixes: no next step | Open Problems |
| "Check again" where the check reruns by itself | Reworded |
| "Clean Up Bad Translations" in a row acted on every language; "Convert", "Keep", "Add" | "Remove All Bad Translations", "Convert Old Name", "Keep Current Base", "Add Entries" |
| "In use" pill (Setup > Languages) | Muted text |
| Two English file sets: "Use This File" on one row only | On both rows |

### Check > Problems

| Found | Change |
|---|---|
| Suggestions could be accepted unseen (closed row Accept; Show as List ticked closed rows) | Closed row leads with "Read Suggestion"; ticking opens the card |
| Under the Unused chip: no bulk action, "Edit each text" with no Edit | Gray "Remove {n} Unused Texts"; line only when rows have Edit |
| Clear Filters dead when only known rows were hidden | Shows known problems; chip x named |
| Held, code-only or maybe-used rows alone: yellow "Some texts are unused" | Own headlines with "Edit the First of {n}" / "Open the First of {n}"; maybe-used neutral |
| Raw tool codes on compact rows | Plain kind text |
| Walk-through hid a text's second problem | Every row of the text drawn |
| Fix had no explanation in the grouped list | Tooltip and accessible name; line in the card |
| Several blue buttons ("Check Again", block primary during a question, Fix Plural Texts, Save, Allow Changes) | "Read List Again" gray; others gray while the block holds the primary |
| Failed check: empty chips and "No problems match"; Fix writes from stale rows; no retry | Body hidden; Fix and Accept off with reason; Try Again |
| Import used Review's messages; refused rows never listed | Problems wording; refused rows listed with reason and Edit |
| "Save to Project" only switched to Overview | "Save on Overview" |
| "Open Run, then Translate" (old names) | "Open Translate, then press Translate." |
| Text-in-code rows said "Not translated yet" | Line removed for those rows |
| Walk notes named "It's Fine" where absent | Note chosen from the row's buttons |
| "Not required; check them after the broken ones" twice | Once |
| "Check Meaning" offered with model runs off, no place named | Developer view with model runs only; "Check Meaning with Model"; refusal names the gear option |
| Labels over four words or without object | "Keep Text in English", "Keep Word in English", "Remove Unused Text", "See Other Languages" |
| Bulk counts used rows under a "texts" meaning | Text counts |
| Missing-language line yellow | Gray missing look |
| Remove / Remove Unused left no line | One result line naming the backup (open item: style guide 7.12) |

### Check > Issues

| Found | Change |
|---|---|
| All issues fixed or ignored: "No issues match these filters", Clear Filters did nothing | "No open issues." with Show All Issues |
| Undo line redrawn late; "Change made" stayed beside "Undone" | Undo in the redraw key; one line |
| "The button opens Translate" with no button; held texts "Fix in Problems" | Sentence without "the button"; Open Language File when translation is off; "Show in Problems" |
| Failed change: "The log says why" with no Open Log | Open Log when written; no log named otherwise |
| "Add a language on Overview" | Setup > Languages, with Open Languages |
| Empty state repeated one sentence; no "Nothing to do" | Distinct texts; "Nothing to do." |
| Undo refusal named Allow Changes "at the top of this tab" | "Allow changes to this project first, then press Undo again."; Allow Changes drawn under the Undo line |
| Fix All retry named a hidden button | "Use the issue's own button." |
| "by user" | "by a person" |
| History not read on cards opened by links; "Close the issue" | Read on every path; "Collapse the issue" |
| Developer mixed close/reopen label mismatch; yellow "No automatic check" | "Update {n} Reports"; neutral |
| Duplicate Update Issue List on a failed read | Once |
| Typed note lost on a failed save; a note could not be cleared | Draft kept until saved; empty note clears |
| No text says what an issue is | "One issue is one kind of problem in one language." |
| "Translate {n} Texts" left the tab; "Apply Fix"; "1 openings" | "Open Translate for {n}", "Change Project File", plurals |
| Update Issue List gray beside its warning | Blue action kind |

### Check > Reports

| Found | Change |
|---|---|
| README new-table preview unreachable (dead `pending`) | Closed "New table" part beside the one-click Update; impossible fixture removed |
| Not-approved refusal shown twice | Once, with Allow Changes |
| Protected folder offered Check Again (cannot clear it) | Neutral line; no_readme says to add README.md |
| Old failed runs turned the past-files list red | Neutral list |
| Green on options and file list, yellow on "Not checked" | No level; neutral |
| "Nothing would block" beside "Not ready to release" | "Passes the ticked rules" |
| Ticking a rule kept the old verdict | Options from settings; loading until the result matches |
| Blocked headline without count; list in a closed fold "below" | Count in the headline; open list under it |
| "Fix the items below" with no items | "Check again to list what blocks it." |
| Only English: "Add a language on Overview" | Choose Languages, opening Setup > Languages |
| Wrong export hint on no files; log named with no log; "after the first check" | Separate lines |
| Allow Changes without a token requested no check | Requests it |
| Report languages as raw codes | Language names |
| Primaries did not say where they go | "Fix {n} in Problems", "Open Translate for {n}", "Show {n} Unused in Problems" |
| Two "Open Report in Browser" buttons (developer) | "Export All Projects Report", "Open All Projects Report" |
| Export after a failed check said nothing | "Exports the last good check." |
| Browser did not start: no next step | "Open the report from {folder}." |

### Setup > Projects

| Found | Change |
|---|---|
| Helper down: every project read "Waiting for idle time." | One headline line "Idle runs cannot start." with Open Settings |
| Idle changes did not redraw Projects; turning a project on waited up to 30 minutes | Redrawn; the helper is asked again after a save |
| Switch flipped back then forward after a save | Saved value held until the new result |
| "The list was read again." without reading it | Requests the check |
| This window's blocked row offered Open (same folder) | "Open Languages" |
| Two identical Open buttons on a blocked row | One |
| Python or tool files missing: skeleton forever | Unavailable view with Open Engine |
| Failed recheck shown as fresh; "open the log" with no log; Try Again not busy | Last good time and label; no-log sentence; "Trying..." |
| Move Up / Down without "Saving..."; focus lost on redraw | Both fixed |
| Idle-off headline detail described idle order | Idle-off variant; none when empty |

## Warnings and their fixes after the changes

| Screen | Warning | Fix in the same card |
|---|---|---|
| Engine | Setup is not finished | Headline primary for the blocking step |
| Engine | Ollama not installed / not running / out of date / not asked | Install Ollama or Get Ollama / Start Ollama or sentence + Check Again / Update Ollama + Check Again / Check Again |
| Engine | Model not on this PC / newer build / fit not known | Download / Update / Check Again |
| Engine | Model too big (step) | Choose a Smaller Model (row neutral) |
| Engine | No folder; no translation files or only English; project check failed | Open Folder; Open Overview; Check Again |
| Engine | Engine check failed | Try Again, Open Log |
| Engine | Download refused (Ollama too old) | Update Ollama, download page, Look Again |
| Engine | Sign-in entry stale / disabled / two starters / unreadable / last start failed | Update Entry or Turn Off / sentence + switch / Turn Off / Check Again / Start Ollama or sentence |
| Engine | Service key missing / unreadable | Add or Replace Key / Check Again |
| Engine | Fixed or pinned model | Use the Table Instead / sentence + Copy Variable Name |
| Engine | Program move unfinished or refused; unused-files failure; low disk; lookup failed | Finish Recovery / fix buttons; Find Unused Ollama Files; folder steps (Show Folder Steps closed); Look Online Now |
| Translate | Texts waiting | Translate, or Allow Changes (neutral when read-only or off) |
| Translate | Changes not allowed; approval change failed | Allow Changes; Allow Changes + Open Log |
| Translate | Count failed; texts could not be counted | Count Again, Open Log or cause button; Count Again |
| Translate | Engine not ready / unreadable | Start Ollama, Open Engine, Choose a Model / Check Again |
| Translate | Low graphics memory | Sentence + Check Again |
| Translate | Broken texts on a row; held back | Fix {n} Broken Texts; Review {n} Held Back |
| Translate | Run stopped or failed | Cause button or sentence, Open Log |
| Translate | Regional waiting, notes, refused Translate, checks failed | Create Regional / Allow Changes; note buttons; Start Ollama, Open Engine, Check Again; Count Again, Open Log |
| Translate | Text list out of date | Update Flutter Text List or Allow Changes |
| Translate | Python or tool files missing; no files / only English; no folder | Sentence + Open VS Code Settings; Open Languages; Open Folder |
| Overview | Headline broken, missing, waiting, doubtful | Headline primary (neutral when read-only, or missing-only with runs off) |
| Overview | Row wrong / missing / doubtful / not in project | Repair or Allow Changes / Translate {n} Texts / Show {n} Doubtful Texts / Change Languages |
| Overview | Suggestion cards; save bar; notes | Card button or Allow Changes; Save to Project or Allow Changes; note fix, Add to Settings, Add All |
| Overview | Partly refused fixes; failed check | Open Problems; Check Again, Open Log |
| Overview | Python, tool files, no folder, no files, only English | Get Python, Change Python Path, Change Tool Location, Open Folder, Choose Translation File, Choose Languages |
| Problems | Broken / warning / missing / unused block | Step button / step button / Translate {n} Texts / Remove {n} Unused Texts |
| Problems | Held-only; code-only | Edit the First of {n}; Open the First of {n} |
| Problems | Out-of-date window; failed check; list unread | Reload Window; Try Again, Open Log; Try Again |
| Problems | Doubled plurals; bad saved translations; changes not allowed | Fix {n} Plural Texts or sentence; Remove {n} Bad Translations; Allow Changes |
| Problems | Rows with no safe fix; import refused rows | Why line + Edit (Translate Again where offered); reason + Edit |
| Issues | Top block | First issue's fix, Allow Changes or Show Issue #n |
| Issues | List not updated; failed read | Update Issue List; Update Issue List or cause button, Open Log |
| Issues | Approval needed; failed change; unsaved settings | Allow Changes; retry sentence + Open Log; Open Overview |
| Issues | Undo refused / failed | Allow Changes / tool sentence, Undo, Open Log |
| Reports | Blocked | Fix {n} in Problems, Open Translate for {n}, Show {n} Unused in Problems; Check Again with no rows |
| Reports | Check failed; file list failed | Check Again, Open Log |
| Reports | No files / only English / unavailable | Open Overview / Choose Languages / Open Folder or Go to Overview |
| Reports | README out of date / not approved / no README / other refusal | Update README Progress Table / Allow Changes / add-README sentence + Check Again / sentence + Check Again |
| Reports | Release rules would block; export notes | Open Problems + sentence; sentence naming the fix, Open Log |
| Projects | Unavailable; list read failed; idle cannot start | Open Engine; Try Again, Open Log or cause; Open Settings |
| Projects | Row changes not allowed or unreadable | Open (other project), Open Languages (this window) |
| Projects | Save refused; project did not open | Try Again, Open Log |

Neutral, not warnings: Engine model-too-big row; Translate better model; Overview read-only rows; Problems maybe-used;
Reports protected folder, "Not checked", past runs; Projects idle off, empty list, project no longer listed.

## Review keyboard focus (fix d48c948e)

Checked in headless Edge 158 and Chrome 158 over the DevTools protocol with the real `screens.html`, CSS, scripts
and strings, a stub VS Code API, and a control copy without the restore line (harness kept in
`D:/tmp/st_wt/focuscheck/`, outside the repo).

- Pass: headline rebuilt with the primary focused (counts change, or only the check time) keeps the focus on the
  primary; the control loses it to `body`, so the line is what keeps it. The fake-DOM unit test cannot catch a
  regression (it does not blur a moved node).
- Pass: an opened question keeps its own focus; focus on Refresh or a chip is not taken.
- Failed and then fixed in this change: a step's Show link lost its focus on a headline rebuild; after a question
  closed the focus landed on the panel, not on the button that asked; a second `init` drew two primaries (the kept
  headline of the old mount was reused). Show links are now made once per mount, the asking button gets the focus
  back when its question closes, and a new mount forgets the old nodes.

## Open items (not done, or unverified)

- Nothing was seen in a real VS Code window. Webview behavior differs from the headless check (iframe, CSP, Electron).
- Confirmations on reversible actions remain on Engine, Overview, Problems and Issues (plan 6b); they need tool-side
  backups and Undo, not in this pass.
- Review has no language filter, so "Review Waiting Texts" from an Overview row opens a group, not the language.
- Problems: the Remove result lines may repeat what the list already shows (style guide 7.12).
- Problems import refused rows not in the problem list get no Edit; the R-P10 import preview step is not built.
- Overview on a read-only project still offers the row Translate button and the translate primary.
- New strings are English only; existing French entries for changed keys were not updated (no translation runs).
- Translate's resumed run does not restore its row badges and item name.
