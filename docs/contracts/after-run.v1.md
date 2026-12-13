# after-run.v1: `after_run <folder> ...`

The project's own steps after a translation run (UI plan 9.6, work item 18). Read by Setup > Languages, section "After translation finishes". Code: `scripts/.shared/hub/after_run/`, `scripts/.shared/hub/cli/after_run.py`.

The extension reads `list` and `presets` in its check kind `after_run` (`extension/src/checks/kinds/afterRun.ts`), and runs `run-auto` every time a run it started (Translate, Review, a write from Problems or Overview) ends well and changed translation files, without reading `list` first: at once (`--when written`) when the project's automatic commit after review is off; when it is on, `--when before_commit` at once, holding the commit until it ends (a failed step stops the commit), and the rest after the commit (a failed commit or push stops them). `enable`, `auto STEP on` and `run` carry the click signal only from the owner's click on the page (`extension/src/pageGate.ts`); `run-auto` never does. An empty answer leaves no run bar, log or notice.

## Where steps come from

The project's settings list them in `after_run` (added with `projconf <folder> change --op add-after-step`):

```json
{"after_run": [{"name": "Upload translations", "command": ["python", "scripts/upload.py"],
                "irreversible": true, "note": "Uploads to the server.", "exit_codes": {"2": "lock held"}}]}
```

`command` is a list of arguments (run without a shell) or one command line (PowerShell on Windows, `/bin/sh` elsewhere). PowerShell gets the command line unchanged plus one tool line after it that exits with the failed program's own exit code (plain `-Command` ends with 1 for any failure, which hid `exit_codes`). Every step runs in the project folder, with no console input, without the owner go-ahead, the click signal, `SAROPA_TRANSLATE_TARGET` or `SAROPA_I18N_MACHINE_TRANSLATE`.

Limits: a step still running after 3 hours is stopped with every process it started (`taskkill /T` on Windows, its process group elsewhere) and reads as failed; Ctrl+C at a console stops the whole tree too. An output line is read in pieces of at most 64 KB; a log keeps at most 50 MB (the output past it is still streamed, and the log says where it stopped).

## Consent

- A settings file is not the owner's consent. A step runs only after `enable` on this PC. The record (`<data>/after_run/enabled.json`) keeps a digest of the command, the folder and the irreversible mark; a change to any of them shows the step as `changed`, and it needs `enable` again.
- `enable`, `auto STEP on` and `run` need the confirm click (`SAROPA_TRANSLATE_CLICK=confirmed`) or a typed yes at a console. An agent session is always refused, `run-auto` included. A child the extension starts from the owner's click on Allow Step, Turn On, Run Now or Use This Python has the agent-session markers VS Code inherited removed (the Allow Changes rule, `extension/src/pageGate.ts`), so the owner's click works in a VS Code started from an agent's terminal; `run-auto` keeps them.
- A step with `irreversible: true` (it uploads or cannot be undone) also needs `--confirm-irreversible` for `run` and for `auto STEP on`. Without it the refusal is `after_run.refused.needs_confirm`: the screen shows the step's `note` in an inline confirm, then runs again with the flag.
- "Run automatically" is off by default and kept per PC. `run-auto` runs those steps in settings order. A failed step, or one changed since it was turned on, stops the steps after it.
- When nothing is set to run automatically for the moment asked (`--when`), `run-auto` exits 0 with empty `runs`, `refused` and `skipped`, before the agent check and without taking the folder lock. A caller may therefore run `run-auto --when before` before every translation run without reading `list` first; only unreadable settings refuse it (`after_run.refused.unreadable`).
- Agent sessions: the agent-session markers (`target_paths.AGENT_ENV_NAMES`, `CLAUDE_CODE_*`) refuse `enable`, `auto STEP on`, `run`, `python STEP PATH` and a non-empty `run-auto`. The tool cannot tell an owner's click from an agent that sets the click signal, so the markers decide; the extension removes the markers VS Code inherited only from a child started by the owner's confirm click (as for `projects approve`), never from a terminal or an agent.

## `list`, `enable`, `disable`, `auto` (always JSON; exit 0, or 1 when refused or unreadable)

```json
{"schema": "after-run-steps.v1", "project": "contacts", "error": null, "approved": true,
 "log_folder": "D:\\src\\contacts\\reports\\after_run",
 "steps": [{"name": "Upload translations", "command": "python scripts/upload.py", "irreversible": true,
            "note": "Uploads to the server.", "exit_codes": {"2": "lock held"},
            "enabled": true, "changed": false, "auto": false,
            "last": {"name": "Upload translations", "status": "done", "exit_code": 0, "result": "Done",
                     "started": "2026-12-04T15:02:10-05:00", "finished": "2026-12-04T15:03:01-05:00",
                     "seconds": 51.2, "log": "D:\\src\\contacts\\reports\\after_run\\20261204-150210_Upload_translations.log"}}],
 "applied": false, "refused": []}
```

`error`: null, or `{reason_key, reason, detail?}` (`after_run.refused.unreadable` with the settings problem in `detail`, or `after_run.refused.damaged_record`). `last`: null until the step has run on this PC. `log_folder`: the project's `reports/after_run` when the project allows changes, else the tool's data folder.

## `run STEP`, `run-auto` (with `--json`; exit 0 when every step that ran finished with 0)

```json
{"schema": "after-run-result.v1", "project": "contacts",
 "runs": [{"name": "...", "status": "done", "exit_code": 0, "result": "Done", "started": "...",
           "finished": "...", "seconds": 1.4, "log": "...", "tail": ["last output lines"]}],
 "refused": [], "skipped": [{"name": "...", "reason_key": "after_run.skipped.after_failure", "reason": "..."}]}
```

`status`: `done`, `failed` or `not_started` (the program could not start). `result` is the exit result in plain words: the step's own `exit_codes` meaning when it has one, else "Done" or "Failed with exit code N". `tail` holds the last 200 output lines; the whole output is in `log`. While a step runs, its output lines go to stderr (with `--json`) and `run-auto` sends one progress line per step (contract C-A). Two runs in one folder never overlap: the second is refused with `after_run.refused.busy`. The folder's lock names the holder's process id and start time; a lock whose process no longer runs (a crash, a closed window) is taken over at once, and any lock older than 6 hours too. `run-auto` with nothing set to run at that moment answers at once with empty `runs`, `refused` and `skipped`, without taking the lock, so it never refuses a translation run as busy. The extension asks it after every write of translations.

Refusal ids: `after_run.refused.agent`, `no_consent`, `not_enabled`, `changed`, `needs_confirm`, `unknown_step`, `protected`, `busy`, `unreadable`, `damaged_record`, `manual_only`, `not_script`, `not_python`. Each text says what to do.

## `app-files`, `app-files-link SET PATTERN|none|auto` (with `--json`; exit 0, or 1 when refused or unreadable)

Which files the app reads, and whether they hold the same texts as the translation files. Writes nothing to the project.

```json
{"schema": "app-files.v1", "folder": "...", "error": null,
 "sets": [{"resource": "app_2", "translation": "lib/l10n/app_{file_tag}.arb"}],
 "links": [{"resource": "app_2", "app": "assets/l10n/app_{file_tag}.arb", "how": "found", "options": ["..."],
            "translation": "lib/l10n/app_{file_tag}.arb", "pending": 3, "error": null,
            "languages": [{"locale": "de", "pending": 3, "app_missing": false, "unreadable": null, "file": null,
                           "texts": [{"key": "...", "english": "...", "translation": "...", "app": "..."}], "more": 0}]}],
 "pending": 3}
```

Detection: a folder in the project (not one the tool writes, not `tmp`/`temp`) whose files are named like a translation set's files for its languages and hold the same text in at least half of the shared texts. `how`: `found` (one such folder, kept), `chosen` (picked with `app-files-link`), `default` (several; the closest is used until one is picked; not kept). `app: null` with `how: chosen` means the owner said the app reads the translation files themselves. Comparison is by text content per language, never by file times; `texts` lists at most 20 per language, `more` counts the rest. A language whose file cannot be read has `unreadable` (the reason) and `file` (that file's project path). A set that cannot be compared at all (unreadable English, settings the adapter refuses) has `error: {detail, file}` on its link (`file` null when unknown), else null; the other sets are still compared.

`app-files-link SET PATTERN` keeps a project-relative pattern containing `{file_tag}` (refused with `after_run.refused.bad_pattern` otherwise, `after_run.refused.unknown_set` for an unknown set, `after_run.refused.own_folder` for a folder that holds translation files); `none` keeps "no copy"; `auto` forgets the choice. Record: `<hub>/after_run/app_files.json` (`app-files-link.v1`, keyed by folder); per-language comparison cache: `<hub>/after_run/app_files_cache.json`.

## `presets` (always JSON)

`{"schema": "after-run-presets.v1", "presets": [{"id": "saropa_contacts_upload", "name", "suggested", "steps": [...], "about": {"<step name>": "one plain sentence"}}]}`; `about` is kept beside the steps (a step is written verbatim into the project's settings) and Setup > After Translating shows it as the step's sentence.

## Project scripts (work item 18b)

A step may name a Python file in the project instead of a command. The Python that runs it is chosen on this PC, never in the settings (an install folder differs per PC):

```json
{"after_run": [{"name": "Check keys", "script": "tools/check_keys.py", "args": ["--strict"], "cwd": "tools",
                "requires_python": ">=3.10", "when": "check"}]}
```

- `script`: a `.py` file inside the project (no drive, no leading slash, no `..`); never together with `command`. `args`: a list of text, one line each; only with `script`. Runs as `<python> -u <script> <args>`, without a shell.
- `cwd` (any step): a folder inside the project; the project folder when absent. A missing folder or script is `not_started` with the fix in `result`. A `cwd` or `script` that leads outside the project through a link (junction, symbolic link), or names a Windows stream (`:`), is `not_started` too (`after_run.result.outside`).
- `requires_python`: comma-separated clauses (`>=3.10`, `<3.14`, `==3.12`, `!=3.13`); a bare `3.12` means 3.12 or newer. Each clause compares as many parts as it names. Checked before the script starts; an unmet one is `not_started`.
- `when`: `after` (default), `before` (before a translation run), `before_commit` (right after translations are written and before any commit: cleanup the project's commit check needs), `check` (after the after steps; reads as Passed or Found problems) or `manual` (Run Now only; `auto STEP on` is refused with `after_run.refused.manual_only`). Every step can run on demand with `run`.
- The enabled digest adds `script`, `args`, `cwd` and `when` only when set, so a step enabled before 18b stays enabled. A change to any of them needs `enable` again.

`list` adds, per step: `when`, `kind` (`command` or `script`), `script`, `args`, `cwd`, `requires_python`, and `python`: null for a command step, else `{"path", "chosen", "version", "free_threaded", "ok", "problem", "problem_text", "requires"}`. `chosen` is false when the script uses the default (the Python running the tool, its standard build). `problem`: `not_found`, `not_python` or `wrong_version`; `problem_text` says the fix (choose another Python in the script's Python list).

`run-auto --when after|before|before_commit|written` (default `after`): `before_commit` runs only the `before_commit` steps; `written` runs the `before_commit` steps, then what `after` runs. `before` runs the `before` steps set to run automatically, and the extension runs it before every translation run it starts (Translate, a regional write, the regional versions card, a Review redo); a failure there stops that run. Idle runs of the background helper run without VS Code: no step runs before or after them. `after` runs the `after` steps, then the `check` steps. A failed `before`, `before_commit` or `after` step stops every step after it; a failed check stops nothing.

`interpreters` (always JSON): `{"schema": "after-run-interpreters.v1", "default": {...}, "interpreters": [{"path", "version", "free_threaded", "problem"}]}`, newest first. Found on PATH (`python`, `python3`; the WindowsApps Store alias is never offered) and in the Windows install folders Saropa Workspace scans (`%LOCALAPPDATA%\Programs\Python`, `Program Files\Python`, pyenv-win, `C:\PythonNNN`, `C:\Python`, `D:\Tools\Python`, `D:\Python`; a folder is scanned only when its name holds a version, and at a drive root only when it starts with `Python`). Each is asked its version with `-I -c`; nothing is installed or downloaded.

`python STEP PATH|default` (always JSON, the `list` document): keeps the Python of one script on this PC (`<data>/after_run/python.json`, `after-run-python.v1`). A path needs the click or a typed yes (a Python is what runs; an agent session is refused) and must answer as a Python (`after_run.refused.not_python`). Nothing is started before the consent: a path whose file name is not a Python's (`python`, `python3`, `python3.14`, `python3.14t`, `pythonw`, each with `.exe` on Windows) is refused without being started, and only after the click or yes is it asked its version; a command step is refused (`after_run.refused.not_script`). `default` needs no click. `presets` (above): `steps` are `after_run` entries ready for `add-after-step`; the Contacts steps are project scripts (`script`, `args`), never a command with a Python path, so the Python is the one chosen on each PC (the tool's own by default, changed with `python STEP PATH`); `suggested` is true when the folder has `scripts/l10n/setup_arb_translate.py`. The Contacts upload is `irreversible`, and its note says that it uploads without asking, deletes server files of languages removed locally, and commits locally even after a failed upload, without pushing.
