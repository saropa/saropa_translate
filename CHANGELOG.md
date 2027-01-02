# Changelog

Saropa Translate is the translation hub for Saropa projects: the VS Code extension and the `translate.py` command line find, translate and check the translation files of your projects, with a local model on this PC.

**VS Code Marketplace** — [marketplace.visualstudio.com/items?itemName=saropa.saropa-translate](https://marketplace.visualstudio.com/items?itemName=saropa.saropa-translate)

**Source** — [github.com/saropa/saropa_translate](https://github.com/saropa/saropa_translate)

**Full Release History** — [saropa.com/developers/saropa-translate/changelog](https://saropa.com/developers/saropa-translate/changelog/)

<!-- MAINTENANCE NOTES -- IMPORTANT --

    One source: this file is the only changelog written by hand, for the extension and the
    command line together. extension/CHANGELOG.md is a generated copy (git-ignored), written by
    extension/tools/changelog.js through npm's vscode:prepublish, which every vsce package and
    publish runs (build.py package and publish.py go through it). Never edit the copy.

    Links: absolute URLs only. The same text is shown from the repo root on GitHub and from
    inside the Marketplace package, where a relative link would point somewhere else.

    Format: Keep a Changelog (https://keepachangelog.com/en/1.1.0/); versioning: SemVer.

    Headings: the open section is headed "Unreleased" or "[X.Y.Z] - Unreleased" (one only; the
    pre-commit hook, build.py check and publish.py read it). A release is "[X.Y.Z] - YYYY-MM-DD",
    the heading publish.py writes. A section is published only when its git tag vX.Y.Z exists
    (git tag -l vX.Y.Z).

    Overview: every section opens with one plain-language line for users, then
    [log](https://saropa.com/developers/saropa-translate/changelog/<major>.x/#vX-Y-Z),
    the open section included. Untagged older versions with no link stay as they are.

    Groups, in this order: ### Added, ### Fixed, ### Updated, then ### Internal for changes no
    user would notice. Sections are separated by a --- line.

Published version: "version" in extension/package.json.
-->

## [0.16.5] - Unreleased

Puts non-critical buttons behind one menu per screen, makes every count add up, makes Finish the main button, adds Save Diagnostics and AI export of open texts, and stops background jobs waiting for an idle keyboard and mouse. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-16-5)

### Added

- Export for AI writes every open text to one file, and Import Filled File reads it back through the usual checks, with a backup and Undo.
- Save Diagnostics, in every screen's menu and the command palette, writes everything the tool knows to a JSON file and a shorter Markdown file, with keys and secrets replaced.
- Status shows a run's progress with the clock time it is expected to end, and lists the languages ready to ship with the reason for each of the others.
- A translation run asks again for a text that a check held back, first with a different request and then with another configured model already on the PC.
- The next VS Code window says once when closing the editor cut a translation off.
- A notice reports background jobs that ended while the window was closed.

### Fixed

- The remaining-work counts add up per language and in total, split into what Translate does (regional English included) and what it cannot do.
- Broken texts recorded as translated are taken by a run, regional English still owed or left in place no longer counts as done, and held, blocked and approved texts are shown.
- Background jobs start and pause by PC load instead of waiting for five idle minutes without keyboard or mouse input; Pause sooner still waits for idle input.
- A run keeps the likeliest language list when several files list a project's languages, and Fix and Translate settles and translates any language a list that cannot be written holds back.
- The gear beside a job held by the daily graphics card limit opens PC Settings at that setting, and Run Now is no longer offered on a held job.

### Updated

- Each screen shows its core actions, with other buttons and sections in one menu beside Refresh and extra row buttons in the row's own menu.
- Finish is the one main button on Status and Translate while every language is selected.
- Counts on Status, Translate, the language list and Reports open exactly the texts they count, and an active filter on Review shows as one line above the list.
- Explanations sit behind an (i) in their section header, and repeated information is said once per screen.
- The nightly and daily graphics card limits also offer 12, 16 and 20 hours and No limit.
- Status expands only the open project and remembers which projects are expanded or collapsed.
- The header's refresh button shows the word Refresh.

### Internal

- Each screen has a tested limit on controls, sections and controls per row.
- Added PC check steps for the graphics card limits and waiting jobs.
- Fixed two extension tests that failed off Windows and two lint errors.

---

## [0.16.4] - 2026-12-29

Groups repeated skipped-language notices in Activity, adds a Copy as JSON button and icon-only label toggle to Activity rows, links GPU daily-cap warnings to settings, and collapses extra Activity sections by default. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-16-4)

### Added

- Translate > Activity: each job row now has a JSON button (using a JSON icon rather than a copy icon) that copies the full job record as formatted JSON.
- Translate > Activity: added a "Show button labels" preference (off by default, so action buttons such as Copy JSON, Move Up, Move Down, Remove, Open Log and Copy Log/Path show as icons only).
- Translate > Activity: when a wait message reports that GPU hours are used up, a settings gear icon opens the Settings tab to adjust `daemon.daily_cap_hours`.
- Translate > Activity: Waiting, Finished today, Logs and settings files, and Also on this PC now fold with live count pills and start collapsed by default, while the active job stays expanded.

### Fixed

- Skipped-language notices (`jobSkipped`) are grouped by cause into one summary sentence listing the count and language names instead of repeating the same message once per language.
- `locale_not_registered` notices now directly instruct users to set `locale_lists` in `.saropa/translate/config.yaml` (or edit the list file named in the job's log) instead of only pointing to the log.

---

## [0.16.3] - 2026-12-28

Keeps the Try {count} Texts button disabled while a translation run is busy. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-16-3)

### Fixed

- The Try {count} Texts button on the Translate tab stays disabled while a translation run is busy, even when its section is not redrawn during a frame update.

---

## [0.16.2] - 2026-12-28

Fixes language-list detection so non-name Python metadata dictionaries no longer block all locales. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-16-2)

### Fixed

- Language-list detection ignores Python dictionaries whose values are not language names (such as validator script maps) whenever a valid language-name table is present, instead of blocking all locales.

---

## [0.16.1] - 2026-12-28

Improves release and test log diagnostics with exact test failure details, path-grouped check summaries, and consolidated triage and release digests. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-16-1)

### Added

- Activity lists waiting jobs in the order they will run, says when one goes ahead of a job that cannot start yet, and offers Move Up and Move Down only where they change that order.

### Fixed

- A button you press (Approve, Save, Remove Keys, Undo) no longer waits behind a background job that is waiting for the PC to be free.
- Waiting and held-back texts no longer turn the Review headline into a warning or a problem.
- A click, and the steps before a translation you start, no longer wait behind a background job that is waiting for an engine, this PC's readings or the graphics card.
- Run Now is offered only where it starts the job: not for a wait it cannot skip (memory, graphics card, engine), and now also for a job waiting to try again.
- A failed regional write, a failed backup included, is tried up to three times, spaced 5 and 30 minutes apart, and one Undo takes back every try.
- Clicks no longer wait behind a job waiting for Allow This Run, or behind a click waiting for the graphics card; steps after a finished translation pass too.
- An ended run's Undo comes back when a newer click that took its progress bar is removed from the line.
- A failed automatic run says so in its own card while a translation holds the progress bar, and an automatic run never takes away a Stop or Undo there; Activity lists every run under way. With no background helper, that card offers Try Again.
- An AI agent's request no longer stays "queued" after its job has ended or left the job history.
- A regional write that runs by itself no longer takes over the progress bar of a translation in progress, and a run with nothing to do puts the earlier bar back.
- Resuming a paused redo or translation when the background helper refuses or cannot start keeps the paused run, its picked texts, its counts and its Undo.
- With commit after review on, the regional files written after a translation are committed with it.
- Activity offers Run Now on any waiting job that gives a reason for waiting, and names the project of queued file changes.
- The background helper no longer queues the same regional English job over and over when a value cannot be written.
- An AI agent asking about a change whose job was removed or failed is told it did not run, not that it is still queued.
- The automatic commit has a Stop button and shows its elapsed time.
- Remove Git Lock refuses while a Git program is still running, and says what to do.
- The edge-space repair no longer puts back a space that Japanese, Chinese and other unspaced languages rightly dropped.
- A commit ended at the time limit with no file ticked or no branch checked out now says what to do.
- A commit is still reported as made when a commit-message hook rewrites its subject.
- A commit check slower than 10 minutes no longer ends every automatic commit: the project's commits then get 60 minutes, and the Commit tab says so.

### Updated

- The automatic commit makes one commit for all the languages of a run, so the project's commit check runs once.

### Internal

- Release and test logs (`publish.py`, `publish_flow.py`, `publish_log.py`, `cmd_check.py`) now record exact test failure lines, label untracked worktrees separately from tracked edits, group spelling hits by path, and print consolidated triage and release digests with the active log path.

---

## [0.16.0] - 2026-12-27

Adds a Status page with unified progress counts and a one-click Finish on Status that replaces the separate bulk fix buttons, makes Review optional and grouped, queues runs on Activity instead of refusing clicks, writes rule-based regional variants automatically without a model, and improves read-only project handling, commit checks, and collapsible screens. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-16-0)

### Added

- A Finish button on the open project's Status row: one click checks, makes regional English by rules, fixes by rule, translates what is missing, redoes broken texts once, commits only the translation files it wrote (never a push), and writes a file for an online AI (Copy for AI, Import Answers) and a report for a person. Each step and any failure shows in the row, and Finish continues where it stopped, also after a restart.
- `failed_report <project> --left` saves every text left, missing ones included, as a page for an AI and a page for a person.
- A Status page, first under Translate: one row per project with a status, one percent done, a warning count, set-aside texts, links to its settings, last log, report and AI handover file, Undo for regional English written in the background, and Progress over time (moved from the home). The percent and texts left are now one count, shown the same in the tab header, the sidebar and the status bar.
- A read-only project made so by a folder you added has a Remove protection button beside the reason; it takes effect at once and offers Undo.
- Check > Problems: **Fix All** covers every language in one click: rule fixes and unused texts removed (backup and Undo), then the local model translates the failed texts again and every missing text, then one brief for an AI coding tool holds what is left, then Check Result; it shows progress and time, has Stop, says how many texts are left and why, and each model step has Undo This Run
- The read-only sentence says why on hover (the rule or protected folder), with a link to Folder Settings when the folder was added there.
- Australian, Irish and New Zealand English (en-AU, en-IE, en-NZ) show their own flag instead of the neutral badge.

### Fixed

- After Remove protection, the result and Undo stay in the section that was clicked, and a project still covered by a second added folder says it is still read-only and names that folder.
- Removing two protecting folders one after the other keeps a separate Undo for each removal, not only for the second.
- Regional versions made by rules (English spelling variants, and es, fr, pt varieties with a base chosen) are no longer counted as texts to translate or offered to a model; they are written by themselves after translation runs and when the English texts change, with Undo, and their rows say so
- Background helper: regional English (en-GB, en-AU and the like) is now made by spelling rules with no model instead of being given to the job and set aside, and texts a finished job set aside no longer queue the same job again
- Check > Problems: opening a group of problems shows each text's English, translation and what is wrong, and a group whose texts are still being listed says so instead of opening empty
- Check > Problems: while a fix is running, the other fix buttons wait and say why instead of failing with "Another run is under way"
- Check > Problems: in **Fix All**, Stop on the run bar now stops the whole fix, a stop during the removal keeps its Undo, pressing it again keeps the earlier Undo, no failed text is skipped on a large project, and counts are never claimed when they could not be read
- Setup > Languages: **Use This File** replaces only the other English files and keeps the extension's `package.nls.json` and other entries in the project's settings
- Check > Problems: the Undo of **Fix All**'s first step also takes back what the model translated afterwards, and a paused model run that is resumed joins the model step's Undo
- Review: a text edited while a translation run writes the same file is no longer lost
- Check > Problems: repairs that rewrite a whole file (merge conflicts, duplicate texts, extra plural forms) wait for other writes instead of overwriting them
- Setup > Languages: **Use This File** no longer drops an unrelated file just because it is named `en.json`; it compares the texts
- Setup > Languages: **Use This File** names the English files it takes off the settings list and offers Undo
- A run the background helper ends at its limit says so instead of "Stopped."
- Review and the other screens no longer refuse a click with "Another run is under way on this screen": every model run and every change to a project's files joins the Activity queue, the clicked card says it was added and links to Activity, and reading a list or a backup runs at once beside it. On the web dashboard, applying a level action and removing unused keys are jobs on Activity too, and so is every change an agent makes or that is approved from an agent's proposal.
- Review on a read-only project (saropa_lints) no longer offers Allow Changes, which answered "The screen was out of date" on every click; it says the project is never changed, and shows no warning or badge count.
- Review on a read-only project also hides the actions that could only be refused, and its More tools header carries no warning; a protection check that could not run no longer calls a project read-only, and viewing every project keeps the next step for writable ones.
- On a read-only project Review offers Keep New, its group tips, row menus and backup text name no action that is hidden, and other screens show the read-only sentence as information, not as a warning or failure.
- Every screen takes read-only from the tool's own answer about the project, not from where exports go, so a read-only project with an approval on record is shown as read-only too.
- A failed Save to Project now shows its reason in the save bar while changes are still unsaved.
- A Dart package with no Flutter text (no l10n.yaml, no ARB files) no longer shows a failed Flutter text list card; an English file that is really missing is named, with a Choose English File button, and the folder or file chosen by hand is now what the check reads.
- Setup > Languages: when the project settings already name the VS Code extension's English file, it is shown as plain information (other files behind Switch to another file), with a warning only when nothing names one; the Flutter rows are drawn only for projects with Flutter text and no longer say Not found.
- This PC > Projects: a project whose settings were not yet saved into its own folder is no longer reported as unreadable by background runs; a read that does fail now says why, opens the file at fault and has Check Again.
- This PC > Projects: a project with changes not allowed has an Allow Changes button in its row, with Undo, and a protected project is shown as read-only information instead of a warning asking to allow changes that can never be allowed.
- Setup > Languages: the Save to Project bar no longer reads as part of Add New Languages, and Fixes Needed no longer says to click the refresh icon.
- Setup > Languages: the card inside Fixes Needed lines up with the rest of its section.
- Setup > Languages: a section closed by hand keeps its fix button on its header, a header fix button opens its section so its progress shows, and Fixes Needed stays after a failed check with no language listed.
- Change Languages and Open Languages buttons open the language sections even while the page is still loading, and do not reopen closed sections when Setup is opened again.
- Problems with only English: the Setup > Languages link opens the language sections, like the button beside it.
- Links and buttons that name a part of Setup > Languages open that exact section (also from a terminal or a report), and ones about after-translating steps now open After Translating.
- A header fix button opens its section everywhere, so its progress is seen; opening a section from a link no longer redraws the page or closes an open list.
- An old project data row marked as a warning always says what to do.
- This PC > Projects: the warning about idle runs that cannot start, and the settings list, now use the switch's name, "Background".
- The project checks (hardcoded text, public hosts) and the progress history now read a project's settings kept in the tool's own folder, as every command does.
- Commit check: only texts your commit changes can stop it (older problems stay listed in Problems), an "https://" joined to a German word is no longer read as a link, Japanese and Chinese joiners may drop the English space, and runs and Fix All now repair lost edge spaces and "=1" plural texts that were shown for 0, with Undo.
- Commit no longer gives up after 20 seconds while the project's commit checks run: it shows the time taken with Stop Commit, leaves no Git lock behind, and says what happened with its button.
- Translate > Commit: a working commit, merge or publish check shows as healthy, and removing it is inside a closed Details section that says what removal would allow.
- Regional versions of texts written by a person in an older variety are now made without waiting for a review.
- Translate > Activity always lists where the run logs, the error log, the helper's logs, the project list and the shared settings are, each openable with Copy Path, even with nothing running; a running program that writes a log now has Open Log.
- On a read-only project the Commit tab offers no ticks, commit, push or commit and publish checks, and old-data import shows its refusal as information with no Import Corrections button.
- Failures and dead clicks now say what happened in the card clicked: a Fix All step that fails is no longer shown as done, an error during another run is shown, rows stop spinning when a selection cannot be saved, out-of-date buttons say nothing ran, and `status progress` and `handover list` answer in seconds on a large project.
- After removing a Git lock file, the automatic commit that waited on it is tried again.
- Commit Again and the automatic commit no longer collide: a click made while an automatic commit is being prepared no longer leaves that commit marked as failed.
- A commit stopped after Git had already made it is reported as made when its message has two or more lines.
- The empty line for a failed click no longer sits in every screen, where it could be taken for the run bar.
- Translate > Activity: a waiting job no longer says it waits for a go-ahead the helper never asks for; it says why it has not started and who added it, offers Run Now where that skips a wait for an idle PC, offers Remove instead of Pause and Cancel, and shows move buttons only where they move something.

### Updated

- Finish is now the only bulk fix button: Fix All, Fix N Problems, Fix by rule on a cause or a selection, Fix This Language, Remove Bad Translations, Fix Plural Texts, the Repairs needed buttons and Queue for Next Run are gone, and each place links to Finish; Finish now also removes duplicate texts and fixes plural texts, and can work on one language. Single-text fixes stay.
- The tool adds nothing to VS Code's Problems tab unless turned on: `saropaTranslate.problemsPanel.level` is now Off by default (a saved choice is kept).
- `plural_forms` and `failed_report --left` accept `--locale` to work on one language.
- Translate > Commit is grouped into collapsible sections, each with its count or state on the header; sections that need action start open, the rest closed, and your open or closed choice is kept.
- This PC > Projects cards are shorter: the "Background runs" switch is now "Background" with a tooltip and no On/Off word, "Open in New Window" is now "Open Project", and the "Waiting for the PC to be idle." line is gone (the tab says it once).
- Setup > Languages is shorter: **Selected Languages** (with a count), **Add New Languages** and **Fixes Needed** are closed sections that stay open once used, the Save to Project bar stays in view, a fix button sits at the top of its card, and Change Languages buttons elsewhere open the right section.
- Check > Problems: the Brief for AI Tool blocks are folded under **Briefs by group**, with their count
- Review is optional everywhere: the automatic commit (now shown at the top of the Commit tab) runs after each translation run without waiting for it, and no count, warning or notification asks for a review.
- Review is grouped: one closed line per language, held-back and newer-check texts split by what is wrong with a Redo on each line, texts shown only when a line is opened, and Show More in place of the texts that were not listed.

### Internal

- Tests no longer depend on the PC's GPU lock or on write runs other test files leave open.
- A test fails when a link to a section of a screen names a section that screen does not have.
---

## [0.15.0] - 2026-12-23

Shows the active translation model and picker at the top of a folded Models tab, and fixes the commit check after updates, slow project checks that lost progress at the time limit, background job notifications and paused-run counts, and edge cases in Try, Compare Models and Add Results to Models. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-15-0)

### Fixed

- The project check, the failed translations report and the AI brief list no longer start from nothing each time on a large project: every finding is saved to the validator record at least every few seconds as texts are judged (emptied when validator code changes, and refreshed on brand-list changes) so a check stopped at its time limit continues where it left off on the next run, and the repeated-word loop check skips its backtracking pattern on texts where no word recurs within three words. The first check after an update can still pass the 10-minute limit once.
- The commit check no longer stops every commit because it reads an old record of where the tool is: an out-of-date check is rewritten when the extension starts (`guard <folder> refresh`, only when a newer version changes behavior and changes are allowed, never touching foreign or absent hooks), records naming removed files are skipped, `guard status` and the Finish card report an out-of-date check or missing tool record with **Repair Commit Check**, `guard install` writes a per-user record when a committed hook cannot reach the active data folder, and a refused commit names the record it read and the exact repair command.
- The finished or failed notification for a background job, the "In between, this ran in this window" notice and the background helper's alerts no longer show an unfilled `{project}`, empty parentheses or `0 of 0`: a translation names its project (or "Translate everything"), leaves out the language parentheses when there are none and reads the real counts across every translate and redo kind, a run with nothing to translate or a finished non-translation job shows no translation notification, and a failed non-translation job names what failed, why and that the log has every step.
- A translate or redo job paused and resumed in the background now totals the counts of every part, including when Resume is pressed before the paused part finishes closing and when the last part had nothing left to translate, so the finish notification, the window's finish notice and the result card no longer undercount or go missing.
- A model whose memory need is not known, such as Hy-MT3-7B, is no longer reported as needing more graphics card memory than the PC has.
- A comparison in which every model gets the same result now shows one neutral line saying no difference was found (because the test only finds broken output) and links to the judging sheets, instead of showing a green OK, a replacement offer per model and an all-zero comparison table outside details.
- The Models tab no longer says "No other model is downloaded" when other models are on disk, no longer tells an undownloaded model row to "Tick Compare on this row" (it now says to download the model first, with **Download**), keeps a fix button on the missing larger-model warning, and no longer says "in use" twice on an open model row.
- `run --per-language N` no longer sends more than N texts in a language: texts held from an earlier run and sent after all now count against the cap, so a run without `--preview` writes no more than was asked for.
- A **Try** refused because another run holds the graphics card no longer replaces the earlier result with every language marked as stopped.
- **Compare with** the model in use now asks and counts with the number of sample texts really sent: one language gets 60 texts at most, not 100.
- A language cut off by a stopped Try now says how to run it again.
- Messages that named screens under Setup now name the real ones under This PC (Engine, Models, PC Settings, Background Helper, Projects), and their links open them.
- Pressing **Add Results to Models** no longer removes the Undo of the previous import when nothing is new, the preview fails or the prompt is declined: each import writes its own record of added rows so a failed store cannot corrupt the earlier Undo, and pressing Undo clears any "already on the Models page" note from the card.
- `engines trial` without the go-ahead is now refused before it asks the model server anything, also when the models to compare are not named.

### Updated

- The Models tab now starts with **Translating with: {model}** in heading-size text (read from the setting translation uses, noting any project override or offering the fix when no downloaded model is ready), paired with a **Change model** selector for downloaded usable models and inline **Go Back** Undo; the model in use stands first in the list with an accented **In use** tag.
- The Models tab groups every model into one collapsed section (merging aliases by model ID, keeping open sections across refreshes, fitting narrow panels without sideways scrolling, and moving "Size unknown" inside the expanded view) holding its downloads, sizes, fit and speed check, rating, comparison result, license and actions, and folds all comparison, full-size and judging-sheet tools below the list into one collapsed **Test for broken output** section (replacing "Which model should translate?", staying visible while a test runs, and opening when linked).
- Ratings show one line per language (such as `German: 10/10 (40 of 40 texts)`) and call a full score "no broken output"; repeated counts, memory windows, whitespace-repair notes and measured dates moved into closed details.

### Internal

- Fixed three failing publish tests: `audit` no longer crashes on a report without a project list, and two tests now match the two-ask English-copy rule and the free-memory model pick.
- Validator memo (`hub/validate/memo.py`): `FullMemo` stores both hard and soft findings in a `full` table alongside `hard`, flushes every 20,000 rows or 5 seconds with a 64 MB SQLite page cache so random-hash inserts avoid disk read storms, refreshes cached context keys on `brand_list.generation` or after 1 second (`test_validate_memo.py`), and archives the verified package-step report for `engines.density`, `engines.screen` and `style.guards` (`b097cb53`).
- Tests now prove that a Try leaves the project, cache folder, measured model sizes, default settings folder and rating store unchanged on pass, fail, refused load and stop, and that `run`, `run --preview`, `engines trial` (with or without model tags), `bench_run` and `bench_speed` are refused without the go-ahead before contacting any model server.

---

## [0.14.0] - 2026-12-23

Adds Try 5 Texts across every project language, gives every model test on Models one clear name, adds headless helper commands and `--json` output across the command line, and fixes stalled checks, false script findings and blocked helper queues. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-14-0)

### Added

- **Try {count} Texts** on Translate (in This run) and on Models translates 5 or 20 texts in every language of the project and reports per language whether it works, with the next step and a link to **Check Meaning in Problems** (the checks find broken output, not wrong meaning); nothing is saved, and the Try controls stay disabled while a run is active (command: `try <project>`).
- **Compare Models** with this project's texts can do **All languages** at once (the default): a few texts of each, shown per language; the command line has `run --per-language N`.
- **Compare with** the model in use now stands under Compare Models, with a choice of 20, 50 or 100 sample texts and of languages.
- Command line: `daemon jobs` (list, show, pause, resume, cancel, kill, set-priority, run-now, reorder, cancel-stuck, cancel-idle, resume-line), `daemon logs` (list, show a job's log, helper record) and `daemon proposals` (list, accept, reject) drive the running helper headless with `--json`, stable exit codes and no prompts; actions that end a job or proposal for good need `--yes`.
- Command line: every `translate.py` subcommand and every `daemon` command now takes `--json` and prints one document on stdout (`ok`, `command`, `exit_code`, `data`, `error` with what, why, fix and absolute paths) while the text for people goes to stderr; commands that already had their own `--json` keep their shape, and one exit-code table (0 ok, 1 refused, 2 usage, 3 already running, 4 no helper, 5 not found, 6 needs --yes, 7 no go-ahead) is shared by all of them.
- Every Open Log, Open Report, Open File and Open Folder button on the screens, in the notifications and in the sidebar menus now has an icon-only Copy Path button joined to it that puts the same absolute path on the clipboard, swaps its icon to a check and says "Copied" to screen readers (or the card's own line when the click redraws it).
- Problems tab: Keep All as They Are on the English-left, unreadable and short-label groups (one language or all) keeps every listed text as it is in one click, with Undo in the same card and no dialog; the CLI is `findings accept --all --kind english_left|garbage|short_label`.
- The "ARB files with CRLF line endings" finding now has a Normalize Line Endings button on the Issues screen: one click rewrites every CRLF ARB file it counts with LF (byte order mark and all other bytes kept), keeps a backup, shows Undo in the same card, and reports the file count with a link to each file.

### Fixed

- Models keeps the Try card when the comparison data cannot be read or is still being read, and after **Stop** a Try shows the texts of the languages that finished instead of their verdicts alone.
- An unrated model on Models now keeps **Go to Compare Models** in its row menu (moving to the button that rates it) instead of repeating a Compare link inline on the row, keeping the list within six controls.
- Hardened identical-English acceptance: short real words ("Add", "Yes") now need the two-ask rule (Latin script only), an accepted echo is saved only after the write gate passes, and the echo store is read once per run instead of once per string.
- A text made only of placeholders and unit symbols, such as "{count} ms", is no longer held as an English copy; a translation that matches the English and was accepted is no longer lost (and held on the next run) when a run stops before writing it; and a sentence of a longer text is no longer left in English just because that sentence has fewer than three words.
- Fixed the busy-build and PC-in-use waits ending early or showing the wrong time: the cap now needs the block to span the whole window, the wait text names the saved cap and idle time, and a project folder named like a build or test folder no longer counts as a build.
- `--json` now keeps stdout to exactly one JSON document even when piped to a closed program, run with no stdout, or buffered: output from child processes and raw writes to file descriptor 1 go to stderr, `daemon serve --json` prints its envelope as soon as the helper is up (then exits with the helper's code), the log tail no longer drops a line at a read-chunk boundary, and a lost document exits without an error dump with a code that tells the result.
- The Models tab no longer lists a llama.cpp model that is not downloaded under "Downloaded" (it counted as downloaded whenever the program was ready; now at least one size must be on disk), and each size row reads "UD-IQ4_XS (Best)" with a "18.8 GB memory" pill, a single warning marker whose tooltip says what to do when memory is short, and no "Not downloaded" text beside its Download button.
- A size row's slow-memory warning on the Models tab now shows its fix in the row: a "Use a smaller size" button for the largest smaller size on this PC that fits the free memory, or, when none does but a smaller size that fits is not downloaded yet, a "Download a smaller size" button that names the size and its download size (it only offers the download, never starts one), or a plain sentence with Check Again when nothing smaller fits; the tooltip keeps only the numbers.
- The pre-commit guards no longer crash with a missing-file error when a commit is made from a linked git worktree; they export the staged files the same way as in the main checkout.
- The helper no longer holds jobs behind `python.exe`, `py.exe` or a busy-looking PC for ever, and no longer stops a running job at 7.8 GB free: a build or PC-in-use wait now ends by itself after 5 minutes even when the readings flip, Run Now skips both waits, a started job pauses only below 5 GB free (60% of the start threshold), and each wait says what it waits for and how to clear it.
- The helper's job queue no longer waits for every `node.exe` on the PC: only real builds, tests and publishes (`tsc`, `vsce`, `jest`, `webpack`'s command line, `npm publish --tag dev`, `npm run build -w`, `jest -w 4`, tools started after `node --require` and similar) count, Claude Code, language servers and watchers (`jest --watchAll`, `npm run watch:ts`, `run dev:server`, `esbuild --watch=forever`) are ignored, the wait names the process and how to clear it, and a busy block ends by itself after 5 minutes.
- Make Judging Sheets no longer writes an empty or English-less sheet and calls it ready: a comparison with no finished answers, only empty answers, or run with a different test set now stops with a plain message (what is missing, a link to This PC > Models to run or pick it), and empty answers are left off the sheet.
- The Models tab's Go Back button now has a sentence above it saying which model is the default now, that Make Default changed it from the earlier one, and what Go Back does, instead of the bare "Go Back to Qwen 3.5, 9B".
- The Models tab now shows a rating on the larger model's card too (its Ollama row skipped it, so the main model never showed a rating); a model with none says to tick Compare on one of its sizes and press Compare.
- Models tab: a model on this PC that fits the graphics card now has a visible Use This Model button on its row (the choice was only in the hidden "..." menu, so clicking a model chose nothing), and the Translate screen's "choose a smaller model" lines link to the Models tab where it is chosen.
- Models: Use This Model and Make Default on a model row now say "Default is now ..." with Undo in the row's own card (the model table or the larger model's card); before, the notice appeared only at the top of the page, far from the button, so the click looked like it did nothing.
- Models: pressing Compare no longer ends in "could not be counted" while a translation or another model run is going; the request count loads no model, so it is no longer treated as a second model run.
- The automatic model pick and the newer-model offer now fit a model to the card memory a load can really get (total minus the desktop's 1 GB and the 0.5 GB load headroom) instead of the card's total, so a model the load would refuse as too big is no longer recommended.
- The Problems window no longer floods with about 20,000 false "wrong script" findings: Greek, Bulgarian and Tamil were checked as Latin-script languages, so every correct text was flagged; they are now judged by their own script. Each file also lists at most 25 entries (most severe first) with identical entries merged, and the rest become one entry that names the causes by rule and points to the Problems screen to review and fix them together.
- The helper no longer prints a `ConnectionAbortedError` traceback in its log when a dashboard tab closes or reloads mid-response; the response is dropped quietly and the server keeps running.
- Finished jobs in Activity no longer print a detail line that only repeats the status chip (such as "finished" under Done); real detail like a failure's cause still shows.
- The Done, Failed and other status chips in Activity rows now sit on the same center line as the title and "Started by" words instead of raised like a superscript, and Open Log and the other row controls sit on the same line trailing the row (wrapping below in a narrow sidebar).
- Activity now says what to do for its warnings: a failed job with no log says to start it again from its screen, and the memory states "refused", "writes stopped" and "failed" carry a sentence and an Open Background Helper button; a stopped run bar is plain information, a failed run bar with no fix or log says to press the same button again, and a too-long Issues note says to shorten it and press Save Note again.
- The Activity memory-database repair lines now name the file (`tm.sqlite`), say the service changed nothing, and say to put a good copy back in the folder it was in, instead of pointing at the data folder (the database can live in another folder).
- A failed project check is now explained in the Files card itself (what failed, why, Open Log, Check Again) instead of pointing at the Translate tab, and failure logs now carry the command, folder, child process id, exit code or signal, duration, last progress step and last 20 stderr lines, with time zones on every stamp, repeats summarized as "x N (first, last)", job logs that keep one progress line every 2 seconds, and the helper's start and end lines naming both process ids.
- A stopped project check now says what failed, why and what to do (no more translation-run wording or "Press the button again"), the Failed texts and AI brief cards show their own reason once instead of "could not be made: <same sentence>" and say "Try Again" instead of "Refresh", and Open Log, Copy Path and Try Again stay together on one row.
- The Problems tab and the VS Code Problems panel now list the same findings after a failed check (both show the last good rows, or both are empty), the card says the rows are from an earlier check, and one note on the English file reads "These problems are from the check at 3:41 PM, 12 minutes ago" and opens the Problems screen, where Try Again is.
- Translate runs no longer park nearly every string whose answer equals the English: invariant texts (`x{multiplier}`, codes) and listed brands are accepted, a word or two in a Latin-script language (Standard, Messenger, Alex Morgan) is accepted when two separate asks return it and is remembered in `echoes.jsonl` so later runs and the write gate do not ask again, sentences and non-Latin languages still park, and a "format" park now names its failing problem in the park row and the job note.
- The plural-forms scan of a big project (contacts, 33 files) no longer asks the disk for the brand list on every one of 28,000 texts (it asks once a second, about 2.4 times faster, while an in-process brand-list change is still seen by the very next parse), gives each file 30 seconds in its own worker without failing the whole check on timeout, leaves at most 3 stuck file readers running before listing the rest as "Not checked" with Open File and Try Again, and shows per-text reading progress while it works.
- Fullwidth punctuation (the CJK comma, brackets and full stop), fullwidth letters and digits, and a fullwidth colon between digits (`10：30` to `:` with no space) in non-CJK translations are now found by the new `script.fullwidth_punct` check and repaired by `normalize_fullwidth_punct` with backup and Undo, clearing the 18 values in the Bengali, Bulgarian, Greek and Hindi catalogs that blocked the commit hook; the key scan also reads `_t(` calls.
- Messages that point to another screen, section ("above", "below", "the Ollama step", a menu path), project, file or log now carry a real link to that place across screens, notifications, tooltips, Problems-panel entries, finish-details rows and Python terminal/report output; `vscode://saropa.saropa-translate/openScreen/<id>` and `/openLastLog` open in the extension, and "Open the log" in error toasts and failure cards opens that failure's own log rather than the newest one.
- Keep All now copies `protected.jsonl` into a run backup before writing (the same whole-file backup the manifest write uses) and returns its `backup_run`, so `restore <project> --run ID --apply` can put the file back; if the copy cannot be made nothing is kept and the card says why.
- The pre-commit locale gate now scans only the catalogs staged in the commit (`check_locale_garbage.py --files`), so an old finding in a file the commit never touched no longer blocks unrelated commits.
- Copy Path no longer shows "Copied" when no message reached the extension, a second click no longer has its check mark reset early by the first click's timer, each Copy Path button names the file it copies for screen readers, and Copy Path beside Open Folder in Logs now says in its card when no log was chosen.
- ARB files are now always written with LF line endings: the ARB writer no longer keeps CRLF from an existing file or English template, the tool's JSON writer no longer adds CRLF on Windows, and a new `arb.crlf_line_endings` check lists CRLF ARB files per folder with the fix beside it.
- Check failures and failed commands' JSON `what` lines no longer show an exit code in the user-facing sentence ("its command failed" with the log linked; the number stays in `exit_code` and the check log reads "stopped with an error (code N)"), and the daemon `--json` option help says "with the reason" instead of "with the exit code".
- "The Saropa Translate tool files are not on this PC." on Review, a paused run's bar and a refused Start Ollama now has a Choose Tool Folder button in the same card (it opens the folder picker; nothing is installed).
- The Review notice "Runs are off while the screens show sample data" (and the paused bar and run bar) now says what to do and where: close the window and open the editor again without the `SAROPA_SCREEN_FIXTURE` environment variable.
- `engines --help` shows a sentence for `data-root` instead of the raw key `engines.data_root.help`.

### Updated

- The model tests have one name each: **Compare Models**, **Compare with** (the model in use), **Rate Models in Every Language** (in Advanced), **Time Settings**, **Time One at a Time**, **Count Requests**, **Check This Model** (under **Fit and speed on this PC**) and **Rate meaning yourself**; the sections are **Speed** and **Fit and speed on this PC**, and command titles, tooltips and walkthrough text now use the Models screen names instead of Engine.
- **Show Scores on Engine** and **Add Ratings to Models** are now one button, **Add Results to Models**, with one preview and one Undo covering both result files (measured scores and check ratings) all-or-nothing.
- Round 1 check ratings imported for `qwen3.5:9b`, `Index-Translate-9B` and `Hy-MT3-7B`.
- `docs/ENGINES_CLI.md` is now `docs/CLI_REFERENCE.md` and covers the whole command line: the `saropa-cli.v1` `--json` envelope and exit-code table, `daemon jobs|logs|proposals`, extension commands with a CLI equivalent, remote-operation facts, the benchmark commands and a "Testing it" section of commands that need no model and no helper.
- `publish.py` now installs `extension/node_modules` itself before the checks, tests and package when it is missing, empty, older than `package.json` or `package-lock.json`, or lacks `tsc` or `vsce`: `npm ci` with a lock file, else `npm install`, skipped when current, and a failure says what failed, why and what to do with the folder and log as links.
- Actions in rows, group headers, the header status line, the run bar and the Translate folder-opener line, along with file openers in rows and adjacent links on Overview, Problems, Review, Issues, Languages and Website, are now quiet or gray buttons with an icon, foreground text and a toolbar hover fill instead of link-colored words or gray boxed buttons; prose links, lone navigation links and Show/Hide toggles stay links.
- Copy Path is now an icon-only button on every screen, including the Problems report paths that still showed a text label; its name moved into the tooltip and screen-reader label, and the check or cross icon still says whether the path was copied.

### Internal

- `models quality-import` takes several files as one all-or-nothing import and `--added FILE` records what it added for `quality-undo`; `engines status` carries `trial_locales`.
- The package step (`build.py package`, so publish too) and `build.py test` (so publish's Tests only too) regenerate the extension's English string bundle before the extension tests and say whether it was current or refreshed; publish commits it with the release files, so a stale bundle no longer stops a release.
- The runs of one Compare Models confirm moved into their own `stepped()` function, which the multi-step guard test requires; behavior is unchanged.
- The pre-commit hook and `build.py check` now run the fast static guards that used to fail only at publish (direct catalog write, drive path in shipped code, literal language list, report text, command and README tables, config resources, settings fixture, contract fixtures, CHANGELOG text) through `scripts/.shared/hooks/static_guards.py`, judging the staged index rather than the working folder and staging mechanical self-repairs as their own hunk with a backup and `--undo` (`test_static_guards.py`).
- The style guard now expects row actions to use the foreground color and toolbar hover (documented in style guide 5.2) and fails any screen file that builds its own Copy Path control instead of using `kit.button({ copyPath: true })` or `kit.fixButton({ isPath: true })`; `screens.kit` pins the check/cross swap and `screens.host` pins the missing-tool fix and link markup.
- Engine trials queued in the background helper no longer fail with `unrecognized arguments: --i-said-run-it`; the flag now goes only to the two commands that declare it (Compare Models and the speed test), and a test parses every job kind's arguments with the real command parser.
- Project checks no longer hit the 10-minute limit over and over: the project, failed-texts, handover and review checks now run one at a time instead of up to nine together, a check that times out writes "Last step reached" to its log and waits 5 minutes (doubling to an hour) before focus, timers or file changes start it again while Refresh still runs it at once, and the unused-text scan counts repeated places in constant time with a progress line per resource.
- The preview of the ARB line-ending fix lists each file without a made-up "line 1" (`issues-fix.v1` `line` is `null`), the Issues tab list of translation-writing fixes is generated from `setting_fixes.TRANSLATION_FILE_FIXES` (`translationFileFixes.generated.ts`, checked and regenerated by `build.py check`), and tests pin the write gate on protected/unregistered projects.
- New tests cover Keep All (`test_keep_all_kind.py`), the brand-list stamp window, check watchdog and failure reasons (`checks.watchdog`, `checks.failure_reason`), the plural-forms per-file time bound and skipped files (`test_plural_forms_budget.py`), and held-entry ages (`problemsPanel.test`, `problems.controller.test`).

---

## [0.13.0] - 2026-12-21

Models now carry a check rating out of 10 per language, Compare Models judges a model against the current default on the same strings, and the helper and the logs say what they wait for and why. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-13-0)

### Added

- Check rating (n/10) per model and per language: Setup > Engine and Setup > Models rows show the overall rating with an (i) holding the fixed sentence and a fold of per-language ratings and plain-words notes; a model or language with under 40 tested strings shows a gray "not tested" with what gets it a rating, never 0.
- Compare Models shows each candidate's rating, a paired table against the default (wins, ties and losses on the same strings), the verdict in words with the next action, the memory window each model ran at (or unknown), automatic-fix counts and plural forms; the plan 5.7 limits moved to a closed reference section.
- Add Ratings to Models button on Compare Models: previews the import, asks with counts, stores the ratings, and Undo removes exactly the records of that import.
- Hy-MT3-7B added to the model list and to Compare Models (contestant H) with its own prompt format, card sampling and an 8192 context; it is never picked automatically.
- Whitespace and line-break repair on every engine answer before it is checked, in the translation run and in Compare Models: the English text's exact leading and trailing whitespace and its line-break form (typed `\n` against a real line break, CRLF against LF) are restored where the count already matches, repaired answers are flagged, and Compare Models lists them under "Repaired whitespace"; interior line-break count mismatches are never guessed and still fail.
- Check > Logs and the browser Logs page also list the helper's JSON records, the setup changes, the model server and install logs, the error record (errors.log) and each Compare Models run's results, newest first, each in words with a neutral status.
- Hy-MT3-7B and Hy-MT2-7B now run in their own format in real runs: one user message, no system message, the card's sampling (0.7, 0.6, 20, 1.05), a context window of at least 8192 for Hy-MT3, and no thinking field in the request; the run log names the model and format, and says in plain words when batches were asked for but the model is sent one string per request.

### Fixed

- `engines make-default` no longer accepts a `@llama.cpp` model (the tag was stored and handed to Ollama); it refuses with exit 2 and says to choose the model on Setup > Engine.
- The helper no longer leaks the graphics card lock: an error between taking the lock and the run (opening the job log, the status write, a child's log or start) left it held with no job running, so no other tool could use the card until the helper ended; the lock is now released on every path out of a job.
- The helper released the graphics card lock twice at the normal end of a job; the second release is now skipped.
- `daemon status` no longer shows an hours-old "idle" while the helper translates: the status file was rewritten only when a poll ended, and a poll that runs a job lasts the whole job; it is now rewritten every 30 seconds while a job runs.
- A terminal command that could not queue its job no longer says "The daemon is not running" for every failure; it names which of four things happened: no helper is running, the helper did not answer in time and may still have added the job (check Activity or the job list before running again), the helper refused with its reason, or a new helper replaced it while the command was sent.
- Compare Models' "passed before the automatic fixes" figure was a copy of the repaired pass count for a run scored live; the run now records how many hard failures each repaired answer had before the repair, and a re-score keeps the answer as the model gave it.
- A job the helper accepted is no longer reported to the terminal as refused when writing its record to the daemon log fails, which made the command get re-run and queue the job twice.
- A terminal command whose connection was refused no longer says the job may be in the line when a new helper started meanwhile; the request never reached any helper.
- The default model no longer shows the state "unknown" with the line "the card was not read" when the card was read: a default whose registry row has no memory figure (Index-Translate-9B, Hy-MT3-7B) is now "current" when it is installed and nothing newer that fits replaces it; "unknown" now only means the card could not be read.
- The graphics card lock holder record is no longer deleted by a reader that read a dead holder's record just before a new holder wrote its own: the removal claims the file by an atomic rename and puts a record that is not the dead holder's back; the helper's held-line status text and its held check now read the queue under its lock, since the status beat thread shares the queue with the poll thread.
- The status bar item shows only its icon in every state: the word "Activity" and the activity line no longer sit beside the icon; the status is in the hover tooltip.
- Add Ratings to Models now stops the whole action on Stop: its report and import-check steps run as one stepped action, as the multi-step guard requires.

### Updated

- The Compare Models gate: a model passes when it is no worse than the current default on the same strings (losses do not exceed wins), with a plain-words verdict and next action, instead of the absolute plan 5.7 hard-failure and plural limits; the old figures stay in the report for reference, and the screen no longer tells the person to compare another model when the model in use failed too.
- `daemon status` asks a running helper for its live status first; when the helper does not answer or is not running, it prints the status file with a first line saying how old it is, why that file is shown and what to do (the JSON form is unchanged).
- Waiting job rows and the run log's last line give a plain-words reason with its numbers ("Waiting for memory: 7.99 GB free, needs 8.0 GB"), and the run log starts with the memory the job was admitted on.
- The held line's text says the whole line is stopped, which job caused it and when the helper restarted, that nothing else starts until Resume Line is pressed on Activity, and which jobs Resume Line will start.
- The run log's line for a string the ladder held back names the checks that failed, the model, the attempts and the ladder step ("held back (checks failed: length, placeholder_parity); model qwen3.5:9b, attempts 3, ladder step 4") instead of `stalled: parked:findings`; `stalled` stays for a real no-tokens stall.
- Index-Translate-9B runs differently: the hub now sends it the format it was rated in, the constrained template in one user message without a system message, with Chinese language names, the card's greedy sampling (temperature 0) and spans shown as written (native mode); a string with nothing to constrain used to get the card's bare line, which the rating never used.

### Internal

- The sidebar's Translate section now lists Activity after Translate, the order of the Translate screen's tabs; the sidebar rows are sorted by `SECTION_TABS`, the one source of tab order.
- The graphics card lock writes a holder record (`gpu_holder.json` in the helper's folder: process, start time, kind of work, job, project, since) when a helper job or a benchmark takes it and removes it on release; a record whose process is gone is ignored and cleaned, and a release Windows refuses keeps the record because the lock is still held; the helper's job-start paths are covered by tests that make each one raise.
- Wait lines every 60 seconds with numbers, the limit and what ends the wait, in the benchmark's wait for the graphics card ("[waited 3 min 0 s of 15 min 0 s; gives up at 2:39 PM; ends when that job finishes or yields]") and in the helper's waits (one line in the helper's log when a wait starts, one a minute after), each naming the holder of the card from its holder record or saying none is recorded; the status `daemon.wait` block gains a plain-words `text`.
- Run logs and the llama.cpp install log use the 12-hour clock for the times a person reads ("2:06:51 PM"); header and footer stamps and every machine log keep ISO.
- Every command typed in a terminal keeps a dated log in the hub's reports folder and prints `Log: <path>` as its last line on stderr, so a command's own output (a `--json` document) is unchanged; commands the extension or the helper start keep their own logs.
- The helper writes a `job_queued` record for each job a client adds, so a lost answer can be checked against its log; the daemon log's `line_held` record names the jobs Resume Line will start.
- The llama.cpp server starts with `--cache-ram 0`, so it keeps no prompt cache in system memory.
- `bench_rescore` applies the whitespace and line-break repair to stored answers, so a run made before the repair step is re-scored without a model; each answer keeps the original text, the repair kinds and the verdict before the repair beside the repaired verdict.
- Rating data: the quality store importer accepts the `rating_out_of_10` metric (null under 40 tested strings) with optional `note_lines`; `bench_report --out` writes `rating.v1.json`; `engines status` model rows carry `measured.rating`; `models quality-import` gains `--json`; new `models quality-undo` removes the records of an import still stored unchanged and refuses when one was replaced since; bench-report.v1 gains `num_ctx` and repaired counts per model; documented in docs/contracts/bench-rating.v1.md.
- Round 1 data: twelve rated records (overall and he, de, ja per model) for qwen3.5:9b, Index-Translate-9B and Hy-MT3-7B imported from the 501-row round 1 set.
- Docs: analyses of the model upgrade plan (review and full response), the round 1 results, the logging audit of every stage and the 2026-12-20 incidents, and the Compare Models gaps with the default picker and rating design (docs/analysis/).
- Tests updated for the round 1 rating import: Index-Translate-9B reads measured beside its vendor figures, and the tracked quality store is checked as the seed import plus the rating records; new tests cover the before-repair count, the refused-connection cause and the failing acceptance record.
- Model profiles (`hub/prompts/profiles.py`) hold each model family's wording, message assembly, language-name table, sampling, context floor and thinking flag once, and both the benchmark adapters and the hub adapters use them, so a rating and a real run cannot drift apart; the benchmark's Chinese language names now read the hub's table.
- Profiled models (Index-Translate-9B, Hy-MT3-7B, Hy-MT2-7B) store their profile and its revision in the prompt version of each value they make (`13+hy-mt3-7b.1`) instead of a `PROMPT_VERSION` bump, which would have sent every held text of every model again; the held-text rule reads only the global part, so no held text is released. Hy-MT3 and Hy-MT2 send the keep-the-edge-spaces line from the shared profile wording, as the benchmark adapters do (the hub cuts edge spaces before the prompt, so a run rarely needs it), and the parity test covers edge-space, plural and plain strings for all three profiled models.
- Tests: the status bar activity test now expects the icon-only bar and the activity line at the head of the tooltip; the bench report contract lists the rated fixture.

---

## [0.12.0] - 2026-12-17

The Setup check now uses the same automatic model pick as the Engines screen, explains why it was chosen, and lets you save it as the default in one click. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-12-0)

### Added

- Setup check: when the model comes from the automatic pick, the check shows "Using automatic pick: {model}" with a Make Default button that stores it in one click (nothing is downloaded or started), and Undo puts the automatic pick back; a pinned model (`SAROPA_QWEN_MODEL`) shows no button
- Setup check: the "Using automatic pick" note now says why that model was chosen, for example "Chosen because the graphics card has 12 GB and this model needs 8 GB"; without a readable graphics card it says the card was not detected and the model is the default for machines without one
- Setup > Languages: "Model for each language" is now a collapsible section (open by default); each row shows the language's flag, and a single select whose first option is "Default (model name)" applies a pick at once with Undo, replacing the Default label, Use Model and Use the Default buttons
- Setup > Languages: Add Top 10 Languages and Add Top 20 Languages buttons add every language of the list (most total speakers, English excluded) the project does not already have, in one change with Undo and the Save to Project bar; a button with nothing left to add is disabled and its tooltip lists the languages already included

### Fixed

- Setup > Languages: files inside dependency, example, build or test-data folders (such as `dependency_overrides/.../example_l10n/app_en.arb`) are no longer offered as a second set of English files, so the "Two sets of English files" warning appears only for two real sets; when it does, it says why the file is in use, drops the guessing wording, and offers Use This File only on the file not in use
- Setup > Models: a suggested upgrade model whose upgrade card is not shown (set aside with Not Now, or the model in use is not marked old) had no visible button on its row, only the hidden "..." menu; the row now carries Show Suggestion Again, Download, or Make Default (when the model is already on this PC, so no download is offered)
- Setup check: "No translation model is chosen" no longer shows when no model was picked by hand; the check now follows the same automatic pick the Engines screen shows, so it reports that model as installed or offers its download
- `engines go-back --expect TAG` now trims whitespace around the tag, compares digest tags (`name@sha256:...`) exactly, and refuses an empty tag or a tag when no default is stored; behavior without `--expect` is unchanged.
- Setup check and Setup > Models: Undo after Make Default (`engines go-back`) no longer overwrites a default chosen elsewhere in between; it refuses in the same card, saying the default changed after this Make Default and to pick the model again on Setup > Models
- Setup > Languages: Add Top 10 / Top 20 Languages says "Added 1: German. Save to the project to keep it." (and the singular Undo line) when one language is added, and matches offered language tags regardless of case or underscore
- The automatic model pick is now one plain rule: the newest model line with a version that fits the card, and its largest version that fits, so cards with 4 GB get qwen3.5:4b and cards with 5.5 GB or more (an 8 GB card, a 24 GB card) get qwen3.5:9b, and no card also gets qwen3.5:9b. Strings translated under the old pick are cached under its stamp, so the next run re-translates them with the new model. Nothing was run.

### Internal

- Setup > Models: one function (`suggestedAction`) now decides the action of a suggested model, and both the upgrade card and the suggested row use it, so they cannot disagree; no visible change
- One function (`model_pick.default_pick`) now names the tool's model for the Setup check and every Engines screen action, so the two cannot disagree; the card-unreadable and pinned cases are tested
- Setup fixes: each fix kind is handled in one place (`fixes.FIX_HANDLERS` for the kinds `setup fix` applies, `fixes.SCREEN_RUN_KINDS` for `make_default`, which the Setup screen runs as `engines make-default`), and a test fails when a kind is unhandled or handled twice
- Test upkeep: the language-list test no longer pins a fixed locale list, the Setup classification test knows the four automatic-pick note codes are OK details, and the Languages density budgets count the Add Top 10 and Top 20 buttons and the Model for each language fold
- One rule (`hub/models/model_choice.best`: newest model line with a fit, then its largest fitting version) serves the automatic pick and the Engines upgrade check, so the page never offers a model the pick would not choose; the registry's `default_ladder` list and the quality ranking are gone.

---

## [0.11.0] - 2026-12-16

A project's old `.saropa-translate` folder now always ends up in `.saropa/translate`, committed files included. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-11-0)

### Added

- After every language run and in Repair, the JSON translation files are checked (valid JSON, readable, no text listed twice; a failing file is named with its line and reason and never rewritten) and, with the new project setting Format translation files after a run (on by default, Setup > Languages), rewritten in one JSON layout (two-space indent, real characters, key order kept, BOM and line endings kept); only files that change are written, with one backup and an Undo on the language's row or the Repair result.
- Setup > Engine > Folders shows the size of the tool's logs folder and of Ollama's server logs folder (log files only) with the free space of each drive, and a Clean Logs button deletes every `*.log` file (rotated `server-N.log` included) in both except the newest of each folder; it asks inline first, naming the files and the space freed, skips files a program is using and says so with their paths, and reports the space freed and the new size afterward. Command line: `translate.py engines clean-logs [--dry-run]`.
- Backups: after each backup is made, the newest 5 backups of each project and each backup type (settings saves, level changes, automatic removals, fixes and every other kind the tool makes) stay and older ones are removed, so backup folders no longer grow without limit; the old backups that already piled up are removed the first time a project is backed up. How many stay is set in Setup > Settings > Backups (default 5, minimum 1), and Clean Up Old Backups on the same card runs the pass by hand and shows kept, removed and freed size with clickable folders. The newest backup and any backup an Undo on screen still points to always stay, a file another program holds open is left in place and named, and only whole backup folders the tool made are ever removed.
- Setup > Languages > Translation files has a Format Files button that checks the project's JSON translation files and formats the ones that differ now, outside a run and even with the format switch off, with a backup and Undo in the same part; the result says how many files were checked and formatted and names each failing file with its line and Open File (new `format_json` command, `format-json.v1`).
- The Engine tab has an Export Settings button that saves every engine setting (model, ports, temperatures, timeouts, per-language models, and whether each online engine has a service access code, never the code itself) to one JSON file in the tool's data folder, then shows a toast with the file's path and Copy Path and Copy JSON buttons.

### Fixed

- Clicking the status bar item no longer fails with "Actual command not found": the click target was re-assigned every second while a check ran, which dropped the id VS Code still showed; it is now set only when it changes
- The old per-project `.saropa-translate` folder is moved to `.saropa/translate` for every project, including projects that commit it (Contacts): committed files move with `git mv` so git shows a rename, and the new folder is no longer left ignored. When both folders exist the newer file wins and the other copy is saved in `.saropa/translate/merged-from-old-folder`; a file in use stays and is moved by the next check; a read-only project is not touched. Problems says what moved or what is left, with the path and what to do
- A check result that could not be saved because too many files were open is retried after a short wait, and the message now says so instead of blaming disk space or folder rights; those two causes keep their own text.
- The tool's data (settings, logs, backups, health snapshots, keys, temporary files, the daily journal and reports) no longer defaults to the system drive: the default is a `saropa-translate-data` folder inside the Ollama model folder, else the checkout's drive, and `%LOCALAPPDATA%` only when neither exists; Setup > Engine > Folders has a Tool data folder row with Change Folder and Use Default Folder
- Files from an earlier version left in `%LOCALAPPDATA%\saropa-translate` are listed in an Old tool data folder row with a Move Files button that moves them file by file (copy then delete across drives, files in use stay and are retried, nothing is overwritten or deleted unmoved)
- Ollama's server logs no longer grow on the system drive: Start Ollama now runs `ollama serve` with its output in the tool's logs folder instead of the tray app (which writes its own `server.log` under `%LOCALAPPDATA%\Ollama`), and Ollama has no setting that moves its own log.
- Setup > Engine > Ollama logs and downloads: Move Server Logs moves Ollama's `server.log` and `server-N.log` files to the tool's logs folder (copy, check the size, delete the original, skip a file Ollama holds and say so, safe to run again); Start Ollama Through Saropa closes a tray-started Ollama, moves every server log and starts it again with its logs in the tool's folder. The "Ollama program and its logs" size now counts the logs in their new place.
- The generated commit-check hook looked for the data folder at the drive root of the Ollama model folder, not in `saropa-translate-data` inside it where the tool puts it, so a hook outside the checkout could miss the tool record; it now uses the same folder as the tool.
- The translation file check no longer words a key repeated inside a value (for example two `description` entries in `@key` metadata) as a text listed twice, which Remove Duplicate Texts cannot fix: it is a failing file named with its key, and the console names a file that lists a text twice once, not once by the check and once by its own notice.

- Setup > Engine > Folders shows the result of a data-folder step once, on the row that was clicked (Move Files on the Old tool data folder row, Change Folder and Use Default Folder on the Tool data folder row), where it used to appear on both rows.
- A check-cache move that fails part way (disk full, drive removed) now deletes the half-built new folder, so the next start can move the cache; the old folder is never deleted by a failed move.
- Setup > Engine: the Export Settings card now sits inside the closed Folders and disk section instead of showing a second button on the default screen, and the Open File link in the Format Files results uses the navigation arrow like other links that only open something.

### Internal

- Tests pin the generated commit-check hook's data-folder search order (`OLLAMA_MODELS\saropa-translate-data`, then the old per-user folder, then the home folder) and that a copy that fails half way or ends short in `root_migration` removes only its own `*.moving` file and keeps the source.
- The function inventory has rows for `engines data-root` and `engines clean-logs` (Setup > Engine > Folders); `ollama-data --move-logs` and `--through-saropa` already fall under the `engines.ollama_data` row.
- `hub/write/json_format.py` is the one check-and-format pass (hooked into `hub/repair/after_run.py` and `hub/cli/repair.py`); the layout lives only in `json_io.dumps`, the setting `format_json` is catalog row C13 with the `files_checked` notice cause, covered by `hub/tests/test_json_format.py`.
- `hub.engines.log_clean` names the log folders in one function (`log_folders`), so redirecting Ollama's logs into the tool's logs folder changes one place; its walk closes each directory handle before the next opens (no open-file-limit failures), and `hub/tests/test_log_clean.py` covers it on temp folders.
- The check cache (`ui-cache`) no longer defaults to `%LOCALAPPDATA%\saropa-translate`: a checkout keeps it in its git-ignored `.cache/`, a chosen data folder is respected, and an existing cache is moved once from the old folder (the old folder is removed).
- The process-table fallback of the process tree check wrote its temporary script to the system temp folder; it now uses the data root's `tmp` folder once known, like every other temporary file.
- One data-root definition per language (`hub/settings/paths.py` `default_root`, `extension/src/paths.ts` `defaultRoot`) pinned by a shared case table (`extension/test/fixtures/data_root_cases.json`); the key store, backups, profile, model settings, hook script, lock files and the extension's temp files all route through it
- New `backups` command (`hub/cli/backups.py`, `hub/write/backup_retention.py`, `backups.v1`) and catalog row B63 (`shared.backups.keep`) with its own Backups group; the retention pass runs from `RunBackup` on the tool's own backup folder only, and the extension passes every Undo's backup run as `--keep-run`.
- The restart-command test now expects the server (`ollama serve`) when the executable is known and the tray app only as the fallback, matching `start_command` (`hub/tests/test_setup_stale_process_store.py`).

---

## [0.10.1] - 2026-12-15

Fewer false alarms from the garble checker on repeated words and on short acronyms. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-10-1)

### Added

- Every problem listed on Problems can be fixed from its card: Retranslate (mark the text for the next run, no model, Undo on the result line) now shows on every kind with a saved translation that has no rule fix (brand name, placeholder, plural, markup, English left, short label, wrong script, outdated), not only garbled text; the same fix is the lightbulb quick fix "Fix this string" / "Re-translate this string" on the diagnostic in the editor (rule repair with backup and Undo first, else the text is marked for the next run, always with a notice); `levels queue` takes `--action-id` so Undo takes back exactly that marking.
- Setup > Languages: when several files each look like the project's language list, a Language lists card shows them with the tool's best candidate checked; Use This File stores the pick as the project's own language lists (backed up, Undo, then Save to Project), so new languages are added to them automatically. A pick that does not settle it says which file to edit
- Setup > Languages: the Language lists card shows what the tool does with the project's own language lists (added automatically, none the tool knows, or which file to edit), taken from the project check
- A language list that holds native names (`"de": "Deutsch"`) now gets the new language's native name; a list that holds English names keeps getting English names

### Fixed

- Garble checker: a repeated word with a colon, Arabic comma or dash between the copies and more text around them (`تم: تم تغيير`) is no longer flagged as a stutter, an Arabic `واحدة واحدة` is excused when the English says "one" twice, and `length.ratio` skips English of two characters or fewer (`FS`, `AI`); real stutters and truncations are still flagged.
- Flutter's "plural part is overridden by a later plural part" warning on Persian, French, Hindi, Bengali and Portuguese files is cleared: where the `one` form serves exactly 0 and 1, the earlier of a differently worded `=1`/`one` pair (the branch gen-l10n already ignores) is removed, as long as the kept form writes the count, so the app shows the same text as before, and a run now applies this by itself with a backup and Undo.
- Translate > Website on a project with no website (an app project with no `site` block) now says so as plain information instead of failing with "no usable site block"; `site <folder> status --json` answers `not_applicable` with exit 0, and any other site step names the fields to add (`site.site_base`, `site.catalog_dir`, `site.tm_dir`, `site.pages`).
- Flutter's "plural part is overridden by a later plural part" warning is now cleared in every language (Filipino, German, Russian and the rest, not only Persian, French, Hindi, Bengali and Portuguese): the earlier of an `=N` and keyword pair is removed (display unchanged) when the kept text writes the count placeholder, from Fix Plural Texts on the Problems tab and after each run
- Problems: every warning now carries its own button instead of a sentence about a button elsewhere: Try Again on an unreadable record of removed translations, on held or removed records the failed-translations report could not read and on a report that could not be made, Make New Report on an old report, Check Again on a stale list, Reload Window on the out-of-date notice, Open For Translators and Open Translate where the sentence named them, and Open Background Helper when another background helper is already running.
- Sidebar: the Problems row now turns yellow and its tooltip says "N texts have a doubled plural form. Open Problems and press Fix Plural Texts." when Flutter plural forms replace each other; before, the row stayed green because the project totals do not count them, so the Fix Plural Texts card (backup, Undo, result in the card) was never opened.

### Internal

- New rule repair `remove_plural_overlap` (`hub/repair/overlap_fix.py`) registered in `RULE_TARGETS` with the `icu.selector_overlap` check as its target; `plural_forms.overridden_choice` decides the removal; the prompt selectors were checked and never ask for both `=1` and `one`, now pinned by a test.
- `plural_forms.overridden_choice` no longer depends on the language table (`flutter_zero_one`); a pair whose kept text has no count placeholder is still left for a hand edit, and the Problems card and CLI sentence for those texts now say why
- `projconf change --op set-locale-lists` (contract `project-config-change.v1`) stores a picked file as the explicit `locale_lists`; project check `language_lists.choices` (contract `project-check.v1`) lists the competing files with the best candidate; detection takes `picks`; `locale_lists` is a managed settings key
- `validate/endonyms.py` is the one table of native language names: regional rows added and `native_name()` for the lists that hold native names
- `sidebarModel.doubledPluralTexts` reads the repairs check's `plurals` block (texts plus texts left for a hand edit) for the sidebar Problems row; two tests in `test/unit/sidebar.test.ts` pin the yellow level, the sentence and that red stays red.
- Extension tests brought back in step with the code: `l10n/bundle.l10n.json` regenerated by `npm run l10n` (hand-placed keys were out of sorted order, one unused text dropped), and the invalid-JSON card test now expects the card's current sentence that the check reruns when the file is saved.

---

## [0.10.0] - 2026-12-14

Problems gains a Brief for AI Tool and a one-button Fix This Language for developers who do not read the language, a new For Translators tab holds the manual tools, brand words can be managed on Setup > Languages, more problems are fixed by automatic rule repairs with Undo, problem codes in the editor are readable names, and a failed action now says so where it was clicked. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-10-0)

### Added

- A guard test fails when a check kind's declared steps (ids, indexes, total) differ from the commands it runs or a multi-command kind declares none; the Steps-after-translating, Brand words, Handover and Project settings checks now name their steps in the header.
- Translate > Activity: a running job's card has a Force Stop button (new helper action `jobs.kill`) that ends only that job's process tree at once, leaves other projects' jobs running, and leaves the job paused (reason `force_stopped`) so Resume continues from the finished texts; the card says the text in flight was lost and is translated again.
- Setup > Projects shows a neutral Running badge (with the running job's current item) on the project row whose background job is running, updating live with Activity, and the sidebar's Projects entry carries a count pill of the registered projects.
- Problems gains Fix This Language, one guided button per language for a developer who does not read it: it fixes what a rule can (backup and Undo), makes a brief for the AI coding tool for the rest (backup first), then waits for Check Result and says the combined result; a failed, stopped or blocked step shows its own line with Try Again and no verdict, counts from a cut project list say "at least", and nothing runs a model or translates.
- The translate prompt now names the brand term behind each `<x1/>` stand-in (`the product name "Saropa": keep it exactly`) instead of a nameless `a product name`; wording lives in `hub/prompts/catalog.py`, term text is escaped, prompt version 13; stand-in form and post-check unchanged.
- The header names the current step of the checks that run several commands in a row (Reports, This PC, Tool settings, Website, Engine, Flutter text list), for example "step 2 of 5: Measuring free memory and disk space", with that step's own time.
- Repair gains 8 rule repairs for problems that had no correcting button: stale extra placeholder deletion, lost placeholder at the end of short labels, brand restored from a per-language noun table (`l'outil`, `الأداة`) or an extra brand removed, French infinitive button labels, stray bracketed English glosses removed, a mangled file name and a translated command word restored from English; each is checked again before it is offered, marked for review, written with a backup and named in the repair preview and apply JSON.
- Translate shows a Translation readiness line above the Translate button that proves each link of the path without translating: no AI agent session marker in the run environment, the background helper answers with a clean environment and the current tool files, the project resolves to a name the helper queue accepts, the engine and model are ready, the graphics card is free, and the tool and extension versions agree. Every link that is not green has its fix in the same card (Restart Background Helper, Check Again, Open Engine, Open Projects, Open Settings, Reload Window), and a link that would make the click fail turns the Translate button off with the reason and the fix beside it.
- Setup > Engine > Folders and disk lists every folder as a row with its full path (opens in Explorer when it exists, plain text with what to do when it is missing), its size and the free space of its drive, and Change Folder, Use Default Folder and Move llama.cpp on the row beside the path; Change Folder and Use Default Folder set the Ollama model folder (OLLAMA_MODELS) themselves on the first click with Undo.
- Setup > Engine has a llama.cpp status card that checks by itself and shows green, yellow or red for installed, build against the build needed (for example 13023, needs 12973 or newer), folder and starts, with Set Up llama.cpp, Update llama.cpp, Set Up Again or Choose Folder in the same card for each fault; with no model using it the card is neutral "Not needed".
- Compare Models lists every size of Qwen 4 as a sub-row under it (plain quality name, exact size name, download size, memory need, Compare tick, Download with progress in the row, Use This Size); the chosen size says "Chosen, not on this PC" with Download and Use the size on this PC, and sizes this PC cannot hold sit in one folded section with a count.
- Ticked sizes are compared against any other model on the sample texts (each size is its own run of `bench_run --quant`, never saved to a setting) and the result is one plain verdict card (better, worse or about the same on N texts) with the scores, what to do next and Use This Model, which also chooses the winning size.
- Regional English files found in a folder no file set reads now have a Set Up This Folder button in the Translate card: it adds a file set for that folder by the file-name shape of the project's own files, adds the found languages, saves, and offers one Undo; failures say why in the card
- Each folder in the Regional English card's Set Up This Folder state now has a closed Preview change section: the settings lines the button would add (the new file set and the languages) and which existing file sets stay on their current languages, read from a dry run (`projconf change --dry-run`) that writes nothing; without a preview the section says why and what to do
- A command that fails now says so in plain words in a notification (what failed, why, what to do) with Show Output, Open Log and a fix button when one exists; every failure is also written to the Saropa Translate Output channel and to a log file that rotates by size in the data folder (reports/errors.log), and a screen script error leaves the same entry
- A new last Check tab, For Translators, holds the manual tools that need someone who reads the language (Edit, It's Fine, Allow This Difference, Add to Glossary, Check Meaning with Model, and Mark N as Fine for ticked rows); Problems keeps the rule fixes, Dismiss All, Revert to English and Retranslate, and a text with no rule fix gets an Open For Translators button. The tab has no badge and opens only by a click.
- Problems has a Brief for AI Tool card for developers who do not read the target language: for each group of texts no rule can fix it shows what the group is, how many texts and which language, Brief for AI Tool makes a backup and the brief, Copy Brief and Open Brief File hand it to the AI coding tool, and Check Result says per text what was fixed or is still open, with reasons, warnings that each carry their fix, and buttons for a brief of the texts left, Queue for Next Run, Undo AI Edits, Open File and Check Meaning with Model; it replaces the Export for AI and Copy for AI labels.
- A running check now has a Stop button in the screen header beside its activity line. It ends only the processes that check started and shows "Stopped" with Check Again; nothing is changed, the last result stays and no failure is raised.
- Brand words on Setup > Languages (in the Tone and wording fold): the words kept as written in every language, a Suggested words list read from the project's English texts with Accept and Not a Brand applied at once with Undo in the same row, Add Word, and Switch Off for a built-in word in this project only; new `brands list`, `switch-off`, `switch-on` and `forget` commands with `--json` back it.
- A check that runs several commands (Progress over time, Texts to review in all projects) now shows the current one in the screen header and the status bar, in plain words with its own elapsed time after the total ("Checking: Progress over time · 1:02:34 · step 2 of 2: Looking for wrong translations · 0:45"), so a slow check shows which command is slow.
- `handover <project> make --root-run RUN` joins a new brief to the Undo chain of an existing first run, so a re-made brief keeps one Undo (documented in `docs/contracts/handover.v1.md`, with the fallback for manifests made before chains existed).
- A "This PC" area in the sidebar holds what is the same for every project (Engine, Models, Projects, Background Helper, PC Settings); Setup now holds only the open project (Languages, After Translating, Project Settings). Settings is split in two, the helper and idle card has its own Background Helper screen, the developer-only list of all projects moved to Projects, and each language has its own model row on Languages with Undo.
- Setup > Languages shows the model each language uses now beside its model pick (its name, or Default when it follows the default); the engine status now lists each language's own model (`locale_models`)

### Fixed

- Automatic rule repairs no longer write a wrong sentence into a stale translation: the extra-placeholder, extra-brand, lost-placeholder-label and brand-restore rules now refuse a text whose sentence count differs from English, a count that opens a sentence, a label that lost a word, a name token after a preposition, and a brand swap beside a menu path; refused texts stay for retranslation, the Brief for AI Tool and the checker findings (16 of the 59 rule repairs on this project).
- A card with several buttons waiting on a running job now shows "Waits for the current run to finish." once, beside the first waiting control, and every other waiting button in the card points at it, instead of repeating the line up to four times (Languages files card, Overview repairs card).
- Check Result: an unreadable language file is explained in plain words; the warning and the text's line say the file cannot be read because its content is no longer valid, and to undo the edit or fix the file, with an Open File button on it; the parser's own message moved to a `detail` field for the log.
- Check Result: a follow-up brief whose own backup folder is gone says so; it used to blame the first brief's backup record; it now names the follow-up's own backup and offers that folder to open.
- Projects spelled "Foo" and "foo" no longer share briefs or backup folders on Windows and macOS; the spelling that made a briefs or backup folder owns it, and any other spelling reads and writes nothing there.
- Undo AI Edits from a stale window refreshes its card; when the tool refuses because the run was already undone, the card reads the brief again, so the result says undone and the Undo button goes away.
- Brief card: Check Result stays beside the reason when no edit was checked yet; the backup-folder warning no longer hides it, because a new check is what records the edits and offers Undo; the folder fix stays on its own warning.
- PC Settings, Project Settings and Background Helper no longer share one set of screen state: opening the second This PC tab left the first stale or drawn as the wrong view. Messages and buttons that named the old Settings place now open the right page: Allow Changes causes open Project Settings, the helper notice and a failed restart open Background Helper, and the status menu hint names Background Helper.
- The reason shown beside a waiting button (Translate while another job runs) is sized from the 12 px small text token instead of a literal 0.92em, so it matches the type scale.
- Buttons on Overview and Setup > Languages that wait for a running job now say so beside the button ("Waits for the current run to finish.") instead of just greying out.
- The Translate settings row held by "changes not allowed" now has its own Allow Changes button instead of a sentence pointing at a switch elsewhere.
- Check Result draws the Open Folder button for a warning about a deleted file (the screen dropped the hub's new open_folder action, leaving the warning with no fix), and a warning whose fix has no button now says what to do by hand
- Count pills in fold and group headers no longer take a status color: the header's one icon carries the level, so a second colored mark no longer stacks (the one-marker guard failed on it)
- A follow-up brief shares one Undo with the brief it follows (the first run): a round-two AI edit by the tool moves the recorded hashes so Undo AI Edits is offered only when the restore will accept it, a hand edit still turns Undo off, and a missing first record says so instead of showing a refused button
- A handover warning about a deleted file offers Open Folder (its folder) instead of Open File, which could not open it
- Raising the prompt version to 13 no longer sends every held text again: a held text stays held unless its English holds a brand term
- The brand-override file guard compares the folder listing case-insensitively, so project Foo never reads project foo's file on macOS
- The brand-restore repair guard accepts only a whole term of the brand list as the inserted brand, not any piece of the English; its rule-table word sets are built once
- Agent-session markers are removed from a child process only when the owner started it (a click, the saved opt-in such as idle runs or steps set to run by themselves, the helper started by either); read-only checks, status polls and preview servers keep the environment they inherited, so the hub can tell an agent-driven start from the owner's click and the guard is unchanged.
- Regional English found in two unread folders now offers Set Up This Folder for each folder, not only the first: the scan reports every language and folder pair, a language already in the settings is still found in a folder no file set reads, and setting up the second folder never lists the language twice.
- A switch, tick, radio or list on Overview choices, Setup Languages, Projects, After Translating and Website that the tool refused or left unchanged flips back to its saved value, is enabled for a retry and says in its own card that nothing was changed, instead of staying flipped and disabled.
- Translate, Review, Problems and Issues no longer hide or demote a button while a question is open (a click replaces the question), a refused switch, pick, segment or tick on Translate and Setup > Languages goes back and can be clicked again, and the unreadable newer checks line carries its own Check Again button.
- A crash in the hub now reads in plain words in the card and the notification that were clicked: the extension reads the crash envelope of a failed command (what, why and what to do, with the hub's error log linked) and the helper's HTTP 500 cause, instead of showing a raw traceback tail or `http-500`.
- A child process listener that throws (helper output and exit events, run, check, lookup and render children, process-tree kills, helper HTTP answers) is now reported and can no longer leave a run, check, helper start or request waiting for ever; a throwing check progress or result listener is reported instead of swallowed.
- The benchmark report JSON no longer carries a null `quant` key on every model when `bench_run --quant` was not given; the key appears only for a contestant that ran at a fixed size.
- The brief check no longer draws a warning without its button: when Undo is withheld, or the English changed with every text already fixed, the warning names Open File as its fix and the result offers that button; the contract notes Undo is armed at the first check that finds a change.
- For Translators: Select All Shown ticks only the rows drawn, every row error says what failed and what to do with a Try Again button, and the not-part-of-this-tab line has an Open Problems button.
- A background helper that crashed or was killed while a translation ran left the run bar on "running" for good; the helper is now started again after two polls with no helper (its journal puts the job back in the line) and, if it does not return, the run ends as failed with a sentence that says what to do.
- Every collapsible section on every screen now shows a small muted count pill in its header (the number of items inside, or one key fact where the content cannot be counted), including Overview notes, Setup sections, Activity's other programs, each issue and the unused-files lists
- The llama.cpp folder buttons no longer stand in Advanced apart from the path they change, the Move to choice for model files names the folder the models leave and shows before a model is ticked, and the closed Ollama program, Unused model files and About the model list headers state their key fact (path, count and size, date) with a count pill.
- Add Found Regional English now confirms in the card once the languages are added, naming them in plain words, instead of showing nothing after they leave the found list
- A model's Download, Try on 20 Texts, Compare and every other reversible action now start on the first click with progress and Stop in their own card; the second confirm card is gone and no button is greyed by an open prompt, while deletes and data moves keep their question
- A download refused before it started (another run on the screen, tool files missing) now says why in the model's own row instead of doing nothing; rows show the exact model name and explain Older, General and Translation only in tooltips
- A background helper that refuses every job as an AI agent session (started before the fix, or from a window opened by an agent) is now restarted by itself once per window when no job runs, and a Restart Background Helper button in the helper card and in the refused run or notice stops it and starts a clean one; a running job is named and only restarted on a second press.
- Activity: a run or job whose log file is gone no longer shows Open Log; the row says "Log removed or moved" in place with the logs that remain listed under a count pill, a failed open is said in the clicked row and never becomes a Failed job row or a top banner, the rows past the first five finished today open in a fold instead of pointing to the Logs tab, and Repair's "edit them on the Problems tab" result gets an Open Problems button.
- Compare Models now lists each smaller Qwen 4 build that is not on this PC and fits it (for example UD-Q3_K_XL, 30.9 GB) as its own row under Not downloaded, with a one-click Download for exactly that build.
- Regional English no longer reads as Not set up when regional English files exist in the project but not in its settings: the card says Found on disk, not set up and offers Add Found Regional English (or, for a folder no file set covers, says to add that folder on Setup > Languages)
- Setup > Settings now shows the background helper's refusal (started from an AI agent session) even with the idle switch off, with Stop Background Helper beside it, instead of "Background helper running" and "Ready. Nothing needs attention."
- A first-check card whose check waits for the window to be in front now says "Will check when this window is in front" as plain info with no spinner or pulsing rows, and the project check's first-time card says "Checking this project for the first time."
- Windows left in the background no longer run start-up checks on open; they wait for the first time the window is in front, and PC-wide checks (engines, this PC) run in one window at a time while the others take its result
- The steps before and after translation sent the project's folder to the background helper as its project name, which the helper refused with a raw validator line ("scope.project: must be null or a registry project name") appended to the failure; only a registry-shaped name is sent now, and the folder stays in the command.
- A refusal from the background helper no longer shows its validator lines as they are: each becomes a plain sentence (`services/refusalWords.ts`).
- A job a person started that ended failed in the background helper's line was drawn in the screen header and counted as an automatic run; it now ends in the card that was clicked, with its cause and fix button, like a run of this window.
- A failed run a person started raises one error notice with the same sentence and Show It, which opens the screen holding the failure; Activity is history only.
- The background helper the extension starts no longer inherits the AI-agent markers of the terminal VS Code was opened from, so a model download or any job is no longer refused as an agent session until VS Code is restarted; a helper an agent starts itself still refuses.
- A refusal of a run put in the helper's line, and of an Activity job control (Pause, Resume, Cancel, Run Now, Resume Line), is now said in the card that was clicked with its button, never at the top of the screen.
- The agent-session refusal names no environment variable, ends in one period, and offers Open Settings; other refusals end in one period and offer Check Again instead of telling the person to "refresh status, then try again".
- Notices that told the person to open Setup > Settings now carry Open Settings, and Activity's agent-session line offers Stop Background Helper instead of asking to close VS Code.
- Every section header count (Setup > Engine "Models 4", "More models 2", fold headers, group headers and the sub-titles of Languages, Overview and Review) is now a pill named by what it counts ("4 models"), never a bare number that reads as part of the name.
- The Models header on Setup > Engine kept its warning mark with no sentence and no button when the larger-model expander inside it was closed; the sentence and its fix now stay under the header while that expander is closed, and a warning no button can clear is plain information with no mark.
- The editor's Problems panel entries now follow Saropa Lints: `code` is a readable snake_case rule name per problem kind (`wrong_writing_system`, `english_left_untranslated`, `plural_forms_broken` and so on, all listed in `extension/src/diagnosticCodes.ts`) instead of the internal `p-...` hash, `source` is `saropa_translate`, and every message starts with `[code]`; the hash stays the internal id for the quick fix.
- Setup > Languages no longer offers "1 change to the project's languages is not saved yet" when nothing was changed: a tool copy of the settings made before the project's file gained its tones or language names listed them as removed; a removal is now recorded by name (`removed_keys` in the tool's copy), a part the copy never held is the file's own, and the Save bar says each change in plain words ("Arabic will be added.", "The tone of the translations will change.") and counts changes to "the project's settings".
- The closed "Files, changes, commits and old project data" header on Setup > Languages no longer says "Open this section for the fix": each warning shows its reason and its button on the header while the section is closed (Choose English File, Add to Settings, Allow Changes, Fix Literal Text, Choose Old Project Folder), and the section and "Tone and wording" carry a count pill with an accessible label ("2 things to fix", "3 groups of choices").
- Notes about the project's own scripts and files (a dry run that changes files, a failed translation reported as success, a translation check no workflow runs) no longer sit on Setup > Languages or turn its section red: only the notes with their own button there (files left out of the settings, literal text in package.json) stay; the rest are listed on Check > Issues with their file and line, and Languages says how many in one neutral line with Open Issues.
- The first click on a reversible action now acts at once, with progress and Stop in its own card, instead of opening a second "are you sure" card: allowing, turning on and running steps, adding or removing the commit, merge and publish checks, Ollama start, install, update and model downloads, service keys, the sign-in entry, llama.cpp install and download, Move Ollama, bringing in old data, retranslating and writing fixes, Problems fixes and Check Meaning, Review restores, redos and level changes, settings switches and fixes, Translate and Translate Only, regional Translate Again and Adapt, and the website writes and test run (each keeps its backup and Undo). Deletes, Replace Judging Sheets, Update Reports, the accepted gate counts, irreversible steps and the "Ask before every file change" option still ask first.
- What a widening switch allows (online services, keys from the environment, assistants on their own, caps) is now a visible line in the switch's own row, so it is still read before the click.
- An open question in one card no longer grays sibling buttons: Add Steps on After Run, the website cards' previews and writes, and the speed test choices wait only for their own card's question.
- Every program the extension starts now has all AI-agent markers removed from its environment (not only the one the Claude Code extension leaks), and a queued job that fails raises one error notice instead of two.
- Adding a language on Setup > Languages no longer appends it to the file set made by Set Up This Folder, which would have created stray files in the regional folder; that set is marked `locales_fixed` and keeps only the languages found there.
- Checker false positives cleared: `length.ratio` now compares against at least 12 characters of English, `label.infinitive` skips status and noun-phrase labels, `english.leftover`/`english.bracketed`/`script.wrong` no longer count code, `--flags`, shared commands, placeholders or kept terms (new `kept` scope of the shared brand list) and read accented words whole, while mangled commands and file names stay flagged.
- The Preview change section in the Regional English card no longer starts one dry run per folder one after another on every check: at most 4 folders are previewed per check, 2 at a time, finished previews are reused while the files found and languages are unchanged, a folder past the limit says how to reach it, a refused preview names its own cause (unreadable settings, changes not allowed) with its fix, a failed one links its log instead of printing command output, and the section no longer says "No preview" twice
- Brand layers: the legacy generator now selects the project terms (accepted, switched off) and resets them afterward; `brands accept` and `reject` store under the config name the readers use; accepted terms no longer enter the whole-string and kept scopes; `english.bracketed` honors the project terms; `restore_code_name` replaces only the glued letters, not a path or sentence dot; `label.infinitive` flags "Show log" style buttons again and shares one participle test with its repair.
- The Preview change section no longer reuses a stale preview after a project settings change that keeps the languages and covered files the same: the reuse key now includes a hash of the tool's settings copy and the project settings file; the l10n bundle gained the preview sentences.

- Handover check: the Undo record is written once, at the first check that finds a change, so a later hand edit is never restored over; a later check warns with Open file and turns Undo off. Texts a soft rule repairs (label.infinitive, english.bracketed, english.leftover, script.wrong) now count as fixable by rule and stay out of AI briefs and the export suggestions.
- Starting Ollama through the Windows go-between works again: `hub/engines/detach.py` is standard library only (it runs as `python -I`, which leaves the shared folder off the path, so the `safe_read` import had killed it before the server started).
- `errors.log` no longer floods: a repeated error at the same place is written once and then summarized every 5 minutes with a count, each entry is capped, the file rotates to `errors.log.1` at 2 MB, and the Ollama app database being missing or locked is no longer logged.
- `errors.log` redaction fails closed: if the scrubber fails, a fixed marker is written instead of the raw text, and the header line is redacted too.
- A closed pipe (`translate.py list | head`) now exits quietly with code 141, with no log entry and no error document, and a `--json` command that already printed output no longer gets a second error document.
- Compare Models: `--quant` is refused with a plain message when several candidates run on the llama.cpp server, instead of reporting a size some of them never used.
- The Compare Models report loads on Python versions before 3.12 (no nested f-strings).
- Readiness reports this process's own GPU lock as held, not as a stale record with process 0.
- Setting Ollama's model folder refuses a folder that does not exist, and a `%VAR%` registry value is compared in its expanded form so an unchanged folder is not offered an Undo.
- The helper answers a negative `Content-Length` with 400, and a stopped child that is already gone (taskkill 128) is no longer logged as a failure.
- A cause fact named `what`, `why`, `todo`, `code` or `log` no longer makes the crash handler raise while reporting.
- A check could stay on "Checking" for over an hour with no way out (Progress over time ran 1:02:34 against a 10-minute limit): an error while a check command ended left the run waiting for ever, and a PC that slept made the clock run on. The end of a command is now always settled, and a whole check run is ended after 20 minutes of wall-clock time with a failure card that says what happened and to press Refresh.

- Translate: the Restart Background Helper buttons in the readiness line switch off while a run goes and on again when it ends, Check Again shows its busy look at once, and every problem without a fix button gives its reason in the closed header.
- Engine: while a llama.cpp card is locked its fix buttons stay, disabled, with the reason beside them, and a fix shared by two facts is pointed at instead of leaving the second fact bare; gigabyte figures the host leaves out show a question mark instead of breaking the card.
- Settings and Engine: a switch or list the host refused or left unchanged goes back to its saved value on the next state instead of staying flipped and disabled, and the host always answers an op with the tab's state.
- Words: the helper and run-guard lines no longer say agent session marker or clean environment, and the failed-restart and unreadable-tool-files lines carry an Open Settings button instead of naming a page.
- Screens: the header of a fold that showed a fact counts again once a count replaces it, Issues keeps each card's open state in its fold alone, folder and tool-size row buttons are text buttons, the warning marks are status badges, and the count pill and new tab gaps use the design tokens.
- Screens: a tick that fails, recovers and fails the same way is drawn again, a failure with no extension to report to goes to the console, and a failure line drawn in a tab's panel goes when the tab draws correctly again.
- Setup > Engine folder rows: a model-folder step whose run failed to start no longer leaves the card busy; the failure is said in the row and the next click runs.
- The automatic helper restart no longer kills a helper another window already restarted clean: the live helper status is read right before the kill, and one shared marker lets only one window restart per refusal.
- Repeated identical errors no longer fill the log: only the first is written, then one summary line with the count when the repeat window ends (the toast was already throttled).
- Programs started by the extension: a write error on their input (EPIPE) is reported instead of thrown, and a timeout now ends the run even when a grandchild keeps the pipes open, after stopping the whole process tree.
- The Translate readiness guard proof now also inspects the environment the check was spawned with, so a surviving agent marker shows Reload Window; the stripping policy is unchanged.
- Check locks: a stale lock is taken over by an atomic rename so only one window wins, the running window refreshes its lock every 15 seconds (a long check keeps it), and an explicit Refresh that waited on another window's lock runs a fresh check instead of taking the shared result.
- Smaller fixes: a direct question is tracked per op run instead of per tab, model ids holding an at sign are no longer cut, a duplicate anchor assignment in the run service was removed, Open Logs with no log also says so in its card, and script errors differing only by a number are throttled as one.
- Stop, the check timeout and the watchdog now also end processes whose parent already exited, by reading the process table first and ending only the descendants of the check that was started; a stale check lock that cannot be moved is reported, and the lock heartbeat is written atomically.
- Brief for AI Tool: Undo AI Edits after a follow-up brief restores the first brief's backup (the state before any AI edit), and a refused Undo of a brief saved before a window reload still names a clickable file; Brand words: Switch Off, Switch On, Accept, Not a Brand and Remove offer Undo only when the word really changed, a rejected run no longer leaves the fold stuck, and a click with no project folder open says what to do; Translators: a failed write's button reopens the tool that failed (named "Reopen It's Fine", not Try Again), and with no tool offered the row says to open Problems.
- A check that is stopped or times out on Windows now finds and ends helper processes it started even when PowerShell is missing or blocked, by reading the process list through `wmic` as a second source, and logs in plain words when neither could be read.
- A stopped or timed-out check on Windows now also reads the process list through a Windows Script Host query (cscript) when PowerShell fails, so helper processes are still found on Windows builds where wmic has been removed.
- Rule repairs now pass a changed-only-the-targeted-span guard (hub/repair/span_guard.py): a repair that edits more than its rule states, or leaves a new double space, stray mark, new script or truncated word, is skipped with its reason (repair.skip.span_exceeded); the 59 repairs the preview offers were audited in docs/analysis/rule_repair_audit.md and all pass.
- english.leftover again flags English glued to native letters (`ВлияниеCascade Delete`), a kept English function word (`依存関係 in pubspec.yaml`) and an English phrase repeated outside brackets (`빠른 저장 Quick Save`), which the leftover-English exemptions had hidden; an English slash alternative such as show/hide is no longer blanked from the English alone. Measured per project in `docs/analysis/checker_exemptions_audit.md`
- Translate: starting a translation for another project while one job runs is accepted and queued in the helper's line instead of refused as "another run is under way on this screen"; the card says it is queued behind the running project and offers Open Activity.
- Setup > Models lists each model once: a model that is on the Engine's model rows now has its Compare tick and its why-it-cannot-run line on that row, so the compare card only keeps the models those rows do not hold (the larger model's sizes); nothing was removed.
- Setup > Models offers the project's texts only while a project is open, labeled with its name ("Texts of my_app") and with no project picker; with no project only the sample texts are offered and a project question is never asked.
- Fix This Language, Try Again and Brief for AI Tool again keep the first brief's backup: a re-make passes the first run to the hub (`make --root-run`), so Undo AI Edits stays offered, and the Undo line that cannot be offered now carries a Check Result button.
- Fix This Language no longer says "at least" or hides the translator count on a fully loaded language, and a flow halted by a stop or a failed brief shows its verdict once every brief it made is checked.
- Follow-up Undo no longer overwrites a hand edit made before the follow-up brief was made: a round-two edit is attributed to the chain only when the file was at the recorded state when the brief was made; the withheld-Undo messages carry no raw error text, split a never-checked first brief from a damaged record, and offer the backup folder as an Open Folder button; `make --from-brief` refuses an undone brief; the restore summary reads "1 file is back".
- Fix This Language: Check Result clears a halted flow only when that run checked every brief and the flow had made every planned brief; a stopped or failed check, or a part that was never made, keeps the halt and its Try Again note, and the unmade part is not counted as left for a translator.
- Brief for AI Tool: a re-make passes the first run as the chain root only after the first brief was checked, a follow-up passes it too, a saved brief after a window reload restores the chain's first run, and a first run the hub no longer knows makes one fresh brief with a plain note saying Undo now covers only later edits.
- Brief for AI Tool: Check Result is offered beside a withheld Undo only when reading again can clear it; a file edited since, a missing backup folder or an unchecked first brief keep their own Open File or Open Folder button instead.
- Brief for AI Tool: Undo AI Edits stays available after a window reload for follow-up and re-made briefs (`handover list` now returns `root_run`), a re-made brief whose first brief was never checked records the first run at its first check so Undo works, and the "first brief never checked" text says what to do.
- Check Result no longer adds false "keys removed" and "texts changed" warnings when an edit left the language file unreadable; the one warning for the file stands.
- A damaged saved brief (a manifest with missing or wrong parts) is treated as no brief instead of crashing Check Result, the list and follow-up briefs.
- A re-made brief only joins an earlier backup that holds a copy of every file it lists; otherwise it makes a fresh backup, so Undo AI Edits never covers fewer files than the brief names.
- Fix This Language keeps what the first AI round fixed when a follow-up brief replaces the brief: the translator count no longer grows by the texts already fixed.
- Copy Brief errors no longer print the system's error text (code and full path); they say what to do and keep the brief file clickable.
- A follow-up made after its first backup was lost no longer promises an Undo the tool will not offer.
- The brand-list settings folder listing is no longer reused when the folder changed within one file-system clock tick.

### Updated

- Compare Models is now Models, placed right after Engine in Setup, and holds the model choice, sizes, download, upgrade, checks, speed test and the model list notes; Engine keeps Ollama, llama.cpp, how models run, backup models, sign-in, keys and disk, with a one-line Models status and an Open Models link (and the reverse on Models).
- Links that ask for a model (Choose a Model, Other Models, Change Model, Choose a Size, download and no-model fixes) now open Models instead of Engine.
- A queued row in Translate > Activity now reads "Queued behind <project>, N ahead." (the run bar's count, now one shared source) instead of "Runs next" or "Runs after the jobs above it".
- Messages that pointed to Setup > Settings, Engine, Models or Projects now name the new place (This PC > PC Settings, Background Helper, Engine, Models, Projects, or Setup > Project Settings); the Developer functions and daily online check options moved to the This PC gear.
- This PC > Engine labels the Translation files step "This project: {name}" while a project is open; the Allow Step controls in After Translating are labeled "This PC"; the read-only Checked projects list in PC Settings shows only with developer functions on.

### Internal

- A prompt version bump now fails a test until the brand-free parked-text set is reviewed, and the brand list lists the project settings folder once per change instead of once per text.
- Spawn policy in one place (`pageGate.ts` OwnerSignal and SPAWN_PATHS): the readiness proof now fails only when an owner-signaled spawn would leak a marker; new tests for the policy, the click-to-helper path with a fake helper (`translate.click.e2e.test.ts`), the machine-wide check lock across four windows (`checks.lock.windows.test.ts`) and the Python owner guard with and without markers (`hub/tests/test_owner_guard_markers.py`).
- Text-style row actions use a new button kind `text-action` (class `btn-text-action`) instead of the link kind; the style guard fails a constant holding the link kind used as a button kind, and genuine navigation keeps the link kind with the arrow.
- Error-handling audit long tail closed in `extension/src`: every event-listener body, floating promise and child process is trapped or reports itself; `plans/error_handling_audit.md` has the re-scan totals (391 sites, 68 flagged before, 50 flagged now, each with its disposition); new `hubCrash.ts` reader with fixture-envelope tests in `hubCrash.test.ts`.
- Test guard fix: the sidebar test that forbids the extension opening its Output channel by itself now allows only the error toast's user-click Show Output callback (exactly one `channel.show(true)` in the showOutput wiring) and still fails on any other `channel.show(` call.
- Publish resume detection finds the release commit by its subject below newer commits, so a run aborted after another commit landed still recognizes and finishes its partial release (`find_release_commit` in `publish_flow.py`)
- Brand list hardening: contracts `brand-list.v1`, `brand-list-view.v1`, `brand-change.v1`, `brand-suggestions.v1` in `docs/contracts/` with a test that their schema ids match the code; a project whose registry name differs from its config name is proven to store and read brand words under one name; a project override file is no longer read by a name that differs only in letter case (`hub/spans/brand_list.py`).
- End-to-end test of Brief for AI Tool (`hub/tests/test_handover_e2e.py`): plan, make, AI edit, check, hand edit, check and `restore --apply` Undo through the real CLI in a temp hub; the extension now reads the restore answer's `files` as plain strings, so the refused-Undo link no longer comes up empty.
- Hub backend of Brief for AI Tool: `translate.py handover <project> plan|make|check|list` (package `hub/handover/`, contract `docs/contracts/handover.v1.md`) makes per-language, per-group briefs of at most 40 texts, copies the listed files into the backup folder before a brief exists, and checks the files afterwards (fixed, still open, other problem, untouched, key removed) with the existing Undo; `problems_export` now exposes `suggestions`, `glossary_of` and `register_of`.
- Regression tests simulate the bad environment (CLAUDE_AGENT_SDK_VERSION, CLAUDECODE and CLAUDE_CODE_ENTRYPOINT set in the parent): every spawn path of the extension (direct run, download, Compare Models, check, helper start, stop and restart) must hand its child no marker, a stale helper that refuses as an agent session is detected and replaced, every project name shape reaches the helper queue as a valid name or as the tool-wide null scope, and the Python guard (hub/tests/test_readiness.py) still refuses a process that has the markers.
- Error trapping, Python side: `build.py` and `publish.py` run under `hub.crash.run_guarded`; the swallowed `except Exception: pass` sites in install checks, detach, the Windows signal readers, the Qwen and NLLB engines, the Ollama request log and the app-database folder read now log through `crash.note` with context (the app-database read is narrowed to OSError, sqlite3.Error and ValueError); `taskkill`, `pkill` and `typeperf` exits are recorded with the stderr tail through the new `crash.note_exit`; bare file and JSON reads in hub and i18n go through the new `safe_read` helper, which keeps each exception type and adds the file and purpose; `brands` registered in the entry-dispatch expected list and the scripts README table.
- Tab op failures (G4 of the error audit): `registry.ts` wraps every tab controller (`screens/tabs/tabTrap.ts`), so an op or confirm that throws is logged with the tab and op, its busy state released and the card line drawn; temp-file hooks, the scan, history and language void promises and the report opener (`safeSpawn`) report too; `tabTrap.test.ts`
- Dashboard script failures: every catch, timer, promise chain and handler in dashboard/js reports through kit.reportError and draws the error in its own card (G7, G8 of the error audit)
- `kit.fold` takes `count` or `fact` for its pill and marks a header without one; `screens.collapsible.test.ts` mounts Setup > Engine in every fixture state and scans every screen for raw details and fold calls without a pill; style guide 7.17
- The Activity tab's remaining-log links carry the arrow-right mark so the link-kind style guard reads them as navigation links.
- Converted askConfirm sites carry `direct: true` with a why-comment; tests assert it (`after.tab`, `project.settings`) and the Translate rig keeps a bar only under the "Ask before every file change" option.
- `LlamaCppBackend.quant_override` and `RoutingClient(quant_override=)` carry the per-run size on the backend object only (engine settings are never written; `test_llamacpp_bench.py` asserts it); `run_meta.json` gains `quant`, which `bench.resume` compares.
- `pageGate.withoutAgentMarkers` and `agentRefusalText` twins (`AGENT_REFUSAL_HELPER`, `AGENT_REFUSAL_TERMINAL`, `isAgentRefusal`) mirror `schema.agent_refusal`; `failureOutcome` returns a `fix` button, `TabContext.jobAction` returns a `JobFailure`, and Activity has a `jobs` run slot.
- `RunState.userStarted` marks runs a person started (`startedByPerson`); `test/unit/refusalWords.test.ts` and `test/unit/runService.queue.test.ts` cover the project name, the mark and the failed-job card.
- `kit.pill(node, count, label)` is the one count pill (kit.fold `countLabel`, grouped-list `countLabel`); `section()` fix lines take an `inside()` test, and `more()` takes `onToggle`; `screens.kit.test.ts` and `engines.screen.test.ts` cover them.
- `kit.fold` takes `fixes` (reason and button per warning, shown only while the section is closed); `projconf._refresh_stale_copy`, `_mark_removals` and the reserved `removed_keys` key keep a removal apart from a part an older tool copy never held (`test_projconf.py`); `languagesHarness.screen` takes the remembered fold choices.
- `brand_list.effective(project=)` now reaches the parser (`parse(project=)`, `ValidateContext.project`), the verdict memo, repair, variants, write, audit, lookup, failed report, source lint, old checks and the saved-translation judge, so a project's accepted terms and switched-off defaults change masking and `dnt.count`; `mt_fallback.use_project_brands` selects them for the legacy shield; `test_brand_list_project_wiring.py` covers it.
- Two red unit tests fixed: the helper restart note now uses three static string keys instead of a built key, and the agent-marker test asserts the current rule (every child drops all markers) with explicit environments.
- extension/src/errorReport.ts is the one error facility: reportError(context, err, options) with safe, safeHandler, safeCommand and a global unhandledRejection/uncaughtException net, identical repeats counted not re-shown; extension/src/safeSpawn.ts reports every child-process failure mode (start failure, non-zero exit with stderr tail, timeout, malformed JSON); dashboard kit.reportError and the window error hooks forward to it through the clientError message; every registered command goes through safeCommand; the run spawn, check child, helper start and exit, hub command runner, status poll and timers, screen op dispatch and message listener are wired to it, and plans/error_handling_audit.md lists every site still untrapped
- Error reporting for the extension's top-level files (G2 of plans/error_handling_audit.md): every `void promise()` in extension.ts and suiteHost.ts reports on rejection, editor listeners, the start-up timer and the subscription disposers are wrapped, hub command exits (report, setup check) reach the log with exit code and stderr tail, and an unreadable session file, a non-JSON daemon answer, unreadable setup output, an unexpected bridge failure, a failed protected-folder probe, a failed cache, lock, journal or envelope write and a failed hover report with the file named
- Style, string and inventory guards green again: plain words in the folder and project-readiness strings, navigation-only link buttons, inventory rows for engines model-folder, handover and brands, llamacpp.quant also declared by Compare Models.
- Reworded two suiteHost strings to plain words (finding to problem) to pass the style guard; the l10n bundle is regenerated.
- `hub/tests/test_safe_read_sites.py` drives the `safe_read` rewrite in modules that had no test (models, pc_profile, site coverage, guard, tm_sync): same exception type, file named; three double-wrapped `loads(read_bytes(...))` sites now pass the path so a bad-JSON error names the file.
- `translate.py readiness PROJECT [--extension-version X] --json` is a read-only command (readiness.v1) that reports the agent session markers its own process carries, the project as the helper queue names it, the graphics card lock (free, held, stale) and the tool and extension versions; it starts no model and writes nothing.
- `bench_run --quant ID=SIZE` (repeatable, e.g. `Q4=UD-IQ1_S`) runs one named size of the llama.cpp model against another model for that run only; the size and its download figure are recorded in the run and named in the report.
- `translate.py brands suggest <project> [--json]` lists brand and do-not-translate candidates found in the project's English texts (names like JSON, llama.cpp or OLLAMA_MODELS used in 3 or more texts, plus capitalized mid-sentence words that pass a shape filter), with use count, example texts and file keys, skipping terms already listed or rejected; `brands accept` and `brands reject` record the decision (read only scan, no model).
- `engines model-folder --set FOLDER | --default | --undo CURRENT PREVIOUS` sets, clears or restores the user's OLLAMA_MODELS (Windows) with an exact Undo, and `engines status` / `llamacpp status` list every hub folder with its size and the free space of its drive (`hub.engines.folders`, `hub.engines.model_env`).
- Crash handler for the entry script (`hub/crash.py`): an uncaught exception now writes a `saropa-cause:` line with plain what/why/what-to-do and the log path, appends the full traceback to `reports/errors.log` in the hub folder, prints a JSON error document (`ok:false`, `cause`, `detail`, `log`, `exit_code`) on stdout for `--json` commands, and exits 70; the helper's HTTP 500 envelope carries the same plain cause with its reference and log path, and a bad `Content-Length` is answered 400. Swallowed errors in 17 best-effort sites (issues, MCP guard, held-text digests, levels page, Logs list, keyscan and helper run close, llama.cpp stop, Ollama memory note, machine-translation and Qwen model calls, winget lookup, GPU sample) now leave a record through `crash.note`.
- Tests for the go-between under `-I` (`hub/tests/test_engines_detach_isolated.py`), the error log flood guard, fail-closed redaction and pipe handling (`hub/tests/test_crash.py`), the quiet app database (`hub/tests/test_active_store_quiet.py`), and the other fixes above in their own test files.
- Extension l10n bundle regenerated with `node tools/l10n.js`: adds "PC Settings", "Background Helper", "Project Settings" and "Runs translations in the background while this PC is idle.", drops the unused "Settings", so `contract.test.ts` passes.
- Tests and inventory rows for the brands and handover commands: `brand_suggest` fixtures fixed, inventory rows added in `extension/src/inventory.ts`, and the brands command listed in the entry dispatch tests and `scripts/README.md`.
- Error audit groups G3, G5 and G6 closed: timers, void promises, listener bodies and child processes in screens, checks, services, git and siblings now report through the one error facility, and non-JSON check output, an unreadable Python probe, bad lookup and render reply lines, a failed process list, git start failures and a failing Chats lookup are reported with their source named; tests in `extension/test/unit/errorCoverage.test.ts`.
- Resolve Conflict now merges plural branches (the other side's "=1" singular is no longer dropped when one side is kept) and, for texts differing only in edge whitespace, keeps the side matching English (joiners ", " and "; ").
- The extension's code is bundled into one `out/extension.js` with esbuild (new dev dependency) by `build.py package`, so the .vsix holds one extension JavaScript file instead of 147 and vsce's bundle warning is gone; the package check now requires `main` to be that bundle and refuses other extension code or a relative require left in it.
- One brand and do-not-translate list: `hub/spans/brand_list.py` holds the shipped terms once (scopes parser, shield, whole_string) and returns shipped + tool-wide `do_not_translate` + project terms + accepted suggestions; the span parser, `mt_fallback`, `dictionaries`, `bad_translations`, source lint and the validate parse cache and memo key read it, so the tool-wide setting now reaches masking and `dnt.count`; decisions persist in `settings/brand_list.json`; `test_brand_list.py` covers it.
- Tests for the one-click paths (commit check, switches, sign-in; irreversible deletes still ask), the failed process list report, the test-count child exit record, the safe_read sites (json_io, audit_coverage, followups, manifest migration, display parse, JSON scalar), the keyscan close-failure log and the no-override llama.cpp backend.
- Models tab hosts the Engine controller for the moved parts (`engine:` op prefix, per-variant anchors in engines.js `create("models")`), with tests for every moved confirmation anchor.
- UI style guide 2.1, 2.3, 2.4 and 2.9 reworded to the shipped structure: sidebar sections Translate, Check, Setup, This PC, their tabs, the This PC header label and the scope areas.
- Seven failing guard tests fixed: the translators strings file joins the hub's translation config, crash.py and brand_list.py are listed as non-catalog writers, the dashboard script guard exempts error-log context labels, the test selector ignores folders a test makes itself, the screens command reads camelCase tab ids (projectSettings), and the locale-filter check reads _main.

---

## Changelog History

For earlier changes see [CHANGELOG_HIRSTORY.md](./CHANGELOG_HISTORY.md)
