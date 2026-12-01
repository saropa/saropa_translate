# One changelog source

The repository kept two hand-written changelogs (root and `extension/`) that repeated and diverged from each other. The release and packaging checks around the single replacement file also accepted headings the release could not read, scanned its content only after version files were edited, and did not confirm that the packaged copy was the current one.

## What changed

Single source (commits `98c465e`, `b6da09f`):

- The root `CHANGELOG.md` is the only changelog written by hand; both files were merged into it.
- `extension/CHANGELOG.md` is a git-ignored copy written by `extension/tools/changelog.js` through npm's `vscode:prepublish`.
- `publish.py` reads and renames only the root file; the open heading may name its planned version.
- `[log]` links point to `https://saropa.com/developers/saropa-translate/changelog/0.x/#vX-Y-Z`.

Hardening:

- The open-heading pattern is defined once, in `scripts/.shared/hooks/changelog_guard.py`, and imported by `scripts/.shared/publish_flow.py`. The pre-commit hook and `build.py check` refuse any other `## ` heading containing "unreleas".
- `build.py check` runs the packaging scan (drive path, key, user name) on the root `CHANGELOG.md`, through `cmd_package.text_problems`, the same function that scans the `.vsix`. `publish.py` runs that check before it edits a version file.
- `build.py package` refuses a `.vsix` whose `extension/changelog.md` differs in any byte from the root `CHANGELOG.md`.
- `build.py check` fails when a section's `[log]` link is not `<base><major>.x/#vX-Y-Z` for the version its heading names (`changelog_guard.log_link_problems`, base URL in `LOG_URL_BASE`). Sections without a link pass; a bare `## Unreleased` heading names no version, so its links are not judged. `publish.py` runs this check before it edits a version file.
- Wording that named a `## Unreleased` heading now names `## [X.Y.Z] - Unreleased`: `CONTRIBUTING.md`, `docs/CONTRIBUTOR_RULES.md`, `bugs/ISSUE_REPORT_GUIDE.md`, `changelog.d/README.md`, the local `CLAUDE.md` and the local skills `git-sync`, `hub-finish` and `issue-review`.
- 0.1.0 section: the two contradicting extension entries are one. History shows commit `ecfb181` packaged `saropa-translate-0.1.0.vsix` with `TRANSLATION_FEATURES = false` (`extension/src/features.ts`): audit reports only, job controls, setup check and fixes, notifications and the live dashboard built but off. Commit `effdc59` turned them on, recorded in 0.2.0. No tag exists for 0.1.0 or 0.2.0.
- `CHANGELOG.md`: entries in the Internal group of the open section.

## Verification

Python 3.14, `python -B -m unittest <module>` in `scripts/.shared/tests`:

| Module | Result |
|---|---|
| `test_package_check` | 28 passed |
| `test_publish_flow` | 33 passed |
| `test_data_paths` | 4 passed |
| `test_check_console` | 1 passed |
| `test_precommit_secret` | 3 passed |
| `test_entry_dispatch` | 40 run, 1 skipped, rest passed |
| `test_cmd_test_npm` | 4 passed |
| `test_screens_cmd` | 15 passed |

- `build.py check`: passed.
- `build.py package`: passed. Extension tests 856 of 856; 576 files in `extension/saropa-translate-0.2.2.vsix`; every relative require resolved; the extension activated and opened every tab in a throwaway VS Code profile; `extension/CHANGELOG.md` was byte-identical to the root file.
- Merge completeness: every entry and overview line of the pre-merge root and extension changelogs (`b6da09f^`) was compared with the current file after whitespace normalization. 39 were not present verbatim; each was checked and its content is in a merged or expanded entry (the pre-merge root's pointers to `extension/CHANGELOG.md` replaced by the full entries). Nothing was restored.
- Release edits: `publish_flow.apply_version` and `release_notes` were run on copies of `extension/package.json`, `extension/package-lock.json` and `CHANGELOG.md` in a temp folder, with no preflight, upload, commit, tag or release. The version defaulted to 0.2.3 (the open heading's plan, equal to one patch above 0.2.2); the three version fields became 0.2.3; `## [0.2.3] - Unreleased` became `## [0.2.3] - 2026-11-30` and no other line changed; the release notes began with the overview and its `[log]` link to `#v0-2-3` and did not end in `---`. `publish.py dry-run` was not used: it runs the full build and packaging but only describes the edits.
- Log-link check: `test_publish_flow` 39 passed (6 new), `test_package_check` 29 passed (1 new), `test_check_console` 1 passed, `test_precommit_secret` 3 passed; `build.py check` passed on the repo's `CHANGELOG.md`.
- Not run: `publish.py` in any mode.

## Further fixes

- `vsce package` (4.1.1) by default rewrites `#12` issue references and relative links in the packaged README and changelog, so a changelog holding either failed the byte comparison. `build.py package` now passes `--no-rewrite-relative-links` (`cmd_package.vsce_args`), which leaves both files byte for byte, issue references included. `extension/README.md` holds only absolute `https` links; a test keeps it that way, since a relative one would now break on the Marketplace.
- The user-name scan matched whole words, so an account named `root`, `build` or `user` failed `build.py check` and `build.py package`. Names in `cmd_package.GENERIC_USERS` now count only inside a home-folder path (`/home/<name>`, `/Users/<name>`, `\Users\<name>`, `~<name>`). Every other name is refused as a word, as before.
- A wrong `[log]` link under a bare `## Unreleased` heading was never checked. `publish_flow.apply_version` now runs `log_link_problems` on the renamed text and writes all three version files only after every edit has passed.
- Wording in `plans/README.md`, `plans/findings_surfacing.md` and `docs/PROVENANCE.md` now names the current heading form; `docs/PROVENANCE.md` also names the heading-form and `[log]` link checks.

Verification:

- Throwaway extension in `d:\tmp`, installed `vsce` 4.1.1: without the flag the changelog and README were rewritten; with it both were unchanged.
- `test_package_check` 33 passed, `test_publish_flow` 40 passed, `test_check_console` 1, `test_precommit_secret` 3, `test_data_paths` 4, `test_entry_dispatch` 40 run with 1 skipped, `test_cmd_test_npm` 4, `test_screens_cmd` 15, all passed.
- `build.py check`: passed.
- `build.py package`: passed twice, once with a temporary `#12` line in `CHANGELOG.md` (removed afterwards) and once on the final file. Extension tests 865 of 865; 576 files; the extension activated and opened every tab; `extension/CHANGELOG.md` was byte-identical to the root file.

## Open items

- The saropa.com changelog page is not live, so the `[log]` links return 404.
- saropa.com's `data/developer-changelogs.json` still lists `extension/CHANGELOG.md` for this product, next to `CHANGELOG.md`. That file is no longer tracked.
