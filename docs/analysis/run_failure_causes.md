# Run failure causes

The catalog of why a run or check fails, and what each screen says. Unlike other files here, it is kept current: `hub/tests/test_causes.py` fails when a code is missing from it.

- Codes: `scripts/.shared/hub/causes.py` (the one classifier). Wire form: `docs/contracts/saropa-progress.md`.
- Words and fix: `extension/src/causes.ts` (the one wording module).

## How a screen shows a cause

- Known cause: one sentence for what happened, one for the fix, and a button where a screen or file helps.
- A button that would open the tab it is on is left out; the fix sentence says what to press.
- "Then try again." closes most fix sentences below and is left out of the table.
- Unknown cause: the tool's own error line, cleaned to one line, then the fix. Open Log is the backup.

## Ollama and models

| Code | Trigger | Message | Fix | Button |
|---|---|---|---|---|
| `ollama_not_installed` | Server silent and no Ollama program found | Ollama is not installed on this PC. | Install it on Setup > Engine. | Open Engine |
| `ollama_not_running` | Server does not answer | Ollama is not running. | Start Ollama. | Start Ollama (starts it in place; Open Engine on a PC with no start command; on the Engine tab the Fix reads "Start Ollama from the Ollama step on this tab.") |
| `ollama_no_answer` | Ollama was started and did not answer within the start's checks | Ollama was started but did not answer. | Start it from its app, then press Start Ollama again. | Start Ollama |
| `ollama_timeout` | Server answers too slowly | Ollama did not answer in time. | Quit Ollama and start it again. | Open Engine |
| `ollama_server_error` | Server error 500 or above | Ollama failed while it was working. | Quit Ollama and start it again. | Open Engine |
| `ollama_error` | Any other refused request | Ollama refused the request: {detail} | Check the model on Setup > Engine. | Open Engine |
| `ollama_too_old` | Ollama refused a model that needs a newer Ollama (`causes.is_version_refusal`: "model requires ollama version X or newer", the registry's 412 "requires a newer version of Ollama"); sent by `engines pull` and the old pipeline's automatic pull | Ollama is too old for this model: {detail} | Update Ollama, then download again. On Setup > Engine the error's card looks up the newest Ollama itself and offers Update Ollama there. | Open Engine (none on Setup > Engine) |
| `out_of_memory` | Server error that names memory | Memory ran out while the model was working. | Close apps that use the graphics card, or choose a smaller model. | Open Engine |
| `vram` | Load refused: too little free graphics memory | {model} was not loaded: too little free graphics memory. | Free {short} MB or more: close {apps}. | none |
| `vram_unknown` | Free graphics memory cannot be read | {model} was not loaded: free graphics memory could not be read. | Restart the PC, or reinstall the NVIDIA driver. | none |
| `not_pulled` | Model not downloaded | {model} is not downloaded. | Download it on Setup > Engine. | Open Engine |
| `not_resident` | Loaded model spilled off the graphics card | {model} needs {need} GB of graphics memory; the card had room for {free} GB. Without numbers: {model} did not fit fully on the graphics card. | Free {short} MB or more: close apps that use the graphics card, such as browsers. | none |
| `load_failed` | Any other load refusal | Ollama could not load {model}. | Quit Ollama and start it again. | Open Engine |
| `ram` | llama.cpp model refused: too little free system memory (`NotEnoughRam`; facts `need_bytes`, `free_bytes`, `quant`, `apps` when readable, `smaller`, `smaller_need_bytes`, `smaller_download_gb`, `smaller_downloaded`) | {model} ({quant}) needs {need} GB of free memory; {free} GB is free. | Free {short} GB: close {apps}; or choose the smaller size {smaller}, which needs {smaller_need} GB. | Open Engine (where the size is chosen) |
| `llamacpp_missing` | llama.cpp is not installed, or older than the model needs (`ServerMissing`) | {model} needs llama.cpp build {min} or newer. | Install or update llama.cpp on Setup > Engine. | Open Engine |
| `llamacpp_no_fit` | No size of the llama.cpp model fits this PC's card and memory (`NoQuantFits`) | No size of {model} fits this PC. | Choose a model that fits on Setup > Engine. | Open Engine |
| `no_model` | Planner: no model chosen for a language | No model is chosen for a language. | Choose one on Setup > Engine. | Open Engine |

Run Again: after a run fails with `ollama_not_running` and an engine check begun after that failure finds Ollama running, the blocked card offers Run Again, which opens the run's usual confirmation again. A redo is first previewed again for the texts it has not yet redone, and the question names that count.

Meaning check: a refused connection is `ollama_not_running`. Any other failure on the way to the server (reset, closed without an answer, cut off, unreachable, timed out) is `ollama_not_running` only when a following version request also fails for a reason other than a timeout. An HTTP error status or a slow server is never reported as stopped.

## Permission

| Code | Trigger | Message | Fix | Button |
|---|---|---|---|---|
| `owner_go_missing` | Model run without the go-ahead | The run had no go-ahead, so no model started. | Press the button again and answer the question. | none |
| `agent_session` | Agent environment variables present | This window was started from an assistant session, so no model may start. | Close the editor and open it from the Start menu. | none |
| `changes_not_allowed` | Write not approved for the project | Changes to this project are not allowed yet. | Press Allow Changes on Setup > Settings. | Open Settings |
| `project_not_registered` | Write to a project the tool has no record of | This project is not set up for changes yet. | Press Allow Changes on Setup > Settings. | Open Settings |
| `project_protected` | Write to a protected folder | This project is protected and is never changed. | Open a different project folder to make changes. | Open Folder |
| `engine_not_allowed` | Online service refused for the project | Online services are not allowed for this project. | Allow them under Run > Translate, or choose a local model. | Open Translate |

## Project and files

| Code | Trigger | Message | Fix | Button |
|---|---|---|---|---|
| `project_not_found` | Project folder cannot be resolved | The project folder was not found. | Open the project folder in this window. | Open Folder |
| `project_settings_invalid` | Project settings or adapter settings invalid | The project's translation settings cannot be read: {detail} | Correct the settings file, or the settings on Setup > Settings. | Open File, else Open Settings |
| `file_unreadable` | Bad JSON, duplicate entry or bad encoding | {file} cannot be read: {detail} | Correct that file. | Open File |
| `duplicate_keys` | A JSON language file lists one key twice (`adapters.base.DuplicateKeysError`) | {file} lists the text {name} more than once. | Translate keeps one copy where the copies agree and removes texts whose copies differ, then translates them. Remove Duplicate Texts does it now. | Remove Duplicate Texts on Translate and Problems (`duplicate_keys --apply`, Undo), else Open File |
| `merge_conflict` | A JSON language file still holds git merge-conflict markers (`adapters.base.ConflictMarkersError`); that language is left out of the count and the run | {file} still holds git merge-conflict markers. | Resolve Conflict keeps one side of each conflict by rule and lists every text a person must choose. Then finish the git merge. | Resolve Conflict on Translate and Problems (`resolve_conflict --apply`, Undo), else Open File |
| `duplicate_keys_not_allowed` | A run could not fix a duplicate-key file before translating because the project's changes are not allowed (`adapters.base.DuplicateKeysLockedError`); that language is skipped | {file} lists the text {name} more than once. | Changes to this project are not allowed, so that language is skipped. Press Allow Changes on Setup > Settings, then translate again. | Open Settings |
| `duplicates_fixed` | A run, Repair or a helper job fixed a duplicate-key file before translating it, with a backup (notice; one per file, shown on its language with Undo) | Duplicates removed from {file}: {kept} kept once, {removed} removed. | The file before the change is kept as a backup. | Undo (on the language) |
| `placeholders_cleaned` | A translation run removed placeholders the English text no longer uses from ARB language files (text and `@key.placeholders` entry), at its start or its end, with one backup for the pass (notice; `hub.write.placeholder_cleanup`) | Placeholders the English text no longer uses were removed from {texts} texts in {files} translation files, so the app still builds. | The files before the change are kept as one backup. | Undo (on the first cleaned language) |
| `files_checked` | A translation run or Repair checked the project's JSON language files (valid UTF-8 and JSON, one object, no text listed twice) and, with the project's Format translation files switch on (default), rewrote the ones whose layout differs in the tool's one JSON layout, with one backup for the pass (notice; `hub.write.json_format`) | {count} translation files were formatted in the tool's one JSON layout. A file that fails the check is named with its reason: {file} fails the check: {detail} | The files before the change are kept as one backup. A failing file: Correct that place by hand, then check again on Problems. | Undo (on the first formatted language); Open File for a failing file |
| `locales_registered` | A translation run added new languages to the project's own language lists (Python tables, Dart list, Android and iOS declarations, Gradle filters) before translating, with one backup for the pass (notice; `hub.write.locale_register`) | Added {languages} to the project's own language lists before translating. | The files before the change are kept as one backup. | Undo |
| `rules_written` | After a translation run, the spelling and word rules wrote the regional files (notice; `hub.cli.run.rules_after`) | {written} regional texts written by rules. | The files before the change are kept as one backup. | Undo |
| `file_missing` | A needed file or folder is absent | {file} is missing. | Restore the file from version control or a backup. | none |
| `file_locked` | File held by a program or read-only | {file} is open in another program or write-protected. | Close the other program, or clear the file's read-only setting. | none |
| `source_unparsable` | An English text does not parse | An English text cannot be read: {detail} | Correct that English text in the project. | none |
| `resource_unknown` | `keyscan remove --resource`, `--item` or an entry of the `--items` list names no resource and no English file of the settings | The project's translation settings list no translation file or English file named {resource}. | Add the missing name or English file to the project's translation settings file. | Open File, else Open Settings |
| `unused_list_old` | `keyscan remove` names a text the scan no longer reports as unused, or that the catalog no longer holds | Not removed, because the check no longer reports these as unused: {keys}. | Check the project again at the top of this screen, then remove from the new list. | Check Again |
| `resource_not_scanned` | `keyscan remove` names texts of an English file that only resources with the key scan off (or with no scanner for their format) define, so no check can ever report them unused | Not removed, because {resource} is never checked for unused texts. | Turn on key_scan.enabled for it in the project's translation settings file, or delete the texts by hand. | Open File, else Open Settings |
| `resource_clash` | Two resources share one name, or a removal would rewrite a language file that is read in two formats | Nothing was removed: two entries in the project's translation settings clash: {detail} | In the project's translation settings file, give each entry its own name and each language file one format. | Open File, else Open Settings |

## This PC and the tool's data

| Code | Trigger | Message | Fix | Button |
|---|---|---|---|---|
| `disk_full` | No space left, anywhere in the error chain | The disk is full. | Free disk space. | none |
| `backup_failed` | Backup cannot be written | The backup could not be written: {detail} | Check free space and folder permissions. | Open Settings |
| `pc_memory` | Python ran out of memory | This PC ran out of memory. | Close other apps. | none |
| `python_package_missing` | Import of a package fails | A Python package is missing: {module}. | In a console, type: py -3 -m pip install {module} | none |
| `tool_settings_damaged` | The tool's saved settings do not read | Saropa's saved settings cannot be read: {detail} | Correct that file, or save the setting again on Setup > Settings. | Open File, else Open Settings |
| `tool_records_damaged` | A record or journal line does not read | A record saved by Saropa cannot be read: {detail} | Remove the damaged line from that file. | Open File |
| `helper_running` | Second background helper | Another background helper is already running. | Stop it where it was started. | none |
| `gpu_lock_held` | Another job (the Saropa Workspace extension, Contacts' old script, a second window) holds the machine-wide GPU lock file `saropa-workspace-locks/<name>.lock` in the temp folder (`hub.translate.gpu_lock`); refused before any model loads | {holder} is using the GPU, so the run did not start. | Wait for that job to finish, then press the button again. Nothing was written. | none |
| `key_unreadable` | Stored service key cannot be decrypted | The saved service key cannot be read. | Store the service key again on Setup > Engine. | Open Engine |
| `git_failed` | A git command fails | Git did not finish: {detail} | Check that Git is installed and the folder is a repository. | none |
| `network` | Online lookup unreachable | The online lookup could not be reached. | Check the internet connection. | none |

## How a translation run ended

| Code | Trigger | Message | Fix | Button |
|---|---|---|---|---|
| `run_stopped` | Run stopped early for another reason | The run stopped early: {detail} | Press the button again to finish. Texts already written are kept. | none |
| `values_restored` | Written texts fail the final check | Some written texts failed the final check and were put back. | Open the log to see which, then translate them again. | Open Review |
| `writes_refused` | Nothing written: every write refused | Every new text was refused before writing: {detail} | Clear the reason given. | Open Review |
| `all_held` | Nothing written: every text held back | Every new text was held back by checks. | Review them under Run > Review. | Open Review |
| `canceled` | Stop pressed, or Ctrl+C | Stopped. | Press the button again to continue. Texts already written are kept. | none |
| `plural_number_held` | Texts not sent again: their same request already put a fixed number in a plural form shown for other numbers | {count} texts were not sent again: the model put a fixed number in a plural form shown for other numbers too. | Each one is listed under Problems: edit it by hand, or translate it again. | Open Problems |
| `plural_singular_held` | Texts not sent again: their answer used the same words for a plural `one` (or `zero`, `two`) form as for `other`, over an older text with words of its own, so the write kept the older text (`parking.HOLD_SINGULAR_KEPT`) | {count} texts kept their older wording: the new texts used the same words for one item as for many. | Each one is listed under Problems: save the new text there if its words are right. | Open Problems |
| `repeated_words_held` | Texts not sent again: their answer repeated words the English does not, so the write kept the older text (`parking.HOLD_REPEAT`; the new checks `loop.echo` and `loop.run`) | {count} texts were not saved: the model repeated words that the English does not. | Each one is listed under Problems: write it by hand, or use Accept as Is there if it is right. | Open Problems |
| `second_tries_held` | Texts not sent again: the first answer failed a check and so did every second try (`hub.translate.second_tries`) | {count} texts could not be translated after several tries. | Each one is listed under Problems: write it by hand, or use Export for AI on Status. | Open Problems |
| `second_tries` | A translation run finished well and asked again, in another way, for texts a check had held back (`tried`, `closed`; notice of a run that ended well, never a failure cause) | {tried} texts held back by checks were tried again, {closed} now translated. | The others are listed under Problems. (All closed: Nothing more is needed for them.) | Open Problems when some are left |
| `holding_damaged` | The file that holds translated texts until they are saved cannot be read (`holding_store.HoldingError`; sent by `run` before any model starts and by `holding`) | Nothing was translated: the file that holds translated texts until they are saved cannot be read. | Press Set Aside and Start Fresh on Translate, then translate again. | Open Translate |
| `languages_skipped` | A run, its count, Repair or the level list left out languages whose file cannot be read and did the rest (notice of a run that ended well) | Not translated: {languages}. Its translation file cannot be read. | {file} lists a text more than once. Remove the duplicates, then translate again. (Other errors: Correct {file}: {detail} Then translate again. A language the project's own lists do not name and the tool could not add, reason `locale_not_registered`: Not translated yet: {languages}. The tool cannot add new languages to the language list in {file}. Press Fix and Translate on Translate.) | Remove Duplicate Texts for a duplicate, Fix and Translate for a language list, else Open File |
| `run_paused` | Pause or Pause After This Language pressed (`run --pause-file`; the file's first line `after-language` waits for the language under way to finish) | Paused. {written} texts written so far are kept. | Press Resume to go on. | Resume (in the run bar) |
| `run_tally` | A translation run or redo finished well or paused: one line per language with `locale`, `written`, `held`, `failed` (never a failure cause; a paused part sends its own and the extension adds the parts; each progress line of a finished text also carries its `outcome`, so a part the editor cut off still counts) | {locale}: {written} translated, {held} held back, {failed} failed. The finish notification says "Translation finished: {count} texts translated." from the written counts, and Show Details lists each language. | Held back: listed on Problems for that language when still missing or held. Failed: the reason is in the run's log. | Open Problems (held); Show Details rows open Problems or the run's log |
| `run_cleanup` | A translation run finished well and ended with its clean-up (hub `run.clean_up_after`): the safe rule fixes in its languages (`fixed`, `backup`), then the failed-translations report saved as the hand-over file (`left`, `file`: full path); `detail` when a step did not finish (notice of a run that ended well, never a failure cause) | {fixed} broken texts were fixed by rule after the run. {left} texts still fail. They are listed in the hand-over file: {file} | Give that file to an AI or a person to fix. | Copy Path (the file's full path; the finish notification carries it too) |
| `none_included` | `scan` with every registered project excluded (exit 0) | Nothing was checked: every project has Background runs set to Off. | Set Background runs to On for a project on Setup > Projects. Then try again. | Open Projects |
| `none_registered` | `scan` with no registered project (exit 0) | Nothing was checked: no project is registered. | Open a project folder and press Allow Changes on Setup > Settings. Then try again. | Open Settings |
| `unknown` | Any other error | The run did not finish: {detail} | Press the button again. If it fails again, open the log. | Open Log |

## Found by the extension itself

The tool sends no code for these; the child process never reports.

| Code | Trigger | Message | Fix | Button |
|---|---|---|---|---|
| `python_missing` | Python cannot be started | Python could not be started. | Check Python on Setup > Settings. | Open Settings |
| `tool_missing` | Tool files absent | The Saropa Translate tool files are not on this PC. | Reinstall the Saropa Translate extension. | none |
| `timeout` | The run passed its time limit | The run passed its time limit and was stopped. | Press the button again. | none |
| `ended_outside` | Process ended with no exit code | The run was ended from outside before it finished. | Press the button again. Texts already written are kept. | none |

A second run on a busy screen, a switched-off feature and a stopped background helper keep their existing sentences and fixes.

## Where causes were found

Past logs under `reports/` showed: an approval refused in an assistant session, invalid JSON in an extension string file, a duplicate entry in a screen string file, a code error (`TypeError`), and graphics memory refusals. The rest comes from the error types in `scripts/.shared/hub/`.
