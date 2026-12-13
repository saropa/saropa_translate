# WS09: write path on Windows, and the catalog gate in each project

**Status: Closed 2026-11-30.** Part 1 verified by an agent on the owner's PC, 2026-11-30, with a real Windows sharing violation (a second process holding the file open without share-delete): `hub.write.atomic.atomic_write_bytes` retried, then raised "cannot replace ...: the file is held open by another program (5 tries)" after 0.81 s with the old bytes kept and no temp file left; held for 0.5 s, the retry wrote the new bytes. `backup.default_root()` is `%LOCALAPPDATA%\saropa-translate\backups`. Part 2 (gate in each project) waits only on the owner approving a project (`bugs/human/APPROVE_A_TEST_PROJECT.md`); installing it is agent work. Remaining agent work is listed in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Plan: `plans/workstreams/ws09_write_path.md` task 8 and its LOCAL-VERIFY items.

## 1. Windows file behavior

**Why:** atomic writes use `os.replace` with a retry (5 x 0.2 s) when another program holds the file,
and backups default to `%LOCALAPPDATA%\saropa-translate\backups\`. Only tested on Linux.

On a test copy of a project (never a real one before approval), ask Claude on the PC to run
`py -3 scripts\translate.py set ...` once with the catalog open in VS Code, once closed.

**Pass:** the value is written (or a clear error when the file stays locked); a backup appears under
`%LOCALAPPDATA%\saropa-translate\backups\`.

## 2. Catalog gate in a project's pre-commit

**Why:** `translate.py catalog_check <project> --staged` blocks a commit that adds a damaged value.
It goes into a project only after that project's migration is approved (D18, D30).

For each approved project, a session on that project:
1. `py -3 <saropa_translate>\scripts\translate.py catalog_check <project> --init-baseline`
2. adds `py -3 <saropa_translate>\scripts\translate.py catalog_check <project> --staged` to the
   project's `.githooks/pre-commit`,
3. adds the union-merge lines for the levels files to the project's `.gitattributes`,
4. times the gate on a commit that stages one catalog.

**Pass:** a staged dropped `{0}` is blocked, the fix passes, and the gate takes a few seconds at most.

## Record

Paste the timing and results per project in the project chat.
