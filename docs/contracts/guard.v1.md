# `guard.v1`

`translate.py guard <folder> status|install|remove [--preview] --json`
`translate.py guard <folder> refresh --json`
`translate.py guard <folder> status|install|remove --target publish [--step ID] [--preview] --json`
`translate.py guard <folder> status|install|remove --target merge [--preview] --json`

The check that runs before every commit (`catalog_check <project> --staged`). An existing hook is
chained, never replaced. The hook finds the tool through `<data>/tool.json`: the first folder (environment or
written-in data folder, `saropa-translate-data` in the Ollama model folder, `%LOCALAPPDATA%`, home) whose record
names a tool and a Python that both exist. With none, the commit is refused and the message names the record read
and the repair command.

`refresh` (run by the extension on start) rewrites an out-of-date check script where the check is installed and
approved. It never adds a check and never writes a hook. The script carries the writing tool's version. A script is
outdated only when its text differs beyond the version stamp and the repair path lines and the writer is newer; an
older version never replaces a different text. A path in the script that is gone is rewritten without a warning.

`status` writes nothing. `install` (which also repairs an installed check) and `remove` write unless `--preview` is given, and need the
project's write approval.

Exit code: `0`; `1` refused (document printed); `2` when `<folder>` is not a folder. A preview exits
`0` even when applying would be refused.

## Document

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"guard.v1"` | |
| `installed` | boolean | The check is in the hook **after** this call (unchanged for `status` and previews) |
| `hook` | string or null | Project-relative hook file (`.git/hooks/pre-commit`, `.githooks/pre-commit`); null when there is no repository |
| `preview` | object or null | Only with `--preview`: `action` (`install`, `remove`), `file`, `lines` (the lines added or removed), `chains_existing` (the hook already holds other lines, which stay). Null otherwise, or when there is nothing to do |
| `refused` | list of `{reason_key, reason}` | `guard.refused.not_git`, `.not_approved`, `.protected`, `.foreign_hook`, `.no_tool_file`; `[]` when not refused |
| `stale` | `{reason_key, reason}`, or absent | Commit `status` only: the installed check needs repair by `install`. `guard.stale.outdated` or `.dead_record` (no folder the installed script searches holds a usable record) |
| `refreshed` | boolean | `refresh` only: the check script was rewritten |

## Publish target

`--target publish` adds the same check to one of the project's publish steps: a `package.json` script
entry named publish, release or deploy (the call goes in front, joined with `&&`), or a publish,
release or deploy script the settings check finds: POSIX shell (`.sh`) and PowerShell (`.ps1`) get a
marker line and the call after the shebang (or at the top), in the file's own line ending. CI workflows
are not offered. The call is
`git -c "alias.saropa-translate-check=!sh <check script> --publish <project>" saropa-translate-check`:
git runs it with its own `sh` from the top of the work tree, in cmd, PowerShell and sh alike, and the
commit check script beside the hook runs `catalog_check <project>` without `--staged` (every file,
read-only). A failing check stops the step (exit 1).

The commit check of the project must be installed first (`guard.refused.no_commit_check`); while a
publish step calls it, the commit check cannot be removed (`guard.refused.publish_uses_it`). Every
commit refusal applies too. Any other step kind (a Python publish script, a PowerShell script that must
start with `param`) is refused with `guard.refused.unsupported_step`; its preview has `by_hand: true` and
the one line to add by hand. `remove` restores the step file byte for byte; a second `install` changes
nothing.

| Field | Type | Meaning |
|---|---|---|
| `target` | `"publish"` (or `"commit"` when `--target commit` is given) | Absent without `--target`: the commit output is unchanged |
| `step` | string or null | The step this call is about (`--step`, else the first found): its file, or `package.json#<script>` |
| `steps` | list | `{id, file, kind, supported, installed}` per step found; `kind` is `package_json`, `shell`, `powershell` or `other` |
| `hook` | string or null | The step's file |
| `preview.by_hand` | boolean | The lines are for the person to add (the step kind cannot be changed safely) |

Further reasons: `guard.refused.no_step`, `.unsupported_step`, `.no_commit_check`, `.publish_uses_it`.

## Merge target

`--target merge` puts the same marked block (marker line plus `sh "$(dirname "$0")/saropa-translate-check" || exit 1`)
in the repository's `pre-merge-commit` hook. Git runs no pre-commit hook for a merge that completes without a
conflict, so a clean merge of a branch with broken translations would otherwise land unchecked; a merge with
conflicts still stops at the step that finishes it, where the commit check runs. The check script beside the hook
is the same file as the commit check's, so `catalog_check <project> --staged` runs against the merged index.

The hook location comes from git (`core.hooksPath` and linked work trees as for the commit hook). An existing
`pre-merge-commit` hook is chained, never replaced; `remove` restores it byte for byte, and a hook this tool
created is deleted. A second `install` changes nothing. The hook is per repository: it runs the check for every
project the check script lists, so `remove` stops the merge check for all of them.

The commit check of the project must be installed first (`guard.refused.no_commit_check`); while the merge hook
calls the script the commit check cannot be removed (`guard.refused.merge_uses_it`). Every commit refusal applies
too (`.not_git`, `.not_approved`, `.protected`, `.no_settings`, `.foreign_hook`, `.no_tool_file`). `status` and
`--preview` write nothing.

| Field | Type | Meaning |
|---|---|---|
| `target` | `"merge"` | |
| `installed` | boolean | The merge hook calls the check script and the script lists this project |
| `hook` | string or null | Project-relative `pre-merge-commit` file |
| `preview` | object or null | As for the commit target |

Further reasons: `guard.refused.merge_uses_it`.

## Fixtures

`guard.absent.json`, `.installed.json`, `.preview.json`, `.refused.json`, `.no-git.json`; publish target: `guard.publish.absent.json`, `.publish.installed.json`, `.publish.by-hand.json`. Merge target: `guard.merge.absent.json`, `.merge.installed.json`, `.merge.not-approved.json`, `.merge.no-commit-check.json`; `guard.merge-uses-it.json`.
