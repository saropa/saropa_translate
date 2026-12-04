# UI reorganization run: finish review of the Python changes

The Python changes of the UI reorganization run (`git diff 483d5dda..e221e33b -- scripts docs/contracts`, 130 files, about 7600 lines added) had no deep review: untrusted after-run commands, whole-file Undo, import, preview accept, idle jobs, settings writes and the new validator checks carried security, data-loss and false-positive defects. The review below found them, fixed them on branch `fix/finish-hub` and measured the new checks against committed translations of other projects, read-only.

## Scope

(A) Python code and tests, contract docs; two extension files for the idle switch-off wiring and one extension test fixture.

## Findings fixed

### After-run steps and project scripts (`hub/after_run/*`, `hub/cli/after_run.py`)
- High: the Python picker started the given path (to read its version) before consent. Nothing starts before consent now, and a file not named like a Python is refused unstarted.
- Medium: a crash left the lock held for 6 hours. Fixed in parallel on main by the after-run builder (holder PID and start stamp, `blobs.pid_alive`); on rebase main's implementation was kept and the review's duplicate dropped, adding only that release deletes a lock this run still owns.
- Medium: no time limit, and stopping a step left its children running. A step stops after 3 hours with its whole process tree (`taskkill /T`, process group elsewhere), also on Ctrl+C and errors.
- Medium: unbounded output. Lines read in pieces of at most 64 KB; a log keeps at most 50 MB and says where it stopped.
- Medium: `cwd` or `script` reaching outside the project through a junction or symbolic link, or naming an alternate data stream, now refuses to start.
- Medium: `powershell -Command` hid exit codes (always 1). One appended line makes PowerShell exit with the program's own code; quoting checked with pwsh and Windows PowerShell 5.1.
- Medium: steps inherited `SAROPA_TRANSLATE_TARGET` and `SAROPA_I18N_MACHINE_TRANSLATE`; both removed, names compared case-insensitively.
- Medium: the Contacts preset wrote this PC's Python path into the project settings. Its two steps are project scripts; the Python resolves on each PC.
- Medium: before-translation steps were skipped when the screen had not read the list. `run-auto` with nothing set exits 0 at once, now before the agent check as well as the lock (main had it after the agent check), so an empty chain in an agent-launched window never stops a translation run.
- Low: malformed version answers crashed `list`; the install scan started more folders than needed.

### Undo, import, preview, export
- `hub/write/file_undo.py`: an Undo that failed part-way refused every retry (restored files looked changed); files already back in their pre-run state count as unchanged. Record paths outside the project (for example `C:/...` in a damaged `written.json`) are refused before backup and before Undo. New test file `hub/tests/test_file_undo.py`.
- `hub/write/import_overrides.py`: a text edited between dry-run plan and write was overwritten; the write is pinned to the planned text and an edited one ends as `drift`. Import files capped at 50 MiB; deep JSON nesting is a clean file error; BOM files covered by a test; file names match case-insensitively on Windows.
- `hub/cli/import_overrides.py`: `run_id` was reported when nothing was written, so Undo always failed; now only when a text was written.
- `hub/translate/preview.py`: a kept row's `extra` went straight into the write call (a hand-edited preview could pass `accept_finding` and bypass a failed check). Only the three post-edit fields a preview run makes are accepted; other rows are `damaged_preview`. A disk error part-way left the run open and lost its run id; accept now ends the run, raises `AcceptInterrupted`, prints the written count and restore command, and keeps the preview.
- `hub/cli/run.py`: failure to save a preview prints a reason, not a traceback. `hub/cli/problems_export.py`: two exports in one second get a `-2` suffix instead of overwriting.

### Idle jobs and settings
- High: queued idle jobs survived switch-off, exclusion, revoked Allow Changes, unregistering and narrowed languages. Jobs carry `origin: idle_switch` and are canceled in those cases and dropped at helper start; Run Now jobs are kept. New helper action `jobs.cancel_idle` (listed in `extension/src/contract.ts` for the drift test). The extension's switch-off already cancels idle jobs one by one with `jobs.cancel` (main, in parallel), so the review's extension wiring was dropped on rebase.
- Medium: a running idle job did not yield to a queued owner run; owner idle-window runs were demoted behind idle jobs; two simultaneous `jobs.queue_idle` asks could queue duplicates. Low: `pt-BR` vs `pt_BR` language limit mismatch.
- High: two writers could lose each other's registry or settings change. New per-data-folder write lock `hub/settings/lock.py` used by store, register, settings, projects and projconf CLIs. `project_config/_io.py` retries the atomic replace on Windows while a reader holds the file.
- Medium: infinity was accepted and saved as invalid JSON; finite numbers only. Low: a settings fix raised after applying when its Undo record could not be read.
- Stale fixture: `test_settings_allowlist.py` reads `extension/test/fixtures/screens/settings.ok.json`; regenerated from the catalog (E1 default off, intended; shorter `run_translate` group text).

### Validators (`hub/validate/garble.py`, `script.py`)
Measured read-only on 516,662 committed translation pairs (contacts `lib/l10n` ARB 418,856; saropa_lints UI 57,651 and `package.nls` 9,605; drift advisor `package.nls` 2,620; log capture bundle 22,470 and `package.nls` 5,460). False positives are hand-classified samples; non-Latin samples judged without a native reader.

| Check | Flagged before | FP sample before | Flagged after | FP sample after |
|---|---|---|---|---|
| encoding.mojibake, leak.commentary, leak.code | 0 | n/a | 0 | n/a |
| newline.escaped | 1 | 0 of 1 | 1 | unchanged |
| tag.invented | 5 | 0 of 5 | 5 | unchanged |
| script.foreign_letters | 111 | 0 of 50 | 111 | unchanged |
| loop.doubled | 1016 | 21 of 50 (+3 borderline) | 755 | 2 of 40 (+2 borderline) |
| label.sentence | 4137 | 0 of 40 | 4137 | not changed |
| label.alternatives | 2568 | about 13 of 50 | 1820 | 2 of 40 |
| english.bracketed | 372 | 9 of 40 | 267 | 0 of 20 |
| english.word_kept | 303 | 3 of 40 | 297 | 0 of 20 |

`arb.template_placeholder_unused`: 0 findings over 3496 contacts keys with a placeholders block.

Fixes: Indic vowel signs stripped as edge punctuation (different words read as doubled); correct reduplication, idioms, cross-sentence and cross-placeholder pairs, two-letter particles and English lists no longer doubled; locale list commas, decimal commas, forms of address, clause commas and "please" openers no longer alternatives; abbreviations, quoted names and GPS-style acronyms no longer kept English. `script.foreign_script_letters` (a hard check) would have refused `pa-PK`, `az-Arab`, `az-Cyrl` and a lone Greek symbol such as "μs"; fixed by reading the code (none occurred in the data). Validator version stays 8 (checks only loosened). `docs/contracts/levels-list.md` documents `--made-by` fields.

### Checked, no defect
- The "Ollama is too old" strings: `node tools/l10n.js --check` reports `bundle.l10n.json` up to date with committed source; every Ollama key in the bundle is in `extension/src`.
- Preview mode writes nothing to the project; stale answers are skipped; writes go through temp-and-replace; backups precede writes and Undo deletes created files; run ids and project names go through `safe_name`; import placeholder and ICU mismatches are refused by the write-path check; the export is JSON only (no CSV/HTML escaping surface); `set.py` matches `set.v1`.
- Diffs of causes, engines, CLI levels/manifest/issues, `qwen_engine.py`, audit, configcheck, prompt builder, coverage report, model registry, health, repair, `setup/live`: no defect found.
- B56/B57 (`shared.tm.database`, `shared.tm.export_repo`): only the change guard and path resolver in `hub/memory/tm_settings.py` use them; their consumer (the translation-memory service) is not in this repo, so there is no reader to wire.

## Commits (branch fix/finish-hub, rebased on main f724ea8f; hashes after rebase differ from the ones below for the first nine)
- 0e26413e whole-file Undo retry and project-folder guard
- 357b5beb import pinned to planned text; caps
- 0ff8758c accept-preview fields and part-way failure
- 803fb894 Problems export same-second names
- d6a69662 idle jobs canceled when the owner's choices no longer cover them; also holds the after-run hardening (two concurrent commits from one shared index collided; message names only the idle part)
- 687ab691 settings and registry write lock, finite numbers
- c6fa3d0b settings-fix Undo record
- fba78921 garble and wrong-script false positives
- 921e7643 levels-list contract `--made-by`
- 5a263432 settings fixture regenerated and `jobs.cancel_idle` in `contract.ts` (its subject still names the switch-off wiring that the rebase replaced with main's per-job cancel)

## Tests (focused, by path)
- `hub/tests/test_after_run.py` 50 passed; `test_l10n_hardcoded.py` + `test_l10n_t.py` 34 passed.
- Undo/import/preview/export: 7 files, 110 passed.
- Daemon and hub settings: 24 files, 528 passed, 2 skipped, 1 failed (the stale fixture, fixed afterwards: `test_settings_allowlist.py` 15 passed, 86 subtests); `test_cli_scan.py` 11 passed.
- Validators: 14 files, 193 passed, 1 skipped, 1150 subtests passed.
- Extension: `idleRuns`, `contract`, `settings.tab` unit tests 186 passed after rebase; l10n bundle check up to date.
- After rebase (conflicts in file_undo, restore, after_run, projconf, idleRuns, CHANGELOG resolved): 26 focused Python files 548 passed, 1 skipped; `scripts/build.py check` PASS.
- `test_l10n_config.py`: 5 failures in dashboard string files not listed in the hub's translation config, not changed here.
- One after-run test run started at 1.77 GB free RAM, under the 2 GB floor.

## Open
- Extension (`extension/src/pageGate.ts`): `changesApproval` should cover `after_run enable`, `run`, `auto ... on` and `python` so the owner's click strips inherited agent markers (agents in terminals keep them and stay refused). `asksTypedYes` omits `after_run ... python`, so choosing a Python from the screen is always refused as not confirmed. `run-auto` started after a translation run keeps a leaked `CLAUDE_AGENT_SDK_VERSION`, so automatic steps are refused whenever the Claude Code extension is installed. `screens/tabs/afterRunSteps.ts` `runBeforeSteps` should drop its list-read check and always call `run-auto --when before`.
- `hub/cli/scan.py:60`: with projects excluded by default and none included, `scan` says there are no projects and offers no fix.
- `hub/write/backup.py` `_rel` does not reject drive parts (`C:`); `file_undo` guards, other callers do not.
- Registries written before default-off keep `active: true` for silently registered projects.
- A step leaving a background process holding its output open can still keep the read waiting after the main process exits.
- `label.sentence` raises 4137 soft flags (0.8% of pairs): true defects in samples, but a long review list.
- Remaining doubled-word false positives in Urdu/Persian near-equal pairs, one Hebrew pair, and synonym lists translating to one phrase.
- Accept retried after a part-way failure counts already-written texts as stale.
- `problems_export --out` overwrites any path given.
- Nothing seen in a running VS Code window.
