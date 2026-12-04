# after-run.v1: `after_run <folder> ...`

The project's own steps after a translation run (UI plan 9.6, work item 18). Read by Setup > Languages, section "After translation finishes". Code: `scripts/.shared/hub/after_run/`, `scripts/.shared/hub/cli/after_run.py`.

The extension reads `list` and `presets` in its check kind `after_run` (`extension/src/checks/kinds/afterRun.ts`), and runs `run-auto` when a translation run it started ends well and at least one step is set to run automatically: at once, or after the automatic commit after review when the project has it on (a failed commit or push stops the steps). `enable`, `auto STEP on` and `run` carry the click signal only from the owner's click on the page (`extension/src/pageGate.ts`); `run-auto` never does.

## Where steps come from

The project's settings list them in `after_run` (added with `projconf <folder> change --op add-after-step`):

```json
{"after_run": [{"name": "Upload translations", "command": ["python", "scripts/upload.py"],
                "irreversible": true, "note": "Uploads to the server.", "exit_codes": {"2": "lock held"}}]}
```

`command` is a list of arguments (run without a shell) or one command line (PowerShell on Windows, `/bin/sh` elsewhere). Every step runs in the project folder, with no console input, without the owner go-ahead or the click signal.

## Consent

- A settings file is not the owner's consent. A step runs only after `enable` on this PC. The record (`<data>/after_run/enabled.json`) keeps a digest of the command, the folder and the irreversible mark; a change to any of them shows the step as `changed`, and it needs `enable` again.
- `enable`, `auto STEP on` and `run` need the confirm click (`SAROPA_TRANSLATE_CLICK=confirmed`) or a typed yes at a console. An agent session is always refused, `run-auto` included.
- A step with `irreversible: true` (it uploads or cannot be undone) also needs `--confirm-irreversible` for `run` and for `auto STEP on`. Without it the refusal is `after_run.refused.needs_confirm`: the screen shows the step's `note` in an inline confirm, then runs again with the flag.
- "Run automatically" is off by default and kept per PC. `run-auto` runs those steps in settings order. A failed step, or one changed since it was turned on, stops the steps after it.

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

`status`: `done`, `failed` or `not_started` (the program could not start). `result` is the exit result in plain words: the step's own `exit_codes` meaning when it has one, else "Done" or "Failed with exit code N". `tail` holds the last 200 output lines; the whole output is in `log`. While a step runs, its output lines go to stderr (with `--json`) and `run-auto` sends one progress line per step (contract C-A). Two runs in one folder never overlap: the second is refused with `after_run.refused.busy`.

Refusal ids: `after_run.refused.agent`, `no_consent`, `not_enabled`, `changed`, `needs_confirm`, `unknown_step`, `protected`, `busy`, `unreadable`, `damaged_record`. Each text says what to do.

## `presets` (always JSON)

`{"schema": "after-run-presets.v1", "presets": [{"id": "saropa_contacts_upload", "name", "suggested", "steps": [...]}]}`. `steps` are `after_run` entries ready for `add-after-step`; `suggested` is true when the folder has `scripts/l10n/setup_arb_translate.py`. The Contacts upload is `irreversible`, and its note says that it uploads without asking, deletes server files of languages removed locally, and commits locally even after a failed upload, without pushing.
