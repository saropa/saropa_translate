# Changelog History

For the latest changes see [CHANGELOG.md](./CHANGELOG.md)

---

## [0.9.1] - 2026-12-14

A release run no longer stops on a branch behind origin or on notes in the tree, and no longer hangs on a test that reads the keyboard. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-9-1)

### Fixed

- `publish.py`: a branch behind origin is pulled with `git pull --rebase` (uncommitted edits kept with `--autostash` when no incoming commit touches them) instead of failing; a pull that cannot be done says what failed, why and what to do, and leaves the tree as it was.
- `publish.py`: edits to CHANGELOG.md and to the `bugs/`, `plans/`, `research/` and `reports/` folders no longer fail the clean-tree check (they are named in a note); source edits still fail, with the reason and the command.
- `publish.py`: the tag and the GitHub release name the release commit itself, so another session committing during the run no longer skips the GitHub release with "HEAD is not the release commit".
- `publish.py`: the build and its tests run with closed stdin, so a test that waits for the keyboard ends at once instead of hanging the release behind the progress bar.

### Internal

- `docs/analysis/publish_failures.md` tabulates all 30 logged publish runs with the root cause of each failure; `tests/test_publish_robust.py` covers the four fixes.

---

## [0.9.0] - 2026-12-14

Test selection also runs sibling tests and source-scanning guards. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-9-0)

### Added

- The `site` command (`translate.py site <project> status|extract|build|gate|sitemap|generate|scope|test_run`) runs a website's page texts and pages from the Website tab: it refreshes the catalogs, builds localized pages, applies the publish gate, writes the sitemap, runs the generators, sets which catalogs a translation run skips, and plans the German test run by handing over its command without ever starting it; the prepared saropa.com settings and migration plan are in `docs/migrations/saropa_com/`.
- Setup > After Translating offers three more ready-made step sets: Flutter's `flutter gen-l10n`, Contacts' Dart commit guards (entry file shape and arb_translate overrides, run before the commit) and Contacts' static JSON bundle audit (before the commit) with its strip of rejected values (button only). A step that starts `flutter` or `dart` now checks first that the program exists on this PC (the PATH, `FLUTTER_ROOT`, `DART_SDK` and the usual install folders; a found SDK is put on the step's PATH) and, when it does not, says on its card which one is missing and how to install it.
- A translation run now honors the machine-wide GPU lock the Saropa Workspace extension and Contacts' old script share (`saropa-workspace-locks/nllb-gpu.lock` in the temp folder, name from `SAROPA_GPU_LOCK_NAME`): while another job holds it the run is refused before any model loads, and the run card says which job holds the GPU and to wait for it.
- A run now adds each new language to the project's own language lists before writing any translation file, with one backup and one Undo; the tool finds those lists itself from the project's files (Python language tables, the Dart supported-locales list, Android `locales_config.xml`, iOS `CFBundleLocalizations`, Gradle `localeFilters`), a new language joins the secondary list (or the only list), nothing is written in settings, and the project check says whether new languages are added automatically; when the files do not show which list is the right one, or a list cannot be read, the language is left out of the run and the card names the file to edit and what to do (an explicit `locale_lists` block in the project's settings still overrides the search, optional).

- The extension asks once for a store rating after the 2nd successful run you started yourself (Rate on Marketplace, Rate on Open VSX, Not now, Don’t ask again); Not now brings it back 10 successful runs later, and a rating or Don’t ask again ends it for good. Not shown before the listings and a public issues page exist.
- The extension asks for a Marketplace or Open VSX rating after the 2nd successful run, then again every 10 successful runs after Not now; a rate button or Don’t ask again ends it for good, and the release stays on hold until the store listings and a public issues page exist
- Setup > Engine > Model checks: after a model download the tool runs the install checks by itself and shows a result card per model (verdict, each check, what to do next, the run's log) with Check This Model to run them again. They cover the memory fit (other resident models count as freed by a load), load time, speed, the card and CPU split, and the offload gate; for the llama.cpp model also the memory in use, shared graphics memory, speed in texts a minute, and the split and expert cache trials. Results are kept in `engines/install_checks.json`.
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
- Meaning checks and whole-estate checks no longer need developer functions: Check Meaning with Model (Problems row menu; asks for your go-ahead on every run), Check Every Project and Export All Projects Report (Reports), the Projects picker and old-generator warning (Review, inside Filter the list) and the checked-projects list (Setup > Settings) show for everyone; the reported-bugs card stays developer only
- The saropa.com page generators (`scripts/.shared/hub/site/generators.py`) write localized emergency pages, article pages (with the English hreflang and switcher update), carousel and news feed JSON from each language's translation memory: dry run, byte-stable atomic writes, a per-locale count of texts kept English, and warnings that each carry their fix
- Translate > Finish: the commit check card can also add a merge check (`pre-merge-commit`), so a conflict-free merge that combines two sides into broken translations is checked too; removing the commit check is refused while the merge check uses it, with the fix in the same card.
- Translate > Finish: a closed Project Checks fold runs the project's own checks together (hardcoded text in Dart code against the accepted counts, and the download address matching everywhere it is written); each failed check lists its files and its fix, such as Accept Current Counts (`translate.py gates <folder> run|accept`).
- Setup > Languages: a closed Bring In Old Project Data fold brings an old project's known-bad list, manual corrections, allowed-identical lists, English variant lists, glossary and brand names into the tool: list, preview, apply, with Undo; the old project is only read (`translate.py legacy_import <project> <old-folder> list|preview|apply`).
- A Website tab on the Translate screen for projects with a website: preview and update the page texts, see which languages pass the publish gate (each held language has a Translate button), build the pages, the sitemap and the generated pages, choose which text files translation runs skip (saved to the project's settings), and plan a small German test run whose command is shown and copied (the tool never starts it; Run German Test asks first) and then check each text's result.

### Fixed

- A word said twice in a row in an answer where the English does not repeat it ("Neuen Kontakt Kontakt", "idrettsdag" at the end of one line and the start of the next) is now refused at any share of the text, not only at half or more (new hard check `loop.adjacent`, validator version 18): the answer is held and asked again with each word written once, never written to the translation files; English that repeats a word ("bye bye") and languages written without spaces are unchanged, and `levels preview` lists texts already written.
- A new `static_json` language file whose English file contains lists of objects (including a top-level list) is now created with the English file's shape, with no English text copied, and the run fills each item: it was refused with "copy the English file by hand". A list of plain texts is still refused, and the card says so.
- A language skipped because its file still holds git merge-conflict markers now says so on the Run and Translate screen (language row, run notice and helper job status) and offers Resolve Conflict with an Open File link in the same card, instead of only "cannot be read" (new cause code merge_conflict).
- Resolve Conflict: when the other side's "=1" replaces the kept "one" in a language where "one" also covers 0 (Bengali, French), the kept "one" text becomes "=0" so the merged text passes the exact-form check on its own and nothing needs a person (contacts app_bn.arb, 13 keys).
- A run no longer writes translation files for languages the project's own language lists leave out (contacts: bg, el, fi, nb, sv were rejected by the project's commit check).

- Problems: the reason beside each text that needs a person to choose after a merge conflict now uses fixed string keys (tie, neither, notes), so the strings-key check and the Problems screen test pass again.
- The memory check before a load counts the graphics memory that other loaded models hold (a load unloads them) in both the load gate and the low-memory warning, so a model is no longer refused for room another loaded model is about to free.
- A model listed in `offload_models` skips the pre-load memory check only after the install checks measured its speed partly on the CPU as at least 5 tokens a second; before that it is refused as before, and the low-memory warning follows the same rule.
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
- Resolve Conflict: an "=1" branch only the other side has now replaces the kept side's "one" branch (Flutter reads the two as one form, so keeping both failed the check and dropped the singular); the merge is still refused when the validators reject the result, which they do for an "=1" text that names a fixed number in a language where "one" also covers 0 (Bengali).
- Problems: a text with a word said twice in a row now offers Revert This Text to English like the other repeat findings, and its card says what happened and what to do in plain words instead of the raw check line
- Translate: the languages a run added to the project's own language lists show on the first added language's row with an Undo button that restores the backup, instead of only a printed restore command
- Background jobs now add their languages to the project's own language lists before translating, as a run does, name a language the lists refuse, and keep the pass on the job for Undo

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

- Setup > Languages: Bring In Old Project Data is now a section of the Files, changes, commits and old project data fold instead of a fold of its own, so the page's control budget is back to 6 (12 with a fix open); the import waits as one plain line while the fold is open for another fix; the Problems broken-person row uses the design-system border token.
- `hub.site.catalogs` and `hub.site.sources` (saropa.com website build): extract every page catalog and the emergency, article, preview and carousel catalogs from the project's `site` config, write them byte-for-byte as the site does (line ending of an existing file kept, never blanking a stored catalog), report a dry run per catalog (count, added, removed keys), and resolve the per-catalog scope (default skips the article catalog, redirect pages refused); the `html_tm` adapter honors `exclude_catalogs` so a normal run skips named catalogs; `test_site_keys.py` pins every catalog key to the site's own.
- `hub.site.build`, `hub.site.seo`, `hub.site.coverage` and `hub.site.page_config` (saropa.com website build): localized pages from the English pages and the TM files (lang and dir, self canonical, hreflang cluster of published languages, og:locale, JSON-LD, links, switcher, legal and English-content notices from the `page_build` config section), the 0.90 publish gate in words with a plain-words verdict per language, `sitemap-pages.xml` for ready languages, atomic byte-stable writes and dry run; page output matched saropa.com's own generator on 232 of 232 real pages once its two later nav and critical-CSS passes are set aside
- `engines check-model TAG` (`hub.engines.install_checks`, `hub.cli._engines_checks`) runs the install checks; `pull` and `llamacpp download` chain it after a finished download, and `engines status` carries the results as `install_checks` (documented in `docs/CLI_REFERENCE.md`). Tests use fake engines only.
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
- Fixed the failures of the publish dry run: the scripts README and the command-table test now list `site`, `gates` and `legacy_import`; the Flutter finder names the system drive from `SystemDrive` instead of a literal drive path; the old-project import plans its overrides in memory instead of writing a temporary file; `.saropa/translate/config.yaml` lists the site, legacy-import and Website tab string files; the guard merge fixtures use the catalog texts and the contracts name their fixtures; the Website meter uses design tokens; the Resolve Conflict click tests use the language-prefixed key; the Problems screenshot fixtures are regenerated; the write-scan, language-list, package-check and project-mode tests match the code.
- Regenerated extension/l10n/bundle.l10n.json from the t() calls with npm run l10n (five new texts for the new-language registration messages); French and Arabic bundles still fall back to English for 356 keys each until the owner approves a translation run.
- `test_parallel.find_dart` resolves the Dart SDK with its real on-disk spelling; the tm suite and the service build launched `dart.EXE` (PATHEXT case), so Dart's sqlite3 build hook ran `dart.EXE.exe` and failed.
- Project settings gain `gates` (file globs and patterns for the hardcoded-text and download-address checks) and `identical_allowed_values` (texts allowed to match English, matched on the English text); Save to Project carries both. Cognate suffix rules and damaged brand spellings of the old project have no destination and are reported as left out.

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

## [0.6.0] - 2026-12-05

A translation of a large project can be started and watched again: the Translate tab counts the texts on any project, and the status bar shows the run with its expected end and opens it on a click.
[log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-6-0)

### Added

- Engine: Qwen4-35B-A3B can run on an 8 GB graphics card through the hub's own llama.cpp server. Choose `qwen4-35b-a3b@llama.cpp` as the model and the hub picks the quant your memory holds (UD-IQ4_XS with 32 GB of RAM, down to UD-IQ2_XXS with 16 GB), keeps most expert layers in system memory and the n-gram table on disk, starts `llama-server` for the run on 127.0.0.1 and stops it at the end, with thinking off. It needs llama.cpp build b12973 or newer and the model files in the hub's llama.cpp folder; `translate.py llamacpp status` shows what this PC can run and the next step, `translate.py llamacpp install` installs or upgrades llama.cpp from its latest release (the CUDA build your driver runs), and `translate.py llamacpp download` downloads the model files from Hugging Face, resumable and checked, after checking the drive has room; status warns when the folder is not on an NVMe drive. Setup > Engine shows the same as a llama.cpp card under Models, with one button for the next step (Install or Upgrade llama.cpp, Download, Use This Model, Stop Using It); installs and downloads ask first.
- Problems: a text held because its new `one` form used the same words as `other` has **Accept as Is**, which saves that new text on one click with a backup and Undo (`translate.py set <project> <key> <locale> --accept-held`); it is refused in the card when the English or the text changed since.
- Problems: on a held card that shows both the text in the file and the **Held answer**, the words that differ are underlined and shaded on each side, so the change Accept as Is would make is visible without comparing the two texts by eye. A changed line break shows a return symbol (not copied with the text), both texts are laid out in their language's direction (Arabic and Hebrew right to left even when the text starts with "{n"), and very long texts are shown plainly.
- Problems: a held card with long texts has **Show Changes Only**, which folds the unchanged stretches of both texts into a muted "..." and keeps three words beside each change, on both texts even where one only adds or drops words; **Show Full Text** shows them whole again. The choice stays across refreshes, and copying or Accept as Is always uses the whole text.
- Checks: a Flutter `zero`, `one` or `two` form that writes its number as a digit ("one{1 fichier}") is now flagged where the language also shows it for other numbers (French and Portuguese 0, Russian 21), with Fix by rule putting the number placeholder in its place (validator version 11). Plural wording and numbers written as words are not detected.
- Translate: the steps before the first run fix themselves in place: **Use {model}** when no model is chosen (with Other Models… for the full list), **Download {model}, {size}** when the model is not on this PC (the click is the go-ahead for that one download, its progress shows under the step), and **Use {model} Instead** when the model needs more graphics card memory than this PC has.
- Sidebar: each translation running or paused, in this window or in the background helper, has its own row at the top of the Translate section with its progress ("German · 340 of 1,204"), a second line with words a minute and the expected end, and Pause, Stop and Resume icons that act on that run; a click on the row opens the run.
- Sidebar: the Translate row has a play icon when nothing blocks a run; it opens Translate and asks the same question as the Translate button. When something blocks, the row says the first step in a few words ("Start Ollama first") and its tooltip says what is wrong; the click opens Translate, where that step's fix is.
- `translate.py redo run` takes `--pause-file` (the same pause and pause-after-language words as `run`) and `--started-at TIME`, which leaves out the texts the hub's own engine wrote since that time, so running the same command again resumes a paused redo without redoing its finished texts.
- `translate.py run <project> --dry-run --json --summary` prints the same `run-dry.v1` document with per-language counts (`by_locale`), the first 50 texts of each language with `requests_total`, and the first 50 held texts with `held_total`, instead of every planned request (contract `docs/contracts/run-dry.v1.md`).
- Translate: the run panel at the top of the Translate tab shows a translation run or a Redo with its progress, words a minute, expected end, start time, the text under way ("Now: German, appTitle"), Pause, Pause After {language} and Stop, a progress bar per language, the background helper's other jobs under "Also running" with Pause, Resume, Stop and Run Next, and Open Last Log. On Review and Finish the run is one line ("Translating · 340 of 1,204 · ends about 9:40 PM") with **Show**.
- Translate: a finished translation run or Redo says when it ended and how long it worked, and offers **Undo This Run**, which takes back every part of a paused and resumed run, newest first.
- `translate.py run <project> --dry-run --json --summary --all-held` keeps every held text in `held` instead of the first 50 (`held_total` is still given); the editor's count asks for it (contract `docs/contracts/run-dry.v1.md`).
- Translate: the language table moved here from Overview, under the Translate button: each language with its completeness, what the next run translates there ("134 to translate"), its sort, its menu, the change since the last check and Progress over time. A language with texts to translate has **Translate Only {language}**, which starts that language alone on its click (with Undo after, like Translate); a language with broken texts has **Fix {n} in Problems**.

### Fixed

- Translate: held texts name their own reason on every run line, notice and Problems row (an unknown reason reads neutrally instead of as a fixed number), a background job holds a refused `one` form like a run does instead of retrying it every job, the `one` form request uses the same placeholder and tag comparison as the checks, a changed English is recognized from the record of the text that wrote it, and the coverage report reads It's Fine acceptances from its own settings folder.
- `audit` and `levels list`: a finding accepted with It's Fine (`set --accept-finding`) is no longer reported again for the same text, so a plural form kept on purpose stays quiet.
- Translating an English `one` form that writes "1" into a language that also shows `one` for other numbers asks from the English `other` form, and the count placeholder in the result is no longer refused as one too many.
- Fix Plural Texts: where French, Portuguese, Russian, Bengali and other languages also show the `one` form for other numbers, the `=1` text was removed whenever `one` wrote the number, even when `one` was plural wording, so the only correct singular was lost and the finding with it. `=1` is now removed only when `one` says the same words with the number placeholder; any other pair is left for a hand edit. A `=1` text worded like `other` is no longer kept over a different `one`.
- Checks: French and Portuguese `=0{…} one{{count} …}` in place of English `=0` and `=1` is accepted; it was refused as a lost `=1` form (validator version 10).
- Check help for coding agents: the fix text for two plural forms in one slot told the reader to remove the `=1` form and put the number in the other, even when the other had plural wording; it now says to make that form's words right first.
- Translate: on a large project (about 200,000 texts on Saropa Contacts) the texts could not be counted, so Translate stayed disabled and Count Again failed the same way; the count now asks for the summary form and fits on any project.
- Status bar: while a run goes, the bar shows its progress words even with a Saropa screen open, adds the expected end once the speed is measured ("ends 9:40 PM"), and a click opens the run's own tab instead of Overview.
- Translate and Redo: a text that Ollama refuses because its answer keeps repeating ("token repeat limit reached") is held back in Review as a runaway, and the run goes on with the other texts instead of stopping (a Redo of 7,219 texts had stopped at 1,076). Any other Ollama server error is tried again, and stops the run only after three in a row.
- Translate: when something blocks a run, the numbered steps (Ollama installed and running, the model chosen, downloaded and small enough, the languages, changes allowed) now stand where the Translate button is, instead of an engine checklist at the bottom of the tab; only the next step has a blue button, a later step says which step it waits for, and the Translate button returns when the last step clears. Allow Changes is one of these steps, and in the regional and Flutter text list cards it is a gray button.
- Review: a Redo now shows as a translation run: words a minute, the expected end, Pause, Pause After This Language and Resume (also after an editor restart), in the run bar, the sidebar's run row and the status bar. Resume redoes only the texts left, and the paused part is listed in the earlier redos.
- Sidebar: Stop, Pause and Resume were listed in the Translate section's "..." menu whether or not anything ran; they are now icons on each run's row, and stay in the Command Palette. The What Is Running icon, which VS Code showed only while the pointer was over the section, is gone from the sidebar title; What Is Running stays in the Command Palette and the status menu.
- One model run at a time: a Translate run, a Review Redo, Problems' Translate Again and Check Meaning, a regional adapt, Compare Models and its speed test, and a model trial could all load models at once on one graphics card. A second one, or a Resume, started from any screen while another goes is now refused with "A translation is running." and **Show It**, which opens the running one; a model run in this project also waits while the background helper translates it (its Show It opens the Translate tab, where the job is listed), and a background job's Run Now or Resume waits while this window translates the same project. Nothing is queued, and the helper's own scheduled jobs run as before.
- Review: a Redo stopped before its end, or cut off by closing the editor, left its finished texts out of the earlier redos, so they could not be undone; the next redo command now lists them under that run.
- Sidebar: a click on a background helper job's row opened the status menu; it now opens the Translate tab's run panel, as **Show It** for a helper job and the status bar's run click do.
- Problems, Review, Reports, Issues and Settings: buttons that opened Overview (Save on Overview, Fix on Overview, Open Overview, Go to Overview) did nothing once Overview was gone; they now open Setup > Languages (to save the project's settings or choose its translation file) or Translate (to check the project or fix a missing prerequisite).
- Problems: on a project with more than 50 held texts only the first 50 were listed, so the rest could not be written by hand or sent again; every held text is listed now.
- Translate and Setup > Engine: a missing prerequisite now has its own fix in its card: **Get Python** (the download page) with **Check Again** when Python is missing or too old, **Choose Tool Folder…** when the tool's files are not found (Engine's card had no button), **Choose English File…** when the project has no translation files (it opens Setup > Languages with the file picker), and **Choose Languages** when only English is there. Before, the Translate card offered only Open VS Code Settings or Open Languages.
- Problems: the per-language Write Safe Fixes and Retranslate that Overview's language rows had could no longer be done for one language. With one language chosen on Problems (Fix {n} in Problems on the Translate home chooses it), the Repairs needed card lists that language alone and repairs only it; Fix Texts by Rule already writes only the listed texts. Remove Bad Translations works on the whole project, as it always did.
- Problems: after **Allow Changes** in the Repairs needed card, its "changes are not allowed" line stayed until it was closed or the card was pressed again; it now goes as soon as changes are allowed.
- Commit: with only the tool's history files ticked, Commit and Push were both blue; Push is blue only when nothing is left to commit.
- Every tab shows one blue button: fixes beside warnings (Start Ollama, Allow Changes, Try Again, Check Again, Add or Replace Key, Use {model} as Default and the rest) were blue beside the tab's own blue button and are gray now; each warning keeps its fix button.
- Status bar: the expected end reads "ends about 9:40 PM", as in the sidebar and the run panel.
- A background job's Run Now or Resume refused while a Redo from Review runs: **Show It** opens the Translate home's run panel, where the run is shown, not the Review tab.
- Translate and Redo: a Flutter `one` form that stands in for English `=1` ("=1{1 other record}") is now asked for with the singular words and the number placeholder ("{count} other record"), not the plural `other` text, and a run no longer writes over an older singular text with a `one` worded exactly like `other`: that text is kept and the write is reported as refused (`singular_wording_lost`; prompt version 8).
- Translate and Redo: a text whose new plural `one` form was refused for using the same words as `other` is no longer sent again on every run; it is held, listed under Problems with the new text ready to save if its words are right, and named in plain words on the run's notice and in a preview. The check is narrowed to Flutter languages whose `one` form also serves other numbers, an English with its own words for 1, and an English unchanged since the old text; the `one` form is asked from the `=1` text only when its placeholders, tags and line breaks match `other`, and an English `one{(1 file)}` beside a number written outside the form is asked without the digit from the first request.
- Checks and Fix Plural Texts: a text accepted with It's Fine under another settings folder is honored by checks, runs and redo; a damaged acceptance record shows the usual "record cannot be read" message instead of a crash in check and scan; and Fix by rule no longer rewrites a plural form accepted with It's Fine.
- Problems: a held row showed Not translated yet and **Accept as Is** saved a new text the card never showed; the card now shows the file's text as **Kept text** beside the **Held answer**, Edit starts from the file's text, and Accept as Is saves only the answer shown (`set --accept-held --answer-hash`).
- Accept as Is: it is refused when a later run held a newer answer than the one shown, and the held list is then read again; an answer held by an older version is also refused when the text was saved after it or has no record from before it, which points to Write by Hand.
- Translate preview: a text held for using the same words for one item as for many now says that the preview does not offer it and how to change it, instead of pointing to Accept as Is on Problems, where a preview lists nothing.
- Translate and Redo: the `one` form is asked from the `=1` text only when it also has as many `#` as `other`, so a form that the checks would refuse on every run is no longer asked for.
- `translate.py run`: the line for such a held text shows the new text and a ready-to-run `set --accept-held` command that names it by `--answer-hash`, so a newer held answer is not written unseen.
- Problems: **Accept as Is** is offered only when the save would go through; otherwise the card says why (the text changed after the answer was held, no record shows the text from then, or the English changed) and names Write by Hand or Edit, and a text changed after the answer was held is labeled **Text in the file** instead of **Kept text**.
- Problems: a refused **Accept as Is** whose text is no longer held keeps its reason on screen instead of losing it with the row.
- Problems: **Accept as Is** also names the text the card showed (`set --current-hash`), so a text saved in the file after the list was read is not overwritten.
- `translate.py run`: the held line's command keeps `--settings-dir` in a dry run and a preview, names the text in the file by `--current-hash`, and is left out (with the reason and what to do instead) when the save would be refused.
- Problems: the line kept after a refused **Accept as Is** shows only once a newer held list no longer has the text (not while a check failed or before it finished), and once closed it does not come back.
- Problems: a held text whose file still holds the text the hold kept is labeled **Kept text** for every kind of hold, not only the one-item plural hold.
- `translate.py set --accept-held`: the refusals for a newer held answer or a text changed since the card showed it name the fix the card has (Write by Hand or Edit, or the card's own fix) instead of an **Accept as Is** that is not offered.
- `translate.py set --accept-held`: the newer-held-answer refusal text itself now says to use the fix the card offers; the shipped string still named **Accept as Is** or Edit.

### Updated

- Sidebar: the sections are now Translate, Check, then Setup, and Setup starts collapsed; the blue "next step" dot is gone (the status icon and the number remain). The "Set the translation tool location" item moved to the Translate section so it is not hidden in the collapsed Setup.
- Sidebar: Pause After This Language, Keep Going and Open Last Log left the Translate section's "..." menu for the run panel; they stay in the Command Palette.
- Check > Overview is merged into the Translate home: the language table and Progress over time are on Translate; the Repairs needed card (write the safe fixes, then retranslate the rest) is on Problems; the project settings notes with Add to Settings, Add All and Fix Literal Text are on Setup > Languages; Check Every Project is on Reports (developer builds). Overview's Few texts left card became each language's Translate Only, and its Cleanup needed card is Problems' Remove Bad Translations. Old links, the status bar and the `saropa_showPage` tool that named Overview open Translate.
- Translate: **Translate {n} Texts** starts the run on its first click instead of opening a question first, and the line under it says that **Undo This Run** takes the run back; the sidebar Translate row's play icon starts the run the same way. The gear option "Ask before every file change" brings the question back. The question also stays while a paused run waits (a new run replaces it), for the regional notes' Translate {language}, for the Command Palette's "Translate the waiting texts", and for Run Again after Ollama stopped a run.
- Translate > Finish is now named **Commit** (sidebar row and tab), since that is what it does. In Setup, Compare Models is the last row (Engine, Languages, Settings, Projects, Compare Models), as it is optional.
- Setup > Engine: with setup done, its blue button is **Open Translate** (was Choose Languages), and the Translate tab shows any step still missing.
- Sidebar: the Commit row and the Commit tab show how many translation files changed since the last commit, and the Problems row uses the error icon.
- Problems, Issues and Reports: buttons that only open another tab (Translate These, Translate {n} Texts, Fix {n} Texts in Problems, Open Translate for {n}, a blocked release's Fix {n} in Problems) are text links now, so each tab's blue button acts on its own list; on a blocked release Export Report is the blue button.

### Internal

- One blue button per tab is guarded: the screen host counts every button drawn blue (not only the marked primary) and warns with their labels, the screen tests count the same way (`fakeDom.blueButtons`), and a style guard lists the only places the blue `action` kind may be used.
- Progress lines (`saropa-progress`) carry `key` (the finished text's ID) and `run` (the backup run id of the part), and a redo writes a pending record (`<hub>/redo/<project>.pending/<run>.json`) before it writes, which the next redo command journals when its process is gone.
- The UI style guide (`docs/UI_STYLE_GUIDE.md`) follows the translate-first redesign (W11): screen and sidebar order Translate, Check, Setup with Setup collapsed, Overview merged into the Translate home, Commit in place of Finish, sidebar run rows with progress words (decision D8), the run panel, one blue button per tab, one click then Undo, the status bar's run words, blocked steps as one numbered list (7.11 kept whole), and one model run at a time with Show It; owner requirement R36 notes the amended sidebar.
- The link-button style guard (`style.guards.test.ts`) and style guide 5.2 accept a navigation link (arrow-right icon, nothing runs on click) beside inline toggles, matching UX redesign 7.5 / W10; the guard failed on the Problems, Issues and Reports links added in W10.
- Writing a translation reads the old text's English from history only when a plural form's own words are lost, not for every text written.
- Accept as Is: one check (`parking.accept_held_refusal`) decides for `set --accept-held` and the dry run's held rows (`run-dry.v1` `held[].acceptable`, `acceptable_reason`, `kept`, `answer_hash`, `current_hash`); the extension sends the tool's hashes back unchanged and no longer hashes answers itself; an old park's stand-in record is the newest by time (`_common.ordered`), a record at the park's instant counts as after it, and one inside a 2-second clock margin before it is refused as unknown; tests run the printed command through real PowerShell and Git Bash.
- Hub strings: `write.set.held_accepted` in `l10n/locales/en/write.json` has the space after its colon, like every other entry.
- Held answers: the newest park of a text is read by time, then file order (`parking.newest_parks`, public, shared by the run, the dry run's held rows and `set`; `ParkingLot.open_parks` too), and every refusal code in `parking.ACCEPT_REFUSAL_CODES` is tested to have a hub line and a dashboard sentence that name a fix.
- The screenshot command's tab test follows the translate-first redesign (Overview is no longer a tab) and now compares the parsed tab list with the tabs each screen shows; the `build.py screens` usage example names a tab that exists.
- `llamacpp` status, install and download are registered in the function inventory, the Engine tab's controls and the UX plan's command table, and its actions and `--quant` flag are pinned by the inventory tests; the page list of the agents' show-page tool follows the sidebar order again (Compare Models last in Setup).

---

## [0.5.0] - 2026-12-04

Saropa Translate is reorganized around the job (set up, translate, check) with a native VS Code look and new Projects and Languages setup pages; Problems reaches every text, with a guided fix path and an export for AI help; many changes now run on one click with Undo; translating while the PC is idle works; a project can commit its translation files and run its own steps after a run; new checks catch more damaged translations; and the project check is faster.
[log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-5-0)

### Added

- Setup > Projects: one tool-wide list of projects in priority order, each with only a Background Runs switch, Move Up / Move Down and Open (a new window, where that project's own settings are made); with idle runs on, each row says whether its idle job waits or what stops it, with Open as the fix.
- Qwen4-35B-A3B (`qwen4:35b-a3b`) is in the model list and the online check reports it as out; it needs Ollama 0.40.21 or newer and about 43 GB of graphics card memory (an estimate over its 37 GB download), so an 8 GB card shows it as too big and does not offer it, a card with room is offered it as a download, its translation quality is unverified, and it is never chosen or downloaded automatically.
- Import Corrections takes a filled Problems export as it is, records AI answers as machine text (`--origin ai`, never as your own and never over protected text), accepts an optional `resource` per answer, and its report lists each refused, drifted or conflicting row by text ID with a plain reason, what each write changes, and the backup run for Undo.
- `translate.py problems_export <project>` writes every translation problem of a project into one UTF-8 file for an AI: every row with no 500-row limit, the rule-made fix or the reason there is none, instructions, the glossary, the register and an empty `overrides` list that Import Corrections reads back; it takes the Problems filters, saves no check and runs no model.
- A project can list its own steps to run after translation finishes (`after_run` in its settings, `translate.py after_run`): each step runs only after you enable it on this PC, a changed command needs enabling again, running automatically is off until you turn it on, a step that uploads or cannot be undone asks first, a failed step stops the ones after it, and each run keeps its output, plain-word result, time and log; the Saropa Contacts upload is offered ready-made and says that it uploads without asking, deletes server files of removed languages and commits locally. The Setup > Languages section for it follows with that page.
- Project scripts: a project's steps can be Python files in the project (`script`, `args`, `cwd`, `requires_python`) that run on demand, before a translation run, after it, or as a check (`when`); each runs with a Python chosen on this PC from the installs found with their versions (`after_run <folder> interpreters`, `python STEP PATH|default`), a Python that does not meet the script's version requirement stops it before it starts with the fix said, checks read as Passed or Found problems, and the consent rules of project steps are unchanged. On Setup > Languages each script card has a Python list (installs with versions, the default, Browse…) with the version warning beside it, every card says when it runs and in which folder, a pencil opens the step in the form, and the form adds a Python script kind with Choose File…, its values one per line, the Python version, a working folder and when it runs; Translate runs the steps set to run before a translation first and does not translate when one fails.
- "Translate when the PC is idle" now works: turning it on in Setup > Settings starts the background helper with VS Code and queues one idle job per included project with missing texts; it is off by default, and when something stops it the switch's group names the reason with Start Background Helper or Check Again beside it.
- Translate > Finish lists the translation files Git reports changed, opens VS Code's own diff for each (Show Changes), and commits only the ticked files by path on the current branch with an editable message ("Commit {n} Translation Files"), leaving anything else you staged untouched; the tool's history files are listed apart and left out unless ticked, Undo Commit works until the commit is pushed, "Push to {remote}/{branch}" is its own click, and Open Source Control opens VS Code's view.
- Per-project choices "After review, commit the translation files" and "Push after committing" (both Off): when on, a translation run's changed translation files are committed by path once Review has nothing waiting in their languages, and pushed if asked; a refused commit or push shows on Finish with Git's own words and its fix.
- Setup > Languages, second in Setup: the project's languages with their share translated, Add a Language and remove, the "Changes to this project's files" switch, the translation files with the Flutter text list folder and English file shown ("found automatically") and Change…, Regional English, and how the project is translated, with its languages in background runs; whether the project takes part in background runs is shown read-only (set on Setup > Projects).
- Setup > Engine's headline offers "Choose Languages" (opens Setup > Languages) once every engine step is done.
- Setup > Languages has "After translation finishes": the project's own steps after a run, each with its command, Allow Step, "Run automatically after a run" (Off by default), Run Now with its result, time, output and Open Log, and Remove; steps marked as uploads ask with their note first; Add Saropa Contacts upload (suggested in that project) or any step by name and command. When a translation run ends, the steps set to run automatically run by themselves, after the automatic commit when that is on; a failed commit stops them.
- Check > Problems finds more damaged translations, ported from the Saropa Contacts checks: broken letters from a wrong text encoding ("Ã©"), a chat reply or program code in place of the translation (these three are broken and are never written), and as warnings a word said twice, a short name turned into a sentence, two translations joined by a comma, and English kept in brackets or beside non-Latin text; each row says what it found, with Edit or Remove Translation.
- Check > Overview notes English texts whose placeholders list a name the text no longer uses, with the file, line and the edit that fixes it.
- Setup > Compare Models has a "Try a Model" card: "Try {model} on 20 Texts" (moved from Setup > Engine) compares one model with the default on the sample texts, and "Try on This Project's Texts" previews the first 10, 20 or 50 texts of the open project with that model and writes nothing until "Use These {n} Translations", which keeps a backup and offers Undo in the same card; both trials offer "Use {model} as Default".
- `translate.py run <project> --preview` translates the planned texts (with `--limit N` the first N) and keeps the answers in the tool's data folder without writing anything into the project, not even a held-text record; `run <project> --accept-preview ID` writes the kept answers with a backup that `restore --run` undoes, skipping any whose English or text changed since the preview (contract `docs/contracts/run-preview.v1.md`).
- Translate > Review: when two or more groups wait (held back, English changed, redone and so on), the headline lists one step per group with its fix, marks the group on screen and offers Show for the others.

### Fixed

- Check > Overview: a project Saropa Translate never changes no longer offers Translate (headline, language rows, menu or "Few texts left"); it says to edit the translation files by hand.
- The message shown when a check of every project finds none now reads "Nothing was checked: there are no projects yet."
- Setup > Engine: Open Review opens Review; service keys that could not be read are read again by Check Again; with no folder open Open Folder is the next step; a blocked setup step's own fix is the blue button; an optional upgrade no longer replaces Choose Languages; Download names the model and its size; empty key, copy and folder buttons say what happened.
- Translate: Change in Projects opens Setup > Projects; a read-only project or turned-off translation is no longer a warning; the button counts the ticked preview texts; a paused run keeps Resume as the next step; after a clean run See Changes in {n} Files is the next step; approval lines name a button that is on the screen.
- Check > Overview: the headline always offers its next step; a clean project's step opens Finish; read-only rows are neutral and say to edit by hand; rows with only doubtful texts offer Show Doubtful Texts; a failed check has Check Again; while a question is open only its answer is blue.
- Check > Problems: a suggestion is read before it can be accepted; Unused shows Remove Unused Texts; Clear Filters also shows hidden known problems; held or in-code texts get their own headline and step; rows show plain words instead of tool codes; a failed check offers Try Again and blocks writes from old rows; imports list the refused rows with Edit.
- Check > Issues: with every issue fixed or ignored the list says so with Show All Issues; a failed change offers Open Log; Undo refused for approval shows Allow Changes beside it; languages are added from Setup > Languages; a typed note is kept until it is saved.
- Check > Reports: the blocker list sits open under a counted headline; the README's new table can be read before Update; old failed runs no longer turn the past reports red; only-English opens Setup > Languages; report languages show by name.
- Setup > Projects: with the background helper not running the page says idle runs cannot start, with Open Settings, instead of every project waiting; a saved switch no longer flips back; this window's project offers Open Languages; missing Python or tool files show Open Engine instead of an endless placeholder.
- A step set to run after translation is no longer skipped when it was turned on from a console or another window: the tool is asked every time, and with no step on nothing is shown, logged or announced.
- Steps set to run after translation now also follow writes from Check > Problems and Check > Overview; they start once, after the whole click has written (as does the automatic commit), not after a run that changed no translation file, and wait instead of failing while another run is under way on Setup.
- Check every project no longer says every project was checked, or writes a report from an older check, when every project has Background runs off or none is registered: it says nothing was checked, beside the button, with Open Projects or Open Settings.
- A step set to run before translation is no longer skipped when it was turned on from a console or another window: every translation run now asks the tool, which runs nothing when no step is on; the end of those steps no longer starts the automatic commit or the steps after translation, and a run stopped by a stopped Ollama is still offered as Run Again after them.
- On Problems, every change that can be taken back now keeps its own Undo until it is used or closed, instead of losing it to the next message; the line sits in the card of the click (above the list once the row has left it), earlier ones fold under Earlier changes, and a failed Undo keeps its button with the reason.
- A running command that reads review states is now named "Reading review states" instead of using the internal word "levels".
- The "more texts translated wrongly" notification says a check found them, since which check, what ran or changed in between and the reasons with counts, and offers Show These Texts instead of a "Do not show again" that silenced these alerts in every project for good; failed runs always notify; an alert that is off is marked on Setup > Settings and Turn Alerts Back On is in the status menu; the new What Is Running list (sidebar pulse button, status menu, or the status bar while a check runs) shows this window's checks and runs, the background helper and its jobs, and the tool's and models' processes from every window, with project, done of total and time spent, and says whether any model or translation is running.
- The Saropa Contacts after-translation preset starts the standard build of the Python that runs the tool instead of one PC's install folder.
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
- What Is Running no longer says a command that can write "changes nothing": applying review state changes, writing the README coverage table and project checks are labeled for what they do.
- The settings history now records a model folder picked on the Engine screen as "chosen on Setup > Engine", the screen's current name.
- A click that arrives outdated on a project that already allows changes now says changes are allowed, as plain information, instead of naming a "Disallow Changes" button no screen draws.
- Problems: Undo of an import of a person's answers put nothing back, because the import protects the texts it writes; it now takes back exactly the texts that import wrote.
- Translations no longer write a line break as the two characters backslash and n, letters of another alphabet (Bengali in Hindi, Devanagari in Urdu, Gurmukhi in Arabic) or made-up tags: a typed line break that matches the English is made a real one, the rest are refused and translated again, the project check reports texts already written this way, and Repair turns their typed line breaks into real ones.
- Setup > Languages showed two blue buttons while a question (online services, removing a language) was open; the question's own action is now the only one, and Translate {n} Texts turns gray until it is answered.
- Translate > Review: the headline's button lost the keyboard focus whenever the counts changed after a click; it keeps it now.
- Translate > Finish: a commit check refused because changes are not allowed showed that warning twice; only the line with Allow Changes remains.
- Steps before and after translation: they are no longer skipped when the step list was not read yet in this window, they also run before a Review redo and a regional write, and the step card says they do not follow idle runs.
- Steps after translation: a step's output now shows in its card while it runs, and Allow Step, Run Now and Use This Python work when VS Code was started from an AI agent's terminal, as Allow Changes does.
- Steps after translation: a run that crashed or was closed no longer blocks the project's steps for six hours; the next run takes its lock over at once.
- Steps after translation: the Saropa Contacts upload steps are Python scripts in the project, so their Python is chosen in the step's Python list instead of being one PC's fixed path.
- Steps after translation and the automatic commit after review follow only runs that wrote translation files; a read-only Translate or Review run (an approval, reading a backup, a glossary add) no longer starts the project's steps.
- The automatic commit after review waits while a translation run is still writing, holds every file while Review lists a text with no language, waits while Review's list is narrowed (Finish says so with Open Review), and refuses with a reason when no branch is checked out.
- Undo Commit is refused for a commit any remote branch already holds, not only the branch's own upstream.
- Steps after translation that waited for the Git step run once that step is settled by hand (Finish's Commit, or the automatic commit turned off) instead of waiting forever.
- Problems: Translate Again checks first whether the text would be sent, and says why and what to do instead when it would not; the question names the model that will run.
- Problems: a held-back broken text stays in the guided path's step totals.
- Problems: a text listed only from the full problem list says where to look in the code, since it has no Open in Code.
- Problems: Edit on a one-line row opens that row's card reliably.
- Problems: Undo of an import marks every language as being written when the import's languages were unknown.
- Turning off "Translate when the PC is idle" cancels the idle jobs still waiting or running in the background helper's queue, including ones left from an earlier session.
- What Is Running keeps the highlighted row while times update, and its top line says yes or no instead of counting one translation several times.
- Reports: every exported report (HTML, Markdown, CSV and JSON) now lists what the Problems screen counts beyond the checks' list, under "Also on the Problems screen": warnings from the older checks, texts not translated yet, texts the code does not use and texts the code uses that the English file lacks; a list the check did not record is named per project instead of left out, and CSV gains report_other_problems.csv.
- After-translation steps stop after 3 hours, or on Ctrl+C, together with every program they started.
- A PowerShell command step now reports the failed program's own exit code, so the step's exit-code wording shows.
- Choosing a Python for a project script never starts the file before the owner confirms, and refuses files not named like a Python.
- A step folder or script that leads outside the project through a link no longer runs.
- Undo of a whole-file change (Flutter text list, manifest) finishes when tried again after it stopped part-way, instead of refusing forever.
- Import Corrections no longer overwrites a text edited after its preview; that row is reported as changed.
- Import Corrections offers Undo only when it actually changed a file, and matches a row's file path in any letter case on Windows.
- Accepting a preview that stops part-way says how many texts were written, names the Undo command and keeps the preview.
- Two Problems exports in the same second no longer overwrite each other.
- Leaving a project out of background runs, removing its Allow Changes, narrowing its languages or removing it from the tool now cancels its waiting idle jobs, and a restarted helper drops old ones.
- A running idle translation now gives way to a run you queue, and reordering projects no longer moves your own idle-time runs.
- Settings and project changes made at the same time are all kept.
- Infinite or not-a-number limits and pause thresholds are refused.
- A settings fix no longer reports an error after it has already been applied when its Undo record cannot be made.
- Garble warnings no longer flag correct doubled words, Indic words that differ by a vowel sign, grammar and list commas, abbreviations or quoted names in brackets, or lower-case acronyms written in capitals.
- Translations for locales that name their script, Pakistani Punjabi, and single Greek symbols are no longer refused as letters of another script.
- Steps set to run automatically before or after a translation run are no longer refused as an agent session just because another VS Code extension is installed.
- `translate.py scan` with every project excluded no longer says no projects are registered; it names the projects and how to include one.
- "After review, commit the translation files" now also follows writes from Check > Problems and Check > Overview (safe fixes and their Undo included), and commits only the files of the languages the tool wrote; a write that ends while a commit is under way is committed next instead of being dropped.
- Translate in the background when the PC is idle no longer reads "starting" forever when the background helper never answers: after one minute Setup > Settings says so and offers Restart Background Helper.
- Translate in the background when the PC is idle is now a user setting only, so a workspace value can no longer make two windows queue and cancel the same idle jobs.
- Stop now ends the whole action where one click starts more than one run: no translation or regional run starts after Stop on the steps before it, no write follows a stopped check or preview, and adding a preset of steps after translation says which steps were not added.
- Project settings still open when hand-edited settings hold a broken file list, and a settings check no longer stops on a file the disk cannot describe.
- A write that ends, or a Review check that finishes, while an automatic commit after review is under way is now committed when that commit ends, instead of waiting for a later Review check.
- Undo of a regional English run now counts as writing those regional files, so the automatic commit and the steps after translation follow it.
- Asking for the steps before translation, now done before every translation run, leaves no log or bar when no such step is on, and Stop on those steps no longer shows "a step before translation did not finish" as a problem.
- A translation with a stray `**` is now refused as broken also when the English has bold of its own (`**Bold** text` answered `**Fetter** Text **`).
- A brand name the English writes joined and the translation writes spaced (`DuckDuckGo`, `Duck Duck Go`) is no longer flagged as a doubled word.
- Review has a Language filter: Overview's Review Waiting Texts on a language row opens Review on that language alone, and the counts, the list and every button cover only the chosen language.
- Problems: Undo after Remove Translation says "Translations put back: N." and Undo after Write Text says "Texts put back as they were: N.", instead of the Fix sentence "Fixes undone: N.".
- Review keeps the keyboard focus: a step's Show link keeps it when the headline is redrawn, a closed question gives it back to the button that asked, and opening the page a second time no longer draws two blue buttons.
- Problems: Remove Unused Text no longer says it removes the text from English; it removes the translations, and its line says to delete the English line by hand.
- Problems: a second Remove Unused Text on a text only English still holds no longer says "1 unused text removed"; it writes nothing and says to delete it from the English file by hand.
- Undo of Remove Language, Add to Settings or Add All on a project that does not allow changes now runs, as the change itself did, instead of asking to allow changes first.
- Overview: the safe-fix result line no longer repeats "A backup is kept." above the Undo line that already says so.
- Remove Unused Texts run from a terminal with `--json` shows the removal and the "yes" question again (on stderr) before anything is removed, and keeps stdout to the one JSON result.
- Undo of a per-language model change: a damaged list of recent changes now stops the change before it is made, and Undo says the saved choices could not be read instead of stopping with an error.
- Undo of a saved-translations purge refuses a damaged undo record with a message, before anything is put back.
- Issues: Stop during Report an Issue or the top block's fix now ends the whole action; the issue's history is no longer read afterward and no "Stopped." appears as a history failure in the card.

### Updated

- Setup > Engine's upgrade card no longer runs the 20-text trial itself: its "Try {version} in Compare Models" step opens Setup > Compare Models with that model chosen, and the trial's result still moves the card on to Make Default.
- Check > Overview: languages are collapsed rows, each with one fix button (Repair or Translate) on the closed row and its causes as plain links when opened; Translate opens the Translate screen with that language instead of running here; the headline names where its button goes, states broken texts first and links the language count to Setup > Languages, where adding and removing languages, the approval, the translation files and the project choices now live; the progress chart sits closed below the list and starts on the three least complete languages; Repair is off, with the reason, in a window older than the installed version.
- Projects now start left out of background and idle runs: registering a project (including the silent registration on its first check) no longer includes it, so a project joins unattended runs only when the owner turns it on.
- Idle jobs are queued in the owner's project priority order (new `projects move NAME up|down`), sit behind runs the owner starts so those never wait for PC idle time, and waiting idle jobs move when the order changes.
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
- Problems: a gray "Export for AI" writes every problem (or the shown ones, while a filter is on, or "Export {n} Selected for AI") into one file for an AI; its result line offers Open File and "Import Corrections…" with "Answers written by: AI / A person" (AI by default), and the import asks inline, keeps a backup, lists each row left out with its reason and offers Undo.
- Problems: the list reaches every text, not only the first 500 of each kind: rows are one line each (flag, language, ID, the problem and the first action; a click opens the full card), 50 a page with Show More and Previous/Next, and "Select All {n} in This View" makes the bulk buttons name the full number; "Not every text is listed" is gone.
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
- Review works on the open project only; "Every project" needs "Show tool developer functions". The developer list of checked projects on Setup > Settings no longer allows or stops changes for other projects: it links to Setup > Projects, and each project does that on its own Languages page.
- Setup > Languages has a Git card with the two switches "After review, commit the translation files" and "Push after committing" (both Off), moved from Translate > Finish, which now shows them read-only with Change in Languages; "Check Before Every Commit" moved from Check > Reports to Finish, with its preview, inline confirm, Allow Changes and Check Again.
- Setup > Engine lists every model in the one Models section, usable ones first; the closed "Too big for this card" and "Other models" groups inside it are gone, and a model in use that is too big is plain information on its row, with the setup step saying to pick a smaller one.
- Setup > Languages says "From your default languages" while a project has no language list of its own and starts from the default languages, with Keep to make that list the project's own (then Save to Project writes it).
- Translate > Translate shows the languages, the model and background runs as read-only lines with "Change Languages", "Change Model" and "Change in Projects"; the language ticks, the per-run model pick, "Try a small batch first", the project choices card and the background helper card are gone from this screen (they live on Setup > Languages, Setup > Engine, Setup > Projects and Setup > Settings).
- Translate > Translate: a language with broken texts shows "Fix {n} Broken Texts", which opens Problems filtered to that language; a language handed over from Problems shows "Translate All Languages" beside its note.
- Translate > Translate: the Flutter text list card shows the translation files folder and English file paths with "(found automatically)" and "Change…", instead of "Found automatically" in a closed fold; "Update Flutter Text List" and "Create Regional English" are blue as the safe fix of their card.
- Translate > Translate: a run that wrote texts offers "Review Changes in {n} Files", which opens Translate > Finish; "Open Languages" replaces "Open Overview" when the project has no language yet.
- Setup > Settings keeps "Translate when the PC is idle", what it is doing and its fix on the "Background and idle runs" card beside the background helper, instead of inside "When translation runs".
- Review: Save Text and Import Corrections keep a backup and offer Undo in the same card, which puts back exactly what that write changed unless the text changed again since (then it says so and changes nothing); Import Corrections no longer asks before writing (the gear option "Ask before every file change" still asks).
- Translate > Review: the redo's model is a read-only line with "Change Model" (Setup > Engine); the Review model picker is gone, so Translate, Review's Redo and idle runs all use the one model setting.
- Issues: a file fix (Apply Portuguese Name, Add Ignore Lines, Add to Requirements) writes on its click with no question, keeps a backup and offers Undo in the issue's card, which puts the files back unless they changed again since; Fix All keeps its question.
- Reports: Update README Progress Table writes on its click with no question, keeps a backup of the old README and offers Undo in its card, which puts the README back unless it changed again since.
- Problems: Write Text and Import Corrections write on their click with no question; Write Text's result line now offers Undo too.
- Overview: Write Safe Fixes on a language row writes on its click with no question and its result line offers Undo; Fix and Retranslate still asks, since it runs the model.
- Every screen now looks like VS Code's own Settings editor and Problems panel: flat sections parted by a hairline instead of boxed cards, no colored left edges, one 16 px headline led by its status icon instead of a 20 px framed title, status shown as one colored icon (its word in the tooltip), and a wider content column (up to 1200 px).
- Buttons inside list rows, group headers and language rows are quiet text actions instead of boxed or blue buttons; filter chips are plain text until chosen; the header's Expand All is an icon beside Refresh.
- Overview's language rows are an aligned list (bar, percent, status, then the fix at the row's end) instead of a stack of boxes; flags are smaller and unframed, text IDs and state tags are muted text instead of chips, and every text box and drop-down is 26 px high.
- Setup > Settings: the overnight window (start, stop and days) moved from the closed "When translation runs" group to the "Background and idle runs" card, beside the idle switch and the background helper it times.
- Setup > Compare Models: the "Try a Model" card's two trials are parted as their own sections and the project preview table fits the card, with long texts wrapping.
- The browser dashboard has the same native look as the editor screens: each status is one colored mark before its word, with no colored edges, tinted boxes or framed badges.
- Translate: Create Regional English / Create Regional Varieties, Remake with Rules and Replace With Rules run on their click with no question; the regional card offers Undo, which puts the texts back and removes language files the run created, unless they changed again since.
- Save to Project (Overview and Setup > Languages) writes on its click with no question; it keeps a backup of the settings file and the unsaved changes, and its result line offers Undo, which puts both back unless the settings changed again since.
- Remove Language (Overview and Setup > Languages) runs on its click with no question; the row offers Undo, which puts the language back in the list unless the settings changed again since.
- The project check is faster with the same result (contacts: 866 s to 479 s): the unused-text scan reads the code once for catalogs with the same scan settings, the placeholder parser looks ahead for its next token instead of trying every pattern at every character, and the settings check lists the project's code files once per check.
- The project check is faster again with the same result (contacts, back to back on one PC: 553 s to 466 s): each Dart file is read for texts once instead of twice, and the settings check asks the disk less while listing the folder and detects the translation files once.
- Reversible actions on Overview, Problems, Issues and Setup > Engine run on their click with no question, and their result line offers Undo: Mark Fixed and Ignore (Undo refused once a newer status change exists), Fix All Mechanical Issues (after its preview), Add to Settings and Add All (one change), Remove Bad Translations (Undo leaves texts saved again since), Remove Translation, Dismiss All Short Labels, Remember Known Problems, Fix Plural Texts, Remove Unused Texts (Undo puts every language file back exactly as it was), Setup > Engine's Go Back, each language's Use or Default choice, and Ignore and Use on the unused Ollama files card (Undo shows the folder again or puts back the model folder chosen before); Undo never overwrites a later change and says what to do when it refuses.
- Questions stay only where nothing can be taken back or a model, download or install runs: Retranslate, Fix and Retranslate, Run Again, Check Meaning, Translate Again, model downloads and removals, Ollama install, update, start and moves, key save and delete, sign-in, settings that widen access, and Issues' Close Fixed Reports (the tool's report list has no backup to undo).
- The project check is faster a third time with the same result (contacts, back to back on one PC: 434 s to 278 s): the settings check reads only files and words that can hold what a rule looks for, source files are lexed a run at a time, and judging translations skips work on text that cannot hold what is looked for.

### Internal

- `docs/analysis/ui_new_user_walk.md`: new-user walk of Engine, Translate, Overview, Problems, Issues, Reports and Projects, with every warning and its fix; the banned-word guard also catches "scanned" and "scanning".
- `docs/UI_STYLE_GUIDE.md` rewritten short: the score sheet and three-theme screenshot matrix are gone; one type, spacing and control-size scale lives in `tokens.css`, and new guard tests check flat cards, no status edges, text row actions and scale-only font sizes.
- `coverage_report --readme --project` keeps a whole-file backup before it writes (no backup, no write: `coverage.refused.no_backup`), names `backup_run` (coverage-readme.v1) and takes `--backup-root`.
- `variants --json` on a real run prints `variants-run.v1` (text lines on stderr) naming `backup_run`; files it creates are recorded in that run's backup, and `restore --run --apply` removes a created file that holds no value afterwards (`created`, `removed_files`, `kept_files` in restore.v1).
- `projconf save --apply` keeps a whole-file backup first (no backup, no write: `projconf.refused.no_backup`), names `backup_run` (project-config-save.v1) and takes `--backup-root`; `hub.write.file_undo` can back up and restore a file outside the project (the tool's settings copy).
- `projconf change --op remove-locale` backs up the tool's settings copy and names `backup_run` (project-config-change.v1, `--backup-root`); `restore` skips the write gate for a run that wrote no project file.
- `issues fix --apply` records a whole-file Undo of its backup and names `backup_run` (issues-fix.v1), so `restore --run ID --apply` undoes it file by file; its run id gains a random part, so two fixes in one second no longer share a backup folder.
- `set --json` prints a `set.v1` document naming the backup run that `restore --run ID --apply` undoes (docs/contracts/set.v1.md); `restore --apply --json` adds `refused_reason: "changed"` when every text changed after the run, and the shared Undo can pass `--include-protected` for a person's own write.
- `hub/tests/test_health_speed.py` proves the faster project check equal to the original paths: the look-ahead parser against per-position matching under every profile, one shared key scan against one scan per resource, and the session's code-file list and pattern-first line test against the original walk and comment-first test; measurements are in `plans/history/2026.12/2026.12.04/ui_reorganization_plan.md` 9.3.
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
- `docs/analysis/contacts_l10n_checks.md` lists every check and processing step of the Saropa Contacts localization scripts, what the tool already had and why the rest is left out; the new checks live in `hub/validate/garble.py` (validator version 7) and the rule `arb.template_placeholder_unused`, with golden rows for the three new broken checks.
- Problems Export for AI keeps its own selection file over the screen's filters and accepts every kind the check counts.
- Idle runs ignore helper starts and answers that arrive after the switch changed; the check scheduler drops a run's start time when the run ends.
- `after_run run-auto` with nothing set exits 0 at once (no lock, no agent check); step output lines are capped at 64 KB and logs at 50 MB; steps no longer inherit `SAROPA_TRANSLATE_TARGET` or `SAROPA_I18N_MACHINE_TRANSLATE`.
- Whole-file Undo refuses record paths that leave the project folder; import files are capped at 50 MiB and deeply nested JSON is a clean file error; accepting a preview takes only the fields a preview run makes.
- New helper action `jobs.cancel_idle`, job field `origin` and a per-data-folder write lock (`hub/settings/lock.py`).
- The levels list contract documents the `--made-by` fields; the settings screen fixture is regenerated from the catalog.
- Backup paths that carry a drive letter are refused, so a copy or restore cannot leave the run folder or the project.
- The hub's translation settings list the finish and languages dashboard text files; the unused French text `variants.json_needs_dry_run` is removed; the project list contract and screen fixture include `rank`.
- Packaging the install file works again: the after-translation presets no longer carry one PC's paths, which the package leak check refuses.
- Backup folder names refuse a trailing line break, and the project view lists only real, non-empty file-name spellings.
- New Undo commands: `issues undo <folder> N --event ID` (history-based; issues.v1 `event_id`), `models locale-undo ID` (journal `locale_undo.json`, 20 entries), `bad_translations --undo ID --project P` (purge journal under the cache's `bad_translations_undo/`, bad-translations.v1 `undo_id`).
- Whole-file undo runs for `projconf change --op add-resources` (new, newline-separated, all or nothing), the issue fix-all apply (project files plus the tool's settings copy), `plural_forms --apply` (`backup_run`) and `catalog_check --init-baseline` (`action.backup_run`, new `--backup-root`); `set --remove` now answers `--json` with its backup run.
- `keyscan remove --json` prints one result document with `backup_run`, and its run backup is recorded as a whole-file run, so `restore --run ID --apply` puts the language files back byte for byte; `engines blobs` adds `--unignore PATH` and `--undo-use USED PREVIOUS`, and `--use` answers with `previous` and `changed`.
- The extension's fake test page no longer lets one failed element comparison grow past 15 GB (its back links are hidden from assert's message), drops the focus of a moved element as a browser does, and the screen host leaves a focus a tab gave back during its redraw.
- The .vsix now ships the compiled `out/src/git` folder (Finish and the automatic commit), `package.nls.fr.json` and the flag pictures' MIT notice, and the package check accepts the Windows and Python install folders the bundled tool names while the contacts source path in `garble.py` is written as a project name, so the 0.5.0 package step no longer stops.
- Release test fixes: the kept run preview file moves to `hub/translate/preview_store.py` so the module that imports the catalog adapters writes no file, the after-run records join the source scan's list of non-catalog writers, and four tests catch up with intended behavior (projects start excluded from unnamed scans, `variants --json` is a real run with Undo, `catalog_check --init-baseline` names `backup_run` and now backs up into the test's temp folder, `bad_translations --project` reads `--undo`).
- Extension release test fixes: the Problems Undo loops state the stepped context where their runs are, and three tests catch up with intended behavior (Fix Plural Texts writes on one click with Undo, the apply result carries its backup run, Setup > Projects is a deep-linkable tab); a bug report records that focused runs miss sibling test files and source-scanning guards.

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
- `engines blobs` gains `--model TAG`, `--leftovers`, `--replace` and `--close-pid PID` for one listed folder (`hub.engines.store_models`); the scan's store rows carry `models` with `only_here`, and results carry `reason`, `holders`, `remaining_models` and `remaining_bytes` (docs/CLI_REFERENCE.md).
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

---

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

## [0.2.2] - 2026-11-30

This release makes the extension start again after 0.2.1 and fixes text counting on a fresh setup, the Flutter text list for apps that keep their files in lib/l10n, and failed checks that filled the Reports tab. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-2)

### Fixed

- Fixed 0.2.1 not starting ("Cannot find module './siblings/capture'"): the compiled `siblings`
  folder (`out/src/siblings`) was left out of the install file. Packaging now also checks that every
  module the code loads is in the install file, and starts the built install file once in a separate
  VS Code window with its own profile, refusing it when it does not activate or a tab does not open.
- Fixed Run > Translate saying "The texts to translate could not be counted" on a fresh setup with no
  model chosen. The texts are counted, the engine checklist says "No model is chosen", and its button
  Choose a Model opens Setup > Engines.
- Fixed the Flutter text list on Run > Translate, and `manifest` ("no app_*.arb files with strings in
  l10n"), failing for a Flutter app whose `l10n.yaml` names `arb-dir: lib/l10n`: the folder and
  English file now come from `l10n.yaml`. Without `--arb-dir` and `--template`, `manifest` reads them
  from `l10n.yaml` when `assets/l10n` holds no ARB files (the contacts layout is unchanged).
- Fixed a failing check running again on every tab switch and writing a new log into the project's
  `reports` folder each time, filling Audit > Reports. A check now reruns only when one of its own
  files changes, on Refresh, or a few minutes after it failed, and the same failure keeps one log.
- Fixed Setup > Settings telling an installed copy to run `python scripts/translate.py models table`,
  a path it does not have. "No model selected" now has a Choose a Model button that opens Setup >
  Engines.
- Fixed the no-model refusal naming `translate.py models select`, which does not exist; it now names
  `translate.py models choose <model> --version <tag>`.
- Fixed `qwen_status` stopping with UnicodeEncodeError when its output is piped on Windows.

### Updated

- Changed `run --dry-run --json` to count the strings of a language with no model chosen (model
  `null`) and name those languages in the new `no_model` field, instead of refusing the whole count.
  A real run still refuses. The MCP `estimate_run` tool gives the same count.

### Internal

- Added two guards to `build.py package`, so `publish.py` stops before any upload when either fails:
  every relative `require` in the built .vsix must resolve inside it, and the .vsix is installed into
  a throwaway VS Code profile (temporary `--user-data-dir` and `--extensions-dir`), started once and
  refused when it does not activate, a command it lists is not registered, or a screen tab does not
  open. `publish.py` preflight now needs VS Code's `code` command on PATH.

---

## [0.2.1] - 2026-11-30

The first Marketplace release: a user README with screenshots, Allow Changes before any write, model license reading, clearer unused-text lists, more accurate project settings notes, findings with their file and line, and a rating request. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-1)

### Added

- Ready for the VS Code Marketplace and Open VSX: a README for users (features, requirements,
  getting started, settings), a current description, categories and keywords, and links to the
  source and issue tracker. Developer notes moved to `DEVELOPMENT.md`, which is not packaged.
- Added four screenshots to the README (Audit overview, Problems, Translate running, Setup), taken
  from test data.
- Added Read Model Licenses to Setup > Engines, shown once a model is downloaded. It reads the files
  on this PC and says how many models were recorded and how many need a person to read the license
  (`models learn --json` on the command line).
- Added a store rating request: a notification after the 2nd successful run, with Rate on Marketplace,
  Rate on Open VSX, Not now and Don’t ask again. Not now, or closing it, brings it back 10 successful
  runs later; the other three end it for good. Failed and stopped runs, automatic checks and the
  backup preview a screen reads by itself do not count.
- Added the file and line of each finding to `health --json` (problems, unused texts, extra keys) and
  `catalog_check --format json`, found by the reader of each translation file; the line is null when
  the text is not in the file. The first check after updating reads every file once.

### Fixed

- Fixed Audit > Overview saying "1 safe fixes written" when one fix went in and others were refused.
- Fixed Audit > Overview and Run > Translate offering buttons that were then refused for a project
  whose changes are not approved yet. Both now show Allow Changes in the headline (it asks inline
  first) and leave out the buttons that would write the project until it is allowed. Previews, links,
  exports and removing bad saved translations stay. A project the tool never changes says so.
- Fixed translate.json and the "Open finding" agent tool opening the wrong line for some texts (an
  ARB text named first in a description, a nested name used twice, a name written with escapes). The
  line now comes from the project check; without one, the file opens at the top and says so, and a
  language file that does not exist yet is reported as such.
- Fixed extensions that ship only `package.nls.json` (a failing build) showing no missing languages.
  Overview now lists the manifest when the settings leave it out, with an Add to Settings button
  (`projconf change --op add-resource`), and Translate (`run`) creates the missing
  `package.nls.<language>.json` files with their first checked translation; its confirm bar says how
  many new files are made, and `--dry-run` lists them. The manifest is kept with every project
  language, also in an `extension/` subfolder.
- Fixed Overview's project settings notes and `doctor` reporting comments, printed hints, country data
  files, generated and minified files as problems (thousands of false locale-list notes on large
  apps), and missing some real ones: an Ollama start or model download through a variable,
  untranslated VS Code message text written on the line after its call, and checks run through
  another script.
- Fixed more `doctor` settings notes: a menu default that starts a translation is now found when a
  helper picks the default or a local wrapper runs the translation, and Chinese that falls back to
  Simplified through code logic (a Traditional check that misses a region, or matching by language
  only) is now reported. No longer reported: `num_ctx` for OpenAI-style addresses, multi-line
  command-line defaults, test fixture files, and lists of a service's or group's languages that are
  not copies of the project's language list.
- Fixed Audit > Problems listing texts the code may still read among the unused texts. They now have
  their own group, "Maybe still used", after "Unused texts". Each row shows a "Maybe used" badge, says
  why in plain words (a name the app builds while it runs, the name still in the code, or a check that
  found too little to trust) and what to do next, and links to the place to check when there is one.
  These rows never offer Remove, and the unused group's count and the Unused chip leave them out.
  Results from an older tool version have no reason, so their rows show the built-name reason.
- Fixed projects with only English never showing their unused texts (`health` skipped the scan).
  Overview's Only English card now counts them, names the texts that may still be read apart, and has
  Show Unused Texts; Problems lists them instead of the "Only English so far" card, and `health` gives
  them in `--json` (the uncertain ones apart and not counted) and in the text summary, each with its
  English file and line. With no other language there is no Remove button: each row opens the text in
  the English file to delete it by hand. That state still writes nothing, and `keyscan remove` there
  changes no file.
- Fixed Overview showing no project settings notes for a project with no translation files, only
  English, or a file that does not load. The notes now appear under those cards and under the failure
  card, with the worst note's color, border and icon and what to do next.
- Fixed `health` reporting `repairs: StopIteration` and offering no fixes when one language file
  serves several English files (`html_tm`); repeated rows of one text now all offer the fix.
- Fixed the screens and notifications showing raw command output (error lines, system messages). A
  failed run, check, comparison read, online lookup or report now says one fixed sentence; the raw
  text goes to the log file or the extension log.

### Updated

- Changed Test Drive Speed on Setup > Settings to check the folders first and ask before it writes,
  naming the test file size, the number of folders and any folder it skips. It now also says when a
  test file may be left behind. `profile_storage --dry-run` accepts `--json` (the test size and the
  skipped folders).

### Internal

- Fixed `build.py package` refusing the extension package over a drive path in a code comment in
  `pc_profile/model_store.py`; the comment now uses an accepted example path.
- Fixed the no-language-lists-in-code test flagging the shell/PowerShell file families and the
  Traditional Chinese region list in the settings check; both are allowed with their reasons.
- Added `scripts/publish.py`, the extension release ported from the saropa_lints release script:
  preflight (tools, Marketplace, Open VSX and GitHub sign-ins, clean `main`, free tag), `build.py
  full`, version and changelog headings, `build.py package`, VS Code Marketplace, Open VSX, commit,
  tag and GitHub release. `dry-run` (the default without a console) writes and uploads nothing;
  `full` runs without questions. Progress shows done of total, the start time and the elapsed time.
  A missing sign-in stops the run before any change, and token values are never printed.

---

## [0.2.0] - 2026-11-30

AI agents can now work with your projects within limits you set, and the VS Code extension has new Setup, Audit and Run screens.

### Added

- Added `translate.py mcp`, a server that lets AI agents (Claude Code, Claude desktop, VS Code agents, Codex, Cursor) read, preview and act on your projects, plus a Claude Code plugin and VS Code agent tools.
- Added the setting `shared.agents.access` (per project `settings.agents`): `off`, `read`, `ask`, `user_directed` (default) or `unattended`, which needs `max_strings`, `max_gpu_hours` and `window`. Agents never overwrite approved, protected or blocked strings.
- Under `ask`, agent requests wait for you to approve or reject them, on the dashboard's Jobs page or with "Saropa Translate: Review agent proposals".
- Added an optional Get Started walkthrough in the Run menu.
- Added to the screens: running Review across every project, restoring from a backup, and "Fails a newer check".
- Added Saropa Suite integration: an extension API, deep-link commands, links with the other Saropa extensions, and Audit > Problems entries for text that Saropa Lints finds written in code.
- The extension writes `.saropa/diagnostics/translate.json` after each project check; turn it off with `saropaTranslate.writeEnvelope`.
- Added `API.md`, describing the command line and local API.
- Added the commands `translate.py health`, `repair`, `render`, `lookup`, `projconf`, `guard`, `restore`, `engines` and `levels preview`, and `--all-projects` for `levels`.
- Added JSON output and progress lines to more commands.
- Added `translate.py findings qa-close` and more configuration checks.
- Engine keys can optionally come from `SAROPA_TRANSLATE_KEY_<ENGINE>` environment variables (setting `shared.keys_from_env`, off by default).

### Fixed

- Fixed the unused-text check reporting texts the code still uses, which "Remove Unused Text" would delete. Uncertain texts are now listed as "Maybe still used" and are never offered for removal.
- Fixed writes into read-only projects and into projects whose changes you had not approved, including logs and exports.
- Fixed setup advice that could lose data by moving or deleting a model store still in use, a program folder or a source project.
- Fixed `health --doctor` skipping the project settings check for some projects.
- Fixed an open editor blocking every background job.
- Fixed the background service misreading processor load, missing other programs' graphics memory use, and stopping with an error during a fullscreen app.
- Fixed errors and aborted runs when another program held the translation cache file open.
- Fixed "It's Fine" problems coming back at the next check.
- Fixed Review actions on the open folder being refused.
- Fixed commands such as `redo attention` refusing a project that `health` had found.

### Updated

- The VS Code extension now requires VS Code 1.101 or later.
- Rebuilt the VS Code extension's screens (Setup, Audit, Run), with status colors, notifications, live plural previews and a hover in Dart and TypeScript that shows every language of a text.
- Suspicious short label warnings are now one group that you can mark as fine or dismiss (also `translate.py findings accept|unaccept`).
- Prompts now give written ordinal forms (such as French `1er`) for more languages.
- Translation features are now on: job controls, setup check and Run Comparison are offered. A model run starts only from your click.
- Removed the old extension pages and the dashboard panel inside VS Code; `Open dashboard` and `Show findings` now open the new screens.
- Removed the settings `saropaTranslate.setup.onlyMissing` and `saropaTranslate.audit.openProblems`.
- The old check scripts (`verify_locales`, `check_locale_garbage`, `bad_translations`, `coverage_report`, `semantic_check`) now take a project folder instead of `SAROPA_TRANSLATE_TARGET`.
- The install file now includes the Python tool.
- Inline confirm buttons in the extension now replace typing "yes".
- One wording for letting the tool write a project's files: "Allow Changes" and "Stop Allowing Changes".
- The project check now reports more warnings, including extra keys missing from English, and runs faster.
- `translate.py daemon signals` now says whether a job could start and what blocks it; a job also waits when running programs cannot be read.
- `translate.py engines status` and `engines online` now show more version details; checking online for newer models is now on by default (`setup.onlineModelCheck`).
- Improved the screens' layout, wording and High Contrast display.

### Internal

- If you run the extension from a source checkout, run `npm ci --prefix extension` once, or it may fail to compile.

---

## [0.1.0] - 2026-11-29

The first build of the translation hub: translate with a local model, check and repair translation files, and review results.

### Added

- Added the translation hub, run through `translate.py` (menu or commands), with translation tools ported from saropa_lints. Model and machine translation runs need your go-ahead each time.
- Added project setup: `translate.py projects add|list|approve|revoke`, an optional `.saropa-translate/config.yaml` per project, and `settings show|set|history`. The tool writes only into projects you approve.
- Added support for ARB, VS Code, web and static JSON, translation memory HTML and TypeScript registry catalogs; unchanged entries keep their exact formatting.
- Added translation through a local Ollama model (`translate.py translate`, with `--dry-run`), using project glossaries. Strings that keep failing are set aside for review.
- Added validation that rejects damaged values (placeholders, plurals, markup, leaked prompts, wrong script) and notes minor fluency issues.
- Writes are backed up and recorded, and never overwrite protected or approved values with machine output; set values by hand with `translate.py set`.
- Added read-only checks: `audit` (with `--fail-on new`), `scan`, `findings list`, `findings qa`, `doctor --config` and reports in Markdown, CSV, JSON and HTML (`report`).
- Added `catalog_check` to block new problems against a baseline, including staged files, with `--fail-on-missing`, `--fail-on-orphans` and the `english_only` setting.
- Added quality levels per string (`translate.py levels`): approve, reject, block, queue and detect outdated translations.
- Added `translate.py redo` to find, preview, redo, compare, keep or restore translations made by older engines, and `status progress` for progress history.
- Added the unused and missing key scan (`translate.py keyscan scan|remove`).
- Added rule-made English variants (en-GB, en-AU, en-NZ, en-IE, en-CA) with `translate.py variants`, without a model.
- Added `translate.py import_overrides` for manual override files and `translate.py manifest` for ARB manifests.
- Added a background service for queued and overnight jobs that waits while the PC is busy, with a live local dashboard (`translate.py daemon`).
- Added dashboard pages for results, findings, settings, models, jobs and setup, in light, dark and high contrast themes.
- Added the VS Code extension's first private build, a `.vsix` install file made by `build.py package`, read only: dashboard and findings pages built from the newest audit of a saropa_translate checkout, chosen with a folder picker (an unset or wrong folder is reported). Its translation commands (job controls, setup check and fixes, notifications and the live dashboard) were built but turned off, and were turned on in 0.2.0.
- Added a setup check (`translate.py setup check|fix`, `pc_profile`) that can install or fix prerequisites only after you confirm, and `profile_storage` to choose drives.
- Added encrypted API key storage on Windows (`translate.py keys`); keys are redacted from logs and reports, and cloud engines are off per project unless `allow_cloud_engines` is set.
- Added model licenses, measured quality and per-language model choice (`translate.py models`).
- Added a shared translation memory client and its settings.
- Added model benchmarks (`translate.py bench_run`, `bench_report`, `bench_blind_export`, `bench_rescore`).
- Added translated interface text support for the tool itself, with English fallback.

### Fixed

- Fixed the `translate.py` menu showing an API key typed into its arguments in clear text.
- Fixed `bad_translations.py --purge` replacing the only good cache backup with a damaged cache.
- Fixed the upgrade mode reusing old NLLB and Google translations instead of re-translating them.

### Updated

- A translation cache or provenance file that cannot be read now stops with an error instead of being treated as empty and overwritten.
- A translation that loses or renames a placeholder is now rejected and the English kept.
- Stricter validation can show existing values as failed, and `catalog_check` fails on new problems outside the baseline.
- `catalog_check` now fails on a key defined by two TypeScript registry files of one bundle.
- `scripts/` now has two entry points: `translate.py` for translation tools and `build.py` for build, checks and tests. Former separate scripts are now `translate.py` commands.

### Internal

- Fixed a security alert (GHSA-g3hv-75wg-m249) in an extension development dependency.
