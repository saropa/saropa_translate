# WS19: Public release (later phase)

Status: tasks 1-3 prepared 2026-12-13 (owner: "Prepare only, publish nothing"); task 1 done (owner
approved MIT as is), task 2 awaits the owner's review
(`bugs/human/README_REVIEW_PUBLIC_RELEASE.md`); task 4 scan done. Tasks 5-7 owner-gated. Mode: CLOUD for repository preparation; LOCAL for every step that touches another
project, each needing that project's approval.

## Goal

When the owner is happy, this repository becomes public, is added to the saropa_suite package, and is
published on saropa.com. Bug reports and the audit stay in the repository (owner: "reports are fine,
transparency is good").

## Rulings that bind it

Owner ruling recorded as R23 in `docs/OWNER_REQUIREMENTS.md`. Contributor rule 3.4 (no personal data)
already applies to every commit, so history is publishable when the time comes. Other projects
(saropa_suite, saropa.com) are edited only with the owner's approval for that project.

## Owns

- `README.md` (outside-user sections), `LICENSE` review, `docs/RELEASE.md` (new, when started)
- A path-configuration module, location decided in task 3 (owner paths are hard-coded today)
- `changelog.d/ws19.md`

## Tasks

| # | Task | Tag | Acceptance |
|---|---|---|---|
| 1 | Review the license (MIT today) and third-party notices for every copied file (`docs/PROVENANCE.md`) and every model license note | CLOUD | Owner approves the license text |
| 2 | README for outside users: what the hub does, requirements (Windows, GPU, Ollama), install, safety gates, how reports and bugs are organized | CLOUD | Owner reviews |
| 3 | Replace hard-coded owner paths (`D:\Tools\Python\Python314\python.exe`, `D:\Ollama\ollama.exe`, `D:\tmp`, `d:\src\...`) in code and commands with configuration and environment variables; docs keep the owner's paths only as examples | CLOUD, LOCAL-VERIFY | Grep test: no drive-letter literal outside configuration defaults and docs |
| 4 | Scan the full history for personal data and secrets before the visibility change | CLOUD | Report of findings; owner decides each |
| 5 | Add the hub to the saropa_suite package | LOCAL | saropa_suite migration approved by the owner |
| 6 | Publish a page on saropa.com | LOCAL | saropa.com change approved by the owner |
| 7 | Change repository visibility to public | LOCAL (owner only) | Owner's action |

## Dependencies and parallelism

Tasks 1-4 can run any time after the owner opens this phase; tasks 5-7 come last.

## Open items found

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)

- 2026-11-30: checked: not started. The owner has not opened the phase; `docs/RELEASE.md` does not
  exist; no history scan report is recorded; drive-letter paths remain in code (for example
  `i18n/semantic_check.py`, `i18n/bad_translations.py`). Tasks 1-7 open.
  `docs/analysis/publish_readiness_survey.md` is a read-only survey, not task work.
- 2026-12-13: owner opened preparation only ("Prepare only, publish nothing"). Tasks 1-3 done in the
  cloud, recorded in `docs/RELEASE.md`: (1) license review, MIT kept as is pending the owner's
  approval; `ordinal_forms.py` gained its missing Unicode License pointer; READMEs name every
  shipped notice. (2) Root README rewritten for outside users; owner reviews. (3) Machine folders
  moved to `scripts/.shared/machine_defaults.py` as setting defaults (`SAROPA_TRANSLATE_SCRATCH_DIR`,
  `SAROPA_TRANSLATE_PYTHON_ROOTS`, `%SystemRoot%`); package check and
  `tests/test_no_drive_paths.py` refuse drive paths elsewhere in shipped code. LOCAL-VERIFY: the
  scratch default and Python list on the owner's PC (item in `bugs/human/WINDOWS_AND_REAL_CLIENT_CHECKS.md`).
  Found: the GitHub API already reports the repository as public; task 7 is the owner's to confirm.
- 2026-12-13: owner approved the license text: MIT, "Copyright (c) 2024 Saropa", unchanged. Task 1 done.
- 2026-12-13: task 4 history scan done (`docs/RELEASE.md` section 4): no secrets; the owner's Windows
  account name in profile paths of 3 files, replaced on main; old commits keep it pending the owner's
  decision on a history rewrite. README review written up as `bugs/human/README_REVIEW_PUBLIC_RELEASE.md`.
- 2026-12-13: owner chose the history rewrite. main rewritten and force-pushed (same tree); the 17
  release tags need the owner's PC (cloud tag writes refused): `bugs/human/HISTORY_REWRITE_TAGS_AND_CLONE.md`.
