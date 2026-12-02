# Audit > Issues: expanders, per-issue fixes and settings check corrections

Objective defect summary: the project settings check reported its own text and other non-defects, and Audit > Issues showed raw rule ids, counted file places as texts and offered no working fix. The follow-up review of that work found fix actions that could change more than their confirm question stated, report success while the issue stayed open, or describe a successful action as a failure.

## Delivered

- Settings check: fewer false positives (Ollama address, locales from disk, bare `pt`, ignorable-step markers); the Ollama port follows `OLLAMA_HOST`; recorded locales stay checked after a catalog is deleted.
- Audit > Issues: one expander per issue with explanation, places, its own fix, Ignore, note and history; `issues fix` (preview, confirm, backup, project write gate).

## Corrections from review

| Defect | Correction |
|---|---|
| Translate N Texts also redid failed and outdated texts | The run passes `--level missing` |
| Add to Settings reported success on a project with its own settings file, which the check reads first | The card says Save to Project is still needed, with Open Overview beside the line |
| A confirmed file fix planned again from current files and could write lines never previewed | The preview returns `digest`; the apply passes `--expect` and is refused on a mismatch |
| `issues fix <name>` could plan on a same-named folder under the working directory | A registered name resolves to the registered folder |
| Add Ignore Lines created `.vscodeignore` beside a package.json `files` list, which `vsce` refuses | No `.vscodeignore` is created there; the refusal says what to edit |
| Apply Portuguese Name rewrote matching pairs on unreported comment lines | Only reported lines change |
| Results of issues out of view read "The change did not go through." | The list-level line uses the same words as the card |
| Fixed or ignored issues appeared under Open once expanded | Only cards expanded while active stay; a segment change resets this |
| A failed backup was reported as a write with backup copies | Separate lines; a failed write names the backup folder; both say what to do |
| Ollama address advice omitted the missing `http://` case | Sentence extended |
| The hard-coded address rule missed clients that connect without `http://` | `Uri.http`, `httpx`, `axios` and `Client(` count as connecting |

## Hardening

| Defect | Correction |
|---|---|
| "Saved" state after Add to Settings came from a cached check | The tool's change answer carries `needs_save`; an answer without it is treated as unsaved |
| A fix button could only refuse beside a package.json `files` list | Instructions and a file link replace the button; a list that packs no temp file is no longer a finding; a partly writable fix says which step is left and is not reported as done |
| An unrelated `Client(` counted as a connection | The sign requires the Ollama library or a host or address argument (at any position) or a literal Ollama address |
| The Translate count differed from `run --level missing` | The list carries `translatable`, counted with the run's rule; the run skips missing texts set to stay in English; with nothing to take the card points to Problems |
| A result on a collapsed card was not visible | The line appears under the header; a card collapsed during a preview reopens for the question |
| A retired language kept in `locale_coverage.json` had no stated way out | The locale check output and the discovered-languages fix text say which entry to delete |
| No test for a fix whose write fails | Added |

## Fix All Mechanical Issues

- Audit > Issues summary card, offered for two or more tool fixes; `issues fix-all` on the command line (`issues-fix-all.v1`).
- One preview, one inline confirmation, a Portuguese variant picker with a default, one digest, one write approval gate, a backup before the first write, atomic writes per file, a result per issue.
- Covers the settings fixes and left-out manifest files. No translation and no model start.

## Corrections from the second review

| Defect | Correction |
|---|---|
| Fix All could send a Portuguese variant other than the one its picker showed | The picker's shown value is sent |
| The temp-file issue could not be closed by an extension with a `files` list | The rule reads the list |
| Add to Settings added at most 20 manifest files | The manifest rule keeps every file in the issue |
| An empty Fix All preview drew nothing | A line says nothing changed and the list is checked again |
| An item with only some files written read "Not changed" | Reported as partial with both file lists; exit code stays 1 |
| A host argument after other client arguments was missed | The pattern allows earlier arguments |

One further finding (known-problem rows inflating the Translate count) was rejected: missing-text rows are never marked known.

## Warnings on Audit > Issues and their fixes

| Warning | Fix |
|---|---|
| Summary: broken or warning issues open | Each issue below opens to its own fix |
| List not updated after the last check | Update Issue List |
| Project not allowed to change | Allow Changes in the card |
| Empty or invalid input | The line names the field |
| Failed change | Retry sentence naming the same button |
| History not read | Close and reopen the issue |
| Settings added but not saved | Open Overview, then Save to Project |
| Fix All row: not saved to the project | Open Overview in the row |
| Fix All row: partly done | The row names the file and the edit, or the written and unwritten files and the backup |
| Fix All row: not changed | The row says why and to press Fix All Mechanical Issues again |
| Fix All or single fix: a step left by hand | The note names the file and the edit |
| Texts held back from Translate | The card says how many and that Problems shows why |

## Limits

- A batch or multi-file fix is atomic per file, not across files; the backup holds the earlier copies.
- A refused write approval refuses the whole batch, including items that change only the tool's settings.
- Negated entries in a `files` list are not read by the temp-file rule.
- The client sign misses a client given its address only through a variable, outside the Ollama library.

## Verification

- Python: `test_setting_fixes`, `test_configcheck_engine`, `_packaging`, `_qa_rules`, `_runner`, `_catalogs`, `_publish`, `_notefix`, `test_issues`, `test_manifest_create`, `test_projconf`, `test_cli_run_locale`, `test_l10n_picker`, `test_report_text`, `test_contract_fixtures` (252 passed after the last edits); `test_expected_locales` and `test_verify_locales` (13 passed). An earlier batch of 32 hub modules ran 550 tests with one failure, corrected and rerun.
- Extension: `tsc`; issues, inline anchor, inventory, marker, open warning, host, string key, style guard, contract, scheduler, overview, problems, project settings and translate tests: 537 run, 535 passed. The two failures are marker guards on a stylesheet outside this work (`tabs/engines.css`).
- No translation or model run. Unverified: the live VS Code screen, real `vsce` packaging, queued or background runs with the changed skip rule, and the cost of the missing-text count on a large project.
