# Need pause and resume, ETA, and meaningful "broken texts"

Status: Fixed (05c1bd7d, df94b39a). On-screen verification in the editor is outstanding: the fixes are covered by unit tests only.

Screenshot: `need_pause_resume.png` (Audit > Overview, Urdu row: "Broken: 394 · Warnings: 1,470 · Missing: 5,869" with a "Broken texts" badge, and a run bar "Translating: ur, 10,279 of 12,528, 82%, Elapsed 3:14:12" with only a Stop button).

## Original report

BUG_need pause+resume, ETA, and meaningful "broken texts"

## Finish Report (2026-12-03)

### Commits

- 05c1bd7d `fix: say which texts are broken, why, and what to do`
- df94b39a `feat: pause and resume translation runs, with speed and expected end`
- Review corrections to both, in a follow-up commit (listed below).

### Meaningful "broken texts" (05c1bd7d)

- Each count on an Audit > Overview language row is a plain line with its reasons (for example placeholder changed, plural forms broken, with counts) and a button that opens exactly those texts on Audit > Problems.
- Problems rows show the translation file and line, what the check found and an Open File button; each kind of problem says what to do.
- The project check reports `languages[].reasons` and takes `--rows-locale TAG`, so one language's texts are listed even when the shared 500-row list is cut (contract `project-check.v1`).

### Pause, resume, speed and expected end (df94b39a)

- The run bar of a real translation run (`run` without `--dry-run`) has Pause. The run service creates a temp file passed as `run --pause-file`; the tool checks for it after each answered request, writes the answers it already has, sends nothing more, unloads the model and ends with the `run_paused` cause.
- The paused run has its own bar with Resume and Stop, is kept in global state (`runs.paused`) so Resume works after an editor restart, and a run under way when the editor closes is kept as paused too.
- Resume runs the same command again; the plan holds only what is left, `--limit` is reduced by the texts done, and the counts and working time go on from the pause.
- The run bar shows words a minute and the expected end as a 12-hour clock time, measured from the first finished text after 3 texts and 10 seconds; before that it says Measuring speed. Progress lines carry the English `words` finished (additive field, contract C-A).

### Review corrections

- A second Resume subtracted the first part's texts from `--limit` twice (the paused record kept the already cut args). The record now keeps the args of the run as first started.
- Stop on a paused run while a preview ran on the same screen pointed the run bar at the stopped run, hid the preview's bar and Stop button and allowed a second child to start. The running run now keeps the run bar.
- Starting any translation run on the screen dropped a paused run of another project. Only the open project's paused run is replaced now.
- A Resume whose child could not start (Python missing) lost the paused run for good. The run is now paused again with the reason beside Resume.
- In a run with more than one model, a model failure followed by a pause ended as `run_paused`, hiding the failure's cause and fix. The failure is now reported.

### Tests

- `extension/test/unit/runService.pause.test.ts`: 4 new cases for the corrections; each fails without its fix. 15 of 15 pass; 428 of 428 pass across the affected extension unit files; `tsc -p .` is clean.
- `scripts/.shared/hub/tests/test_engine_followups.py`: a new case for a failed model followed by a pause; it fails without the fix. 43 of 43 pass.

### Hardening: paused runs per project

- Paused runs are kept per screen and project (`pausedKey(section, project)`, lowercased on Windows), in memory and in the kept store; a run records the project it started in, so a project switch during the run files it under the first project. Pausing in project B no longer replaces project A's paused run.
- A Resume whose child cannot start says why once, on the run bar with its fix; the paused bar keeps Resume without repeating the reason.
- Stop on a paused run while another run is going redraws the screen with the running run's state and sends nothing about the stopped paused run, so no "run ended" notice fires.
- The paused run bar no longer adds a warning border beside its status marker (one signal per status); the marker guard test failed on it.
- Review correction: the start of a resumed run looked up the screen's paused run again and deleted another one (one kept with no known project); a resumed start now drops nothing.

### Tests (hardening)

- `extension/test/unit/runService.pause.test.ts`: per-project keeping, a project switch during a run, stop while busy sending no paused-run state, Resume leaving another paused run in place, and the spawn-failure case updated (reason on the run bar only). Extension 1551 of 1551 pass; `tsc -p .` is clean.

### Owner-approved hardening: one key per project folder

- `projectKey` gives each project folder one spelling for the paused-run key: separators, `.` and `..` parts and a trailing separator are normalized, and on Windows the `\\?\` long-path prefix is dropped and the path lowercased. Kept records are keyed again from their own project on load, so records saved under an older key (one per screen, or another spelling) are found and written back under the current key; of two records for one folder, the later pause is kept.
- Review correction: starting a run dropped the paused run the screen merely showed: the screen's only one when the host named no project, or one kept with no project. Those may belong to another project, so a new run now drops only the open project's own record.
- Links and substituted drives are not followed (that would need the disk, and a folder that is gone must still find its paused run).

### Tests (owner-approved hardening)

- `extension/test/unit/runService.pause.test.ts`: folder spellings to one key (Windows and POSIX), an old-key store found and written back, the later of two records kept, a new run leaving shown-but-foreign paused runs. 23 of 23 pass; `tsc -p .` is clean.

### Not verified

- Pause, Resume, the paused bar after an editor restart, words a minute and the expected end were not checked on screen against a real model run.
- The words-a-minute figure and the expected end count the load time of each model after the first in a multi-model run (the speed mark is set once per part). Not changed.
- Choosing a language on Problems runs a full project check with `--rows-locale`, which also saves the audit file, syncs issues and moves the "since last check" baseline. Not changed.
