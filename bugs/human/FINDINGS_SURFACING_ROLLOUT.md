# Findings surfacing: rollout and PC checks

Status: Open. Created 2026-12-13 when `plans/findings_surfacing.md` items 3 to 6 were built (Problems panel, settings
note links, `path:line` gate lines with critical settings notes, the publish check) and the plan was archived to
`plans/history/2026.12/2026.12.13/findings_surfacing.md`. Item 7 of that plan (rollout) lives here.

Why: every item needs the owner's Windows PC (a real VS Code window, real projects, PowerShell, npm) or a
project's approval, so no cloud session can do it. An agent on the PC can do all of it; none needs a model run.

Where to record: tick the item here with the date and what was seen, per project, and close this file into
`plans/history/` when every item is ticked or dropped. This file may name projects; the plan does not.

Rules: install only into a project whose changes are approved (`projects approve`, ruling D30) and with the
owner's go for that project; saropa_lints is protected and is never changed; no model run.

## A. Checks in a real VS Code window (any approved project)

1. **Problems panel** (item 3): open a project with a broken text. The Problems panel lists it under
   "Saropa Translate" at the translation file and line; the quick fix "Show in Saropa Translate" opens the row on
   the Problems screen. Unused texts show faded on the English file. Setting `saropaTranslate.problemsPanel.level`
   to Off empties the panel; back to "Translated wrongly or may be wrong" fills it at the next check.
2. **Settings note link** (item 4): Setup > Languages, project notes card: an evidence place opens the file at its
   line; a note whose file was deleted says "This file is not there any more."
3. **Gate lines link** (item 5): in the VS Code terminal run `py -3 scripts\translate.py catalog_check <folder>`
   on a project with a broken text; Ctrl+click on `path:line:` opens the file at the line.
4. **Reports count** (item 5): Check > Reports, "What blocks a release": a project with a critical settings note
   shows "N serious project setting notes also stop it."

## B. Rollout, one project at a time (plan item 7)

Per project, in this order, recording each project's result in the table below:

1. `py -3 scripts\translate.py guard <folder> status --json` and the same with `--target publish`.
2. Show the owner both previews (`install --preview`, and `--target publish` with the chosen `--step`), or open
   Translate > Finish where both cards show them. Get the owner's go for this project.
3. Install the commit check, then the publish check (the publish check needs the commit check first).
4. One commit with a known broken value staged: it must stop and name the file and line. Undo the change.
5. One clean commit: it must pass.
6. One publish dry step, if the project has one (for npm: run the entry's first part, the `git -c ...
   saropa-translate-check` call, by itself from the project folder): a broken value stops it with exit 1;
   clean passes. On Windows confirm the call works from cmd, PowerShell and Git Bash (git runs `!` aliases with
   its own sh; LOCAL-VERIFY).
7. Confirm a warning prints and does not stop.
8. Remove both checks (publish first) on a scratch branch and confirm the files are byte for byte as before
   (`git diff` empty); reinstall.

| Project | Commit check | Publish step | Broken commit stopped (file:line) | Clean commit passed | Publish dry step | Removed byte for byte |
|---|---|---|---|---|---|---|
| | | | | | | |

Projects with a Python publish script get the line to add by hand (the preview shows it); record where it
was added.

## Not verified in the cloud

- The publish call in cmd and PowerShell on Windows (tested with POSIX sh and real git only).
- A `.ps1` publish step that has `#Requires` lines or a signature block (the block goes at the top).
- Suite siblings reading `translate.json` may also list these problems in their own panels (double entries).
