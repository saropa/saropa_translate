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
- Resolve Conflict now merges plural branches (the other side's "=1" singular is no longer dropped when one side is kept) and, for texts differing only in edge whitespace, keeps the side matching English (joiners ", " and "; ").
    user would notice. Sections are separated by a --- line.

    Published version: "version" in extension/package.json.
-->

---

## [0.9.0] - Unreleased

Test selection also runs sibling tests and source-scanning guards. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-9-0)

### Added

- The extension asks once for a store rating after the 2nd successful run you started yourself (Rate on Marketplace, Rate on Open VSX, Not now, Don’t ask again); Not now brings it back 10 successful runs later, and a rating or Don’t ask again ends it for good. Not shown before the listings and a public issues page exist.
- The extension asks for a Marketplace or Open VSX rating after the 2nd successful run, then again every 10 successful runs after Not now; a rate button or Don’t ask again ends it for good, and the release stays on hold until the store listings and a public issues page exist
- Every translation run that finishes now cleans up by itself. It writes every fix the tool has in the languages it translated, plural fixes included, with nothing left for a person to read first (a backup is kept, and an approved text is never changed). Then it saves what still fails to a hand-over file for an AI. The run's result line and the finish notification name that file's full path, with Copy Path. On Check > Problems, Fix also writes the plural fixes that used to wait for Accept.
- Resolve Conflict (`resolve_conflict <project> --file PATH`, a card on Problems): keeps one side of each git conflict by rule (the side that passes the checks, else the side that is not English, else this branch's), lists every tie and every text where neither side passes with both versions, backs the file up for one Undo, never writes a file that would still be invalid, and says to finish or abort the git merge and stage the file; other invalid JSON says where and that there is no automatic fix.
- Reports are handed over by their path: the Failed translations card on Check > Problems shows the full path of the newest report with Copy Path, and Export for AI names the whole path of the file it wrote, with Copy Path.
- Setup > Settings opens with a list of what needs attention: a heading with the count, then one line per section with its title, what is wrong and a Show button that opens the section holding the fix. When nothing needs attention and every section has been checked, one line says Ready. Before, the closed "Settings for all projects" heading carried every problem in one long sentence.
- Check > Problems: each cause of a problem has one button on its line. Fix N by Rule writes the safe fixes for every text of that cause, also texts not listed yet. A cause with no safe fix has Hand Over, which saves all of its texts in one file for an AI; the answers come back with Import Fixes. Each cause now says what is wrong in one plain sentence.
- `translate.py` commands that translate, download, install or compare (`run`, `redo run`, `bench_run`, `bench_speed`, `engines pull|remove|trial|ollama install|ollama update|ollama-move`, `llamacpp download|install`, `semantic_check`) now join the background helper's line when typed in a terminal with the owner's go-ahead: the helper is started if needed, the terminal prints the job's place and follows its log to the end, and Ctrl-C stops that job. `--detach` leaves it in the line and returns; `--no-queue` runs it in the terminal as before, but refuses while a job runs in the line. A shell without the go-ahead, or an agent's shell, gets the command's own refusal as before
- The steps after translation that a project set to run by themselves now run in the background helper's line after the run that wrote, listed on Activity with Stop, instead of in the editor window; an ask that finds no step on leaves no row. They are queued with the project's own switch as their go-ahead, never a click's (`jobs.queue_job` may now record `consent: schedule`). The automatic commit after review still runs in the editor, since it waits for Review's check
- Model downloads (Ollama and llama.cpp), model removals, and Ollama and llama.cpp installs, updates and program moves now join the background helper's line too. A download offers Pause on Activity and continues from what it already fetched on Resume; installs, moves and removals offer Stop only. The model a waiting translation needs, downloaded from the Translate home's fix, goes to the front of the line, ahead of that translation
- Compare Models, the speed test, a model's trial on sample texts, the model previews of Compare Models and the meaning check now join the background helper's line too, instead of being refused while another model run goes; their cards still get the counts, rows and summary the run printed (the helper now keeps a run's JSON result apart from its messages). On Activity these jobs offer Stop only, since they have no clean point to pause at
- Translate, Translate Again and Retranslate (Translate, Overview, Problems) and Review's Redo now add the run to the background helper's line instead of running in the editor window: the card says "added to the line" with Show in Activity until the helper starts it, the run waits its turn behind other work rather than being refused, and it goes on if the editor is reloaded; Pause, Resume and Stop are on Activity, and the card still gets the result, the finish notice and Undo This Run when the job ends. The helper's job result now keeps the run's cause and refusal lines, its last lines and every part's backup run for this
- The browser dashboard's Jobs page is now Activity ("Activity and alerts" in its menu) and lists jobs in the same order as the editor's Activity tab: running first, then waiting in run order, then ended, newest first. A screen's "A translation is running" refusal now opens Translate > Activity from every tab (Show It went to the sidebar or the run's own tab, which no longer draw it); the style guide describes Activity as the one place for progress, and a guard test keeps bars, pace and job controls off every other screen
- The screens no longer repeat a run's progress: a run started from a card is one line in that card (running or paused with Show in Activity; ended with its verdict, fix and Open Log), and its bar, counts, elapsed time, pace, Pause, Stop and Resume are on Translate > Activity only. The Translate home lost its per-language bars and its Also running list (a job's skipped languages and retry note moved to its Activity row); Overview's card and row spinners, the engine cards' working lines and the Logs tab's live tail are gone; Commit's Open Translate is now Show in Activity
- Activity is now the one place that shows a run's progress: the status bar shows a plain Activity link while anything runs or waits paused (no counts, pace or end time), the sidebar's Translate section lost its run rows, run percent badge and idle line (the Activity row spins instead), What Is Running opens Activity, whose new folded Also on this PC section lists the Saropa programs on this PC, and the status menu's and Command Palette's six job pickers (Run, Pause, Resume, Cancel, Priority, Move) are gone in favor of each Activity row's own buttons
- Translate > Activity: one list of what runs now, what waits (in run order, with why: next, paused, waiting for your go-ahead, or held after the helper stopped) and what finished today, with the chosen row's log beside it. Each row says who started it, its progress and pace, and offers Pause, Pause After This Language, Stop, Resume, Run Next, Move Up, Move Down, Cancel and Open Log as fit; after a PC restart or helper crash one Resume Line button runs the line again. It is the top row of the sidebar's Translate section and the tab after the Translate home, and the status bar opens it for any run under way or paused. Rows change their numbers in place and never redraw under the pointer
- Check Before Every Publish (Translate > Finish, under the commit check; `guard <folder> ... --target publish [--step ID]`): adds the same read-only check to a project's package.json publish, release or deploy script, or its `.sh` or `.ps1` publish script, through a one-off git alias that works in cmd, PowerShell and sh; other step kinds show the line to add by hand, and remove restores the file byte for byte
- The commit and publish check (`catalog_check`) prints each line as `path:line: error: ...`, so terminals and logs open the place, and critical project settings notes now stop it (at commit time only when the commit stages the note's file); JSON gains `settings` and `counts.settings`, and Reports says when setting notes stop a release
- VS Code's Problems panel lists the project check's problems at the translation file and line (broken as errors, warnings, setting notes at their line, unused texts faded), with one quick fix, Show in Saropa Translate; settings `saropaTranslate.problemsPanel.level`, `.unused` and `.settingsNotes`
- Settings notes carry the evidence's `file` and `line` (one hub parser, `configcheck.split_evidence`); the settings notes card opens each place at its line, says when the file is gone, and shows an older tool's note as plain text
- Problems now reports a required-keys guard file with an empty list, a baseline holding more entries than the total it records, and a garble gate that only blocks when a flag or environment variable is set, each with a plain sentence saying what the project owner decides and where.
- `translate.py restore <project> --run ID --singular [--apply]` puts back only the singular plural wording a run dropped (Fix Plurals never saw it: the new value passes every check), keeping the run's other changes; it writes its own backed-up run that the ordinary restore undoes
- The background helper's job rows say a failed job's cause in plain words with what to do (disk full, Ollama stopped, unreadable file and more), from a new `cause_code` on the job status
- Problems: an html_tm text whose `[[x]]` tokens only differ in spacing (`[[ a ]]`) or in a swapped open and close of one pair now gets a Fix (`repair`); a token lost, added or renamed says in one sentence that no automatic fix is safe and to edit the text or translate it again
- Problems: Revert This Text to English (row menu) and Revert N Texts to English (selection bar) take wrong-script translations (Korean in Hebrew) back to English in one run with one backup and Undo, with no model run; `translate.py repair <project> --revert-script --preview|--apply --select FILE`
- Problems: a Long texts card lists translations over the length limit (`length.blowup`) with the English beside each, the limit and the actual length in plain words, an optional one-line note and Accept This Text, which records the check as fine with Undo in the same card; the project check rows carry `blowup` (limit and length) taken from the finding itself
- Setup has a new step, After Translating, listed right after Languages: the project's steps after a run (publishing, code generation) were the last closed card of Languages and nobody found them. Each step shows its name, one plain sentence of what it does and why, and its status (off until allowed); one Details toggle holds Allow Step, Run Now, the switch, Open Log, Edit and Remove. Ready-made steps for Saropa Contacts and saropa.com come in a picker with the recognized project already selected; nothing is added or run without a click. At most six controls show before anything is opened.
- Problems has one primary button, Fix N Problems: it applies every rule-based repair (texts fixed by rule, including the swapped [[a]] and [[/a]] markup fix and repairs flagged for review, unused-text removals, bad saved translations, project-file fixes) under one backup set with one Undo, runs no model, re-checks, and closes what is gone in the History record; what it will change is shown beside the button before the click
- Problems: Retranslate on a looped or garbled text only marks it for the next translation run (`translate.py levels queue`); it starts no model, and the run is started on Translate
- Settings check: `ci.l10n_tests_unwired` notes a localization test that no workflow, hook, publish script or package.json script runs, or that pytest `testpaths`/`--ignore`, a mocha or jest spec, or a skipped `dart_test.yaml` tag leaves out
- Settings check: `locales.legacy_code` notes a withdrawn or ambiguous language code (`iw`, `in`, `ji`, `no`, `zh-CHS`, `zh-CHT`) in a language file name or locale list, with the code to use instead
- Settings check: `locales.platform_codes_disagree` notes an iOS `.lproj` or Android `values-` language folder with no matching translations, and a translated language with no folder there
- Settings check: `engine.prompt_cut_short` notes English text, context or a glossary cut to a fixed length on its way into a translation prompt
- Settings check: `engine.prompt_code_only` notes a translation prompt that names the target language only by its code
- Settings check: `code.failure_exit_zero` notes a translation script that only logs a failed language or text, or counts failures and still exits 0
- Settings check: `code.sentence_from_pieces` notes a sentence joined from translation calls and literal words (Dart, TypeScript)
- Settings check: `plural.count_without_plural` notes English ARB texts that show a count with no ICU plural
- Settings check: `code.dry_run_writes` notes a Python script with a dry-run flag that writes a file outside a dry-run test
- Problems: a translation whose English changed since the translation last changed is an Outdated warning (one per language, at the key's line), from a record the check keeps in the tool's data folder; the first check starts the record (`outdated_tracking`), a changed translation clears the row, and It's Fine on the row (or `findings accept --check text.outdated`) marks it fine, with Undo
- With `--doctor`, the project check notes a language file that holds values for texts the settings keep in English (`settings.english_only_translated`)
- Problems: texts that repeat a word or run on are cleaned instead of only listed: a repeat is said once (a Fix, counted in Fix N Problems) when what is left is a whole translation, otherwise Revert This Text to English takes the text back and marks it for the next translation run, with no model run, one backup and Undo; `translate.py repair <project> --revert-repeats --preview|--apply --select FILE`
- With `--doctor`, the project check lists English texts with two or more spaces in a row (`source.whitespace_runs`), English texts that spell a brand in a damaged form such as "dice bear" for DiceBear (`source.brand_broken`, from the shared brand list and the project's do-not-translate terms), and short ARB labels with no `(max N chars)` length hint in their description (`source.length_hint_missing`); each note names the English file and line to change and carries its fix sentence, and no project file is edited.
- With `--doctor`, texts listed in a project's required-keys guard file are judged per language as a class apart from missing texts: a language where one is missing or still English gets a high note (`required_keys.fell_back`), a name no English text has gets one at the guard file (`required_keys.not_in_source`), and regional English files are not held to the list.
- With `--doctor`, translated texts that have no made-by record are sampled per language (200, fixed seed) and sorted by cheap signs of damage: a copied key name, the text made from the key name, or a damaged brand; a language with a suspect row gets a note (`provenance.untracked_suspect`) pointing at `untracked_sample.csv` in the tool's data folder for a native speaker to check.
- The automatic commit after review commits each language that has nothing waiting in Review as its own commit while other languages stay held, and Undo Commit steps back one language at a time.
- The automatic commit changes CRLF line endings to LF in the files it commits, unless the project stores CRLF for that file, and commits a regenerated `lint_baseline.yaml` with the translations when the project has a before-commit step that makes it.
- The Saropa Contacts after-translation steps preset gains "Rebuild the lint baseline" (`scripts/audit/lint/lint_baseline_generate.py`, before the commit), so the commit check does not refuse new translations over baseline drift.
- A translation run removes placeholders the English text no longer uses from the ARB language files at its start and at its end, even when the run stops, pauses or fails, with one backup and one Undo shown in the run result, so `flutter pub get` no longer fails on them. A good run can leave two Undo runs: one from the run-end placeholder pass and one from the clean-up after the run, which runs only on a clean exit.
- New hard check `markup.spacing` flags a space the English has beside a `[[x]]` token that the value lost (also for right-to-left languages); Fix restores only the spaces the English had, with backup and Undo, and languages written without spaces are skipped. Validator version 17.
- Acronyms, codes and measurements (UAE, HVAC, A2, 111 m) are kept as written by code and never sent to the engine; they are stamped as a rule value, not a model translation.
- Echoed capital-city and landmark names (`capitalCity*`, `capitalCityLandmark*` keys) are accepted in Latin-script languages; non-Latin languages still reject an echo and an echo never replaces an existing translation.
- Stored values holding an echoed control token (`/no_think`, `<|im_end|>`, `<|endoftext|>`) get the repair `remove_control_token` with backup and Undo.
- Review: Restore From Backup now offers Restore Dropped Singular Wording when a run dropped plural singular wording, listing the texts (now and after) and the texts with no digit that a person must write, then putting the wording back in one click with Undo in the same card
- Problems shows one neutral info note, with no button, when the checker was updated since the last check (this check judged every text again, so the list may differ although no file changed); the note clears once a newer check is on screen
- Problems now shows three setup checks, each with its fix in the same card: a translation folder inside an example, dependency or build folder gets **Point Resource at {folder}** (the folder holding the most language files), language files on disk that the project's list lacks get **Add {languages} to This Project**, and a listed language with no file says that translating creates it. Both buttons change only the tool's own settings copy, keep a backup, offer Undo and never start a translation.
- The setting "Always remove broken translations" (Setup > Settings, off by default, asks to confirm when turned on). With it on, a translation that fails a hard check is removed as soon as a project check finds it (`levels remove-broken`), so the app shows US English there; approved, locked, outdated and hand-written translations are never removed this way, and only projects that allow changes are written (contract C12 points 1-2).
- Every removed translation, by a click, by the setting or as a rejected meaning, is now counted per text and language (`levels removals`, project-check.v1 `removals`). Problems shows a Removed translations card and a "Removed before" line on each such row; a text removed twice or more keeps breaking, and its card offers Show Text, Choose Another Model, Edit and Add to Glossary.
- Review rows have Reject Meaning (`levels reject`, C12 point 3): it asks first, removes the translation with a backup, records the rejection, and the next run translates the text again.
- Check > Problems has a new "Failed translations" card: after every check the tool makes a report of the translations that failed (broken in the file now, held back by a run, or removed after failing), each with its US English, the failed value, why it failed, the placeholders and plural forms to keep, and the glossary terms (`failed_report`, contract failed-translations.v1). The report is saved with a Markdown page in the tool's own data folder, never in the project, only when the failures changed; the newest 10 are kept.
- The card's Copy for AI puts the page on the clipboard for an AI chat; Open Report opens it; Paste Fixes imports the AI's answer from the clipboard and Import Fixes... from a file, both through the same check, backup and Undo as Import Corrections.
- Import Corrections now skips rows whose new value is empty (a text not answered) and keeps a row's `resource`, so an answer lands only in the file it names.
- The translation memory service `saropa_tm` (Dart, Drift) in `tm/`: the only writer of `tm.sqlite`, serving the six calls of `tm/API.md` over loopback HTTP with a per-start token, so the hub can reuse checked translations across projects.
- Loud failure on open: a missing file while a manifest exists, an unreadable file, a failed `quick_check` or an unknown schema is refused with the reason and nothing is created; a row count more than 1% below the manifest stops writes.
- The hub now uses the translation memory: every value it writes is stored there, exact matches from earlier translations are reused without asking the model (following each project's sharing setting), and answers the memory knows are wrong are held back.
- While the memory's service is not running, its updates wait in an outbox in the hub folder and are sent in order once it is back, so the hub never blocks on the memory and never drops an update.
- The helper (`translate.py daemon serve`) starts and stops the memory service and reports its state in its status document.
- The extension package ships the compiled translation memory service (`dart build cli`, the program and its SQLite library), so an installed extension can use the memory without the Dart SDK; packaging without the Dart SDK on PATH leaves it out with a warning.

### Fixed

- Problems: the reason beside each text that needs a person to choose after a merge conflict now uses fixed string keys (tie, neither, notes), so the strings-key check and the Problems screen test pass again.
- After Translating: a step that is not allowed and whose last run failed now shows Allow Step beside its warning instead of only inside Details, a bad Python says its list is below, and comments use US spelling.
- Fix: one language file left with git merge-conflict markers (contacts' `app_bn.arb`) or any other invalid JSON no longer stops `audit`, the project check, `scan` or the run for every language; the file is one high Problems finding naming it and its line, in no count as clean or missing, and the other languages are still checked.
- Check > Problems: a broken plural text now says what is wrong in plain words, with the language name, such as "Arabic needs more wordings for numbers than this translation has. Missing: few, many, two, zero." It showed the check's own line before, such as "count: ar needs ['few', 'many']". The line under Fix N Problems names only what the fix will change, without "0 unused texts" and other zero counts.
- Check > Problems was blank since the Problems page moved its tools behind History: a drawing error stopped the whole page. It shows again. On a large project it now lists every cause of a problem with its true count (before, causes whose texts were not loaded yet were left out, and the headline counted only the loaded texts), and the page is sent at most 500 texts per cause, so a project with hundreds of thousands of texts no longer stops the screen. Each cause's language count covers all of its texts.
- A project whose translation records are saved in its repository (the `.saropa-translate` folder) no longer has them moved by a check or any other command. The move put them in a folder the project's git settings ignore, so git listed every file as deleted. The tool now keeps using the saved folder where it is.
- A text the settings keep in English is no longer sent to translation when it has a stray value and its level was asked for (failed, outdated); only an absent value was skipped before.
- Screens no longer move by themselves: a screen opened by another extension or a deep link shows without taking the keyboard focus, the background helper no longer sends a notice when a job starts or every few percent (only when one ends or fails), the Translate preview list is no longer rebuilt on every progress tick, and the browser dashboard keeps the old page on screen until the next one is ready. Style guide rule 7.16 and guard tests hold it (Activity plan Step 1).
- Settings: the After Translating strings are listed in the translation config.
- After Translating: the step actions (Stop Allowing, Open Log, Edit, Remove) and Open Log Folder are secondary buttons, not text links, so the link-button style rule passes; every action stays available.
- French and Arabic "could not create the translation file" regional-variants message now carries exactly the English placeholders (locale, reason); the stale path placeholder is gone, clearing the Placeholder changed finding for both languages.
- `translate.py doctor` and `audit --doctor` no longer end with an error when one settings check crashes: the crashed check is one note ("A settings check stopped with an error") with what to do, the other checks still report, and the command exits 1 instead of reading as clean.
- A language list the project marks with a `l10n: subset` comment (on its line or the line above) is no longer reported as differing from the other lists while it holds only languages the project ships; a list that lost a language or holds an extra one is still reported.
- A new `static_json` language file is refused when the English file contains a list, instead of being created with lists turned into objects keyed "0", "1"; the card says to copy the English file and translate from there.
- A translated value longer than 4 times its English plus 10 characters (an echoed rule list or a loop) is now refused as the hard check `length.blowup` and offered for retranslation; `length.ratio` stays a soft note (validator version 15)
- An html_tm value that keeps every valid `[[b]]` token but adds a stray `[[ b ]]` is now refused by the token-count check
- Overview, Problems: the run bar no longer repeats the sentence the card's own result line already says for report export, manifest texts, saving settings, Undo of a setting change or a removal, and a setting changed from a row
- Languages, Settings, Review, After Translating: a failed Keep, name change, row-less setting save, earlier-redos or backup read, redo preview, app-files choice or step change says its reason once, on the card's own line with Open Log and the cause's fix button, instead of the run bar repeating it
- The refusal for a new `static_json` language file now says in plain words that the English file holds a list and names that English file, which the card links, instead of a path to the file that was never made.
- Remove Unused Text: a removal that is stopped, fails or answers unreadably after deleting translations (including one that stops partway) now offers Undo for what it deleted, recorded only for the files the run saved, so files it never reached no longer make Undo refuse the whole run; a stopped removal names the texts left, and a removal whose Undo could not be recorded says so with where the files as they were are kept, instead of "A backup is kept.". The dashboard and agent removal return the Undo run and what the run-end check put back.
- Hard `length.blowup` no longer refuses a correct long ICU plural: text outside the blocks and each branch body are judged against the English parts, so a language with more plural branches (Arabic six against English two) is not counted against the whole English string; an echo in one branch still fires
- Dashboard removal of unused text: a failure while closing the run no longer replaces the original error, so the partial-removal answer with its Undo run is still given.
- The "more texts translated wrongly" notification states the real cause and gives the earlier check time once: a checker update says the checker was updated and the files may be unchanged, and changed files no longer read as "language files changed by something else" (English files count too; a changed English text makes its old translation fail).
- Review: after Undo of a Restore From Backup write, the backup is read again at once, so Restore Dropped Singular Wording and its list show the texts that are waiting again instead of the old state
- Spaced loops of Thai and Indic words that carry vowel signs and other combining marks ("บันทึก บันทึก บันทึก") are now the hard `loop.run` check, as they are in other scripts (validator version 16); before, they read as the soft doubled-word note and were written
- Native language names (endonyms) and `saropa_*` or `#saropaapp` names no longer trigger the cross-script, wrong-script and kept-English checks.
- A name initial such as "A." in "A. E. Waite" stays with the name when a long text is split into sentences.
- Control tokens (`/no_think`, `<|...|>`, `[INST]`) are cut from the raw model reply before the answer is judged.
- An empty `[[a]][[/a]]` pair at the start or end of a text is kept by code instead of being sent to the model, which dropped it and parked the text.
- Values the saropa.com tool marked `manual`, `dictionary` or `cognate` (as text, per-sentence list or object) are read as protected, and a machine run never overwrites, prunes or clears them.
- Text output of the Python probe, program moves, setup process control and the ARB manifest git call is decoded as UTF-8 with replacement, so a non-UTF-8 byte no longer crashes on the Windows code page.
- Plain words such as MENU, EXIT, SALE, LOGIN, "5 min" and "3 ads" were never translated: only real acronyms, codes and listed units now pass through untouched.
- A key with "Joiner" in its name (carpentryJoinerTitle = "Joiner Services") was skipped forever; only a bare joiner value is treated as a grammar fragment now.
- Repeat repair refused a good collapse in Japanese, Chinese and Thai because it counted spaced words; unspaced languages are now measured in letters.
- The placeholder cleanup now skips approved, protected and blocked texts (listed as left as they are), covers only the languages of the run, and records provenance for each text it rewrites.
- The placeholder cleanup no longer deletes translated branch words of an ICU block on a dropped argument (listed as needing a hand edit) and collapses the double space a removed placeholder left.
- Windows program lists and PowerShell output are decoded in the right code page, and the GPU and VRAM probes pass an explicit encoding, so non-ASCII text no longer turns into replacement marks.
- Untracked-translation sample CSV now neutralizes cells that start with = + - or @, so opening it in a spreadsheet cannot run a formula.
- Importing the validator no longer scans 131,072 code points for combining marks; the table is built on first use.
- Markup spacing no longer demands a space beside punctuation or a quote (for example a guillemet before a token), and Tibetan, Dzongkha and Cantonese join the unspaced-language list, kept in one place.
- A project can set its own echo key patterns (echo_key_patterns in its settings); the capital-city defaults live in one place.
- Review: Restore Dropped Singular Wording now says so when the tool writes nothing (every text refused), with what to do, instead of looking like a dead click.
- Problems: a failed cache write no longer keeps the old checker version, so the "checker was updated" note clears after the next check.
- Problems: the checker-updated note hides once any check newer than the one it was shown on is on screen, so a check that cannot save its record can no longer bring the note back after every re-check.
- Review: the Restore Dropped Singular Wording card stays while the same backup is read again instead of flickering away, a refused-only card carries Allow Changes (or says where it is) in the card itself, and an older read of the same backup can no longer overwrite a newer one.
- Review: the nothing-written line uses a tone the screen can draw and has its message in the string bundle; Reject Meaning answers in its own row; the Filter part no longer reopens on every refresh.
- After Translating: a disabled step that changed shows Allow Step once, and a disabled step no longer carries a green marker beside Not allowed.
- Review: a dropped singular text with no digit ("One contact") is restored word for word into an exact `=1` form shown for its own count alone; the `one` keyword and an `=1` that also shows for other counts (French 0, Russian 21) still go to a person, and the card says why
- The full test run on main, which failed on Linux: the extension compiled again (a possibly-null llama.cpp card in a density test), and its unit tests, hub tests and tooling tests pass.
- Folder and run names shown after an export, a fix, a plural fix or on Settings are taken from either separator, so a Windows path reported by the tool no longer prints whole.
- The project-file step of Fix N Problems runs as one stepped action, so a Stop during its preview keeps the write from starting.
- The Long texts limit line uses the muted screen token instead of a raw VS Code color.
- Compare Models refusing Qwen 4 (the larger model split across the graphics card and system memory): a start was refused whenever free system memory was under what the model keeps there, so on a 32 GB PC with the editor and a browser open it could never be ticked or run. The model file is read from disk as needed, so it now starts when its size fits the PC's total memory and at least 2 GB is free; it is slower while other apps hold memory. Try a Model and translation runs follow the same rule.
- Qwen 4 offering a 20 GB download of a smaller size, and a comparison refusing it as "not downloaded", while its files were already on this PC: the size on this PC is now kept when it fits the PC, instead of switching to a smaller size by the free memory of the moment.
- Setup > Engine's note for Qwen 4 with little free memory now says it runs slower (not that it cannot run), a comparison's log and results say when Qwen 4 ran with less free memory than it wants, and each such start is written to the engine events log.
- `build.py package` refusing every package: the drive-path scan now accepts the documented example paths in compiled extension code, as `test_no_drive_paths.py` already did, and that test now judges each file under its packaged name so the two cannot drift apart again.
- Packaging on a PC without the Dart SDK now makes the package without the translation memory service and prints a warning, instead of failing. Translating works without it; the memory shows as not installed.
- Translate and Redo now run in the editor window when the background helper cannot be started or reached, with one plain notice per window, instead of failing every click.

### Updated

- Check > Problems: the list of causes is folded by default under "Problems by cause", whose heading says the totals in one line (for example "7,354 broken texts (6 causes). 40,520 warnings (5 causes)."). Anything that shows a text, such as a filter or Edit from the top, opens it.
- The repository README is written for outside users: what the tool does, requirements, install from source, safety gates, folder settings, model licenses, and how reports, bugs and plans are kept; the extension README's license line now names every bundled third-party notice
- Folders that used to be one PC's own (the scratch folder, a Python tools folder, the Windows folder) are settings with defaults: `SAROPA_TRANSLATE_SCRATCH_DIR` (default: the system temp folder) and `SAROPA_TRANSLATE_PYTHON_ROOTS`, and nvidia-smi and taskkill are found through `%SystemRoot%`
- Issues and Problems are one screen named Problems: the default view is one sentence, the Fix button, a History toggle and closed groups; the Issues record (Open, Back Again, Fixed, Ignored, notes, Report an Issue) is the History view, and the old Issues name opens it
- Reports shows a Fix on Problems link beside the texts that block a release, instead of a list with no fix of its own
- Problems keeps every earlier detail behind its History toggle, labeled in plain words: the step list, progress and walk-through, counts by kind, filters, export, repair cards and the record's trend and sync line; Review, the Languages notes, the Translate language table and the commit check link to Problems instead of listing fixes of their own
- Setup > Languages shows one main button and at most six controls by default (it showed 9, plus a remove x per language): translation files, settings notes, the changes switch, Git and the After Translating line are one closed fold, Files, changes and commits, and tone, app description, regional English and the names kept in English are one closed fold, Tone and wording; explanations that were paragraphs are the tooltip of an (i) icon with the same words, a fold's warning shows on its header and opens it, and folds no longer nest
- Engine screen opens to about six controls per section: the first two models and services stay, and the rest sit in labeled expanders (More models, Backup models and memory, Larger model, More online services and choices, Test choices, Result details and rating sheets, Ollama program and its logs, Unused model files, About the model list); an expander opens by itself while a warning inside it needs its fix, and the Models section no longer opens by itself while setup is unfinished
- Review shows six controls instead of seventeen: one group picker with every group and its count replaces the seven group buttons and the Show Empty Groups toggle, a group's one-line explanation is an (i) tip beside it, the language picker and filters sit in one Filter the list section, and the steps by group, redo options, import and export, backups and earlier redos sit in one More tools section whose header names what is inside and shows a failed read; nothing was removed, and Edit moved into each text's ... menu.
- Translate shows one main button and five closed section headers in its default state (27 controls with four languages before): This run now holds the languages, model and background-run lines with their Change buttons, Preview Texts and the model details; Languages holds the language table behind a header that carries the worst status and says where to look; each language row keeps its fix on the closed row and holds its "..." menu and per-language count in the opened row; the headline no longer repeats the waiting count that stands on the Translate button
- Setup > Settings is quieter: the healthy default state is a search box, the attention list and three headers (This project, Background and idle runs, Settings for all projects; 5 controls instead of 19), a section that needs attention opens itself with its fix button, including a section the person had closed when a warning newly appears in it, so the warning's fix button is never hidden, every closed header says what is inside, the groups under "Settings for all projects" sit under plain task headings (Translating, Messages and screens, Folders and helper, AI assistants, This PC), and "translation memory" and "engine tuning" show as "saved translations" and "model behavior" with the tool's name and its meaning in an (i) tooltip; no setting, count or explanation was removed and the old names still find the rows in the search.
- Translation prompts for Bengali, Russian, Ukrainian and Urdu now say how an ordinal number is written (1ম, 2-й, 3-ій, 2واں), read from CLDR 49, and for German, Polish, Turkish, Persian and Filipino (2., 2م, ika-2) with the spelling in common use; prompt version 12
- `levels reject` works: a translation whose meaning is wrong is removed, so the app shows US English and the next run translates it again; the reason is kept in the level history
- Bare grammar fragments (article and joiner keys) are never sent to the engine; an empty value counts as done in Japanese, Chinese and Korean, and other languages write them with Edit.
- The attempt ladder adds one relaxed-masking call (only product names masked) for a text with more than 18 stand-ins that failed the first steps.
- Translate > Activity in the editor and the browser dashboard's Activity page now show the translation memory's state (working, starting, not running, not installed, refused, saving stopped or stopped), with the helper's details and how many translations wait to be saved.

### Internal

- The function inventory now names the check that runs the failed-translations report (`failed_report`) and pins `--singular` as a flag Review passes to `restore`, so `inventory.test.ts` matches the screens.
- Public release preparation (WS19 tasks 1-3): license and third-party notice review in `docs/RELEASE.md`; drive-letter folders live only in `scripts/.shared/machine_defaults.py`, which the package check exempts by name, and a test refuses them anywhere else in shipped code
- The background helper can run a queued job of any kind as a command-line child (`daemon/runner.py`, Activity plan Step 3): it starts `translate.py` with progress lines on, keeps the job's progress in memory, writes every line to the job's dated log, pauses a translation through its pause file and ends any other kind's process tree, and records the result (texts written, held, failed, the backup run for Undo This Run). The owner go-ahead reaches only the child of a job a person clicked or queued from a terminal that had it, never the helper itself, a scheduled job or an agent's job (`job_env`). A job that was running when the helper stopped now waits paused with the whole line until Resume Line (`jobs.resume_line`); new actions `jobs.queue_job` and Pause After a language (`jobs.pause` with `after_language`).
- The background helper's job record has a version 2 (`job.v2`, `docs/contracts/jobs.v2.md`) with a job kind, the command a child job runs, its go-ahead, log, result and the job it follows, and its status document is `jobs.v2`, whose job rows carry progress (done, total, current item and pace) worked out once in Python; older `job.v1` records read as the helper's own text jobs and readers accept both schemas (Activity plan Step 2; nothing visible changes yet).
- Six bug reports already fixed on main moved to `plans/history/2026.12/2026.12.13/` (unused-text removal Undo, Problems export for AI, engine output checks, plural `one` source, Qwen4 llama.cpp open items, focused test selection); the model-run and PC checks they left are in `bugs/human/MODEL_RUN_CHECKS_PLURAL_AND_SCRIPT.md`, `OLLAMA_OFFLOAD_SPEED_CHECK.md` and the updated `QWEN4_LLAMACPP_8GB_PC_CHECKS.md` (folder steps now match the `saropa-llamacpp` folder and Choose Folder)
- Test selection (`test_select.py`) now adds the other tests of a module a changed test imports, and finds extension guards that list a source folder (`readdirSync`) by the folders their code names, so a new guard needs no table entry
- Tests for `length.blowup` and the stray `[[ b ]]` case in `scripts/.shared/hub/tests/test_validate_length_blowup.py`
- `singular_guard.lost_pairs` is the one reader of dropped singular wording, shared by the write guard and the recovery (`fixes.restore_singular_fix`)
- `translate.py keyscan remove <project> --record-run RUN` records the Undo of a removal run that was cut off; every removal prints its run id and backup folder on stderr before its first write.
- Tests for the `[[x]]` token repair and the wrong-script revert in `scripts/.shared/hub/tests/test_repair_markup_revert.py` and `extension/test/unit/problems.revert.test.ts`
- The after_run presets answer carries an `about` map (one plain sentence per step name), kept beside the steps because a step is written verbatim into the project's settings; Languages keeps one line with the step count and a link to After Translating
- Tests for `length.blowup` on multi-branch plurals and for a failing run close on the dashboard removal error path (original error and Undo answer kept)
- Tests for After Translating in `extension/test/unit/after.tab.test.ts` (moved from the Languages tests) and `scripts/.shared/hub/tests/test_after_run.py`
- Tests for the Languages density limit in `extension/test/unit/languages.density.test.ts` (visible controls per state, no nested folds, every moved item still present in a fold or tooltip); the Languages screen helpers moved to `languagesHarness.ts`
- Tests for the Engine screen density limit in `extension/test/unit/engines.density.test.ts` (visible-control counts per state and section, every moved item found in its expander)
- Review screen tests count the visible controls in every group (at most six) and prove that each moved item is still inside its closed section or tip.
- Tests for the Translate density limit in `extension/test/unit/translate.density.test.ts`: visible controls by state, and every moved part still present in its labeled section
- Tests for the Settings density limit (visible controls per state, every catalog setting still inside an expander with its explanation, headers that say what is inside, task headings, plain names with tooltips) in `extension/test/unit/settings.tab.test.ts`.
- Plans folder cut from 45 plans to 9; finished, obsolete and PC-only plans moved to `plans/history/2026.12/2026.12.13/`, PC work to `bugs/human/`
- `levels preview` timed on 140,000 generated values (about 14 s cold on a 4-core cloud machine); the plural example and category tables checked against CLDR 49 (all match; Bulgarian ordinals stay on CLDR 47 with the other later targets)
- Two tests no longer depend on the machine: `test_publish_flow` patches its GitHub release lookup, and `engines.density.test.ts` compiles again
- `hub/health/sourcelint.py` makes the English-source, required-key and untracked-sample notes from the files the check already reads through the adapters (`rules_gates.required_key_names` reads the guard file); `extension/src/git/commitPrep.ts` holds the line-ending and lint-baseline preparation of the automatic commit and `LastCommit.earlier` keeps the earlier checkpoint commits for Undo.
- Tests for the repeat collapse, the repeats revert and the combining-mark loop check in `scripts/.shared/hub/tests/test_repair_repeats.py`, and for the row action and Fix N Problems step in `extension/test/unit/problems.revert.test.ts` and `extension/test/unit/problems.fixall.test.ts`
- `hub.write.placeholder_cleanup` reuses `file_undo` and `duplicate_keys.Policy`; cause code `placeholders_cleaned` is a notice, never a failure reason; `ProjectConfig.identical_listed` added and `identical_ok` also covers the echo key classes; `ModeConfig.relaxed_for`; regression tests for each change above.
- Tests: the helper job panel is pinned to say a failed job's plain cause sentence (and keep the helper's own line for an unknown code); the Review restore tests expect the singular read that opening a backup now makes.
- The Recycle Bin drive check reads paths with Windows rules on every OS, so its tests exercise the real logic off Windows.
- Golden corpus rows for length.blowup were added; hub tests that write a known-problems list or a run back up into their temp folder instead of LOCALAPPDATA; Windows-only path tests skip off Windows with a portable twin that runs everywhere.
- Two extension tests failing on main: Revert This Text to English on a mixed selection is now one stoppable action, and the Problems screenshot fixtures carry the new reverts count.
- The hub write-scan test failing on main: the untracked-translation sample CSV is now written by its own small module (hub/health/sample_csv.py), so the module that reads catalogs writes no files.
- The memory's schema with a migration from version 1 to 2 (`translations.level` and the quality-level history on `events`, contract C12) and a backup of the file before any migration.
- `import-levels`, which moves a project's interim `levels.jsonl` history into the memory (all-or-nothing, dry run, safe to repeat).
- The `tm` test suite to `scripts/build.py test` (runs `dart test` in `tm/`; skipped and reported without the Dart SDK).
- The Python reader now accepts schema version 2 (`tm_client.READER_SCHEMA_VERSIONS`).
- Quality-level changes are also recorded in the memory's history (new `level_event` call, additive to API version 1).
- `build.py test --changed-since <ref>` selects the test files covering what changed since a git ref (an agent's merge base), by path only, and lists the files not run; a test asserts every extension test that calls `readdirSync` is detected as a source-scanning guard

---

## [0.8.0] - 2026-12-11

Screens are easier to read, errors say what to do and link the files they name, and the extension no longer updates itself. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-8-0)

### Added

- Translated texts are no longer lost when a run stops: every answer is stored first, checked with no model, and only then written. A text a stopped run did not save shows on **Translate** with **Save Them Now** (a backup is kept and **Undo** takes it back), the next run saves it by itself, and a stored-answers file that cannot be read shows its file and **Set Aside and Start Fresh**.
- A text whose answer repeats words the English does not (a word said twice in a row, or the same words three or more times) is held on **Problems** with the answer as the model gave it, **Write by Hand** starting from the answer with the repeat taken out, **Accept as Is** for languages that double a word on purpose, and **Translate Again**.
- `translate.py holding PROJECT` shows the texts waiting to be saved and held back, `--write` saves them, and `--set-aside` moves an unreadable file aside (`docs/contracts/holding.v1.md`).
- **Setup > Engine**, under **Folders and disk**, shows how big Ollama's folder, logs and update downloads are, file by file, and **Clean Up** deletes old logs and downloaded installers after asking; a large log Ollama is writing has **Clear Current Log**, which restarts Ollama (Windows).
- **Move Ollama Logs and Downloads** on the same card moves them to a folder on another drive: Ollama is closed, the files are copied and checked, a link is left at the old place and Ollama is started again; **Undo Move** brings them back, and the original is kept until **Delete Old Copy** (Windows).

### Fixed

- Answers that said a word twice in a row ("Zufällig zufällig") or looped the same words were written to the translation files; the checks `loop.echo` and `loop.run` now refuse them (validator version 14), and a retry tells the model to write each word once. English that repeats a word itself ("Knock knock!" as "Toc, toc, toc !") is not refused. Texts already written are not changed; `levels preview` lists them.
- Make Default and Go Back on Setup > Engine now hold their own Stop guard, so a Stop during the save never starts the follow-up step of turning the llama.cpp model off.
- A project cleanup that its commit check needs can now run before the commit: set the step's "When it runs by itself" to "Before a commit" on Setup > Languages. It runs right after translations are written, the automatic commit waits for it, and a failed cleanup stops the commit. The Saropa Contacts ready-made step uses this; a step added earlier keeps "After translations are written" until changed.
- Choosing another default model on Setup > Engine (including Undo and Go Back) now takes effect while the larger llama.cpp model is in use; if that model cannot be turned off, the same card says why and offers Try Again and the log.
- **Setup > Compare Models** is rebuilt around one question, which model should translate: pick the 40 sample texts or this project's texts and one language, and press **Compare**. Each model is listed once with its size, as downloaded or not; only a downloaded model that can run can be ticked, the others offer **Download** or say what to do (a memory shortfall is temporary: close other apps, then **Check Again**). Fixed: a model that was not downloaded showed no size, stayed ticked and was treated as runnable.
- On **Setup > Compare Models**, **Use This Model** now works for every model it is offered on (also in place of a llama.cpp model), is not offered for a model that cannot run, and shows beside it whether the model passed the quality checks; a model too big for the graphics card says so and cannot be ticked; a model that fails during a project comparison stays visible with the reason; translations that could not be written are kept, and another model's wait until you press **Undo**; opening from Engine keeps the other models ticked; and a speed test that cannot start says that nothing was run.
- The translation history stays in git when a project's `.gitignore` excludes `.saropa/`, `.saropa/*` or `.saropa/**`, and **Commit** also lists the history files removed from the old `.saropa-translate/` folder.
- A step or setting that fails without a reason from the tool now says what did not happen and what to do, and a missing Python package is named in plain words with a **Copy Command** button.
- Paths in status bar and sidebar tooltips are links, a chosen model or work folder has an **Open Folder** button, drive roots, one-name Flutter text folders and folder names ending in a parenthesis link correctly, and messages name buttons and screens as they are labeled now.
- A link or **Open Log** that opens nothing now says so in the card that was clicked; the blocked idle runs card's **Change Tool Location** opens the tool folder picker; a log folder that cannot be opened says what to do; and messages name the **Refresh List** and **Remove This Translation** buttons as they are labeled.
- Switching between VS Code windows no longer rechecks the engines each time: a window focus checks only when the last result is more than 5 minutes old, and open windows share one fresh engine result.
- The Commit, Reports and Logs screens read more plainly: sections are visibly separated and sub-parts indented, buttons and report options name what they act on, each fact is said once, the result of Undo Commit stays on screen, warnings carry their fix and log button, and each log shows its outcome in words.
- Errors and offers explain themselves: every file, folder and log named on a screen or notice is clickable, messages no longer show exit codes or internal IDs and say what to do, and update and install offers say what they are for.
- **Setup > Languages** and **Setup > Settings** are clearer: every part has a title and subsections look like subsections; buttons name what they change (**Choose English File…**, **Keep This List**, **Change Folder…**); a failed check shows why with **Try Again**; blocked idle runs and log folders have a button that opens the right place; and outdated or jargon wording is rewritten.
- Items in every "..." menu now name what they act on (**Use Qwen 3.5 9B for One Language…**, **Export German Report**, **Lock This Translation**), and a model's "..." button sits on that model's title line.
- The tool's folder in a project is now `.saropa/translate/` instead of `.saropa-translate/`. An existing folder is moved there the first time the tool reads the project, without overwriting any file, and a `.gitignore` that excluded all of `.saropa/` is narrowed so the settings and history are still committed.
- Setup > Engine: everything in a section is indented under its title; the larger model is titled "Larger model" with its **Advanced model settings** inside it; **Older models** and **Too big for this PC** come last; **Change Folder** sits under a **Model folder** title.
- An action that failed without an error message no longer reads "The action did not finish: [object Object]"; it shows the reason when one is given, else "The action did not finish."
- **Do not show again** on a run notification now says when the setting could not be saved, with **Try Again** and **Open Settings**; before, nothing was said and the notifications kept coming.
- **Setup > Engine** no longer draws an arrow before the model name that looked like an expander, and the Ollama version and model name are the same text size as the rest of their step; count tiles on the browser dashboard use that size too.
- **Translate** screen and its language list: parts have titles (**Run settings**, **Progress by language**), labels name what they act on (**View 3 Errors**, **Check 2 Warnings**, **Export German Report**, **Include All Languages**), the preview opens under its button, status marks no longer read "Not tested" where nothing is tested, and the languages are no longer listed twice.
- A setting's explanation now opens from an **Explain** toggle instead of an (i) icon with a garbled tooltip, and on **Setup > Engine** a model with no smaller backup on this PC says in one sentence that the run stops if it will not load.
- **Setup > Projects** and **Setup > Compare Models** are clearer: **Open in New Window** says what it opens, each result or error appears in the section of the button that caused it, sections and buttons name what they act on, and **Open Engine** replaces a settings button that fixed nothing when Python is missing.
- Review is easier to read: buttons and menu entries say what they act on, the Redo model and filters have their own section, backup texts no longer show as warnings, failures offer Open Log or a fix button, and a failed plural preview can be tried again.
- The background helper no longer grows to gigabytes of memory while "Translate when the PC is idle" is on: it runs one project check at a time and answers other requests at once, VS Code waits longer for that check and does not repeat it every few seconds, and a helper that must refuse it does so before reading any project.
- **Check > Problems** and **Check > Issues** are clearer: the problem list has its own title, buttons name what they do (**Start Step 2**, **Fix 3 Issues Automatically**, **Translate 12 Texts**, **Show 1 Hidden Known Problem**, **Hide Current Problems**), file paths open the file, repeated and jargon wording is rewritten, and filters and chart notes no longer appear when there is nothing to show.
- **Background and idle runs** says in one live line whether the background helper is running: **Translate when the PC is idle** is now the one place background work is turned on (no Start button or sidebar option), the helper starts and restarts by itself with a **Try Again** button only when that fails, job actions start it when they need it, a helper that was killed shows as stopped within seconds, and warnings name their fix instead of pointing to "the fix below".
- Background runs recover and explain themselves better: a slow project check no longer reads "not answering" or offers to restart a working helper; **Stop Background Helper** ends a helper that another window or a terminal started (also `translate.py daemon stop`); with idle runs off, the helper starts when VS Code opens and jobs you queued are waiting; a helper started from an AI agent's terminal says so instead of offering a **Try Again** that cannot work; starting a helper that hangs gives up after about 20 seconds; a failed check on **Setup > Settings** has **Try Again**; open windows no longer show an outdated engine result after the default model changes; and the browser dashboard no longer names the removed Start button.
- **Fix Plural Texts** now fixes French, Portuguese, Hindi, Bengali and Persian texts whose `=1` and `one` forms are worded differently: `one` becomes `=0`, so 1 shows the singular text and 0 shows the count; before, they were all left for a hand edit.
- A translation run no longer leaves long texts untranslated because the model joined their paragraphs: they are sent again one line at a time and put back together with the original line breaks.
- Texts made only of placeholders and punctuation (such as `{symbol} {code}`) are now written as they are instead of being rejected as untranslated English on every run.
- A refused push on **Finish** with no branch target to push to (a detached head or no remote) now has **Open Source Control** beside its message; before, only **Push Again** was offered, and only when a target existed.

### Updated

- Everything else on **Setup > Compare Models** (setting variants, the full-size test, the request preview, trying one model against the one in use, earlier results, judging sheets, reports and developer choices) is in one closed **Advanced** section, and the speed test moved to a closed **Speed test** section on **Setup > Engine**, starting in German like the comparison. Comparing on a project's texts translates its first 20 texts with each ticked model, and each result has its own **Use These Translations** with **Undo**.
- The VS Code extension no longer updates itself: the **Update Extension** button, sidebar row and command are removed, so Saropa Translate never builds, packages or installs itself.

### Internal

- The write path's judgment is one function, `commit.judge`, shared by the holding audit and the commit, and `holding.v1`, the staged-answer database (`translate/holding_store.py`, `translate/holding.py`), is covered by `test_holding_store.py`, `test_holding_flow.py` and `test_cli_holding.py`.
- `publish.py` and `build.py` say before the tests how many workers run, and when low memory, a worker limit or a process using a full CPU core will slow them, name the cause with its fix (which program to close, the `Stop-Process` command); a reduced run repeats it in the final summary. Nothing is closed automatically.
- `npm run lint` in `extension/` reports no findings: the `no-base-to-string` and `no-useless-assignment` rules are off, `require("vscode")` is allowed, and the remaining findings are fixed with no change in behavior.
- The extension's `settings.ok.json` fixture carries the catalog's current Languages and words group text again, so `test_fixture_rows_match_the_catalog` passes; the fixture, not the catalog, was stale.

---

## [0.7.0] - 2026-12-11

Plural and ordinal forms are checked in every supported language, Compare Models starts when the models really fit and names any model that cannot run with its fix, and the larger model offers every size that suits this PC. Every run, check, helper job and engine call now writes a dated log you can read on screen, and every failure says why and opens its log. The language table stays readable in a narrower window. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-7-0)

### Added

- The VS Code extension updates itself: when the extension source in the tool folder differs from the installed copy, an **Update Extension** button (sidebar, screen header and Command Palette) compiles, packages, installs and checks the new copy, then offers **Reload Window**.
- Language table: **All**, **Needs repair** and **Needs translation**, each with its number of languages, show only the rows with that status, plus any row still showing a result, question or run; the choice is remembered like the sort.
- Repairs needed (Problems): shows how many broken texts can be fixed now, how many need retranslation and how many have a suggested fix to check, each with its own button.
- **App files not updated** appears with **Run Update** while the app's files lack translated texts, and is checked again after every repair or translation run; with no update step it points to Setup > Languages, and a file that cannot be read is named with **Open File**.
- **Open Last Repair Log** on Problems opens the newest repair log.
- The tool finds which files the app actually reads (such as contacts' `assets/l10n`, copied from `lib/l10n`) and keeps that per project; Setup > Languages shows it with a picker when several folders match ("None: the app reads the translation files", "Find Again", **Keep This Folder** for the one shown) and **Choose File…**, which refuses the translation folder itself and asks which set is meant when a file fits more than one.
- `translate.py after_run <folder> app-files` and `app-files-link SET PATTERN|none|auto`: compare the app's files with the translation files text by text, and pick or forget the app's folder.
- Setup > Engine lists every size of the larger model (Qwen 4) that this PC can hold, each with its download size, the free memory it needs, whether it fits now and whether it is on this PC, with Use This Size and Choose Automatically; sizes too big for this PC are folded away.
- `translate.py llamacpp quant --set QUANT | --default` chooses the larger model's size from the command line.
- Setup > Languages marks each language whose plural forms and ordinals (1st, 2nd) are checked with a green check, and names any check the tool skips for a language in plain gray text; `translate.py projconf <folder> show --json` reports the same per language as `plural_checks`.
- Logs go to dated folders: `reports\YYYYMMDD\YYYYMMDD_HHMMSS_<what>.log` in the project, or in `%LOCALAPPDATA%\saropa-translate\reports` for tool work and protected projects; each log is opened when the work starts and written live, with the command line, all output, the exit code, the cause and the duration.
- Check > Logs tab: the newest logs (project, tool data folder, and the old tool reports folder) with what ran, the project, the outcome and its cause; the chosen log reads in place, follows a running log every 2 seconds, and opens in the editor or its folder.
- The browser dashboard has a Logs page with the same list and live reading, and each failed job on Jobs and alerts links to its log.
- A Saropa Translate log channel in the Output panel takes the extension's messages and every run's live output.
- The background helper writes its output to a dated helper log, and each helper job writes its own run log in the project.
- Ollama requests are logged to a dated request log, and `ollama serve` and `llama-server` output goes to dated logs.
- While a translation runs or is paused, the Saropa Translate icon in the activity bar shows its percent done, with the task, percent and count (and "Paused") on hover; the badge clears when the run ends.
- A translation that finishes and writes texts says how many texts it translated (counting every part of a paused and resumed run) in a notification with Open Review, Show Details and Do not show again, once per run, and keeps the run's own notice (languages skipped, plural texts held) with its button; Show Details lists each language's translated, held-back and failed texts, with held texts opening Problems for that language and failed ones the run's log. A run that wrote nothing gets the usual run-ended notification instead. The finish notification never holds back a failure's notification, and the run-end notification setting now says it covers it.
- After the checking rules change, the Translate home says how many stored translations now fail a newer check, with Review Them, which opens Review on that group; nothing is shown when none do.
- With Saropa Log Capture installed, the checks log there live: each check and command as it starts, how it ended and how long it took, time limits and errors, with a marker at each check's start and end, errors and warnings in the viewer's level filters, a `saropa-translate` tag and category, and links from Python error lines to their file (needs Saropa Log Capture 9.11.0 or later). **Open Captured Log** in the Command Palette opens the file.
- saropa.com: the tool finds the site's page texts (every page, every language, British English included), shows "Page texts: N pages, N texts" with their folder on Setup > Languages, and writes each translation into the site's translation memory with a made-by record naming the tool, its version, the engine, the model, the time and whether a person reviewed it; Review's Approve and its Undo keep that record's reviewed flag in step.
- Setup > Languages: **Names kept in English** lists the project's do-not-translate names with **Add Name** and a remove x per name, and a removal offers Undo; for saropa.com the list starts from the site's own names.
- After translation finishes: a saropa.com preset adds **Refresh Page Texts** (before each run) and **Build Language Pages** (after), each off until allowed on this PC; neither publishes nor deploys the site.
- Commit lists each saropa.com made-by file beside its language file, so both go in one commit.

### Fixed

- **Try a Model** says before any click when Qwen 4 (llama.cpp) does not fit the free memory, with **Open Engine**, and a trial refused for a model that will not load now shows its fix button.
- Check > Logs showed "Ended without a result" for a run that was still going, and likewise for the background helper and extension update logs; they now show Running.
- Compare Models reported a model that did not fit on the graphics card as not downloaded; it now says how much graphics memory it needs, how much the card had room for, and what to close.
- Compare Models refused a larger model at once while another model held the graphics card; it now waits for the card first.
- Check > Logs: a log with no end line (Ollama server, engine events) is shown as plain information instead of a warning that nothing could clear.
- **Start Ollama** on Setup > Settings failed when Ollama had started since the list was read; the button is no longer offered then, and a late click reports that Ollama is running.
- The progress line of a running check reads plainly, such as "Reading Indonesian translations (11 of 24)": it no longer counts past its total (saropa.com showed "347 of 24"), names the language instead of its code, drops the doubled "Checking:", and no longer shows "Checked 1 hour ago" beside it.
- Every page says when it was checked once, at the top, with the time of the check behind its numbers; an older list shown after a failed check says when it was taken.
- The Translate page no longer says "Not checked yet" when the project has been checked but the waiting texts are not counted yet, or cannot be.
- A running check of a project with several sets of translation files counts each language once (not "of 48" for 24 languages), Review counts languages instead of three times that many, and the line names the English file being read so it keeps moving.
- A broken translation file in a project whose English is split over several files is reported once, not once per English file.
- An English file deleted while it is being read stops the check, instead of listing all its texts as not translated.
- Checks of a project whose English is split over many files are faster: each English file is read once, not once per language.
- The background helper's "engine did not answer" status line is short enough to fit.
- Running translation on a project whose changes are not approved now says so at once instead of first spending minutes counting every text.
- Idle runs and the background helper's job buttons work again: the helper received every request from VS Code empty and answered "body is not JSON".
- The background helper also accepts requests sent in chunks, as extension 0.6.6 and earlier send them, so an older extension talking to this helper no longer gets "body is not JSON".
- When the background helper rejects a request, the **Background and idle runs** card and the notices now name the request, the helper's answer and the log file, with **Restart Background Helper** and **Open Log**.
- Language table in a narrower window: the percent was drawn over the "to translate" count, a code such as "pt-BR" ran into the progress bar, a long model name pushed the **...** menu onto its own line, and a row with two long links scrolled the page sideways.
- Language table: a "May be wrong" language with texts still to translate offered only **Translate**, which does not clear the warning; its row now shows **Check** first, then **Translate**.
- Language table: a "Not in project" language with doubtful or untranslated texts had no **Change Languages** on its row; it now shows it first.
- Language table: the row button **Fix N** counted every broken text but only opened Problems; it now reads **View N**.
- Every repair ends with a result and **Open Log** for that run; a repair that changes nothing says so and why, and a stopped one is reported.
- Repairs needed no longer writes suggested fixes that need your check; they are written only with **Accept**.
- **Open last log** now finds logs inside the date folders of `reports`.
- Review: the check no longer sits on one step for minutes on a large project. Its six read-only commands run at the same time, the language files are read about three times faster, the kept check results are no longer thrown away when another Python opens them, and the step shows how many language files are read ("Reading the texts to review (40 of 108)"). On contacts: about 1 min 50 s before, 23 s after.
- `levels list --format json` of a large project without `--review-rows` no longer runs past 6 GB of memory; the list is written as it is made.
- Repairs needed: the "need retranslation" count now comes from the same plan **Retranslate** runs, so it no longer counts held or accepted texts the run skips, and it includes texts with only a suggestion that the run sends; when it cannot be counted the card says so instead of showing another number, and counts read before a repair finished writing are not shown.
- Finnish, Czech, Slovenian and 16 other languages had no plural rules, so a translated plural or ordinal with missing or wrong forms passed without a word; all 53 supported languages are now checked, and Catalan and Swedish prompts say how ordinals are written (1r, 1:a).
- Projects checked before the new plural rules kept their old clean results, so missing forms in those 19 languages were not found until a file changed; the next check reads them again. Compare Models now asks a Flutter app plural for the same forms a translation run does and scores it the same way: an `=1` form Flutter also shows for other numbers (Russian and Ukrainian 21, 31; French, Portuguese, Hindi, Bengali and Persian 0; Filipino 0, 2, 3) is asked for as `one` with the number, a fixed-number `=1` answer fails there as in a real check, and a correct `one` answer, or an `=1` that writes the number, no longer fails.
- Compare Models waited for more graphics memory than a model needs: it now sizes the need from the measured loaded size, the same figure a translation run uses, instead of the model file size.
- Compare Models no longer skips a model silently: a ticked model that is not on this PC or does not fit the free memory now is named before the run, with Leave Them Out and Open Engine, and a run that skipped a model ends with the reason instead of as done.
- The default models to compare no longer include a model that is not on this PC; an installed model that fits takes its place.
- The larger model chose its size by total memory and then refused to start for lack of free memory; it now picks a size that fits the free memory now, one on this PC first.
- A start refused for too little free memory says how much is needed and free, which apps to close, and the smaller size that fits now, with Choose a Size.
- A run that hung or crashed left no log: the log was written only when the run ended. It is now written from the start, and Open Log works while the run is going.
- Failed run, failed helper job, setup check and report notices now say the reason and offer Open Log.
- Start Background Helper said it was running as soon as the process existed; a helper that stops right away is now a failed start with its own last line, exit code and Open Log.
- The background helper no longer dies or drops errors silently: crashes, loop errors and server errors are logged, and an engine failure makes the job wait and try again instead of failing, with the reason and retry time shown on Translate and in the dashboard.
- Ollama failures say what was asked, why it failed (with memory numbers and the apps holding the graphics card when known), what to do, and where the request log is.
- A job refused because the helper was started from an AI agent session now says so and how to start the helper properly.
- A compare run waiting for the graphics card says why on its run bar.
- Open Log of a run whose log is gone, an out-of-date file link, and Translate clicks that started nothing now say so in the card instead of doing nothing.
- The Jobs page's refresh and helper-not-running warnings now say what to do.
- Running translation in the sidebar: a paused run's elapsed time now includes its last part before the pause, the percent uses the display language's decimal mark, the text just translated shows again ("Now: German, appTitle"), a refused Resume's Show It sits on its own row instead of being cut off, and Resume from the Command Palette or status menu, the status bar's click on a running or paused translation, and Show It bring the sidebar's Translate section into view instead of opening a page without the run; on the page, the line under Translate points to the sidebar after a Resume or a Review redo too, keeps the reason when the button is unavailable, and a screen reader hears that the run started.
- Translations that fail a newer check: the Translate home's count no longer changes with Review's "Narrow the list", Review Them now shows that whole group for this project in every language, and Approve in that group now clears the text from it (it was refused) and offers Undo; `levels approve` accepts a chosen text's newer-check findings when its selection marks it, and `levels undo <project> --action-id ID` takes back that approval.
- Review's Approve now says how many texts it really approved and why others were not (changed English, locked, other failed checks) with what to do next; it offers Undo whenever something was written, also after a partly refused Approve, accepts only the problems the row showed, works in the every-project view, and its Undo says exactly what it took back; after Approve and Undo a text can be marked for a redo again.
- Compare Models now tells a Flutter app plural the number rules a translation run gives (write a form from its English with the number in place of the digit, or only words when the number is written outside the plural), and its retry names the rule a fixed-number answer broke.
- Saropa Log Capture's current version gets the project's translation line in its session header and the missing-translation list again.

### Updated

- **App files not updated** now compares the app's files with the translation files text by text instead of guessing from run times: it shows how many texts differ, which languages and texts (expandable), and clears once the texts match; a retranslation that stopped part-way or failed before writing no longer raises or hides it wrongly. Where no copy is found it says so as plain information.
- Setup > Engine folds older models and models too big for this PC into closed groups, unless an older model is the one that fits.
- Setup > Engine's Qwen 4 card now shows one line and one button for the next step, and picks how to run the model and which size by itself; the way to run it, the sizes (named by quality and download size) and the folder are under a closed **Advanced** section, and any warning stays in view with its fix, on either way of running it, including a default model that is missing, unreadable or too big for the card and a llama.cpp that cannot be checked; its buttons ask and report in the same card, and a picked way ends when the default model changes.
- The engine event log moved into the dated reports folder; Audit > Reports lists logs in the dated folders as well as the old flat ones.
- Every run a person starts is logged, not only failures; automatic reads that end well are not kept.
- Texts saropa.com's own tool kept in English count as missing, so a translation run picks them up.

### Internal

- `daemonClient.nodeRequest` sends `Content-Length` (Node sent bodies chunked); `daemon/server.py` decodes chunked bodies (`read_body`, same `MAX_BODY` limit) and refuses malformed framing or an unreadable action by its real reason and logs it; new `services/helperFailure.ts` words broken requests.
- A test in `settings.tab.test.ts` fails when a subdivision flag code (such as `es-ct`) has no `SUBDIVISIONS` entry in `settings.js` or no name in `settings.en.json`.
- `hub.validate.memo`: one record file per fingerprint (`validate_memo-<hash>.sqlite3`), the fingerprint ignores the Python build flags (3.14 and 3.14t share it), and records unopened for 7 days are removed.
- `hub.after_run.app_files` (detection, record `after_run/app_files.json`, per-language comparison cache `after_run/app_files_cache.json`), `hub.repair.retranslate` (the run's plan for `repair.v1` `retranslate`), new check kind `app_files`; contracts `after-run.v1` and `repair.v1` updated; tests `test_app_files.py`, `test_retranslate_selection.py`.
- `_jsontext` parser decodes strings with the json module's `scanstring` and skips whitespace with one regex match; `levels preview` looks up known-bad and accepted findings only where they can matter; `audit.levels.collect` and `preview` take an `on_file` progress hook.
- `scripts/.shared/log_layout.py` is the one definition of the log layout; `extension/src/logFile.ts` is its twin and a test holds them equal.
- Editor screens send their script errors to the extension log; the screen host logs every message it drops.
- The style guide allows the one log channel; a guard test allows exactly one.
- `run` and `redo` send one `run_tally` cause line per language (written, held, failed) when they finish well or pause, and each finished text's progress line carries its `outcome`; the run service counts outcomes as they come (so a part cut off by closing the editor still counts), lets the end lines replace them, adds the parts up and keeps them in the paused-run record; tests for both.
- Tests for live logs, the helper log and early exit, the request log, the event log layout, the helper's logging, retries, the logs views and tab, and the compare wait label.
- `cldr_plurals.CLDR_VERSIONS` records which CLDR release each language's plural rows came from (47 for the 19 later languages, 49 for the rest); `test_intl_plural_rules` also compares every cardinal row with the installed intl; `cldr_plurals.flutter_swapped` is the one `=N`-to-keyword rule the hub validator and the benchmark checks share, and benchmark ARB rows report `icu_exact_form_shared`.
- The review check reads `levels preview` a second time without `--since`/`--check` while one is on (`stricterWhole`); `ProtectedStore.accept_for_action` and `unaccept_action` record and take back acceptances by action id; `audit.levels.lift_accepted`, `accept_findings` and `undo_action`; a string whose only level record was undone reads as unrecorded again; bench `_number_rules` reads the rules from `units.plan`, and `defect_lines` takes the exact-form findings' details.
- `levels approve|block|unblock|clear|queue --json` prints a report of texts written, skipped and refused with codes (`audit.levels.SKIP_CODES`); `--select` items carry `"accept_findings": [check ids]` instead of `true`; `memory.levels.net_history` is the one rule for a history canceled by undos (`LevelStore.level`, the level list, `undo_action`); the shared Undo takes `commands` (one per project) and `doneOf`.
- Bench and llama.cpp tests for preflight, measured-size admission, skipped-model exit codes, the size options and the memory refusal; a reader of the apps holding system memory (`pc_profile/ram_apps.py`); causes `ram`, `llamacpp_missing` and `llamacpp_no_fit`.
- `hub/tool_info.py` holds `tool_version()` (moved from `problems_export.build`) for the problems export and the made-by records; `html_tm.made_by_record`, `render_made_by` and `made_by_edit`; `commit.mark_reviewed`; `audit.levels.undo_action(config=)`; `detect.page_texts`, `site_dnt_terms` and `resource_fields`; `test_saropa_com_support.py`.
- The release tests pass again: the app-copy writes moved to `hub/after_run/app_files_store.py` and the write scan lists it and `engines/detach.py`; `dashboard/strings/logs.en.json` is listed in `.saropa-translate/config.yaml`; the extension's settings fixture matches the catalog; run and setup-fix tests follow the up-front approval check and the already-done setup step.
- The extension has ESLint with type-aware rules (`extension/eslint.config.mjs`, `npm run lint`), so lint problems show in the VS Code Problems panel; existing findings are not yet fixed.
- `test_cli_levels` no longer fails by test order: its fake adapter replaces only `audit.levels`'s lookup, so a write-path module first imported during a test cannot keep the fake.
- Two extension tests that stopped packaging pass again: the multi-step guard no longer reads a callback parameter as the screen action of the same name, and the screen host test's fake scheduler has `blockedBy`.
- Packaging no longer refuses the install file over an example Windows path in a code comment of the Saropa Log Capture integration.
- `build.py` and `publish.py` run only the test files that cover what changed since the last release tag (Python and extension), say how many were selected and why, and run the full suite with `--all-tests` (publish menu 3 too); the progress total no longer reads 100% early when a suite cannot be counted.

---

## [0.6.6] - 2026-12-08

Every language in the language table has its flag and name, and the table's columns line up. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-6-6)

### Fixed

- Bulgarian, Greek, Finnish and 16 other languages showed a code badge ("BG") instead of a flag and their code ("bg") instead of their name in the language table; all 53 supported languages now have both.
- Translating to Finnish, Bulgarian, Greek and 16 other languages with an Index-Translate model stopped with "no language name for locale"; every supported language now has its name in that model's prompt too, and a project's own language name is put into that prompt in Chinese when it is spelled as the language picker writes it ("Persian", "Filipino") or with accents ("Norwegian Bokmål"). The plural-form check still skips these 19 languages until their plural rules are added.
- Settings > language flags: choosing Catalonia (Catalan's flag) was dropped without a word, and the pick showed the raw code "ES-CT"; it now saves and reads "Catalonia".
- Run > Review on a large project (contacts) spun for ten minutes and more, with the status bar stuck on "Checking stored texts against newer checks": three of its steps judged every stored text again on each check. Unchanged texts are now judged once and remembered, so on contacts the slow steps take about 40 seconds each instead of about three minutes, and a check command that runs past 10 minutes (was 30) is stopped and shown as failed instead of spinning.

### Updated

- Language table: the row links are short (**Fix 3**, **Translate**, **Translate 4**, **Check 2**), with the language still named on hover and for screen readers, and every row uses the same column widths so bars, percents, counts, status and buttons line up; "N to translate" no longer wraps.
- Language table: two buttons in a row (**Fix 1,234** and **Translate 11,764**) no longer cover the **...** menu, and a larger editor font wraps the rows instead of scrolling the page sideways; Serbian is named "Serbian (Cyrillic)" in translation prompts, matching the script check.
- Running translation: its progress, percent bar, start time, elapsed time, speed and expected end, with Pause, Pause After This Language, Keep Going, Resume and Stop, moved from the Translate page into the sidebar's Translate section, so it is always in view and the page no longer jumps when a run starts, pauses or ends; with nothing running the section says "No translation running".

### Internal

- Added 21 flag-icons 7.6.0 flags (`dashboard/flags/`) and 19 language names to `hub.prompts.languages.ENGLISH_NAMES`; `test_locale_list_sync.py` now fails when a target language has no flag or no name.
- Review fixes: flag codes accept a subdivision (`es-ct`) in `settings.ts`; the language rows share one subgrid column template on the list with a `@container` switch; `test_locale_list_sync.py` checks prompt names against `schema.LANGUAGE_NAMES` and Serbian's script; the overview test finds Translate Only by its accessible name; the CSS guard parser enters `@container`.
- New `hub.validate.memo`: hard findings kept in `validate_memo.sqlite3` in the cache folder, keyed by every input of `validate` and emptied when the validator code, its phrase table or Python changes; used by `audit.levels.collect` and `preview`. The check scheduler logs each check command with its end and duration, and has tests for a command that never answers.

---

## [0.6.5] - 2026-12-07

One language file that cannot be read no longer stops every language: that language is skipped and named with its fix, and a file that lists a text twice is fixed with one button. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-6-5)

### Added

- Translate and Problems: **Remove Duplicate Texts** fixes a language file that lists a text more than once: copies that agree are kept once, texts whose copies differ are removed with their `@` entry and translated again on the next run; a backup is kept and **Undo** takes it back (command line: `translate.py duplicate_keys <project> --file PATH --apply`).

### Fixed

- A language file that cannot be read (a duplicate text, a missing comma) no longer stops the translation count, the run, Repair or the Review list for every language: only that language is skipped, its row says why with its fix, and the run's result names the skipped languages.
- **Repair N Texts** says a failure once in its card, with the fix button beside it, instead of the same sentence twice.
- A project check that cannot read a translation file now offers the fix in its failure card (**Remove Duplicate Texts** for a duplicate, else **Open File**).
- The Background Helper no longer fails a whole job or its idle queue over one unreadable language file: it translates the other languages, and the job's line under **Also running** names the skipped language and where to fix it.
- A language file that lists a text more than once is no longer skipped: Translate, Repair and the Background Helper fix it first (copies that agree kept once, copies that differ removed and translated again), keep a backup, and show the result with **Undo** on that language. Only a project whose changes are not allowed skips it, with Allow Changes as the fix. A run narrowed to other files or languages leaves the file alone, a refused run still reports the fix and its Undo, texts of different types (true and 1) are no longer treated as the same, and a duplicate nested inside a text's details is shown as a file to correct by hand instead of offering a fix that cannot work. A Background Helper job's removal line and **Undo** stay on the language's row after the job ends, a one-language run that fails after removing duplicates shows both the failure and the removal with its **Undo**, and the helper's line names the language's row instead of saying "below". The removal line says "on the next run" when the run or job failed or was stopped, keeps its **Undo** when Ollama comes back after a failed one-language run, and does not come back after a restart once it was undone or closed; the helper's line says one sentence per language, by its name.

### Internal

- New cause codes `duplicate_keys` and `languages_skipped`; `run --dry-run --json`, `repair --preview/--apply --json` gain an additive `unreadable` list; new contract `duplicate-keys.v1`.
- Background helper: new journal event `job_skipped`, an additive `skipped` list on each `jobs.v1` job row, and a `skipped` hook on the daemon's run parts.
- New cause codes `duplicate_keys_not_allowed` and `duplicates_fixed`; `repair --apply --json` gains an additive `duplicates_fixed` list; `jobs.v1` job rows gain an additive `fixed` list; `hub.write.duplicate_keys.settle` is the one place a run fixes such a file; `RunRefused` carries the fixes made before a refusal; the idle queue queues a duplicate language only when its fix can succeed; a fix that finds the file changed leaves no backup behind; job fixes are de-duplicated by file and backup run.
- The no-language-lists guard test no longer fails the build on the `"to"` key of the llama.cpp folder move's busy result, a word that only looks like a language tag.
- The all-projects "stop before any write" test damages the English file instead of a language file, since a damaged language file now only skips that language.

---

## [0.6.4] - 2026-12-05

The larger model's files now download beside your Ollama models, and its card lets you choose the folder. A release now stops before anything is published when there is no install file. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-6-4)

### Added

- Setup > Engine, larger model card: says which folder the model files go in, with **Choose Folder…** and **Use Default Folder**; a drive without room or not NVMe is fixed from the same card (command line: `llamacpp folder`).
- Setup > Engine, larger model card: **Move llama.cpp** brings an installed llama.cpp into the same folder as the model files (copy, check, then remove the old copy; never while its server runs), and a failed move or a left-over old copy is fixed from the card (command line: `translate.py llamacpp move`).

### Fixed

- Setup > Engine says each fact once: one check time (in the header), no repeated "OK", "Up to date" or next-step sentences, and the model in use states its size, build and date only on the Model step.
- Setup > Engine lists the larger model once: one card holds both ways to run it (split with llama.cpp, whole model in Ollama) under one name, with the way recommended for this PC first; its drive warning also shows with its fix while Models is closed.
- The larger model's files no longer default to the system drive: they go in a `saropa-llamacpp` folder inside the model folder Ollama uses, unless a folder was chosen; files already downloaded or started in the old place are still found.
- llama.cpp itself no longer stays on the system drive: it installs into the same folder as the larger model's files, moves along when that folder is changed, and the card says where both are; a move that cannot follow is said in the card (the command exits with an error), a failed move names the step that failed, and a move whose record cannot be written is taken back instead of reported as not moved while the new copy was already in use.
- Installing or moving llama.cpp never replaces or deletes a `bin`, `bin.old`, `bin.new` or `bin.moving` folder of your own: a folder holding one is refused by **Choose Folder…**, and the install or move stops before changing anything.
- The larger model's files are still found after the model folder changes (a chosen folder, or Ollama's moving), so the download is not offered again; when they are used from another folder than the chosen one, the card names that folder with **Choose Folder…** and **Use Default Folder**, and a removed folder or unplugged drive is skipped.
- A larger model chosen for translating whose files are not found, or whose llama.cpp is missing, now says so in its card with **Stop Using** or the install button as the fix.
- With Models closed, a failed llama.cpp move or a left-over old copy now shows its own sentence with **Move llama.cpp** or **Remove Old Copy**, not an empty line with another button.
- **Remove Old Copy** says what it removed or why it could not, naming that button, and removes the old copies of every earlier move, not only the last; it is offered only once llama.cpp is in its folder, so it never starts a copy.
- A running llama.cpp is recognized in folders whose names have letters outside English, so it is never moved or removed while it runs.

### Internal

- `llamacpp status` writes nothing: the folders holding the larger model's files are noted by `llamacpp download`, `folder` and `move` instead.
- `publish.py full` no longer uploads, commits, tags or creates a GitHub release without this run's release `.vsix`: after an ignored package failure those steps are BLOCKED, a rerun keeps the applied version, and the `gh workflow run` hint appears only when the release exists.

---

## [0.6.3] - 2026-12-05

Version 0.6.2 was tagged but never published; this release brings its changes.
[log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-6-3)

### Internal

- The llama.cpp install log is written by its own module (`hub.engines.llamacpp.install_log`), so the one-write-path source scan passes without exempting the `llamacpp` command.
- Save App Details runs as one multi-step action (`stepped`), so its second write cannot start after Stop; the multi-step guard test passes again.

---

## [0.6.2] - 2026-12-05

Install llama.cpp now recognizes the llama.cpp it installs, and says what happened and where the log is.
[log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-6-2)

### Added

- Setup > Languages, "How this project is translated", has What this app is and Who uses it: every translation request then says what the app is and who uses it instead of only "a software product". The box starts with a suggestion read from the project's pubspec.yaml, package.json or README (marked not saved yet), Save App Details keeps the change, and Save to Project writes it to the project's settings file (`context.description`, `context.audience`). Left empty, requests are worded as before and existing translations are not marked out of date.
- Each text is now translated with up to three finished texts from the same screen and their translations, shown to the model as examples only, so wording stays the same across a screen; a plural form or a long text split into sentences also sees its whole English message. Only trusted translations are shown (never failed, out-of-date, rejected, held back or doubtful ones), texts written earlier in the same run join in, and an answer that copies an example is refused and asked again. On by default; Setup > Languages > How this project is translated has the "Show nearby texts as examples" switch. Existing translations are not marked out of date.

### Fixed

- Install llama.cpp said only "Finished." and the card went on saying llama.cpp was not installed: newer llama.cpp releases print their version in another form, which was not read. Both forms are read now, an installed program that reports no build number is a failure and no longer "Finished.", every install attempt writes its own log (`logs/llamacpp-install-<time>.log` in the tool's data folder), and the card shows the tool's sentence, the log's full path and Open Log after a success as well as a failure.
- A failed llama.cpp install or model download (including too little room on the drive) now says what to do next.
- The model is now told what each placeholder holds: the type, sample value and description in an ARB file (for example `{name}`, type String, sample value "Math"), and VS Code comments, which were not sent before. Existing translations stay as they are; only texts held for review are asked for once more on the next run.
- Languages could get no tone instruction without any sign of it: a regional language such as Mexican Spanish ignored the tone set for Spanish, and tones written in a project's own words showed as Not set. Setup > Languages now shows every language's tone in force (own words included, kept as written), offers Formal, Informal (the language's default marked), Own words, or Same as the base language or project, and Fill Missing Tones gives languages without one their default in one change. A regional language now takes its base language's tone until it has its own. Tone changes apply to texts translated later; nothing is marked out of date.

### Internal

- Prompt version 9 (placeholder element notes, the project's product description and audience lines, nearby texts and whole-message reference blocks, `hub.translate.nearby`, project setting `nearby_texts`, catalog row C12); the blocks are dropped from a call whenever they alone would make `num_ctx` grow, and `test_nearby_texts.py` covers picking, prompts, copy refusal, batches, the Chinese template and the run.
- `test_nearby_texts.py` ComposedTests checks that the app description, the inherited tone, placeholder notes and nearby texts appear together in single, retry, ICU branch, split sentence, batch and Chinese-template prompts, and that `num_ctx` is sized from the full prompt.

## [0.6.1] - 2026-12-05

Qwen4-35B-A3B through llama.cpp installs again and can be compared with the other models, and removing unused texts from the Problems tab works again.
[log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-6-1)

### Added

- Compare Models lists Qwen 4, 35B-A3B (split across card and memory, llama.cpp) beside the other models: a comparison starts the tool's own llama.cpp server for it, runs it split across the graphics card and system memory instead of skipping it, and stops the server after its turn. Try a Model offers it once llama.cpp and its files are on this PC, and Use as Default chooses it the same way as the Engine card.
- Translate > Commit: a damaged settings file is checked again each time it is saved, its failing line is marked in the editor, and the card names the line, column and problem, or says that no line is known (`project-config.v1` `error` gained `problems`, `line` and `column`).
- Problems: an imported answer left out only because it is the same as the English (such as "No" in Spanish or "{time}?" in German) is no longer a dead end: its row offers Accept as Translated, and Accept All as Translated keeps every such row at once. The answer is still checked for everything else, is kept as your own decision, and later checks no longer flag it; a backup is kept and Undo takes it back. On the command line this is `translate.py import <project> <file> --accept-english all` (or row numbers).

### Fixed

- Translate > Finish said "No translation files to commit. Every translation file matches the last commit" while Git showed changed and new translation files: it listed only the layouts the tool can guess from file names, not the files the project settings name. It now lists both, shows `parked.jsonl` with the tool history files, and no longer says the files match while the settings are not read, a translation is still writing (including a background job on a project registered under another name, and the gaps of a row-by-row change), or Git has not been read since writing ended. A file such as `app.json` or `manifest.json` beside the language files is not listed (only real language tags and tags the project declares are), a background job that ran while the tab was closed is followed by a new Git read, a damaged settings file opens with Open Settings File or Open Tool's Copy, and push, undo and commit check failures on the tab say what to do next.
- Install llama.cpp said "no Windows CUDA build in the release": llama.cpp now marks its numbered builds as pre-releases, so GitHub's latest release is a version with no Windows files. The install now reads the recent releases and takes the newest build with a Windows CUDA archive your driver runs.
- Problems: removing unused texts stopped with "No resource named lib/l10n/app_en.arb"; `translate.py keyscan remove --resource` now takes a resource's name or the path of its English file, and when the settings list neither, the card names the settings file to correct instead of saying to press the button again.
- Problems: importing an AI's answers said "The run did not finish, and gave no reason." although the answers were written: an import that leaves some rows out ended with no sentence of its own. The import now reports how many answers were written and how many were left out, the card shows that result alone, each left-out row names its exact cause (a placeholder missing in a plural form, an answer equal to the English) instead of "failed a check", and an import stopped part-way says what stopped it.
- Problems: where two resources list one English file, removing an unused text now removes it from the language files of each of them in one run with one Undo, instead of stopping; a text one of them still reads, or may read, is no longer listed as unused and is refused, a text both leave unused is listed once, a resource whose key scan is off is left alone, and a resource whose files cannot be listed now reports that fault instead of an unknown resource.
- Problems: removing a text that is no longer unused (the code or catalog changed since the last check) told the person to press the button again, which could not help; it now says which texts were not removed and offers Check Again.
- Unused texts and resources that share files: the project check, `keyscan scan`, the audit report, `keyscan remove` (by resource name or English file) and the dashboard's removal now apply one rule, so a text a sharing resource reads or may read, through the same English file or language file, is unused in none of them, including a text written in two English files; a removal names any sharing resource whose key scan is off so its code can be searched first, `keyscan scan` and the audit say why their list differs from the check's count, and settings that read one language file in two formats stop the removal with the file to change.
- Problems: removing an unused text no longer deletes a translation another text still needs: in VS Code extensions whose language files are keyed by the English, two texts with the same English share one translation, and a resource sharing the language file may still show it; such a translation now stays, the preview and result say which texts keep it, it is not counted as removed, and picking both texts removes it once.
- Problems: Remove Unused Texts now removes every picked text in one run (`keyscan remove --item FILE KEY`), so two unused texts of two English files that share one translation can be removed together; a text unused by every resource sharing its language file is removed with it instead of being kept forever; the count and Undo cover only texts whose translations left, a kept text is said to be kept and stays listed, and notes come only from the removal that ran; a resource whose files cannot be listed stops the removal, a removal of a second resource's text on a shared language file is no longer refused as unknown, a blocked text sharing a translation keeps it for every text, and texts only a resource with its key scan off lists say to turn the scan on in the settings file instead of offering Check Again.
- Problems: Remove Unused Texts sends the picked texts as one list on stdin (`keyscan remove --items -`), so hundreds of texts and IDs starting with "-" work; one blocked translation no longer turns every row red and drops the Undo (only that row is red, with its fix, and the others are counted with Undo); rows are matched by English file and ID, so two texts with one ID are told apart; a project whose changes are not allowed keeps its rows and says to allow changes instead of saying the texts were removed; an answer that cannot be read claims nothing; and an ID written in two English files with different English has each of its translations removed or reported.
- Problems: the progress, result, errors and Undo of Export for AI, Import Corrections and the other buttons above the list showed in the block at the top of the screen; they now open directly under the clicked button, a failed export or import is said once with what to press, and the top block keeps only what its own buttons start.
- Translate: on a large project (contacts) the home kept saying "The texts to translate could not be counted" with no Translate button after updating, because a failed count from the older version was kept and shown again; a new version now counts afresh, and the count never blocks Translate: while it runs, after it fails, or before it ever ran, Translate Texts stays on (blue, without a number) and the run finds its own texts, the sidebar's play icon and the Command Palette do the same, and the failure still shows its reason with Count Again and Open Log.
- Translate: a language row's Translate {n} Texts did nothing while the count had failed, and a row with wrong translations showed only Fix in Problems; every row with texts not translated yet now has Translate Only {language} on the row itself (beside Fix in Problems), it starts that language on one click with backup and Undo This Run, and when it cannot start, the reason and what to do show on that row.
- Translate: a click on Translate Texts just as the count finished or ran again could start nothing and say the button was out of date; the button now starts the run as it stands at the click.
- Translate: while the first count was still running, a stopped Ollama turned Translate off with "Finish the engine checklist first." but showed no step to fix it; the numbered steps with Start Ollama (or the missing step's fix) now stand where the button is.
- Translate: when the engine check could not be read, the home hid Translate behind a one-step list while the sidebar's play icon still started a run; the check that could not be read is now information only, so Translate stays, and it is listed with Check Again only beside a step that really blocks.
- Translate: a Translate refused because another model run was going removed the earlier run's Undo This Run; the earlier run can still be taken back after the refusal.
- Review: a redo stopped part-way, then settled by a later redo command, recorded texts changed since by hand or by another run as its own, so Undo This Run could overwrite those later changes; only what the stopped redo wrote itself is recorded now.
- Problems: a failure of Keep in English, Hide Known Problems, Remove Bad Translations or Check Meaning with Model showed twice in the clicked card, on the run bar and on the line under it; each is said once now (Check Meaning on its run bar, the others on their line with Open Log), and Stop on them reads as stopped, not as a failure.
- Problems: Accept as Translated stopped part-way by an error removed the rows it never reached and said "Kept as translated" in green; those rows now stay listed with their button and the line says what stopped it. A list closed while it ran no longer comes back, Undo no longer lists rows again whose text changed since, and Stop on Import Corrections or Accept as Translated reads as stopped, not as a red failure.
- Problems: while a walk-through was open, the result line of a row clicked in the list below went to the top block; it now opens under the action bar, and only the walk-through's own rows keep their lines in the block.
- Import: when every row left out only matched the English, the summary still said to change those rows in the file; it now says to accept them as translated.
- Problems: Stop during Import Corrections or Accept as Translated offered no Undo for the texts already written; the line now says how many were written before the stop and offers Undo, or says nothing was written, and accepted rows written before the stop leave the list while the rest stay.
- Problems: Accept as Translated now lists the rows the run still refused even when an Undo changed the list while it ran, names the rows the file already held instead of dropping them silently, and tells apart two files that hold the same text ID in one language.
- Problems: a failure whose cause has its own fix button no longer ends with "Press the same button to try again."; the line says that cause's fix.
- Problems: during a walk-through, a row clicked again from the list after moving on no longer reports its result in the top block.
- Messages about removing unused texts use plain words, and the one about a file never checked for unused texts names the setting to turn on.

### Internal

- `import_overrides` takes `--run-id ID` (a new, safe backup run name; a used one is refused) so a caller can undo a run stopped part-way with `restore --run`; `docs/contracts/import.v1.md` documents it and the row identity (locale, path, key) the Problems tab relies on, pinned by a contract test.
- The tool's message lookup gained `Localizer.has(key)`; the import's per-check sentences use it, so a check with no sentence no longer adds a false "missing in English" entry to the missing-key report; `Localizer.literal(key)` shows a sentence that names a placeholder as an example (such as `{name}`) without a false "missing parameter" entry.
- The extension's packaging tool now resolves `minimatch` 11.0.10 instead of 11.0.9, fixing security alert GHSA-3924-r96c-gp9w in a development-only dependency.
- The screen fixture test reads a settings-file error's `line` and `column` as a position (whole numbers from 1) instead of comparing the line number with the reason's catalog text, which failed the publish test run.

---

## Changelog History

For earlier changes see [CHANGELOG_HIRSTORY.md](./CHANGELOG_HISTORY.md)
