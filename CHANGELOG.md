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

---

## [0.5.0] - Unreleased

The Settings sidebar icon is yellow or red only while a setup item is open.
[log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-5-0)

### Added

- Qwen4-35B-A3B (`qwen4:35b-a3b`) is in the model list and the online check reports it as out; it needs Ollama 0.40.21 or newer and about 43 GB of graphics card memory (an estimate over its 37 GB download), so an 8 GB card shows it as too big and does not offer it, a card with room is offered it as a download, its translation quality is unverified, and it is never chosen or downloaded automatically.
- Import Corrections takes a filled Problems export as it is, records AI answers as machine text (`--origin ai`, never as your own and never over protected text), accepts an optional `resource` per answer, and its report lists each refused, drifted or conflicting row by text ID with a plain reason, what each write changes, and the backup run for Undo.
- `translate.py problems_export <project>` writes every translation problem of a project into one UTF-8 file for an AI: every row with no 500-row limit, the rule-made fix or the reason there is none, instructions, the glossary, the register and an empty `overrides` list that Import Corrections reads back; it takes the Problems filters, saves no check and runs no model.
- A project can list its own steps to run after translation finishes (`after_run` in its settings, `translate.py after_run`): each step runs only after you enable it on this PC, a changed command needs enabling again, running automatically is off until you turn it on, a step that uploads or cannot be undone asks first, a failed step stops the ones after it, and each run keeps its output, plain-word result, time and log; the Saropa Contacts upload is offered ready-made and says that it uploads without asking, deletes server files of removed languages and commits locally. The Setup > Languages section for it follows with that page.
- "Translate when the PC is idle" now works: turning it on in Setup > Settings starts the background helper with VS Code and queues one idle job per included project with missing texts; it is off by default, and when something stops it the switch's group names the reason with Start Background Helper or Check Again beside it.
- Translate > Finish lists the translation files Git reports changed, opens VS Code's own diff for each (Show Changes), and commits only the ticked files by path on the current branch with an editable message ("Commit {n} Translation Files"), leaving anything else you staged untouched; the tool's history files are listed apart and left out unless ticked, Undo Commit works until the commit is pushed, "Push to {remote}/{branch}" is its own click, and Open Source Control opens VS Code's view.
- Per-project choices "After review, commit the translation files" and "Push after committing" (both Off): when on, a translation run's changed translation files are committed by path once Review has nothing waiting in their languages, and pushed if asked; a refused commit or push shows on Finish with Git's own words and its fix.
- Setup > Languages, second in Setup: the project's languages with their share translated, Add a Language and remove, the "Changes to this project's files" switch, the translation files with the Flutter text list folder and English file shown ("found automatically") and Change…, Regional English, and how the project is translated, with its languages in background runs; whether the project takes part in background runs is shown read-only (set on Setup > Projects).

### Fixed

- The "more texts translated wrongly" notification says a check found them, since which check, what ran or changed in between and the reasons with counts, and offers Show These Texts instead of a "Do not show again" that silenced these alerts in every project for good; failed runs always notify; an alert that is off is marked on Setup > Settings and Turn Alerts Back On is in the status menu; the new What Is Running list (sidebar pulse button, status menu, or the status bar while a check runs) shows this window's checks and runs, the background helper and its jobs, and the tool's and models' processes from every window, with project, done of total and time spent, and says whether any model or translation is running.
- Packaging the install file works again, and the Saropa Contacts after-translation preset starts the standard build of the Python that runs the tool instead of one PC's install folder.
- When Ollama refuses a download because it is too old for the model, `engines pull`, the Setup download and the old pipeline's automatic download now say to update Ollama instead of showing only Ollama's error; on Setup > Engine the refused download's card then looks up the newest Ollama by itself and offers Update Ollama right there, or says what to do when no newer release is out, this PC has no update command, or the lookup got no answer (Look Again), and `engines pull` at the console prints the update command after the same lookup.
- After an update, a window still running the older version says so on every screen with Reload Window, writes no repairs until then, and no longer points the commit check back at the old version.
- VS Code no longer warns that Saropa Translate took a very long time and blocked other extensions: a very large answer from a background check is no longer copied again and again as it arrives, and a check that prints too much is stopped.
- Run > Review shows Approved and Locked texts in large projects again: it asks only for the rows it displays (new `levels list --review-rows`).
- The Settings icon in the sidebar is no longer yellow when no setup item needs anything.
- A language shown as Brazilian Portuguese (or another named variety) now draws that variety's flag, even when the project's code is plain pt.
- Sidebar spinners stop: Saropa Lints rewriting its findings file no longer starts the project check again, a change in the shared `.saropa` folder during a check marks it out of date instead of queueing another, and a check spins only its own sidebar row.
- The sidebar Translate number is now what the next run translates (the same number as its tab), not every missing text summed over all languages.
- A clicked sidebar row no longer stays highlighted after its screen opens, so only one row looks active.
- `repair --json` and every other JSON command now print UTF-8 from any console, so an accented translation redirected to a file no longer comes out in the Windows code page.
- Reports > Export Report no longer has fewer warnings than Problems without saying so: the check's audit file now also holds the old checks' warnings and the ID of each missing text, and the saved line names how many warnings the report leaves out, which Problems lists.
- The "When translation runs" settings group no longer shows a green status while idle translation cannot run: off reads neutral, and blocked reads yellow with its fix.
- Translate's "Open Overview" for adding a regional language now opens Setup > Languages, so a translation task no longer sends the user to a Check page.
- Review's "Made by" line on approved and locked texts now names the engine and model from the language's history file, and a text with no recorded maker shows no line instead of "not recorded".

### Updated

- Projects now start left out of background and idle runs: registering a project (including the silent registration on its first check) no longer includes it, so a project joins unattended runs only when the owner turns it on.
- The screen header and the status bar (while no screen is on view) now say what is running, how far it is and the time spent; a failed check ends there with its name, the time and its fix.
- Icon-only buttons ("…", (i), ×, Refresh) use VS Code's quiet toolbar look instead of a filled blue square, so they no longer read as alerts.
- Each status is marked once: a plain icon and word with no pill outline, no colored names or titles, and tab counts in VS Code's plain badge (the headline carries the level).
- The Allow/Disallow Changes line no longer sits in the Overview, Translate and Review headers once changes are allowed; Allow Changes appears only where a write is blocked, now inside the Regional English and Flutter text list cards too, and Disallow is the switch on Setup > Languages.
- The fix button beside a warning (Allow Changes, a failure's fix) is blue.
- Problems: the primary is now "Fix {n} Texts by Rule" and runs on its click with no question; a line under it says Fix edits by fixed rules, does not translate again and keeps a backup, and the result line offers Undo, which puts back exactly what that Fix wrote.
- Problems: a plural suggestion is never written by Fix; its row says "Check that each plural form has the right word for its numbers." with Accept, Edit and Reject (the "Read before writing" tag is gone), and Reject leaves the text for a hand edit.
- Problems: a broken text with no safe fix says why on its row, with Edit and, for a plural form that needs new words, a gray Translate Again whose question names the language and model; "Show {n} Without a Fix" filters to those texts.
- Problems: the totals reconcile: one line per kind in its own unit (broken texts must be fixed, texts that may be wrong, texts not translated with Translate These, English texts no code uses), a note that each text in each language counts once under its worst problem, and no grand total; texts found in code and texts runs skip are named on their own lines as outside the May Be Wrong count.
- Problems: the chips read Must Fix, May Be Wrong, Not Translated and Unused; the list header says what the chosen chip shows and, when a text with two problems puts the groups above the total, says so.
- Problems: broken texts are one block at the top with one marker and a guided path: Fix by rule, Check suggested plural words, Write the rest by hand, each text in one step so the counts add up, "{done} of {total} fixed", what is left after this step, and one blue button for the current step; steps 2 and 3 walk the texts one at a time (Accept, Edit, Reject; Why, Edit, It's Fine, Translate Again) with Previous, Next and Show as List ("Accept {n} Ticked"); another chip shrinks the block to one line; with nothing broken the block walks the warnings, and with only missing or unused texts it offers Translate or Remove; the red markers on chips, groups and rows are gone.
- Problems: in a window older than the installed version the block says so with Reload Window as the only blue button, Fix, bulk Fix and Accept are off with that reason, and the header's line steps aside on this tab.
- Problems: every group of the list starts closed as one summary row with its text count (unit in the tooltip), its languages and one gray action naming its number ("Fix 3 by Rule", "Check 4 Suggestions"); the open or closed choice per group is remembered.
- The Problems and Issues tab badges name their unit in the tooltip ("9 broken texts"; "3 open issues: one per kind of problem in one language").
- The screen header's "Open Warnings" button is now "Expand All" and opens every closed section of the tab.
- The sidebar follows the job: Setup, then Translate (Translate, Review), then Check (Overview, Problems, Issues, Reports); "Run" is renamed Translate and "Audit" is renamed Check, on the sidebar and the screen titles alike.
- Benchmark is now Setup > Compare Models, an optional step between Engines and Settings, and its results offer "Use {model} as Default" for the best passing model on this PC (the same change as on Engines).
- Only Translate, Review, Problems and Issues show a number in the sidebar, and each tooltip names its unit ("499 texts to translate in 3 languages").
- The blue dot in the sidebar marks the next step of the job: the engine while it is not ready, then texts to translate, texts waiting for review, the first project check, then wrong translations.
- Get Started moved to the Setup menu, and its steps follow the job: engine, languages, compare models (optional), translate, review.
- Setup > Settings is tool-wide: "This project" keeps only the assistant choices for this project's runs, the project's language list and the "no languages" warning leave it (they move to Setup > Languages), and an Allow Changes button shows there only while changes are blocked.
- The background helper has its own Settings section, "Background and idle runs", with Start/Stop Background Helper for every user instead of a Developer-only drawer.
- Update Flutter Text List runs on its first click with no question first; it keeps a backup of the old list, and the list card offers Undo, which puts the old list back unless the list changed again since (then it says so and changes nothing).
- Setup > Engines is now Setup > Engine: its headline says "Engine ready" or "Setup is not finished" and carries the next step's button; Models, sign-in start, online services and "Folders and disk" are closed sections that keep a warning's fix under their header; Choose New Folder is no longer blue.
- Review: the tab-wide Redo sits in the headline, which says how many texts a check stopped; only chips with texts show (empty ones behind "Show Other Groups (0)") and none is colored; every language group starts closed with its own fix ("Redo 54 French Texts", "Approve 54 French Texts", "Keep 3 New Japanese Texts") and no red edge, name or pill; rows carry no status word; "Maker not recorded" is gone; the Model and "Old text found in" pickers moved into "Narrow the list", which now shows again.
- Issues: a top block states the count with one blue button for the first open issue's fix; the kind groups start closed, each with its count, how many need work and a gray "Open Issue" button; each issue card keeps one blue button; "Translate {n} Texts" now opens Translate with that language chosen instead of running from the card.
- The project's Allow/Disallow switch now lives on Setup > Languages as "Changes to this project's files: Allowed / Not allowed"; the Developer list on Settings still lists every project.
- Setup > Settings lists "Default languages for new projects" again, and they now take effect: a project with no languages of its own starts with them, and its first change saves them into the project.
- A project can set one tone for every language, with per-language exceptions ("Same as project" follows the whole-project tone).
- Setup > Settings gains controls for settings that had none: the fixed-translation list (add and remove terms), the overnight start, stop and days, and "Pause when the PC is busy" (Pause sooner, Recommended, Pause later) in place of nine separate numbers.

### Internal

- The model list marks the Qwen4 license verified after a full read of its LICENSE file (recorded with its hash), points its license link at the plain LICENSE file so Get License Text can fetch it, and watches the guessed sizes qwen4:9b and qwen4:14b, because Ollama's registry has no tag list.
- Ollama's "too old for this model" refusal is one shared, loosely worded match (`hub.causes.is_version_refusal`) and a new cause code `ollama_too_old`, with tests for both known wordings, likely rewordings and the Qwen4 row on the Engine screen.
- The UI style guide (5.2, 5.4) and the style guard tests cover the toolbar icon look, the blue safe fix, one status marker per fact and the header without the allow/disallow line.
- Finish's Git work runs the git program VS Code's Git extension uses, without a shell or terminal prompt; tests use temporary repositories and a temporary bare remote only.
- Groundwork for the Problems screen: the repair preview now names the text, language and reason sentence for every broken translation without a safe fix, and the extension keeps that reason on the row and separates fixes that must be read first; the screen does not show either yet.
- The screens' shared grouped list gained summary rows (name, count with its unit, one status, one fix button, optional start-closed), paging inside a group (50 a page, "Showing X–Y of N", Show 50 More, Previous and Next), compact one-line rows that open to the full card, and Select All {n} across pages; no screen uses paging or compact rows yet.
- The helper card's data builder (helperView) moved to helperClick.ts so Translate and Settings draw the same card; UI style guide 2.9 and 5.2 describe the tool-wide Settings page.
- `projconf change` gains `add-after-step` and `remove-after-step`, and `docs/contracts/after-run.v1.md` documents the new command's documents and consent rules.
- Shared Undo for reversible actions (`extension/src/screens/undo.ts`, `kit.undoLine`): a tab offers Undo for a write's backup run in the same card, and `restore --run ID --apply` now also undoes whole-file runs (`hub.write.file_undo`), refusing when a file changed since; `manifest --json` on a write names its `backup_run`, and a manifest write without a backup is refused.
- New helper action `jobs.queue_idle` (`daemon/idle_jobs.py`) and extension service `services/idleRuns.ts`, with focused tests; catalog row A20 is writable.
- The problems export strings file is listed in the hub's own translation config, so audits cover it.
- Setup > Languages composes Overview's and Translate's existing actions (their builders are shared through SaropaOverviewParts and SaropaTranslateParts); the Flutter text list place moved from Translate's tab memory to a shared store (manifestPlace.ts); the Get Started step id is now "languages".
- CLI: `settings pause-preset NAME`, `settings show` reports `pause_preset`, `levels list --made-by` adds each text's engine and model, and the project config gains the `set-register-all` and `use-default-languages` changes and the `locales_from_defaults` field.
- The translation-memory database and export settings keep no screen control, since nothing in the tool reads them yet.

---

## [0.4.3] - 2026-12-03

Flutter plural messages whose forms silently replace each other are now caught, and each language says which of its texts are translated wrongly or may be wrong, why, and offers the fix.
[log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-4-3)

### Added

- French translations of the tool, dashboard and extension texts, and the first Arabic dashboard texts.
- Checks find Flutter ARB plurals holding `=0` and `zero`, `=1` and `one`, or `=2` and `two` together, nested ones too, where the later text silently replaces the earlier: such a translation is broken and is not written, and the settings check reports the same in the English template with file and line.
- Problems rows for this open the language file at the text's line, and the commit check's text report names `file:line`.
- Setup > Engines has a "Start Ollama when this PC signs in" switch (Windows, your account only, off by default): it starts Ollama with no window, shows what sign-in does now, reports anything else that already starts Ollama (startup entry, scheduled task or service) instead of adding a second one, says when tasks or services could not be read, asks before changing anything, loads no model, and removes only its own entry and files; the same is `engines ollama-signin status|on|off`.
- The sign-in card and `engines status` say whether Ollama answered after the last sign-in start, with Start Ollama in the card when it did not and Ollama is still not running.
- A run blocked because Ollama was not running now offers Run Again in the same card once Ollama answers; it asks the run's usual confirmation again and nothing runs by itself.
- Audit > Problems shows each problem text's translation file and line, what the check found, and an Open File button; showing one language lists its own texts even when the shared list was cut short.
- Problems has a Doubled plural forms card that lists the language files and, in a collapsed section per file, each text before and after the fix; one confirmed press removes the extra form, changing nothing else in the files, with a backup, only where changes are allowed. Where the language uses `zero`, `one` or `two` for that number alone the keyword goes and `=N` stays; where it uses it for more numbers (Russian `one` for 21 and 31, Bengali and French `one` for 0) `=N` goes when the keyword form writes the number, and otherwise the text is left for a hand edit with a sentence saying what to do. Also `translate.py plural_forms <project> --preview|--apply`; `--preview` prints each change before and after.
- Checks find Flutter ARB plurals with an `=0`, `=1` or `=2` form that does not write the number where the app also shows that text for other numbers of the language (a Russian `=1` text for 21 and 31, a French or Bengali one for 0), with file, key and line; such translations count as broken and come up for translating again. Translating now writes those as the `zero`, `one` or `two` form with the number instead, and repairing does so where the `=N` text writes its number in digits once; a text that writes its number in digits is flagged even when the count is also written outside the plural.
- A running translation has a Pause button: the texts already written are kept and the run waits in its own bar with Resume and Stop, also after the editor restarts; the run bar also shows words a minute and the expected end as a clock time once there is enough to measure. Also `translate.py run <project> --pause-file <path>`: create the file to pause, run the same command again to resume.
- Regional varieties (WS27 task 9), for a language whose project config sets `varieties.<language>.base`: translation runs, Translate Again (`redo`), queued jobs and the Issues count skip the region tags made from the base (pt-PT beside pt, and pt-BR when it is the base), so a text removed from an "only differences" file is not translated again; the bare language is asked for its base variety by name (a `language_names` entry on it is ignored); engine translations already in those region files are replaced by the next `variants` run, counted first in its preview (set `enabled: false` to keep them); zh-TW and zh-HK engine output gets the Chinese vocabulary rules before it is checked and written, and `variants` applies newly added rules to existing translated engine values whose English has not changed, listing those made with a since-changed rule for Translate Again; `doctor` names each skipped tag with its base. Projects without such a setting behave as before.
- Regional varieties (WS27 task 11): `translate.py variants` takes `--language LANG`, `--adopt-unknown` (with `--locale`: also replaces that tag's texts of unknown origin), `--remake-adapted` (with `--locale` or `--language`: the rules replace model-adapted texts, no model) and `--adapt` (after the rules, the model adapt pass for languages whose settings turn `adapt` on; it needs a chosen model, an approved project and the owner's go-ahead, all checked before anything is written; `--adapt --dry-run` only counts); its preview document (`--dry-run --json`) gains a `varieties` block with each regional tag's base, counts, texts waiting for their base split by cause, outdated texts and model candidates, each resource's fallback and each language's written-in detection. `projconf change` gains `set-variety-base`, `set-variety-adapt`, `set-variety-enabled`, `set-variety-written-in`, `set-variety-fallback`, `add-keep-base` / `remove-keep-base` and `add-variety-phrase` / `remove-variety-phrase` (with `-many` forms); a base or written-in change needs Allow Changes and, when it takes effect, marks the bare texts written for the old variety outdated so Translate rewrites them (text unchanged); `projconf show` sends each language's variety settings and detection and each resource's fallback. The project check, Issues and coverage no longer count a text missing from an "only differences" regional file as missing.
- Regional varieties (WS27 task 12): Audit > Overview's "Regional varieties" row (replacing "Language varieties") shows per language the base variety (the default marked, with Use as Base until one is chosen, and an inline Switch Base / Keep question when the switch marks existing texts outdated), ticks for the regional versions the project ships, Make regional versions and Adapt with the model switches, what the existing texts were written in with its evidence (two Written in buttons when it cannot tell), Convert or Remove Name for an old variety name, the texts that always match the base and the phrases the rules never change, and per translation file Full copies (Default) or Only differences. Run > Translate's card becomes Create Regional Varieties: it writes regional English and the regional versions of other languages (ticks per version), offers Adapt with the Model when a language has it on, and shows each waiting or outdated count by cause with its own fix (Add, Translate, Written in, Translate Again, Remake with Rules, Review, Keep Engine Translations, Replace With Rules, Convert, Remove Name). Review gains Keep As Is for outdated texts (`set --keep-as-is`, the same text marked current) and opens on English changed from those fixes. `projconf change --op convert-language-name` turns an old one-name or joined variety name into base, written-in and region settings; turning a language's regional versions back on needs Allow Changes and marks texts outdated when its base was switched while it was off. The offered variety names now come from `hub/variants/varieties.json`.
- Regional varieties (WS27 task 13): `translate.py variety_preview <project> [--locale TAG] [--limit N] [--offset N] [--json]` shows, without writing anything or running a model, the base text beside each regional text the next `variants` run would write, with the changed words marked, the text there now and who made it, removals, and texts a check would refuse (document `variety-preview.v1`). Run > Translate has a Regional differences card under Create Regional Varieties that fills itself from it, one pick per regional version, changed words struck and underlined, and Show more.
- Repairing a non-ARB ICU plural that lacks the `one` form now builds it from the `=1` text where that text writes its number as one standalone digit and the language's `one` form holds 1 (Russian 1, 21, 31; French 0 and 1), putting the count (`#` or `{n}`, as the rest of the plural writes it) in place of the digit; anything else is left unchanged and listed. Through the existing repair (Problems and `translate.py repair`).
- Audit > Problems lists each text the translation run holds back for a fixed number in a plural form, with its file and line, why, and the model that wrote it; each row has Edit, and Translate Again (where model runs are allowed), which asks first and then sends only that one text. Also `translate.py run <project> --resource <file>` to run one language file only.
- A held text on Audit > Problems has Write by Hand when the model's answer was kept: it opens Edit with that answer, the fixed number taken out, so only the words need fixing; it saves only through Save Text and its confirm.
- A translation run over several languages has a Pause After This Language button beside Pause, and a command in the command palette and the Run menu: the run finishes the language under way, then pauses before the next one, and Resume goes on with the languages left; it is hidden while only one language is left. On a console, write `after-language` into the pause file.
- Keep Going sits beside "Pausing After This Language..." on the run bar, and is a command in the command palette and the Run menu: it takes the request back, so the run goes on past the language under way; if the run had already stopped to pause, its paused bar with Resume shows instead.
- After Stop on an action with several files, languages, projects or texts, the run bar in that action's own card says what was done and what was not, by count and name ("Stopped. Done: 1 of 2. Not done: app_fr.arb. Press the same button again to do the rest."), in place of the plain "Stopped." and of the red "Stopped." lines on rows, notices and cards; a stopped translation started outside the Translate tab says how many texts it finished. After Stop, Undo keeps the parts not yet undone and offers Undo again; a restore names each file (and each part of a long file) and leaves the next step to Read Backup Again; a stopped redo says it is not listed in the earlier redos; a Stop after every file or text was finished says only "Stopped. Done: N of N.".
- The status bar now warns, and says what to do, when a background job can no longer end its wait by itself: a failing reading, too little memory, or a job that cannot start.
- While the background helper says the job it waits on cannot start, the status menu's first entry is Cancel This Job: after the same pick as Cancel a job it cancels that job only, changes nothing if the job has ended or can start again at the moment of the cancel, and reports the result; with an older helper it cancels nothing and says so.

### Fixed

- The background helper answers status requests while a job is translating; before, they waited for the run to end and readers took the helper for stopped.
- A refused job control no longer shows an empty "Refused:", and an unanswered one says to refresh the status instead of calling it refused.
- A job canceled, paused or moved at the same moment as the helper acts on it no longer stops the helper or is undone.
- Translating, repairing and previewing Flutter ARB plurals no longer asks for or adds a `zero`, `one` or `two` form beside the matching `=0`, `=1` or `=2` form.
- A language row on Audit > Overview no longer says only "Broken texts": it counts the texts translated wrongly, those that may be wrong and those not translated yet, names the reasons with a count each (a reason opens those texts on Problems), and has Repair, Review and Translate buttons; during a run it says the counts are from the last check; each kind of problem on Problems now says what to do.
- The Overview headline, the sidebar and Audit > Problems say "translated wrongly" and "may be wrong" instead of "Broken" and "Warnings".
- The status bar, new-problem notifications, Suite day summaries, notification and diagnostics settings, Setup > Settings choices, the Benchmark and Engines tables, Translate's language list, Issues, Reports, the plural preview, the progress ring, the Capture header, the Workspace board, the sidebar's Overview and Translate tooltips, the Problems filter chip and the browser dashboard's status word also say "translated wrongly", "may be wrong", "not translated yet" or "Needs repair" in their counts and status lines; button labels such as Translate Missing Texts and the browser dashboard's table columns keep "Missing".
- A paused translation run shows in the status bar with a pause icon, also after the editor restarts, and a click opens the screen with Resume; a helper error, setup needed, a failed check or problem counts keep the status bar, with the paused run as a tooltip line naming the Resume command and its pause icon beside theirs, so it is seen without hovering.
- Pause and Resume of a translation run are also commands, in the command palette and the Run menu beside Stop; Resume resumes one run (a list to pick from when several are paused) and opens its screen, so a refusal is in view, and Pause says when the run is already pausing or the pause request could not be written.
- A language with only untranslated texts is no longer marked as needing attention when translation runs are off in the build; its line says translation runs are off instead of offering Allow Changes or saying the buttons return.
- The "not translated yet" line of a language row on Audit > Overview has a Show Texts button that opens those texts on Problems.
- A language row on Audit > Overview says a run is working on it during any run that writes its translation file, also one started on Run > Translate or resumed, and no longer during Export, Add, Remove or a safe-fix preview.
- Opening Problems from a reason count on Overview shows the known problems behind it when the shared list was cut short, instead of "No problems match"; it no longer stops waiting for that language's list as soon as the list is asked for.
- When one language's list on Audit > Problems cannot be read, the error shows where its texts would be, with Try Again and Open Log, instead of a notice saying to use Refresh.
- Overview language rows say a run is on them during Create Regional English too, and during fixes, edits and removals from Problems and Review.
- A language found on disk but not in the project's languages has its Add to Project Languages button on its row, also while changes are not allowed (Add changes only the tool's copy; saving to the project asks for the approval), and says when the button returns during a run.
- When Ollama is not running, every card and run bar that says so now has a Start Ollama button that starts it right there, with its progress in the same card; the "not running" line changes once Ollama answers, and a language row no longer shows the same failure twice. Every blocked row keeps its own button, a click that starts nothing (another run under way, or Ollama already being started) says why, and a blocked run's result card keeps its counts and Open Log.
- Start Ollama now shows how many checks it has made while it waits, ends in a stated failure with Start Ollama when the server never answers, says when Ollama is already running or already being started instead of launching it again, and a check begun before the failed run no longer counts as proof that Ollama is back.
- Pressing Stop while Ollama is starting, however quickly, no longer ends an Ollama server that was started.
- Run Again for a redo that stopped part way asks only about the texts still left, with a fresh count, instead of redoing the finished ones.
- A start from Setup's fix now waits for the server and blocks a second start until it answers or the wait ends.
- A comparison or meaning check that fails because Ollama is not running now offers Start Ollama and Run Again; for the meaning check this includes a connection that is reset, cut off or unreachable while nothing answers, and never a server error or a busy server.
- After Ollama comes back, no "not running" text stays beside Run Again, including after a model removal, and a closed section no longer hides the only visible fix button.
- Regional varieties: after a base switch, a base text written by a person is no longer counted as "not translated" with a Translate fix that refused it; it is counted under the person's texts in the old variety, whose Review fix lists it (Keep As Is, Edit or clear), and the text is never overwritten.
- Regional varieties: Translate Again now takes up to 500 texts per language instead of 500 in all, so a language listed late is no longer left with nothing to redo; when more remain, its confirm bar says how many stay, and the note keeps their count and its Translate Again button for the next run.
- Pausing a translation run in one project no longer replaces another project's paused run; a Resume that cannot start says why once, not twice; and stopping a paused run while another run is going no longer counts as that run ending.
- Automatic plural repair no longer writes grammatically wrong text: it used to fill a missing form with a copy of the `other` form ("1 Elemente") and replace a Flutter `=1` with the `other` text ("1 contacts"). It now writes only a form that is right by construction, and leaves any other text unchanged on Problems, whose plural line says to write the form with Edit.
- A paused translation run is found again however its project folder was written (slashes, a trailing slash, letter case on Windows, `.` or `..` parts, a `\\?\` prefix), also for runs kept by an older version; of two kept for one folder, the later pause is offered; starting a run no longer removes a paused run of another project that the screen was showing.
- A Flutter plural form whose count is written outside the plural no longer gets translated again on every run when the model writes a fixed number into it ("(1 файл)"): the request says to write only the words, a failed answer is asked once more with that defect named, and a text whose same request already failed that way is held and listed by name with what to do (write it by hand, or run that key alone to try again); the Translate counts leave held texts out and the run bar says how many were held.
- Resuming a run paused by an earlier version no longer translates past the number of texts first asked for: its limit is worked out again from the run's own counts, and a run whose texts are all done ends as done instead of sending one more text.
- Automatic plural repair now refuses any digit that is not a whole number on its own, in every writing system: decimals and grouped numbers in Latin and Arabic writing, ordinal and inflecting suffixes ("1st", "1er", "1ʳᵉ", "1-й", Bengali "১ম", "第1", "1番目", "1번째"), signs and units ("#1", "1%"), leading zeros and digits beside a placeholder; Bengali and Chinese, Japanese and Korean counters ("১টি", "1个", "1件", "1개") are still accepted, and one doubtful digit refuses the whole text.
- The plural preview and the check's own wording now say to remove the number from an `=0`, `=1` or `=2` form when the number is already written outside the plural, instead of telling every case to write the number in.
- A held text is sent again once the model under the same name has been updated, or a smaller model from the step-down list stands in; within a run, a model whose only texts are held ones is still checked for an update.
- A failed translation run no longer gives "texts were not sent again" as its reason: that notice now comes only at the end of a run that finished, and opens Problems.
- Pausing a run no longer hides texts the run-end check put back, or a model failure just before the pause; the run is reported as stopped with that reason.
- Translate Again that writes nothing says why with its fix instead of "Sent once more", and a held text is one row on Problems, not also a missing row.
- A project whose only remaining texts are held ones now still gets them sent once its model has been updated, instead of ending "Nothing to translate" before any model check; the background helper now does the same for its queued jobs.
- A refused or failed Pause or Pause After This Language on the run bar no longer leaves the button on "Pausing..." with the speed and end time hidden; the buttons, speed and end come back.
- Pause After This Language is no longer offered for the languages of a model that could not load, and when the first model cannot load the run now pauses before the next model instead of going on.
- A pause file written with `echo after-language` in Windows PowerShell 5.1 (UTF-16 with a byte-order mark) or saved as UTF-8 with a byte-order mark now pauses after the language instead of at once.
- Overview language rows no longer say a run is on them during a run in another project, or while texts are only marked (Review's approve, lock, unlock and mark for the next run; Problems' dismissing short labels and undoing It's Fine).
- Resume from the command palette resumes nothing and says "Nothing is paused." when the run picked from the list was resumed or replaced while the list was open.
- Overview language rows say a run is on them during Fix Plural Texts, Remove Unused Text, Import Corrections and Restore from a backup only for the languages those change (from the preview), instead of every language; issue fixes, which change no translation file, mark none.
- With every project chosen on Review, Use English marks only the open project's language rows it writes, also when another folder is opened while it runs.
- When a language's list on Audit > Problems cannot be read because another run is going (or runs are off), the line says so and what to do, beside Try Again.
- Stop during Remove Unused Text on Audit > Problems now ends it: no removal starts after a stopped check, and no further file after a stopped removal.
- Keep Going from the command or menu no longer leaves the run bar on "Pausing After This Language...", and after a plain Pause it says the run is pausing now.
- A pause request taken back with Keep Going just as the tool reads it no longer pauses the run at once, and a model that stops early (server down, timeout) no longer keeps its languages counted for Pause After This Language.
- When a language's list on Audit > Problems was refused because another run was going, it is read again by itself once that run ends.
- Fix Plural Texts checks the files again just before writing and marks only the languages it changes then; Stop during that check runs nothing, and nothing is written when no plural text is left.
- Stop now ends every multi-step action on Problems (row-by-row Remove and It's Fine, Undo, Fix, Remove Unused Text), Review's level changes over several projects, Overview's Fix and Retranslate (no model run after Stop) and Reports' extra pages (no failure note after Stop).
- A language list on Audit > Problems refused because another run was going is read again once nothing refuses it any more, also when the cause was an approval change on another screen; it tries by itself at most three times.
- Stop during Keep on Run > Review no longer starts its second step, and a Problems list read waiting for another run to end is dropped when another folder is opened or the screen closes.
- The status bar tooltip's "Recent checks" chart no longer shows as a solid white block: its bars are set apart and show changes near the highest count, and the line is left out when the recent counts are all equal.
- The status bar tooltip now names the next step when the tool is not located, setup is needed, or the background helper is waiting or has an error.
- A background job waiting for something that clears by itself no longer shows as a warning on the status bar, and ranks below project problems and a paused run, whose tooltip still names the wait.
- A damaged saved problem count no longer reaches the status bar's trend line or chart.
- The status menu is headed by one short line instead of the whole tooltip, which was cut off.

### Internal

- The project check takes `--rows-locale` and reports `languages[].reasons` (project-check.v1).
- Model runs must declare how Run Again repeats them (`TabRunRequest.repeat`), so a new run or step without that decision does not compile.
- Starts of Ollama through the tool share one lock (`hub/engines/startguard.py`), the new `ollama_no_answer` cause covers a start that gets no answer, and check results record when the check began.
- One shared Start Ollama handler (`extension/src/screens/ollamaStart.ts`) serves the Engines tab and every in-place button; `engines pull`, `trial` and `remove` now report the `ollama_not_running` cause so the page can offer it.
- The `run` command takes `--pause-file`, sends the English `words` finished on its progress lines (contract C-A) and ends a pause with the new `run_paused` cause; the run service keeps paused runs in global state. The style guide no longer bans every time estimate: a running translation's measured end is allowed (6.2).
- The markers guard lists the paused run bar's attention rule (`.run-paused`), which it reported as unknown.
- Regional varieties (WS27 task 1): the target list gains pt-PT, es-419, es-ES, es-MX, fr-CA, fr-FR, zh-CN and zh-HK (53 tags) in every synced copy (pickers, flags, Qwen labels); prompt names for the new tags, and zh-TW, zh-HK and zh-CN now read their own region names instead of the script fallback (prompt version 5).
- Regional varieties (WS27 task 2): `locale_tags.language_of`, `region_of` and `is_region_variety` are the one language reduction for the script, invented-word, infinitive and old-detector checks; CLDR plural lookup folds case before the exact row (`pt_PT` and `pt-pt` now get pt-PT's rules); NLLB no longer sends a shipped region variety such as fr-CA as its bare language (pt-BR keeps its old code).
- Regional varieties (WS27 task 3): project config key `varieties` (per language `base`, `adapt`, `enabled`, `keep_base_keys`, `protected_phrases`, `written_in`; `varieties.en` is `english_variants`) and per-resource `variety_fallback` (`full` or `base`); defaults in `hub/variants/varieties.json`; `hub/variants/varieties.py` decides per resource which tags are variety-made, same-as-base or script-variety and returns the engines' skip list as `(resource, tag)` pairs; config errors for a base in another script, a base that disagrees with a region-named bare file, a region tag listed beside such a file and two resources naming different regions.
- Regional varieties (WS27 task 4): every adapter carries `variety_fallback_default = "full"` (pinned by the protocol test); `docs/VARIETY_FALLBACK.md` records per format what the code confirms and the proof needed before any adapter defaults to only differences (none moved).
- Regional varieties (WS27 task 5): new language-neutral rule engine `hub/variants/rules.py` (`apply_rules`, `apply_rules_traced`, `build_rule_set`): rows with computed ids (sha256 of tag, from, to, flags) and a `rule_set_hash`, whole-word or substring match, punctuation-spacing rows, spans and ICU frames kept; loader guards refuse self-growing rows, chains, stop-listed sources, duplicate targets and Simplified characters in Traditional Chinese rows; English respelling (`english.respell`) now runs on it with its tests unchanged.
- Regional varieties (WS27 task 6): rule tables `portuguese_rules.json` (pt-BR <-> pt-PT), `spanish_rules.json` (es-ES <-> es-419/es-MX), `french_rules.json` (fr-FR <-> fr-CA words plus spacing before ; ! ?) and `chinese_rules.json` (zh-TW/zh-HK vocabulary only, Traditional characters, no conversion table), each with a stop list of ambiguous words and its reason; all word lists are marked unverified against a native reviewer; expected output in `fixtures/variants/variety_cases.json`.
- Regional varieties (WS27 task 7): provenance records gain `variety`, `base_hash`, `rule_rows`, `rule_set_hash` and `revalidated` (each only when set) plus `latest_by_key`; level rows `outdate_base`, `variety_prune` and `outdate_variety` with their own base-hash and variety keys, and `was_approved` for formerly approved values; `commit_value` stamps bare and variety writes, refuses a variety value made from a base that moved, prunes through `removal="variety_prune"` (variety writers only, failed values included), revalidates an unchanged text (`revalidate=True`), lets a full-file base copy equal an allowed English base, and refuses variety writers on formerly approved values; restore, redo restore and repair carry the stamps of the text they put back; stamping is active only for a language with an explicit `varieties.<lang>.base`, so nothing changes for existing projects until then.
- Regional varieties (WS27 task 8): `variants` also derives region varieties of other languages (pt-PT beside pt, fr-CA beside fr, es-419, es-MX) from the bare catalog by rules and glossary (`generate.plan_varieties` / `apply_varieties`): only from a current base value in the current base variety (others counted as waiting by cause), full-file base copies or, for `variety_fallback: base`, prunes of machine values equal to the base; rewrites and revalidates the hub's own values, outdates adapted, human and approved values whose base moved without touching their text, keeps formerly approved, adapted (rules-only run), hand-edited and unknown-origin values; engine translations are counted, not adopted, until the engines skip base-covered tags; written-in detection of unstamped bare values (`varieties.detect_written_in`: language name, marker words, Chinese script); a text edited by hand between plan and write is refused (`changed_since_plan`) and a base written for an older English waits; active only for a language with an explicit `varieties.<lang>.base`.
- Regional varieties (WS27 task 10): model "adapt to variety" pass `hub/variants/adapt.py` (`run_adapt`), new provenance tier `adapted` between `rule` and `llm_api`, versioned adapt prompt `hub/prompts/adapt.py` (English source, base text, rule-made draft, both variety names, required glossary terms) and adapt checks `hub/validate/adapt.py` (word-overlap floor against retranslation, required variety glossary terms, an answer that undoes every rule edit); it needs a `GoAhead` checked before every request and refuses any language without an explicit base and `adapt: true`; answers go through `commit_value` (full validator, plan-time text expected): equal to the base prunes in an only-differences file, equal to the stored text is revalidated, refusals keep the rule-made value; `plan_varieties` lists `adapt_candidates` (rule-made and base-equal texts, and adapted values whose base moved) and skips texts the model already answered for the same base. Tests use the scripted fake backend only.
- Pause and resume corrections before release: a second Resume no longer cuts `--limit` twice, Stop on a paused run no longer hides a preview running on the same screen, a run started in another project no longer drops this project's paused run, a Resume whose child cannot start stays paused with the reason, and a model failure during a pause is reported as that failure, not as paused. The `plural_forms` catalog is listed as a resource in `.saropa-translate/config.yaml`, and its "file changed" reason is a catalog line.
- Validator version 6 adds the hard check `icu.exact_form_shared`; `cldr_plurals` holds a copy of what a Flutter app shows (gen-l10n part order, `package:intl` 0.20 plural rules, read from the local SDK and pub cache) and `icu.skeleton` accepts an English `=N` written as its keyword where that `=N` would spread. plural-forms.v1 gains `values`, `more`, `left` and `left_files`. Paused runs are kept per screen and project (`pausedKey`). The paused run bar no longer adds a warning border beside its status marker (the screen marker guard test failed on it).
- `hub/tests/test_intl_plural_rules.py` compares every `cldr_plurals.FLUTTER_RULE` entry with the newest `package:intl` `plural_rules.dart` in the pub cache (or the file or package folder `SAROPA_TRANSLATE_INTL_PLURAL_RULES` names) over counts up to a trillion, skips with the reason when intl is not installed, and checks that the run-time count samples reach every category; every entry matched intl 0.18.1, 0.20.2 and 0.20.3. Repair gains the skip reason `repair.skip.plural_needs_words` (repair.v1); `icu.own_number_at` is shared by the check, the request plan and the repair; paused-run keys go through `projectKey`.
- Prompt version 6: an ARB `=N` kept beside a count written outside gets a hint to hold no number, and `defect_lines` names the `icu.exact_form_shared` number-outside defect; the ladder retries such branches once (`ladder._redo_shared`), and `runner.held_reason` holds a text whose newest park has the same English, model and prompt version with only that finding (skip reason `plural_number_held`, `plan.held`, run-dry.v1 `held`, new notice cause `plural_number_held`, `count_missing(model_for=...)`); a run with `--key` is not held. Kept paused runs are v 2 (args as first started); v 1 records are migrated with `migratePaused`, and `resumeArgs` floors at 0. `icu.own_number_at(standalone=True)` uses `icu._standalone` and returns nothing when any matching digit is doubtful; `fixes._one_from_exact` builds the non-ARB `one`. New tests: `hub/tests/test_plural_number_hardening.py` (22), extension pause and cause cases.
- Held texts are recognized by a stable code (`hold: plural_number_outside` in `parked.jsonl`, `parking.hold_of`/`hold_in`) instead of the end of the check's message; older records without it are read by the frozen `LEGACY_OUTSIDE_FIX` sentence. Parks also record `model_digest` (from the run's backend meta); `runner.held_reason` compares digests only when both are known, and `runner.release_held` sends held texts after load when the loaded tag or digest differs from the park's, capped by `--limit`. run-dry.v1 `held` rows gain `english`, `file`, `line` and `why`; `run --resource` (Filter.resources). The `plural_number_held` cause is sent only on a run ending `EXIT_OK` and the extension's `SUCCESS_ONLY_CODES` keeps it out of failure causes. `values_restored` during or before a pause, and a server error, set `failed_stop`. Problems row kind `plural_held` reads the `flutter` check's `held` list (`heldTexts`, `buildHeldRows`, `retryArgs` with `exactKeyPattern`). Tests: `test_plural_number_hardening.py` (36), `test_engine_followups.py` pause cases (3), `extension/test/unit/problems.held.test.ts` (18), causes and Problems screen cases.
- Held parks keep the rejected answer (`parked.jsonl` field `answer`, from ladder meta `answer`; null on any other park); run-dry.v1 `held[].draft` comes from `icu.without_fixed_number`; Problems row action `handEdit` (Write by Hand, `set.value`) with `RowView.draft`. `run` with only held texts calls `_dispatch` when `_held_go` finds both gates, else contacts nothing; `jobs._released` releases by digest in daemon jobs. The contacts `icu.exact_form_shared` figures 167 and 171 are the same check on the same files: 167 values, 171 findings (two plural blocks flagged in `continentSectionSubtitleCountriesContacts` for fr, ru and uk, and in uk `filterTipHidden`). Tests: `test_plural_number_hardening.py` (46), `problems.held.test.ts` and Problems screen cases.
- The run service reports the languages its live runs write (`RunService.writing`, `TabContext.writing`, `RunRequest.writesLocales`), and the screen host re-sends open tabs when that set changes; `ScreenHost.pauseRun` and `resumeRun` return named answers.
- A run request that writes the project must declare which translation files it touches (`writesLocales`: languages, `"args"` or `"all"`); the compiler refuses one without it, and a test with expected type errors fails if the declaration becomes optional again.
- A test pins that `projconf change --op add-locale` leaves every project file byte for byte the same and that Overview's Add runs without the approval.
- `run` keeps each language's texts together, reads `after-language` in the pause file as a pause at the next language's start (`pause_mode`, `runner.execute(pause_at_language=...)`), and sends `languages` (languages not finished yet) on its progress lines (contract C-A); the screen protocol's `pause` message takes `at: "language"`.
- The run service writes the pause file through a side file renamed into place, sends a changed `languages` count past the progress throttle, counts a run in `writing()` only while its start project (`Live.project`, compared through `projectKey`) is open, and answers a refused Pause with a higher `pauseRefused` count on the run state; a test checks that the extension and `run.py` spell `after-language` the same.
- `keyscan remove --preview --json` prints the removal as data, each changed file with its language; run requests may declare their writes per project folder (`writesIn`), the Review check keeps every registered project's folder (`approval.folders`), and `RunService.keepGoing` with the `keepGoing` screen message takes back a pending Pause After This Language (the pause file is renamed aside, then removed); a test pins the settings fixes the tool makes, which write no translation file.
- Screens can wait for their screen to have no run (`TabContext.whenIdle`).
- `RunService.approvalUnderWay` is public; the screen host answers `whenIdle` waits on the next turn, for every screen that no run refuses; the Review tab's `runFor` returns the run's outcome.
- `run` keeps per-language grouping and the language-boundary pause with held texts: held texts released during a run join their language's stretch and its `languages` count (`reporter.grow` takes their languages), a model whose only texts are held starts no language until it actually loads, and Translate Again on Problems declares its one language (`writesLocales: "args"`).
- Multi-step screen actions run on one shared helper (`extension/src/screens/steps.ts`: `ctx = stepped(ctx)`), so once a step ends stopped no later run of that action starts, cleanup runs included, and rows never reached end without an error; the per-action Stop checks it replaces are gone, and `test/unit/steps.guard.test.ts` reads the screen sources and fails when a function can start more than one run without it.
- `stepped()` records the item each step names (`RunRequest.item`, `plan()`), builds the summary (`stopLine`) and puts it on the stopped run's bar through `TabContext.stopNote` and `RunService.stopNote`, which also shows that bar for an in-card result; `RunOutcome.runId` names the run. Items are `StepItem` (`id` and shown `name`), so same-named files or texts are counted apart (`fileItems` shows the path only where names collide), and an action may give its own next step (`nextStep`).
- The background helper's status file says what ends each wait (`daemon.wait`: `ends`, `reason`, `job_id`, judged in `daemon/waits.py`), and the Windows signals carry total graphics and system memory; the extension reads the field and shows a restart warning for a helper that predates it. Cancel This Job sends `jobs.cancel_stuck`, which the helper carries out only while the job is still found unable to start (`waits.cannot_start`); the status menu moved to `services/statusMenu.ts`. Tests: `test_daemon_waits.py`, `statusBar.test.ts`, `cancelStuck.test.ts`, `statusMenu.test.ts`.
- Fixed five failing publish tests: the variety code that reads catalogs moved from `projconf` into `hub/variants/settings_rows.py` so no module both imports catalog adapters and writes files, `variety_preview` was added to the scripts README and the pinned command list, and the tests of the hub's own settings now expect French and Arabic.
- Fixed packaging refusing the install file: comments in `runService.ts` quoted example drive paths, which the compiled file keeps and the package leak check rejects.

---

## [0.4.2] - 2026-12-02

A run or check that fails now says why and how to fix it, graphics memory warnings say which apps to close, and translation runs no longer slow down between texts.
[log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-4-2)

### Added

- Run > Benchmark, Speed settings (command `bench_speed`): times 1, 2 and 4 requests at once against 1 and 4 texts per request on qwen3.5:9b, shows texts per minute, failed and reworded texts, and makes judging sheets for the meaning; a test stopped by Ollama or a missing model says why and how to fix it.

### Fixed

- A run or check that fails or stops early now says what happened and how to fix it, in the same card, with a button where a screen or file helps, instead of only naming a log file.
- A run that ends well but writes nothing says why: every new text was held back by checks, or refused before writing.
- A failure with no known cause shows the tool's own error line, with the log as backup.
- A translation run asks the model for the next text while the previous one is being checked and saved, and no longer rereads its whole history after every text, so the model does not wait longer as the run goes on.
- The graphics memory check uses the measured size of each model on the card, per context size, instead of an estimate from its file size, and returns to the estimate when a load does not fit.
- The graphics memory warnings on Run > Translate name the apps to close and how much each holds, largest first, without Windows system processes, and say so when closing apps cannot free enough.

### Internal

- Failure causes are named in one Python module and worded in one extension module; the tool sends a `saropa-cause:` line, and the catalog is `docs/analysis/run_failure_causes.md`.

---

## [0.4.1] - 2026-12-02

The sidebar sections now have their own icons.
[log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-4-1)

### Added

- Setup > Engines, Free up disk space: every Ollama folder row has Open Folder, which shows that folder in File Explorer.
- Setup > Settings: the model-folder card has Show Model Folders, which opens Setup > Engines and lists the Ollama folders at once, each with Open Folder, Move and Delete.
- Setup > Engines, Ollama program folder: Choose New Folder checks an empty or new folder at once, then Move Ollama downloads the official installer, checks it is signed by Ollama Inc., stops Ollama, installs it there, starts and checks it with every model, and points PATH and the sign-in shortcut at it; model folders never move, a model folder or other file inside the old program folder refuses the move with Show Model Folders, and a move that stopped part way offers Finish Recovery (command line: engines ollama-move).

### Fixed

- Setup > Settings: the model-folder warning said another folder was named by an OLLAMA_MODELS variable or Ollama Settings > Model location even when only the old Ollama app's settings.json named it, so it could not be cleared; it now names the actual setting (the old file with its full path) and offers Update Old Ollama Settings, which keeps a backup copy beside the file and points its modelLocation at the folder in use (also `translate.py setup fix ollama.store_conflict`), and Delete in Free up disk space now protects exactly the folders the warning names.

- Run > Translate warns before the confirm click when free graphics memory is too short for the model, with the MB to free and Check Again, and a model already fully on the card is no longer refused for lack of free memory.
- A translation run that could not load its model now says why on Run > Translate, with sizes in GB, the MB short and what to do, instead of only "The run did not finish"; the failure is said once and a retry keeps the chosen small batch.
- The Setup, Audit and Run sidebar views each declare an icon, so a view moved out of the Saropa Translate container keeps a recognizable one and VS Code no longer reports a missing property.
- Setup > Settings: App-wide settings now names the sections that need attention, and once opened it marks and opens them, instead of leaving the section at fault unmarked.
- Setup > Settings: a project that does not allow changes no longer raises a warning in Checked projects or App-wide settings; Allow Changes stays as an option, and a protected project is shown as read-only with no button.

### Internal

- The hub write-path source scan now lists the Ollama program-folder move and the old Ollama settings repair as non-catalog writers, so the release test run no longer fails on them.
- The manifest-text escaping test no longer raises a Python SyntaxWarning for an invalid escape sequence; the text it feeds in is unchanged.
- The manifest-text tests declared one test class twice, so the first copy never ran; they are merged into one class, and the escaping test now feeds real JSON escapes into the manifest and checks they are there.

---

## [0.4.0] - 2026-12-02

[log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-4-0)

### Added

- Setup > Engines, Free up disk space: each Ollama folder now lists the models it holds (hf.co models included); in a folder Ollama does not use, checked models can be deleted or moved (to the folder Ollama uses by default, or another folder), with an All models checkbox for the whole folder, an inline confirm, blobs shared with other models kept, each moved file checked by size and sha256 before the source is removed, and a different copy at the destination replaced only after Replace and Move; a failure stays in that folder's row with what was removed, what remains and why, plus Try Again and, when a program holds the files, Close (program) and Try Again; a warning appears only when a checked model is the one in use and no other folder holds it.
- Audit > Issues has Fix All Mechanical Issues when two or more open issues have a fix the tool can make: one preview, one confirmation in the same card, a Portuguese variant picker with a default, and a result for each issue; the same is available as `translate.py issues fix-all`.

### Fixed

- Setup > Settings no longer shows the setup list as Checking for good when the PC check returns no list; it says the list could not be read and offers Re-check.
- Setup > Engines, Free up disk space: the warning on a folder row (a checked model in use that is in no other folder) now follows the one-marker rule, so several such rows no longer each show their own warning icon inside the marked card.
- Deleting an Ollama folder that Free up disk space showed as not in use was refused as "the store Ollama uses": the check counted the OLLAMA_MODELS value VS Code had when it started, which still named the old folder after the saved variable moved to another drive; the saved user and machine values now decide, and the process value counts only when neither is set.
- Ollama started by the tool (Start Ollama, the setup Start fix and the translation engine) now gets the saved OLLAMA_* values instead of a stale copy inherited from VS Code, so it cannot start on an old model folder.
- The Setup check no longer warns that the model folder variable has different values because of the old copy VS Code still held after the saved variable changed (a warning Restart Ollama could never clear), no longer picks that old folder over the saved machine value or the Ollama app's Model location, and shows a second model folder that no setting names as a plain note with its size instead of a warning; while Ollama still runs on the old folder and both the app and the saved user variable name the new one, the fix is only a restart and never writes the old folder back.
- Find Unused Ollama Files now follows the model lists newer Ollama writes (manifests-v2), so a manifest Ollama keeps as a file, and the weights it names, are never listed as unused when no older-style manifest names them.
- Ollama folder retries and cleanup are narrower and safer: Try Again removes only files the failed run left, each moved copy is checked by sha256 right before its original goes, the destination (space, conflicts, write access) is checked before any program is closed, closing sends a normal request and Force Close is a separate confirmed button that says unsaved work can be lost, hashing shows progress, a Recycle Bin refusal gives its reason, files named by an unfamiliar manifest layout are kept, half copies of a canceled move get Remove Unfinished Copies, and a refused destination says to choose another folder.
- Ollama folder delete and move no longer lose or strand files: weights stay while a manifest naming them cannot be read or removed, a model counts as deleted or moved only once its manifest is gone, source files left after a move are reported as a failure with Try Again, copied files are checked again before the source is removed, a folder with a damaged manifest keeps its whole-folder Delete and Move, and retries keep Replace and Move or ask again when the Recycle Bin can no longer take the files.
- Ollama folder changes run one at a time: a second Delete, Move, Undo Move or Remove Unfinished Copies while another is running (dashboard and extension, or two windows) is refused with "wait until it ends, then try again" instead of both changing the same folders and losing entries of the leftover records; the lock is released by Windows when a run ends or crashes. A folder holding only a failed run's metadata files stays listed with Remove Leftover Files after a new scan, and a blocked scan caused by a stopped move's half copies now says so and points to Remove Unfinished Copies instead of saying a download may be running.
- Deleting an Ollama folder's files now clears a Windows read-only mark that blocked the delete, refuses a model folder that holds program files or is itself a link, and reports each file it could not remove with its reason instead of only a count.

- The graphics driver memory fallback check now warns when Global Settings lets models spill and neither Ollama program's own value can be read, names every program that stores its own value, counts an unchecked result as not checked in the setup summary, and shows why a program's value could not be read in the PC profile.
- The setup and PC profile steps for the NVIDIA CUDA memory fallback setting now lead with NVIDIA App, where NVIDIA moved it (Graphics > Global Settings > Driver Settings, CUDA Memory Fallback: Prefer no fallback), and keep the NVIDIA Control Panel path for PCs without NVIDIA App.
- The NVIDIA CUDA memory fallback warning now clears after the setting is changed: on current NVIDIA drivers the check could not see the stored value and kept reporting the driver default.
- A graphics driver memory fallback setting that cannot be read or understood no longer counts as unset or raises a warning; Setup shows it as a plain note that it is not checked.
- The NVIDIA CUDA memory fallback warning can now be acted on when ollama.exe or llama-server.exe has its own value: the setup steps and the PC profile advice name the program and send you to Program Settings, and a last setup step says what to do if the warning is still there after Re-check.
- The project settings check no longer reports its own rule text, address text shown in setup steps, git-ignored scratch files, tests for whether a language file exists, or a language table that already names a Portuguese variant; the Ollama port now follows OLLAMA_HOST, a language file deleted from a checked extension is reported missing when its coverage record names it, leftover translation temp files are git-ignored, and the local NLLB packages are listed in a requirements file.
- A refused Allow Changes on a protected project (such as saropa_lints) now shows its reason inside that project's own row, right under the button, with the next step (choose a different project folder), instead of in a line at the top of Settings; the redo refusal for a protected project gives the same next step.
- Audit > Issues: project file issues have plain titles instead of rule IDs and "does not pass", count places instead of texts, and no longer offer Open Project Settings, which only led to Overview: each has its own fix (Add Ignore Lines, Add to Requirements, Apply Portuguese Name with Brazilian as the default, or Add to Settings, each with an inline confirm) or says exactly what to change, with Open File to Fix; untranslated texts have a Translate button that runs only from its confirm click.
- Audit > Issues: the screen reader line no longer keeps "Started: ..." after a run has ended, the warning is worded once in the summary card instead of again on each group, the trend sentence says that it counts repeats, and project file issues listed for the tool's own folder are rechecked so they close once fixed.
- Audit > Issues fixes now stay within what their question says: Translate N Texts translates only missing texts; a file fix writes only the previewed lines, never into a same-named folder, never rewrites a Portuguese pair in an unreported comment line and never adds a .vscodeignore beside a package.json files list; Add to Settings says when Save to Project is still needed; results of issues out of view no longer read as failures; old fixed or ignored issues no longer appear under Open; a failed backup or write says what happened and what to do; and the hard-coded Ollama address check again sees clients that connect without http://.
- Audit > Issues no longer reports a card as fixed while the added file still needs Save to Project, or while a step is left by hand.
- Audit > Issues shows what to edit, with a link to the file, where a fix button could only refuse; an extension that lists its packed files in package.json clears the temp-file issue once that list stops packing temp files.
- The Translate button on a missing-texts issue shows the number of texts a run takes, and a run no longer translates missing texts that are set to stay in English.
- A result on an issue card that was closed during a run is shown under its header, and a card closed during a preview opens again for the question.
- Add to Settings adds every left-out manifest file, not only the first 20.
- The project settings check no longer reports a file that only displays the Ollama address because an unrelated client is created in it.
- The locale check and the discovered-languages card say how to remove a retired language.

### Updated

- The graphics driver memory fallback card now shows what was read from the driver: the Global Settings value and any value of its own for ollama.exe or llama-server.exe.
- Setup > Settings no longer shows the row of section links or the summary at the top; a Needs attention checkbox beside the search box leaves only what needs attention, and the closed headers say where the fix is.
- Setup > Settings keeps the Needs attention box ticked or cleared between visits, also after the page is closed; a kept tick shows in the box and says "Still checking" until the statuses arrive.
- Buttons now have one shared look per kind on every screen: real actions (Allow Changes, Stop Allowing Changes, Start, Run, icon-only actions) are the VS Code blue primary button, every other standalone choice (Cancel, Dismiss, Back, Skip, Keep, Open log) is the gray secondary button, only an inline Show details or More toggle is a text-only link in the theme's link color (the link kind no longer renders as a blue button, on the standalone dashboard page too, which now shares one button stylesheet with the screens), and list-like controls (issue rows, filter chips, Translate segments, progress legend keys, group toggles) use VS Code's native list and option colors instead of the blue fill; a test fails if a stylesheet defines another look, a look twice, a button on the wrong class, a Cancel-type button that is not gray, a link that is not an inline toggle, or two blue primary buttons in one button row.
- Setup > Settings now opens on the open project: a first section titled with the project's folder name holds its Allow Changes or Stop Allowing Changes (refusals under the button; a protected project gets a plain read-only sentence instead of a button), its languages with Open Overview, and its own assistant choices; every app-wide setting now sits in one "App-wide settings" section below, closed by default, whose header shows the worst status inside it and how many sections need attention.
- Audit > Issues: each issue is now an expander that holds its own explanation, files and lines, fix, Ignore, note and history; opening one changes nothing else on the screen, and the separate detail panel is gone.

### Internal

- `projects list --json` (projects-list.v1) now reports `protected` for each project, so Settings can tell a permanently read-only project from one that can be allowed.
- `engines blobs` gains `--model TAG`, `--leftovers`, `--replace` and `--close-pid PID` for one listed folder (`hub.engines.store_models`); the scan's store rows carry `models` with `only_here`, and results carry `reason`, `holders`, `remaining_models` and `remaining_bytes` (docs/ENGINES_CLI.md).
- New `issues fix <project> N --preview|--apply [--choice C]` (issues-fix.v1) writes the mechanical settings fixes with a backup behind the project write gate, `issues list` adds `about`, `fix` and `fix_choices`, and every settings rule has a plain title in the English catalog (docs/contracts/issues.v1.md).
- Added tests for a failed fix write, Fix All, the missing-text count, the client pattern, kept manifest samples and the retired-language hint.
- Removed literal drive paths from comments in `hub/pc_profile/active_store.py`, which ships in the extension, so the packaging check passes the bundled tool files again.
- Added tests for the run bar's "Done" line after a clean finish without a summary, with and without a start time.

---

## [0.3.0] - 2026-12-01

[log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-3-0)

### Fixed

- `translate run`, `redo run` and daemon jobs crashed with a TypeError right after planning because the live resource reader was built without its context; one shared builder (`live.real_resources`) now serves all three, and a test runs each real builder.
- The Setup check treated a stale process copy of OLLAMA_MODELS as the active store and pushed the owner's chosen folder back to it; the active store is now the running server's folder, else the user variable, process variable, app Model location, then machine variable (never a default folder), and every Model folder row names that one folder.

### Updated

- Screen tab titles now read "Saropa Translate: Setup" (and Audit, Overview and the rest) instead of "Saropa · Setup".

### Internal

- Two code comments in the Setup check and PC profile quoted example drive paths, which made the release package check refuse the bundled tool files; reworded without paths

---

## [0.2.6] - 2026-12-01

This version makes the release script wait for the Open VSX publish and report whether it worked. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-6)

### Added

- Overview: the literal-text note (package.json text that needs a %key% in package.nls.json) has a Fix Literal Text button; it previews the changed lines of both files inline in the same card with the proposed key names, and Write Texts to Project writes them once changes are allowed (Allow Changes sits in the card while they are not).
- Overview explains the missing settings notes on the tool's own folder: one neutral line says the settings check does not apply there, with a Choose Project button that opens the folder picker.
- The two US spelling lists on Overview (texts and phrases that keep US spelling) take a whole list at once: paste one entry per line or separated by commas, or use Import from file for a .txt or .csv, and one click adds everything deduplicated and says "Added 240, 12 already there".
- Long US spelling lists show a count, a filter box and one page of 50 with Show more instead of every row.
- Setup: a step card whose own check is older than the screen's "Checked" time now shows "Checked 2 min ago" (the Files card reads the project check); a card as fresh as the header shows nothing.
- Setup: a step card showing its own older "Checked" time now has a Recheck button that re-runs only that card's read-only check (no download, model start or translation), a failed check's old time reads "Last successful check", and a gap under one minute shows no line.
- Problems: untranslated texts are grouped by language ("French: 4,660 not translated") with a Translate These button that opens Run > Translate, a next-step line with Check Again, and each language's texts as one-line rows (ID, English, Edit) shown 50 at a time.
- Overview: the "manifest strings are not in the settings" note card has an Add All button (for example "Add All 3 to Settings") when two or more files are left out; it asks inline, adds each file to the tool's own copy of the settings, stops at the first refusal, and the Save to Project bar still asks before anything is written to the project.
- Setup: the merged model-folder warning (the Ollama app and server use different model folders) has a Set Model Folder button that writes the OLLAMA_MODELS user variable to the folder the server last started with (else the active store), with the confirmation in the same card and an outcome line that says to quit and restart Ollama from its tray icon; no model folder is moved, renamed or deleted.
- Setup: a Restart Ollama button appears in the card once the OLLAMA_MODELS variable is set and only the restart is left (Windows, with a known start command); after an inline confirmation that says any translation or model download in progress stops, it quits only ollama.exe and "ollama app.exe", starts Ollama again and re-checks, refuses with a plain sentence while a translation job is running, and is logged; the tray-icon sentence shows only where the button is not offered.
- Engines: after Move to Folder or a store Move, the same card shows an Undo Move button (click once, then ARE YOU SURE) that sends the files back; it refuses with a plain sentence and its fix when the original place is taken, the files left the destination, or Ollama is running and uses the folder, and only the last move can be undone.
- Setup: after Restart Ollama the same card reads Ollama's own server log and says which model folder the restarted Ollama uses ("It now uses the Ollama folder on drive F."); a different folder is a warning that names the fix (set Model location in Ollama's Settings, then restart again) and keeps the Restart Ollama button in the card, and "log has not shown the folder yet" is a neutral line with a Re-check that reads the log again (read only, Ollama is never contacted).
- Overview: a pasted or imported US spelling list (texts and phrases) shows a preview in the card first, with counts of new, already listed, repeated and left-out entries and capped examples, and writes only on "Add N entries" (Cancel writes nothing)
- Engines: a Disk space row at the top of the tab shows how much unused Ollama space the last scan found (or "Nothing to free up"), with a Show Unused Files link to the Free up disk space section; before any scan it offers Find Unused Ollama Files, which runs the same read-only scan and takes you to the section (neutral line, no warning, no new scan code); it also says how long ago the scan ran ("Scanned 3 days ago") and, once the scan is 7 days old, offers a plain Scan Again; the last scan and its time are kept across panel reloads and restarts (dropped when the saved copy is unreadable, a change finishes, or the Ollama model folder setting changes), and a kept scan makes the first Delete or Move click scan again before it asks.

### Fixed

- The Re-check button on an unconfirmed Ollama restart (`setup verify`) now has its own function row and declared control, so the inventory test that pins every subcommand passes again.
- Fix Literal Text, tried on copies of nine real extension manifests, now finds texts written with any JSON escaping or a raw U+2028, places equal texts on one minified line, gives all commands of one category a single `category.<name>` key, names tool parameters `tool.<tool>.param.<name>`, and gives a new package.nls.json the manifest's line ending; the audit now also names literal `displayName` and `userDescription`.
- Fix Literal Text can no longer write a plan nobody previewed: `projconf manifest-text --apply` is refused without `--expect DIGEST`, and a missing or outdated digest drops the preview and leaves one Preview Again button beside the reason in the same card.
- Fix Literal Text on a minified or one-line package.json shows only the changed fragments with a little context and an ellipsis at each cut (lines over 160 characters), where it showed the whole line; normal manifests keep whole-line diffs.
- Fix Literal Text: a change the preview had to cut (a minified line, or a text longer than 160 characters) now has a Show full text button in its own row that swaps in the complete before and after text inline, so the text being replaced can be read in full before it is written; the preview carries it as `full_before` and `full_after`.
- Fix Literal Text no longer shows a doubled ellipsis at the end of a fragment whose text was clipped and whose line also goes on.
- The manifest's tool parameter texts in package.nls.json (file, text name, line) use plain words, which the plain-words test already required.
- Overview: importing a .csv of US spelling texts splits each row on commas into separate entries (phrases keep one phrase per line), a hand-edited language name shows as a read-only "Custom value" with Replace with ticks instead of empty ticks that the next tick overwrote, and an unsent paste no longer carries over to another project.
- Overview: a phrase that holds a comma ("Dear Sir, thank you") is added as one phrase instead of two, and a refused paste stays in the box even after a later chip is removed.
- Engines: the Engines group no longer starts closed with a yellow header while a service that needs a key is inside it; it opens by itself when a service needs a step, so Add or Replace Key is in view (a group you close stays closed).
- Engines: the model-folder help copies the variable name OLLAMA_MODELS alone instead of "OLLAMA_MODELS=<new folder>", a placeholder that had to be edited before use.
- Engines: the service rows no longer say the key state twice (the badge and then "No service key stored"); the line under the badge now says only what to do, "Add a key to use this service."
- Engines: the license-reading result no longer says "needs a person to read" (a task with no place to do it); it states that the license could not be matched automatically, and the missing-tool-files card says where to reinstall (the Extensions view in VS Code).
- Overview: opening the tool's own folder as the project no longer shows a "Project settings" card of notes about the tool's internals; the settings check skips it, and the card's footer now reads "Each card says what to change and where" instead of mentioning red notes.
- Translate: the button on the empty Regional English card is now "Open Overview" (it only opens Overview, where regional languages are added), and the card says so.
- Problems: the "Maybe still used" group no longer lists every text of the project (4,660 identical rows): the unused check now reads the hub's own Python and dashboard code, and the texts it still cannot prove are one row per blocking pattern with a count and examples, in a closed group that says once what to do.
- Language varieties on Overview are tick boxes instead of a dropdown, so a project that ships both European and Canadian French (or both Portuguese or Spanish varieties) can have both on; nothing ticked uses the default and the Not set choice is gone.
- The varieties row is named "Language varieties" instead of "Which Portuguese, Chinese and others", and the "Needs attention" note on the project languages card now has its fix, an Allow Changes button, in the same card.
- Command category and tool parameter texts in the extension manifest are now `%key%` references into `package.nls.json`, so they can be translated and the manifest audit rule no longer reports them.
- Allow Changes and Disallow Changes now respond at once: the button turns to "Allowing..." or "Disallowing..." on the click, the card flips to the new state when the permission is written instead of after the full re-audit, and a refusal still shows its reason inline.
- The approval row no longer repeats itself: the green "Changes to X are allowed" box is gone (the row says it), the approval row uses a plain icon instead of a bordered pill, and status-framed cards keep only their colored left edge instead of a full outline too.
- Overview: an extension text file left out of the settings is listed once, in its note card with its Add to Settings button, instead of also in a second red "Extension texts left out of the settings" block (that block now shows only files the notes do not list, for example when the notes are hidden).
- Locale coverage no longer shows 100% while strings are missing: the percentage is floored and held at 99 until every string is present.
- The Qwen engine's stall restart (`restart_ollama`) now needs the owner go-ahead before it stops or starts `ollama serve`, and the Ollama start command shown on the Engines tab on Linux comes from the one shared start-command builder.
- The language lists no longer drift: the 45 target locales live once in `hub.locale_tags.TARGET_LOCALES`, the project language picker (`LANGUAGE_NAMES`) now offers all 45 and drops the duplicate `ko-KR`, Qwen accepts all 45 (it refused `pt-BR`, `zh-TW` and 19 more), and the flag table has a row for every locale (no flag where none ships) with `zh-Hant` resolved in code.
- Settings and Engines switches and lists no longer jump back to the old value when a save ends, which made every setting look unclicked and need a second click; the clicked value now stands until the settings are read again, and a refused save still shows the real value.
- An optional model upgrade is no longer drawn as a warning: the "A better model fits this PC" card has a neutral frame and no yellow "Upgrade" badge, the suggested model row and the "Upgrade suggested" step are neutral, the Translate screen's better-model hint is neutral, and the offer no longer raises the Engines tab to "Needs attention" or adds to its count (only unfinished steps do).
- Problems: closing the "Not translated yet" group no longer freezes the screen; untranslated texts are built only when their language is opened, and closing one only hides its short list.
- Problems: the "Only the first 500 of each kind are listed" line no longer shows for untranslated texts; each language says how many are listed and that Translate These covers all of them.
- The Benchmark, Overview, Issues, Reports, Review, Translate, Settings and Engines tabs now follow the warning rule: a yellow or red marker always has its fix in the same card (a button, or one plain sentence naming the act), and states nothing on screen can clear show as gray information instead of a warning.
- Benchmark: a ticked model that is not installed offers Install in Engines, "Not complete" results show the next step with its button (Make Judging Sheets, Open Judging Sheet, Write Report, or run the comparison again), retry notes name the button, and a failed gate, an unticked missing model and translation features turned off are plain information.
- Overview: a warnings-only headline opens the warnings on Problems, suggestion cards, the Save to Project bar and held project settings carry their own Allow Changes button, and read-only or translation-off states are plain information.
- Issues and Reports: refused and gone notes, "Stopped" past runs and unchecked report pills are plain information; failed changes say to press the same button again, warning rows point to the detail card's fix, and every unreadable Reports part (release rules, commit check, README table, past reports) has Check Again, with Open Problems on a release rule that would block.
- Review and Translate: backup and earlier-redo read failures offer Read Backup Again and Read Redos Again, texts that cannot be put back, undecided earlier redos and "nothing to do" notices are gray, a stopped or failed run says to press the button again, an uncounted result has Count Again, and Allow Changes sentences say it is at the top of the tab.
- Settings: every group note says what to do and where (for example "Some projects do not allow changes. Use Allow Changes on each project below."), a PC variable override without a command says to remove it and restart VS Code, the This PC and Change History sections no longer warn without a control, and save and drive-speed retries name their button.
- Engines: a warning model row carries its own fix (Download, Re-check, or "Pick a smaller model from the list below"), a failed key check has Re-check, a failed or offline online lookup has Look Online Now, the pinned-model banner always says how to clear it, a low disk no longer marks the setup chart, and an old model list is plain information.
- Engines warning audit: the question of a switch that asks first (service keys from environment variables) opens in the settings card instead of a top banner, a stopped Ollama with no start command says to start it from its app or with `ollama serve` and then Re-check, a service that needs no key is a neutral fact (not green), a low disk is marked once by its change-folder card (the Models header no longer repeats it, and the Change folder toggle is not drawn while the help is already open), the About section opens by itself while the online lookup has not got through so Look Online Now is visible, the Set Model Folder result has an icon besides its colored edge, and the Free up disk space card is cleared when Python goes missing instead of staying with live Delete and Move buttons.
- Problems: notices with nothing to fix (nothing to undo, a text no longer on the list, no open issue, no translation to remove, Check Meaning without model runs) are gray information instead of warnings; refused fixes, a difference that cannot be allowed and "None of these can be removed here" say what to do next (edit the text, mark it as fine, or check the code and delete by hand); the "not approved" notice goes away once changes are allowed and names the place when no Allow Changes button can be drawn; and with only unused texts left the action bar offers Remove instead of "No safe fixes here".
- Shared approval and save lines: "Changes to this project are not approved yet" now says where to press Allow Changes (on this line on Problems, at the top of the tab on Overview, Translate and Review); the Translate project choices no longer send the owner to the Overview tab for a button at the top of Translate; the read-only approval line and neutral save notes show a gray info icon instead of a yellow warning with no fix.
- Translate These on Problems now opens Translate with that language the only one ticked, scrolled into view, with the note "Language set from Problems: French"; it only selects and never starts a run.
- Translate These on Problems now opens Translate with that language the only one ticked, scrolled into view, with the note "Language set from Problems: French"; it only selects and never starts a run.
- Setup check: Copy now appears only on steps that are literal text to paste (a command, a folder path, an environment variable name), never on instructions such as "Click Apply."; the two model-folder warnings (several folders hold models, app location differs from the active store) are one warning with the folder to enter as a copyable step, and the context length warning names its variable as a copyable step.
- Setup > Engines no longer shows the raw label "engines.blobs.trash_confirm" on the Ollama folder buttons and the permanent-delete sentences are written out; a network folder is no longer labeled as a drive, and a stray click or Escape elsewhere on the screen no longer refreshes the tab after the confirm is gone.
- Settings: every setting now saves on its first interaction, pick lists and VS Code lists included: the row shows Saving, then Saved or the tool's real error, the clicked value stays until a newer check, and the Save Changes bar, Discard Changes and the unsaved-change marks are gone.
- Allow Changes and Disallow Changes on Problems, Review, Reports and Translate no longer add a green "Changes to X are allowed" line next to the approval row that already shows it; only a refusal shows a line
- Engines: a stale Delete, Move or Remove confirmation can no longer run after the question was canceled or replaced, a scan or a new question is ignored while a change is running, a Move folder that is not a full path is refused with a sentence, an unused model with no reported size no longer reads "0 MB", and the local Re-check button on a warning card reads the PC only instead of also looking up versions online.
- Setup: the Set Model Folder fix is hardened: only the OLLAMA_MODELS item owns the variable write (the model-folder conflict card no longer shows a second button for it), the check re-reads the User variables from the registry so a fresh write clears the button and leaves only the Ollama restart step, and a test writes and removes a throwaway variable in the real registry.
- Setup: Restart Ollama is hardened: after an applied restart the card no longer comes back because the stored profile still holds the old process-scope OLLAMA_MODELS (the fix log settles it until the next write), the restarted Ollama inherits the live OLLAMA_ user variables instead of this program's stale copy, and only one card carries the Restart Ollama button.
- Engines: Undo Move is hardened: a timed-out or unclear "is Ollama running" check is retried once and then refuses with a sentence that says what to do (it no longer counts as not running), Undo removes only the folders the Move created and only when empty, the saved move record carries a version and file sizes and is checked before anything is copied (a stale one is removed, a newer one is kept), and the record is saved atomically.
- Setup: the model-folder proof after Restart Ollama reads a folder name with a space whole (it cut a folder name such as "Jo Smith" at the space and showed a false "uses a different folder" warning after a correct restart).
- The screen no longer flickers while checks run: the header's "Checking again" words update in place and an unchanged frame or check result is not sent to the screen again.

### Updated

- Setup: the disk-space row's rescan button now reads "Check Again" instead of "Scan Again".
- Audit > Overview "Project settings" notes are grouped into one card per kind (64 literal-text notes become one card with a place count) and every card, plus the section header, now says what to change and in which file; kinds the tool can fix (manifest files left out of the settings) get an Add to Settings button.
- `publish.py` now watches the release.yml run for the new tag for up to 10 minutes (a check every 30 seconds with elapsed time) and ends with Open VSX confirmed, the failing job and step with the run link, not started, or still running; Ctrl+C stops the watch cleanly, and a missing or signed-out `gh` keeps the old pointer line.
- The Settings "Background helper" warning now carries its fix: a Start Background Helper button (Stop Background Helper while it runs) with the failure reason shown in the same card, sharing one click handler with the Translate tab.
- The Setup screen states each fact once: the header verdict lives in its status pill, a finished run shows no second OK pill or printed log path (Open Log stays), the model tag and the upgrade sentence are not repeated, and the files and ready cards keep only their new facts.
- Setup: the Files card says "1 language" (not "1 languages"), and a clean finish with no summary now shows "Done in 0:12" in the run bar instead of a blank result.
- The Engines tab's Find Unused Ollama Files scan sits in its own "Free up disk space" section, titled and with a one-sentence intro, drawn last on the tab after every engine, model and status card and set apart by a rule (green card unless blocked or failed, each warning with its fix sentence); the scan, results and delete flow are unchanged.
- Engines: Make {version} the Default applies on one click with no confirm bar; the card then says "Default is now X" with an inline Undo ("Switch back to Y") and Dismiss, cleared by the next change, and the click never starts a download or model run.
- On Setup > Engines, each Ollama folder row now has Move, Delete, Ignore and Use This Folder for Ollama as buttons that confirm in place: the first click turns that button into ARE YOU SURE, the second runs it, and Escape or a click elsewhere puts the label back (no separate confirm block); each row shows when the folder was created and last updated and, on macOS, the volume name or "this Mac" instead of a drive letter; Change folder now sits inside its own card.

### Internal

- Tests: `test_manifest_text.py` pins the real-manifest shapes (shared category key, escaped texts, one-line equal texts, U+2028, tool texts, CRLF new nls file).
- `projconf <folder> manifest-text --preview|--apply [--expect DIGEST]` (code in `hub/project_config/manifest_text.py`, contract `project-config-manifest-text.v1`) derives key names from the place of each text in contributes, never overwrites a key holding other text, and refuses a write whose digest is not the previewed plan; `rules_manifest.literals` is the one walk shared by the audit finding and the fix.
- Tests: Overview pins the comma phrase, the refused paste draft, the file import (fake FileReader), the custom language name and the per-project paste state.
- Tests: Overview pins a neutral "Project choices" header (no Allow Changes drawn) while the approval is unknown and a yellow one only with Allow Changes inside the section, the Linux start command (`ollama serve`, never the tray app or `open -a`) is tested through `tools.start_command`, and the Add All and one-place manifest cases are covered in the controller and screen tests.
- Key scan: `.saropa-translate/config.yaml` gives every hub, dashboard and extension catalog a `key_scan` section (the default globs matched no file, so every key was `scan_untrusted`); new Python lexer for `t()` calls, `plural_functions` (`tp`), literal choices (`a ? "x" : "y"`), sibling catalogs not reported as missing, a per-run token cache, a lexer fix for a regex inside a template substitution, and a `pattern` field on uncertain rows.
- `projconf change --op english-variants` accepts `add-keep-many:` and `add-phrase-many:` (a list, or `-` for standard input) and returns `counts` {added, already, skipped}; several varieties of one language are stored as one `language_names` name joined with " and ", so the stored format and older settings files are unchanged.
- The pre-commit hook now runs `check_locale_garbage.py` (leaked prompts, loops, wrong script) when a locale catalog is staged and confirms `locale_catalog_check.py` still imports, so the configcheck audit sees both checks wired; `test_locale_list_sync.py` fails when the extension picker, project picker, flag table or Qwen list differs from `TARGET_LOCALES`.
- Fix: the server-log parser comment in `probes_common.py` held a literal drive path, so the packaging check failed `test_the_real_tool_files_pass_the_check`; the comment is reworded and the code is unchanged.
- Every settings-check note now carries `fix` and `title` fields from `hub/configcheck/notefix.py` (one sentence per rule in `health.json` under `health.fix.*`, a generic sentence for a rule without one); the unit test fails when a registered rule has none.
- Fix: the release-watch tests used a fake `gh` that read the wrong argument position, so every call got the run-view answer and no run was matched; the fake now reads the subcommand correctly and the three `WatchReleaseRunTests` pass (test-only, code unchanged).

---
- A new test fails when any string key used by a screen has no English string (this exposed the raw "engines.blobs.trash_confirm" label and the missing permanent-delete sentences); the scan reports each folder's created and updated days and a disk label per platform.
- Fix: `test_manifest_text.py` expected line 5 for the command entry in the raw U+2028 test; the entry is on line 6 (4-line header plus the `commands` line), so the test now expects 6.
- The hub-repo settings skip finds the hub by its marker file (`scripts/.shared/hub/health/check.py`) instead of a path match, so a renamed folder, symlink or second clone is skipped too; one helper decides the skip for the early states and the full check.

## [0.2.5] - 2026-12-01
This version shows each Setup action's progress, errors and questions inside the step that owns it, adds a way to find and clear Ollama files that nothing uses, and changes how releases reach Open VSX. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-5)
### Added

- Run > Translate has a Background helper card with Start Background Helper and Stop Background Helper. Run Now, Pause, Resume and Stop for background jobs need the helper, and nothing in the screens could start it before. Start only launches the helper and never gives the go-ahead for a model run. Stop ends only a helper this window started.
- Run > Translate, Regional English has one tick per language, so a click writes only the ticked languages (`variants --locale`).
- Run > Translate, Flutter text list has Choose the files by hand: pick the translation files folder and the English file for a project whose layout the tool does not find (`manifest --arb-dir` and `--template`). Find Them Automatically goes back.
- Setup > Settings (developer view) has Preview Release beside the build steps: every check and test and the install file, with nothing pushed or uploaded. The real release stays in a terminal. `publish.py` has rows in the function inventory, and a test keeps its modes in step with the inventory.
- Setup > Engines has Find Unused Ollama Files under the models list. One click lists the unused model files in the folder Ollama uses, every other Ollama folder found on the PC's fixed drives (path, drive, size, number of files), and the installed models nothing uses. Unused files can be deleted or moved to another folder, each after an inline question that names the size once; a folder Ollama does not use can be moved, deleted, ignored for good, or recorded as the model folder to use (the steps to apply it are shown; Ollama is never restarted). Nothing is touched while a download may be running, and files a model uses are never touched.
- Find Unused Ollama Files has a collapsed Why these files are unused list, largest first. Each file shows its size, the day it changed and its age, the model it belonged to (read from an older copy of the model in another Ollama folder on the PC) and the last day Ollama's log shows it in use. A file no source names says Origin unknown. The list only reads; the scan data (`engines blobs --scan`) gains the optional fields `modified`, `model`, `model_date` and `last_used` per unused file, and keeps the old ones.
- Setup > Settings has an Ollama model folder row (Ollama group): Choose Folder saves the path only, Clear returns to Ollama's own choice, and the row shows the command to copy that sets OLLAMA_MODELS (Ollama must be restarted for it to take effect). Use this folder for Ollama under Find Unused Ollama Files records the same value.
- Run > Translate can narrow one run. "Try a small batch first" limits how many texts are translated, the boxes in Preview Texts translate only the ticked texts, and "Model for this run" picks one installed model for that run only. The question names the narrowed count, and the choices clear once the batch has gone.
- Run > Review can narrow a redo to the texts one old model made ("Made by") or whose old text was found in one place ("Old text found in"). A new Earlier Redos card lists past redos by redo and by decision (not decided, kept, put back). Restore From Backup already puts back single ticked texts.
- Reports has What goes in the report: tick the review states, this PC or the setup state to add those pages to a report, and pick the language of the report pages (the languages the tool has messages for). A page that cannot be read stops the export and is named, so a report never looks complete without a page you asked for. Reports also has Release check rules: tick Count known problems too, Missing texts block and Extra texts block, and the card says what a release check would stop on under those rules. The README card already showed its preview before any write; that preview is now listed as covered. The jobs page has no tick: only the background helper writes its file.
- Review has Narrow the list. Only checks added since a version and Only this check narrow the newer-check group; Only texts with a problem and Only texts whose English changed narrow the approved and locked groups. The whole list stays whole for every count and every English text, and Show Everything clears the choices.
- Audit has an Issues tab: the open project's issues as the tool keeps them, so a problem it already knows is never shown as new. One status at the top (green when none is open, yellow for warnings, red for broken issues), filters for Open, Back Again, Fixed and All, language, kind and search, and for the picked issue its examples, history, note and one next step (Fix in Problems, Open Project Settings). Report an Issue adds a problem the checks miss; Mark Fixed closes such an issue. A Problems row links to its issue, and the sidebar shows the number of open broken issues.
- Audit > Issues can ignore a known, accepted problem. Ignore asks for a short reason in the issue's card and confirms there; the issue then moves to a new Ignored filter, no longer counts toward the summary color or the sidebar number, and shows its reason and who ignored it. Later checks still update it but never raise it as new; if the problem goes away it closes as usual, with the reason kept in its history. Stop Ignoring restores it.
- The summary card on Audit > Issues shows a small trend: for each recent check that changed the list (up to 14, within 30 days), a bar up for the issues it opened or brought back and a bar down for the ones the tool fixed, with the totals in a sentence below ("8 opened, 3 fixed in the last 3 checks that changed this list"). Before two such checks exist, one plain line says the trend appears later.

### Fixed

- Setup > Engines, unused Ollama files: Delete now moves the files to the Recycle Bin (Windows) and the result says "Moved to the Recycle Bin. Empty it to free N GB." The space returns only when the bin is emptied. When the files do not fit in the bin (its size for that drive, minus what it holds), the bin is switched off, the drive is not a fixed drive, or this is not Windows, the question says Delete would be permanent and why, offers Move to Folder, and the result says "Deleted permanently." The tool refuses to delete without the permanent flag when the bin cannot take the files.
- Unused Ollama files: a whole-folder Delete or Move of another store is limited to stores the check lists, and refuses a folder Ollama may read at its next start (the app setting, the variable, the chosen folder), a store holding a link to another folder, and an empty or relative destination. Each file is checked against the manifests again just before it is removed, so a download that finishes during the run keeps its files; a manifest that spells a digest in capitals still protects its file; a failed move leaves no half copy. A confirm message without the button's one-click token no longer deletes or moves anything.
- The Ollama model folder command (Setup > Settings and Setup > Engines) quotes the folder safely: single quotes on macOS and Linux, and a literal PowerShell form on Windows when the name holds $, a backtick, %, a single quote or ends with a backslash. Before, a name with $ or a backtick would have run as shell code if pasted.
- Overview: language rows and the headline list only the counts above zero, with no colored border on rows and suggestion cards (the badge or icon is the one signal); the headline Translate button steps aside while the card starts the same run; the running card says "Working." instead of pointing at a bar at the top; the "Almost finished" card is now "Few texts left".
- Problems and Review no longer repeat themselves: the Problems headline gives the verdict and leaves the counts to the chips, rows drop the language name under a language group, a row's menu lists only what has no button, the old tool's bad-translations card gives its count once, the "problem is gone" line is a plain line that clears itself, and unused-text rows keep their reason in a closed "Why". Review shows the maker of the texts once per language group, drops the how-to paragraph, shows the generator note and approval line in plain words, and has no border on restore rows. A change waiting to be saved to the project now shows a Save to Project link in its row, and a failed Review check has a Check Again button in the card.
- Translate and Reports keep each fact once and each fix inside its own card. The model is named in the engine card only; waiting languages are plain rows with no warning (only the language being translated shows a badge); the result card and failed export, commit check and README messages carry Open Log themselves instead of pointing at a bar above; failed counts have a Count Again button; a missing regional language has an Add Regional English button; and a refused write offers Allow Changes in the card instead of sending the user to Review.
- On Setup > Engines, a failure, progress line, result or question for an action now appears inside the step that owns the button you clicked (Ollama, Model, the upgrade card, the follow-ups, the model table, the engine list), with its Open Log link, instead of in a banner at the top of the screen. The Download question replaces the button in place and gives the size once ("Download 5.2 GB to this PC?").
- A failed model trial now says which model is missing. The trial compares the current default model with the one being tried; when the default (the comparison model) is not downloaded, the message names it, says it is the comparison model, and gives its download command. The card that started the trial also offers that download (command with Copy, plus a Download button).
- On Settings, Overview, Problems, Reports, Review, Translate and Benchmark, a failure, progress line, result, notice or question for an action now appears inside the card, section or row that owns the button you clicked, with its Open Log link, instead of in a banner under the headline. Examples: a language row's menu choice on Overview, one text's button on Problems or Review, Create Regional English on Translate, Compare Models on Benchmark, a setup fix or a settings switch on Settings.
- On Setup > Settings, each fact now shows once and each status has one signal. A ready PC is stated only in the headline, not again in the setup section. A model that is not installed shows its size only on the Download Model button. Setup items, project rows, fix results and the override line keep their icon or word and lose the colored border. Python and Ollama are no longer badged in This PC, since the setup list reports them. The "Start with the first item below" line is removed.
- Engines > Models showed the free space of the wrong drive when the Ollama app stored models elsewhere than the shell variable said. The folder and its free space now come from the folder Ollama actually uses (the running server, then the app's Model location, then the variable). The Models header names the folder, offers Change folder with the exact steps and a Copy box, and a low-disk warning shows that fix open.
- Setup > Engines no longer shows a permanent yellow "Needs attention" for the old NLLB engine. A legacy engine is shown as "Not in use" (or "Found, not tested" when its model is found), is not counted, and offers Set Model Folder and Hide This Engine (a hidden engine can be shown again from a link under the list).
- Setup > Engines (developer view) finds the old NLLB model in a Hugging Face cache folder, wherever the model folder is set. The NLLB row names the variant read from the folder ("NLLB-200 3.3B, CTranslate2 float16"), the short revision and the folder, and says "Found, not tested" in a neutral state that never counts toward Needs attention. Before, the row said the model folder was not set and showed "Not known", because the tool looked for a different model folder name and ignored the engine's default folder and saved choice.
- The NLLB row has a Set Model Folder button. It opens the folder picker and stores the path only; it runs, loads and downloads nothing. The row offers no Run or Test button.
- Every row in the Engines list states its version: Qwen rows show the tag, the NLLB row its variant and revision, and online service rows say that the service chooses its own version.
- Every yellow step on Setup > Engines now has a control in its own card that clears it (Re-check, Open Folder, Open Overview, Choose a Smaller Model, Show the Suggestion). On Setup > Settings every open setup item that is not a one-click fix has Re-check, and two notes that nothing on screen could clear (background runs not available yet, helper not running) are plain information, not warnings.

### Updated

- The extension's README shows, under Getting started, a screenshot of Setup before it is finished, with a model download in progress.
- Setup cards state each fact once: the model name appears only as the heading, the Download button is a plain verb, and sentences that repeated the heading or the status badge are gone (Ollama shows the version number alone; the Models list drops the "too big" chip its group already says).
- Settings switches no longer show an On or Off word beside the name (the switch itself shows the state), and "Saved." is a small line with a check icon next to the switch that fades after a few seconds, not a boxed badge inside the panel.
- The build's test step no longer fails on the Issues page: its dashboard strings file is now listed in the translation config, the issues document builds its project block without a literal that the language-list guard mistook for the Indonesian tag, and hub tests find the read-only gate module whatever the test order.

### Internal

- The function inventory pins command flags: `InventoryEntry.flags` names each flag a screen passes and the source file that builds it (`run --limit/--key/--model`, `redo --model/--old-model/--source/--run/--all/ --decision`, `restore --key/--locale/--resource`), and a test checks the command defines it and the file passes it. `redo review` is now a control of Review.
- Screens anchor bars to cards: `RunRequest.anchor`, `RunState.anchor`, `ConfirmRequest.anchor` and `ConfirmView.anchor` name the card (`data-anchor` of an empty `run-slot` box) that shows a run bar or confirmation. `TabController.anchor(op, args, ctx)` names the card of each op; the host fills the anchor on runs, confirmations and a thrown click's failure report. `SaropaFrame.placeRun` moves the run bar into its slot (and back to the header when the card is not drawn), and the host calls it after each tab redraw. Every tab names anchors now (Engines, Settings, Overview, Problems, Reports, Review, Translate, Benchmark); an op that starts no run names none.
- `kit.runSlot(anchor)` makes the slot and `kit.confirmPlacer(holder, top, build)` keeps a tab's open question inside the slot of its anchor across redraws (the top box is the fallback). `TabContext.anchor` is the card of the click being handled; Problems and Review store it with their notice line so the line is drawn in that card (`notice.anchor`). A one-click button (Allow Changes, a project row's approval) is anchored through `TabController.anchor("oneClick", key)`. Problems and Review give each row its own slot (`row:<id>`); a button for several rows names the action bar (`actions`).
- Fix to the Engines mechanism: `SaropaFrame.placeRun` and the Engines confirmation looked for the slot with `NodeList.filter`, which a browser does not have, so the bar never moved in a real page; both copy the list to an array first.
- `hub.engines.ollama.ModelNotPulled` (a `LoadRefused` subclass) carries the missing tag; `translate engines trial` words the refusal by role through `engines.trial.missing_old` and `engines.trial.missing_new`.
- `engines nllb-folder PATH` stores the NLLB model folder in the engine's own config file; `hub.engines.nllb` reads the folder layout (read only); the status carries the NLLB variant, revision and folder; the kit gained a neutral status level (an outline circle).
- `hub/pc_profile/active_store.py` resolves the model folder; `engines status` JSON `disk` gains `store_source` and `low` (under 10 GB free, or under the pending download).
- `docs/analysis/nllb_ollama_fallback.md` records why Ollama cannot serve the CTranslate2 NLLB model and the closest real options. No fallback is offered in the UI.
- `saropaTranslate.nllbHidden` is a saved setting (a flag only); the NLLB model folder is stored by the tool itself (`engines nllb-folder`), not as a VS Code setting.
- `translate.py engines blobs` (`--scan`, `--delete`, `--move FOLDER`, `--ignore PATH`, `--use PATH`, `--store PATH`, `--dry-run`; code in `hub/engines/blobs.py`, tests in `test_engines_blobs.py` and `engines.blobs.test.ts`). A mode flag is required; delete and move re-scan first, refuse an unreadable manifest, partial or just-written files, a destination inside the store or short of space, and the whole active store. New setting `engine.ollama_models` (the folder chosen for Ollama). `hub/pc_profile/active_store.py` is shared with the model folder fix.
- Open VSX is published by a GitHub Actions workflow (`.github/workflows/release.yml`) with trusted publishing, from the `.vsix` on the GitHub release. `publish.py` no longer needs `OVSX_PAT` once the workflow is committed, and reports Open VSX as handled by GitHub Actions, not as published. `--skip-open-vsx` does not stop the workflow.
- Screen look rules live in one place (`dashboard/css/screens.css`, "Shared look rules"): one container level per item (a card inside a card is drawn flat), one signal per status, a save confirmation is small borderless text with a check icon beside the control (`kit.saveNote`, fades after 4 seconds), and a switch shows its state by position, not by an On or Off word beside its label. Engines, Overview, Translate and Setup > Settings all use `kit.saveNote`; a refused save no longer adds a colored frame to its row on top of the note's icon.
- The background helper starter (`extension/src/services/helper.ts`) no longer starts a second helper when Start is clicked twice before the first process exists; the second click shares the first answer. The changelog no longer names a drive path (the changelog check refused it).
- Per-project issue database (backend of the planned Issues page, `plans/history/2026.12/2026.12.01/issues_page_per_project.md`): `hub/issues/` keeps the tool's own issues in SQLite at `<hub root>/issues/issues.db` (WAL; a damaged database is an error, never an empty list). Issues come from each project check (`texts` per check kind and language, `settings` per rule, `unused`, `extra`, `saved`) or by hand. A repeat sighting updates the same numbered issue; the tool closes an automatic issue only when its source ran completely without it, reopens a returning one under its old number, and closes a hand-made one when its text's value changed with no check firing. New command `translate.py issues list|sync|add|note|close --json` (contract `docs/contracts/issues.v1.md`, catalog `issues.json`). The project check syncs after its history point; a failure is the optional `issues_error` field of `project-check.v1` and never fails the check. Tests in `test_issues.py`.
- Extension half of the per-project Issues page: check kind `issues` (`issues list --json`, after the project check; a damaged record is a failed check with the last good list kept), tab controller `screens/tabs/issues.ts` and `issuesModel.ts`, screen `dashboard/js/screens/tabs/issues.js` with `css/tabs/issues.css` and `strings/issues.en.json`; `issues` added to `TAB_IDS` and `SECTION_TABS.audit` (contract C-B, mirrored in `host.js`), the sidebar, the page tool's list and the function inventory (`issues.list|sync|add|note|close`, R34). The Reported Bugs chip and Close Fixed Reports moved from Problems to a developer card on the Issues tab (same `findings qa` / `qa-close` commands). Tests `issues.kind`, `issues.controller`, `issues.screen`; Problems, anchor, inventory, sidebar and host tests updated, Problems screenshot fixtures regenerated. Two writers meeting on a brand-new issue database no longer fail with "table already exists": the second one re-reads the tables under the write lock.
- Issue ignore: issue database layout 2 adds `ignored_at`, `ignored_by`, `ignore_reason` and the status `ignored` (layout 1 is migrated in place on open, in one transaction, adding nullable columns only; a failed migration leaves layout 1). New actions `translate.py issues ignore <folder> N --reason TEXT [--by WHO]` and `issues unignore <folder> N [--by WHO]` with `ignored`/`unignored` events; `summary.ignored` in `issues.v1`, and ignored issues stay out of `broken`/`warning`. Contract `issues.v1.md`, catalog `issues.json`, fixtures `issues.ignored.json` and `issues-change.ignore.json` (other issues fixtures gain the null ignore fields). Extension: `issues.ignore` and `issues.unignore` controls and inventory rows (R34), `ignoreArgs`/`unignoreArgs`, an Ignored segment, a neutral status for ignored rows and cards. Tests in `test_issues.py` (ignore, re-detect while ignored, close while ignored, unignore, refusals, migration and its rollback) and `issues.kind`, `issues.controller`, `issues.screen`.
- Issue trend: `issues list --json` gains `trend` (`issues.v1`, additive): ordered points `{checked_at, opened, fixed, open_total}`, read from the existing `events` table (no new table, no layout change). A check is the group of sync events with one time stamp; only sync-written events make a point (an automatic issue's `opened`, a `check_fired` reopen, a `check_passed` or `value_changed` close), and `open_total` replays every event of the project. Window: the newest 14 points within 30 days. `Store.project_events`, `sync.trend`/`trend_points`, catalog `issues.summary.trend` for the text output; fixtures gain `trend`. Extension: `IssueTrendPoint`, `trendView` and `IssuesState.trend`; an inline SVG strip in the summary card (`is-trend*` classes, text and muted tokens only, `role="img"` with the sentence as its name). Tests in `test_issues.py` (`TrendTests`: empty history, opened/fixed/open total per check, person actions, ignored issue closed by a check, window, CLI, damaged database) and `issues.controller`, `issues.screen`.
- Extension bundled tooling: copies of the hub's `write/restore.py` and `report/text_out.py` placed under `extension/tool/scripts/.shared/hub/` so the extension ships them.
- The extension's `l10n/bundle.l10n.json` is regenerated with `npm run l10n` after a merge that kept strings from both sides left it out of step with the `t()` texts (two contract tests failed).

---

## [0.2.4] - 2026-12-01

The status bar item is now a single icon that is easy to read, and this version also updates the build and release tools. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-4)

### Fixed

- The Saropa status bar item showed words with poor contrast. It is now an icon only, with the label in the tooltip. Warnings and errors tint the item background using the theme's own status bar colors. The tooltip also says how the problem count changed since the check before, with a small chart of recent checks.
- Fixed background jobs not starting while VS Code was open, because the Dart and Flutter servers it runs by itself counted as a build.

### Internal

- Fixed `publish.py` hanging at one hub test: a test of project approval read the real console and
  waited for typed input. The test now sets its own stdin, every test process gets an empty stdin,
  and a test that runs longer than 120 seconds (`SAROPA_TEST_TIMEOUT`) is stopped and named as a
  failure, with its stack in the log. A test that runs 15 seconds or more is named on the progress bar.
- The unit tests run in parallel, one process per test file (slow files split in parts), with the
  worker count capped by cores and free memory (`SAROPA_TEST_WORKERS` lowers it). A process that
  crashes, hangs or reports fewer tests than it found fails the run. The Python suites went from
  3 minutes 3 seconds to about 25 seconds on a 24-core PC.
- A clean pass of the Python suites is recorded under a fingerprint of the files, tools and settings
  the tests read, and an identical later run reuses it and says REUSED. `--force-tests` on `build.py`
  and `publish.py` runs everything.
- The release's checks-and-tests step no longer runs the extension's npm tests; the package step,
  which runs them anyway, is now the one place they run.
- The `publish.py` menu starts the full release when Enter is pressed alone, and a new option 3
  runs only the tests, with the same progress bar and log.
- Fixed a settings check asking the network for a `\\server\share` export folder, which took seconds
  and could hang offline. Two storage tests no longer read the Windows version, which failed under load.
- `publish.py` shows a progress bar for the tests (done of total, percent, elapsed) and a pass, fail
  and skip result instead of every test report. A dry run or full run writes all its output to
  `reports/<date>/<date_time>_publish.log`, with tokens masked. A failure names the failed tests and
  the log, and skipped suites and tests stay in the step status and the verdict. `build.py` run
  directly is unchanged.
- Fixed the build summary listing skipped test suites that had not been skipped: a test wrote into
  the build's notes file.
- `build.py package` now leaves the `.vsix` in the project root instead of `extension/`. A package that
  fails a check never reaches the root, and `publish.py` uploads and releases the file from there.
- Fixed the commands that `publish.py` prints for finishing by hand using the Windows-only `cd /d` on
  macOS and Linux.
- Fixed `publish.py` stopping at the first problem with no way on. Every failure now asks Ignore,
  Retry or Abort, with how to fix it. This covers preflight, tests, package, uploads, commit, tag,
  GitHub release and bad arguments. Retry runs the check again. A missing Open VSX or Marketplace
  token is re-read from the Windows environment settings or can be pasted hidden. Ignoring a missing
  sign-in skips that store and says so.
- Fixed the release commit taking along any other file that was already staged. It now commits
  only its three files. When the tree is not clean, preflight lists the changed files.
- Fixed a rerun of `publish.py` failing on its own earlier work. An upload the store already has,
  a release commit already made, a tag already on that commit and an existing GitHub release now
  count as done.
- `publish.py` output is in color, honors `NO_COLOR` and shows step N of total with percent done.
  Uploads, pushes and sign-in checks show a running timer.
- `build.py` gets the same Ignore, Retry or Abort prompt on a failure as `publish.py`.
- Fixed `publish.py full` right after a finished release resuming it and uploading the `.vsix` to
  GitHub again. A release that is pushed, tagged, on GitHub with the `.vsix` and in every store is
  no longer resumed; preflight says there is nothing new to release. A partial release still resumes.
- `publish.py` checks that the release commit is pushed by asking `origin`, not the local
  remote-tracking ref, which could be missing or stale. A GitHub release that already has the
  `.vsix` keeps it, and an older `gh` without `--verify-tag` is handled.
- `publish.py` runs pinned releases of `ovsx` and `vsce`, and the Marketplace upload skips a
  version the store already has.
- `publish.py` reports NOT FULLY RELEASED when the tag or GitHub release is skipped because the
  pushed release commit cannot be confirmed, and refuses a second release commit with the same subject.

---

## [0.2.3] - 2026-11-30

Screens are calmer: sections fold, each warning is marked once, and fixable setup steps are yellow instead of red. Allow Changes and its new Disallow Changes are one click each and work when you click them, only one model upgrade is suggested, and model clicks are no longer wrongly refused. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-3)

### Added

- Added an Open Warnings button to each screen header. It opens every closed section and list group
  of the shown tab that holds a warning or error, and is shown only when there is one.
- Added Create All Missing Folders to the Setup check when two or more folders are missing: one
  question lists every folder, then each is created with a running count, a Stop button and an
  outcome per folder. `setup fix` gains `--expect`, which refuses a change other than the one shown.
- Added collapsible sections to every screen. The main status and the next step stay open; the rest
  starts closed, each header showing a count and a status color and icon, so a closed section warns of
  problems inside it. What you open or close is kept across rechecks, reopening the screen and
  restarting VS Code.
- Added the new Setup > Settings layout: settings grouped as the settings catalog groups them, each
  group with a green, yellow or red status and its reason, and a strip of buttons at the top that
  opens and goes to any group. Every setting has an (i) button that opens a short explanation under
  it, a search box finds settings by name, explanation or group (with Clear Search when nothing
  matches), and on/off settings are switches that save on one click and say Saving, Saved or the
  tool's reason in their own row. VS Code's own options and per-project choices are listed with
  their current place to change them.
- Added the extension's VS Code options to Setup > Settings with real controls that save into VS
  Code's own settings: on/off options are switches, lists such as the notification level join Save
  Changes, the tool data folder, tool folder and Python are chosen with VS Code's picker (the data
  folder asks first), each language's flag has its own pick, and "Translate when the PC is idle"
  shows as a disabled switch with its reason. The per-hour notification limit is one list that writes
  both places it is kept. While automatic actions on broken text are paused, a group with Resume
  Automatic Actions appears. The gear menus keep working on the same options. The VS Code setting
  descriptions now use plain words, and the notification level shows Broken only, Broken and
  warnings, Everything.
- Added settings to Setup > Engines: a yellow banner when one fixed model replaces the model table,
  with Use the Table Instead; a yellow banner when a PC variable pins the model, with the fix to
  copy; a switch to also read service access codes from environment variables, which asks first
  before turning on; per installed model, the smaller installed models to try when it will not load;
  and, for developers, Thinking off and a per-model switch for running partly from main memory.
  Each has an (i) explanation from the settings catalog and shows Saving, Saved or the tool's reason
  in its row.
- Added project choices where they are used. Audit > Overview: which Portuguese, Chinese, Spanish or
  French each language means, British and other English from rules, texts and phrases that keep US
  spelling, and the languages in background runs. Run > Translate: tone per language, whether online
  services may receive the project's texts (asks first), reuse of translations from other projects
  (all and per language) and whether the project takes part in background runs. Audit > Problems:
  Allow This Difference (with a reason, dated by the tool) and Add to Glossary; Run > Review: Add to
  Glossary. Setup > Settings > Assistants: what assistants may do in the open project and their limits
  when acting on their own (asks first). Each row has its (i) explanation and says Saving, Saved or the
  reason in the row; choices that need changes allowed say so. Project choices are kept by the tool
  until changes to the project are allowed, then Save to Project writes them into the project. New
  commands: `projconf change` ops `set-language-name`, `set-register`, `english-variants`,
  `add-parity-exception`, `add-identical-allowed`, `add-glossary`, and `projects set-active` and
  `projects set-locales`.
- Added more protected folders on Setup > Settings > Folders: Add Folder... picks a folder the tool
  must never change, each with Remove. saropa_lints is always protected and cannot be removed; folders
  from SAROPA_TRANSLATE_PROTECTED are listed as set on this PC. The setting is
  `shared.protected_folders`, read by every write check.

### Fixed

- Fixed a Setup check that could not finish ("Setup check failed") showing as a yellow warning:
  it now shows red.
- Fixed a list group staying closed when a second refusal had the same reason as the first: each new
  refusal opens it again.
- Fixed a setup state that nobody had classified showing as a yellow warning: it now shows red.
- Fixed the Setup check's Fix buttons appearing to do nothing: the question, the progress and the
  outcome (done, or why not, with Open Log) now show in the item's own row, and a failed fix is also
  written to the extension log. A click refused because of AI agent variables now says so.
- Fixed gaps around a setup fix: only one runs at a time, the running row has its own Stop, a failed
  fix names the tool's reason, the last fix's "Done" line stays in view, and a slow or non-Ollama
  answer on Ollama's port shows as not checked. An AI agent session cannot start the Ollama server.
- Fixed "Whether Ollama is running could not be checked" (also from `setup check`) when another
  extension adds an AI agent variable to VS Code, or when no console was attached: the status read
  no longer needs a go-ahead. An agent session is still refused when it would start the server, and
  a refused or failed clicked `setup fix` now says why on stderr.
- Fixed a setup problem being shown twice: the step's command and buttons are now in the step itself,
  and the separate "Next step" panel is gone. A stopped Ollama shows on its step card, with the
  command, Copy and Start Ollama.
- Fixed the model list flagging an upgrade on several rows: only the suggested model is marked, the
  model in use just says "in use", and each row states its status once.
- Fixed Try on 20 Texts, Start Ollama and other confirmed actions (model trials and updates) being
  refused as an AI agent session when the Claude Code extension was active in the same window: it
  adds `CLAUDE_AGENT_SDK_VERSION` to every extension's environment. A confirmed click no longer passes
  that one variable on; all other agent variables are still passed on and refused.
- Fixed a stopped model action showing only "The run did not finish": the screen now says why
  and what to do, including when Ollama is not running.
- Fixed Allow Changes needing two clicks: its first click only opened an inline question with a
  second Allow Changes button. Allow Changes is now one click on Overview, Translate, Review, the
  Problems notice and the developer project list, and an allowed project shows that it is with a
  one-click Disallow Changes. A spinner shows while the change runs, then the result.
- Fixed Allow Changes being refused as an agent session ("never given from an agent session") when
  the owner clicked it, because VS Code's process had inherited agent variables. For a clicked
  approval or disallow only, the variables the tool's guard reads are left out of that one run.
  Terminals, other commands and anything not started by a click keep them, and are still refused.
  The Python approval guard is unchanged.
- Fixed a refused Allow Changes showing "The run did not finish" twice (top bar and card) with no
  reason. The result is shown once, beside the button, with the tool's own reason and Open Log.
- Fixed gaps in one-click Allow Changes and Disallow Changes: a second click while the change runs
  no longer starts it again (the button waits), a click on a button the screen had not yet updated
  now says that nothing changed instead of doing nothing, and Allow Changes on a folder the tool
  does not know yet says to open Overview first instead of doing nothing.
- Fixed Allow Changes and Disallow Changes on two screens at once (Overview and Translate) both
  running: the second now says a change is already under way on another screen. Translate no longer
  frees its Allow Changes button while that button's own click is still running. The "screen was out
  of date" line now names what the button says now, such as "The button now says Disallow Changes."
- Fixed a lowercase copy of the go-ahead variable (`saropa_translate_owner_go`) in VS Code's
  environment reaching every command the extension runs on Windows, where variable names ignore
  case. It is now removed in any case, like the click signal and the leaked agent variable.
- Fixed GitHub release notes ending with a stray `---` line: the separator between changelog
  sections is no longer part of a section's text.
- Fixed warnings stacked inside warnings on every screen. A warning or error is now marked once, by
  the outermost card or section that has it; rows, lines and confirmation bars inside it are drawn
  plain, and a badge with its own word ("Not installed") keeps the word as text. An error inside a
  yellow card still shows red. The Setup check, the Problems report list, the Setup step chart and
  the Review backups list now carry one marker for the group instead of one per row. A marked
  headline shows its border and one badge, without the large icon. Inside a red card a yellow row
  keeps its word as plain text, and a refused write keeps its red icon. Screen readers still hear
  the status word of each row.
- Fixed Overview offering Save to Project and a suggestion card's button twice while their own
  confirmation was open.
- Fixed the Setup step chart saying "Fix the step marked Problem first" when no step carries that
  mark: it now names the step.
- Fixed gaps in the calmer screens: a failed Allow or Disallow Changes on Problems, Translate and the
  developer settings offers Open Log again; a refused write opens the closed group that holds it;
  opening Restore From Backup again retries a failed preview; and "Changes are allowed" is removed
  once the approval is taken back on another screen.
- Fixed the job progress choice "Never" being kept two ways: the settings list named it as empty
  while the screen saved 0. The list now holds 0, the value the helper reads as no progress
  notifications, and an empty value means the default step (every 25 percent) everywhere.
- Fixed collapsible section headers on every screen showing two open/close marks and the status badge
  run into the title ("Languages and wordsOK"): one turning arrow now, with a gap between title,
  count, status and note, and a visible keyboard focus ring.
- Fixed the install file being refused for two texts the package check read as machine paths (an
  example folder in a settings message and a clock-time pattern on the Settings screen).
- Renamed the setting "Flag beside each language" to "Country flag beside each language", so its
  explanation reads plainly.

### Updated

- Job notifications use one set of choices: "Notify about translation jobs" turns them all on or off,
  and the started, finished and failed switches under it and the progress step (now every 25 percent by
  default, or Never) decide each kind. The helper's own job alerts no longer show a second
  notification for the same job.
- Messages from the tool now follow VS Code's display language unless a language is chosen on Setup >
  Settings or set on this PC.
- `settings set project:<name>` saves the tool's copies of a project's languages, words kept in
  English, glossary and allowed differences again while the project does not allow changes; once it
  does, the project's own settings file is their home and these are refused there.
- Added a Full Release History link to the top of the changelog, and changed the extension's homepage
  link to saropa.com/developers.
- Ollama's status is now shown only on its step card on Setup > Engines: its second row in the
  Engines section is gone, and that section is hidden when it has nothing to list.
- Changed the Setup model list: models too big for the graphics card, and models not on this PC with
  no known fit or test result, are in closed "Too big for this card" and "Other models" groups that
  show their counts. The model in use and the suggested one stay in view.
- Changed Problems and Review to open only the first group of their lists. A filter or search on
  Problems opens the matching groups.
- Changed Setup to show red only for real failures (a check that did not finish, unreadable
  translation files, a damaged model file, missing tool files). Ollama stopped or not installed, a
  missing model and other fixable or not-yet-set-up items are now yellow warnings, on the step, the
  headline, the engine row, the tab badges and the sidebar.
- Changed `engines pull`, `trial`, `remove` and `ollama` to give a `summary` in `--format json` and
  `jsonl` output when refused or failed, naming agent variables or a stopped Ollama and the fix.

### Internal

- Merged `extension/CHANGELOG.md` into this file, which is now the only changelog written by hand.
  The extension's copy is generated: `extension/tools/changelog.js` writes it from this file through
  npm's `vscode:prepublish`, so every `vsce package` and publish (`build.py package`, `publish.py`)
  ships the current text. The copy is git-ignored, `build.py package` refuses a .vsix without it, and
  `publish.py` now renames and reads only this file's open section.
- Fixed the changelog guard accepting open headings that `publish.py` could not read: both now use
  one pattern, and the pre-commit hook and `build.py check` refuse any other "Unreleased" heading.
- `build.py check` now scans this file for a drive path, key or user name, so such text stops a
  release before any version file is edited instead of at packaging.
- `build.py package` now refuses a .vsix whose changelog differs from this file, not only one
  without a changelog.
- `build.py check`, which `publish.py` runs before it edits a version file, now fails when a
  section's `[log]` link does not point at the version its heading names, including the
  `<major>.x` page. A section without a link passes.
- Corrected the 0.1.0 section: the extension's first build was read only, with its job controls,
  setup check, notifications and live dashboard turned off until 0.2.0.
- Fixed `build.py package` refusing the .vsix when this file held an issue number such as `#12` or a
  relative link: `vsce` rewrote them in the packaged copy. It is now told not to rewrite links.
- Fixed `build.py check` and `build.py package` failing on a machine whose account is an ordinary
  word (`root`, `build`, `user`): such a name now counts only inside a home-folder path.
- Fixed a wrong `[log]` link under a bare "Unreleased" heading going unnoticed: the release checks
  the renamed heading before it writes any version file.
- Added the settings catalog (`hub/settings/catalog.py`, settings UI plan step 1): all 137 settings
  across eight stores with store, path, default (read from the code that applies it), group, control,
  choices and confirm text, plus a label and a plain-language explanation for each in the new
  `settings` string area. `settings show --json` adds `catalog` and `effective` (value in use, saved or
  default), so the night limit shows 6 hours and failed tries 3 instead of "no limit". Tests fail for a
  setting without a control or explanation, and for a VS Code setting missing from the catalog.
- Added the environment scan to `settings show --json` (settings UI plan step 2): `overrides` lists each
  PC environment variable of the catalog that is set, the settings it concerns, whether it is used
  instead of them, a status and, for a yellow row, the fix to copy. `SAROPA_QWEN_MODEL` now shows as
  the model in use with source `environment`. Key values and passwords in addresses are never printed,
  and the owner go-ahead is never listed.
- Changed `settings set` to save only what the settings catalog allows (settings UI plan step 3):
  read-only values (benchmark results, the engine address, the copies of the project file's languages
  and words) and unknown paths are refused before any file is read. Turning on online services for a
  project, keys from environment variables or assistants acting on their own needs the screen's confirm
  click, `--yes` or a typed yes, and is always refused in an agent session. The Settings screen checks
  each edit against the same catalog, and its pick lists come from it.
- Added the settings inventory tests (settings UI plan step 10): every catalog row of Setup >
  Settings is drawn with one (i) holding the catalog's explanation, including rows shown only while a
  PC variable is set, automatic actions are paused or assistants act on their own; every row of
  Engines, Overview, Problems and Translate has a checked way to reach it; and package.json declares
  no setting the catalog lacks. The list of settings without a control is pinned at none. The
  plain-words check now also reads the catalog's labels and explanations.

---

## Changelog History

For earlier changes see [CHANGELOG_HIRSTORY.md](./CHANGELOG_HISTORY.md)
