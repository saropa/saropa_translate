# publish.py failure prompt and .vsix location

## Defect

`scripts/publish.py` exited on the first failure (a preflight blocker, a failed step or a bad
argument) and offered no way to fix and continue. The built `.vsix` was left in `extension/`, and a
printed hand-finish command used `cd /d`, which breaks on macOS; that part was committed as
`f7e54fe`.

## What changed

Every failure of a release now asks `[I]gnore  [R]etry  [A]bort` after showing what failed, how to
fix it and what Ignore would do. The prompt, colors, step progress (step N of total, percent done,
12-hour start time, elapsed time) and a live timer for captured children live in
`scripts/.shared/publish_console.py`; the steps live in `scripts/.shared/publish_flow.py`.

A review of the first version found eleven defects; each is fixed:

1. Tag and GitHub release ran from whatever HEAD was after an ignored version or commit failure.
   Both now run only when HEAD is the release commit and is contained in the remote-tracking
   branch (`release_head_problem`); otherwise they are skipped with the reason. `gh release create`
   gets `--verify-tag`, so it never creates the tag itself.
2. A rerun of `full` after a partial release planned the next patch and failed. `unfinished_release`
   recognizes the state (package.json's version has a dated changelog section, no open section with
   entries, and HEAD is that release commit or the version edit is uncommitted). The run then keeps
   that version, skips the version edit, accepts its own uncommitted release files and an existing
   tag, and the commit step looks for the release commit at HEAD before giving up.
3. Retry on a token could never replace a rejected or expired value. `reload_token` takes a
   Windows-settings value only when it differs from the one in use; otherwise a hidden paste is
   offered. Upload-step retries refresh the token the same way.
4. "already exists" anywhere in the output (an npm `EEXIST`, say) counted a failed upload as
   published. The line must now name `<publisher>.<name>` followed by this exact version, and
   `EEXIST` lines never count.
5. An unattended dry run stopped at its first failure. Without a console a dry run now records each
   failure as ignored, goes on, and exits 1; a full run still aborts.
6. Ignoring the branch check on a detached HEAD pushed to a remote branch named `HEAD`. The branch
   check names the detached state, its Ignore text says the push will be refused, and the commit
   step refuses before committing.
7. A run with an ignored failed upload wrote "Published to" that store in the commit body and ended
   `RELEASED` with exit 0. The body names only stores that have the version (`plan.uploaded`); a run
   with any ignored failure ends `NOT FULLY RELEASED`, lists the public steps done, and exits 1.
8. A stale `.vsix` with the new version's name could pass the package step. The file is deleted
   before every package attempt, and the step fails when package.json does not carry the release
   version.
9. A Retry of the version check that changed the version left the tag and working-tree results of
   the first pass in place. Checks marked `uses_version` run again when the version or resume state
   changed.
10. A crash or Ctrl+C in the first preflight pass escaped the prompt and the summary. Every
    exception in a check is a problem to decide about; Ctrl+C anywhere in `full` or `dry_run` ends
    with ABORTED and the summary.
11. The hand-finish commit command repeated the `release: v<version>` literal; it now uses
    `release_subject`, built by `release_subject_for`, the single source.

`scripts/README.md`, `docs/PROVENANCE.md` and the module docstrings describe the new behavior.

## Tests

`scripts/.shared/tests/test_publish_prompt.py` covers each fix with fakes for git, gh, the uploads,
the registry, the keyboard and the paste (no network, no git writes):

```
cd /d D:\src\saropa_translate\scripts\.shared\tests
D:\Tools\Python\Python314\python.exe -m unittest test_publish_prompt test_publish_flow
```

Result: 105 tests, all passed. No other test in the repo references the changed symbols or strings.

## Unverified

- No real release has run with these changes: no upload, tag, push, commit or GitHub release.
- The exact store messages for an existing version: the matcher follows vsce
  (`<publisher>.<name>@<version> already exists`, or `v<version>`) and ovsx
  (`Extension <publisher>.<name> <version> is already published`); a store wording outside these
  forms is treated as a failure and asks again.
- `gh release create --verify-tag` against the installed gh version.
- The remote-tracking ref being updated by `git push origin HEAD:refs/heads/<branch>` (the pushed
  check relies on it).
- Colors, the live timer and the hidden paste on a real Windows and macOS terminal.
- A full run right after a finished release, with no new changelog entries, resumes that release;
  every step then counts as done and the `.vsix` is attached to the GitHub release again.

## Hardening pass

1. **Finished release no longer resumed.** `check_version` now reads the release state when HEAD is
   the release commit (`release_missing`): release commit on `origin`, tag on `origin` at that
   commit, GitHub release holding `<name>-<version>.vsix`, the Marketplace listing the version
   (`vsce show <id> --json`, read-only) and, unless `--skip-open-vsx`, Open VSX listing it (one GET of
   `https://open-vsx.org/api/<publisher>/<name>/<version>`). All confirmed: the release is not
   resumed, and the version check reports "v<version> is already released ...; there is nothing new to
   release" plus the normal "no Unreleased section with entries" problem, through the
   Ignore/Retry/Abort prompt. Any part missing or unreadable: the release resumes, and the note lists
   what is not done yet (for example `Open VSX`). `github_release` keeps a release that already has
   the `.vsix` instead of uploading it again with `--clobber`.
2. **gh `--verify-tag`.** The installed gh 2.76.2 lists `--verify-tag` in `gh release create --help`.
   `gh_supports_verify_tag` reads that help at run time; without the flag, the release is created only
   when the remote tag is on the release commit (`_unverified_tag_problem`), and the flag is not passed.
3. **Pinned tools.** vsce: the release in `extension/package-lock.json` (4.1.1; `vsce_version`,
   `vsce_package`), used by the printed `npx` login hints; the uploads already run that installed copy.
   ovsx is not a dev package, so `OVSX_VERSION = "1.4.0"` in `publish_flow.py` (the current release per
   `npm view ovsx version`) is its one source; the upload and the printed command run `ovsx@1.4.0`.
   The Marketplace upload adds `--skip-duplicate` (listed by the locked vsce's `publish --help`).
   No dependency was added or installed.
4. **Store wording.** vsce 4.1.1 `out/publish.js` throws `` `${description} already exists.` `` (two
   places), matching the "already exists" half of `already_published`; the text of `description`
   could not be read (file access denied), so the exact `<publisher>.<name> v<version>` form is not
   confirmed from source. `--skip-duplicate` removes the dependency on it. ovsx 1.4.0 is not in the
   local npm cache, so its "is already published" wording is unverified.
5. **Pushed check.** `release_head_problem` used `refs/remotes/origin/<branch>`, missing without a
   matching fetch refspec and stale after the remote moved. `pushed_problem` now asks `origin` with
   `git ls-remote --heads`; HEAD equal to the remote head passes; otherwise the remote commit is fetched
   when absent locally and `merge-base --is-ancestor` decides. An unreadable remote is reported as
   unknown. `check_remote` compares against `FETCH_HEAD` from its own fetch for the same reason.

Tests (`test_publish_prompt.py`, `test_publish_flow.py`) add: finished release not resumed, partial
release (only Open VSX missing) resumed, each part of `release_missing`, the Marketplace and Open VSX
readers (fakes, no network), the old-gh path, the kept GitHub asset, the `ls-remote` pushed check
(never `refs/remotes`), fetch before the ancestry test, and the pinned vsce/ovsx and
`--skip-duplicate`.

```
cd /d D:\src\saropa_translate\scripts\.shared\tests
D:\Tools\Python\Python314\python.exe -B -m unittest test_publish_prompt test_publish_flow
```

Result: 116 tests, all passed. `test_entry_dispatch` and `test_package_check` (87, 1 skipped) and
`hub/tests/test_configcheck_publish` (7) also pass. `publish.py --help` exits 0.

### Unverified after this pass

- The JSON shape of `vsce show --json` (`versions[].version`) and the Open VSX API answer for a missing
  version (404 or an `error` field): both readers treat anything else as unreadable, which resumes.
- ovsx 1.4.0 "is already published" wording; vsce's `description` text.
- No real release, upload, tag, push or network read ran.

## Second review pass

A second code review raised six findings; each was checked against the code and fixed.

1. **Unconfirmed push skip read as released.** In `publish.py full`, a tag or GitHub release skipped
   because `release_head_problem` returned a reason (unreadable remote, unpushed or non-release HEAD)
   was only printed as SKIPPED, so `_release_verdict` said RELEASED and exited 0. That skip is now
   added to `run.ignored`, so the verdict is NOT FULLY RELEASED with exit 1. Skips from a flag
   (`--skip-open-vsx`) keep RELEASED; skips from an ignored sign-in were already counted.
2. **Duplicate release commit.** `commit_and_push` with HEAD already `release: vX` and pending edits to
   the release files made a second commit with the same subject (the tag then landed on it, while the
   `.vsix` came from the first). It now refuses with the reason and the stash or undo commands, so
   the step fails and the normal Ignore, Retry or Abort prompt follows.
3. **Loose prompt answers.** `ask_failure` took any answer starting with i, r or a. Only the single
   letter or the full word (ignore, retry, abort), any case, is accepted; anything else asks again.
4. **Notes read inside the spawn try.** `build.py run_step` read the notes file in the same `try` as
   `subprocess.run`, so an `OSError` reading notes was reported as "could not start" and the exit code
   was lost. The notes read has its own guard; unreadable notes are empty notes.
5. **Porcelain parsing.** `check_clean` cut plain porcelain lines at column 3, keeping `old -> new` as
   one path and leaving quotes on unusual names. It now runs `git status --porcelain -z`, parsed by
   `porcelain_entries` (a rename or copy's original path is its own field). The shown lines read
   `XY new (from old)`; `plan.dirty_paths` holds every raw path for the Ignore text (`dirty_effect`
   now takes paths).
6. **Open VSX counted before the token check.** `release_missing` runs inside the version check, before
   the Open VSX token check can switch the target off, so with no OVSX_PAT a release finished without
   Open VSX was resumed on every run. `open_vsx_counted` now requires no `--skip-open-vsx` and a token
   (environment or Windows settings, read-only); the "already released" message names Open VSX only
   when it was counted. Trade-off: with no token set anywhere, a finished release is reported as
   released rather than resumed for a pasted token; setting OVSX_PAT makes Open VSX count again.

Tests added: unconfirmed-push skip gives NOT FULLY RELEASED and exit 1; a flag skip stays RELEASED;
edits after the release commit are refused with nothing committed; stray words at the prompt ask
again; unreadable notes keep the exit code; `-z` parsing of renames, spaces and non-ASCII names, and a
rename kept while resuming; Open VSX not counted without a token. Existing clean-tree tests use `-z`
output.

```
cd /d D:\src\saropa_translate\scripts\.shared\tests
D:\Tools\Python\Python314\python.exe -m unittest test_publish_prompt test_publish_flow test_entry_dispatch test_package_check
```

Result: 211 tests, all passed (1 skipped).

### Unverified after the second pass

- `git status --porcelain -z` output from a real tree with a rename was not captured; the parser is
  tested on hand-written output in the documented format.
- No real release, upload, tag, push or network read ran.
