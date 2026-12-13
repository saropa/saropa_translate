# Issues page per project: finish report

The tool now keeps its own per-project issue record in a SQLite database in its data folder and shows it on Audit > Issues, so a problem it already knows is never shown as new. A review of the two commits found one real defect (a first-writer race on database creation), fixed in a follow-up commit; the remaining open items are in `plans/issues_page_remaining.md`.

## Built

- Backend (`scripts/.shared/hub/issues/`): `store.py` (SQLite, WAL, schema version, counters, events), `signatures.py` (16 hex of SHA-256 over source, rule, locale, resource, key), `sync.py` (lifecycle, manual-issue rules), `values.py` (current value of a named text).
- CLI `translate.py issues list|sync|add|note|close --json` (`cli/issues.py`), contract `docs/contracts/issues.v1.md`, catalog `hub/l10n/locales/en/issues.json`. The project check syncs after its history point; a failure is the optional `issues_error` field of `project-check.v1` and never fails the check.
- Extension: check kind `issues`, tab controller `issues.ts` and `issuesModel.ts`, screen `issues.js` with `issues.css` and `issues.en.json`; `issues` in `TAB_IDS`, `SECTION_TABS.audit`, sidebar, page tool list and function inventory. The Reported Bugs chip and Close Fixed Reports moved to a developer-only card on the Issues tab. Problems rows link to their open issue.
- Review fix: the tables of a brand-new database are re-read under the write lock before they are created, so a second first writer no longer fails with "table already exists". `IssueEvent.detail` is typed as the decoded object the tool sends.

## Decisions

- Numbers per project come from a counter row and are never reused; a reopened issue keeps its number.
- An automatic issue closes only when its source ran completely in the check and its signature is absent; a source that did not run, a cut list or a crashed settings rule leaves it unchanged.
- A damaged, foreign or other-version database is an error, never an empty list; the check kind turns it into a failed check with the last good list kept.
- Automatic issues cannot be closed by hand; manual issues close on a changed value with no check firing, or by an explicit Mark Fixed that records who.
- Only project-relative paths are stored; nothing is written into a project or a bug folder.
- Review nits left as they are: the CLI `add` accepts a drive-relative path such as `C:x` that the extension form refuses first; `issues list --number` reports a summary of that one issue only (the extension does not read it from that call).

## Tests

- `D:\Tools\Python\Python314\python.exe -m unittest test_issues` (in `scripts/.shared/hub/tests`): 29 pass (2 added: first-writer race, rollback of a failed sync; the race test fails on the previous `store.py`).
- `test_contract_fixtures`: 7 pass. `test_health`: 47 pass. `test_audit_qa_queue`: 28 pass.
- Extension (throwaway `D:\tmp\st_build\tsconfig.json`, `NODE_PATH=C:/Users/<user>/AppData/Roaming/npm/node_modules`, then `node --test` on `issues.kind`, `issues.controller`, `issues.screen`, `problems.controller`, `problems.screen`, `problems.fixtures`, `problems.kind`, `inventory`, `screens.host`, `screens.kit`, `sidebar`, `inline.anchors`): 264 pass, 0 fail (3 tests added for next step per source, example views and history).
- The only `tsc` error is the unrelated missing `@vscode/test-electron` module in `test/integration/run.ts`.

## Not verified

- Appearance of every state, in three themes, at 1280x800 and 380 px.
- Behavior in a real VS Code window against the real contacts and saropa.com projects.
- Two real processes writing the database at once (the race fix is covered with a simulated second connection).
- The packaged `.vsix` and where it writes.

## Owner steps (LOCAL)

- Take screenshots of every state of Audit > Issues in three themes, at 1280x800 and 380 px.
- Open contacts and saropa.com in a real window; confirm that issues appear from the tool's checks and that nothing is written into the projects.
- Package the `.vsix` and confirm it writes only under `%LOCALAPPDATA%\saropa-translate\issues\`.
- Run two writers against the database at once (a project check and an `issues add` together) and confirm neither fails.

## Ignore action

A follow-up slice lets a person ignore a known, accepted issue with a short reason (commits `ffa76ea`, `a018109`).

- Built: database layout 2 (nullable `ignored_at`, `ignored_by`, `ignore_reason`; status `ignored`), with an in-place migration from layout 1 in one transaction that adds only missing columns and rolls back on failure. CLI `issues ignore <folder> N --reason TEXT [--by WHO]` and `issues unignore <folder> N [--by WHO]` (number positional, as for `note` and `close`), `ignored` and `unignored` events, `summary.ignored`; contract, catalog and fixtures (`issues.ignored.json`, `issues-change.ignore.json`) updated.
- Rules: an ignored issue is still updated by checks but keeps its status, never counts toward `broken`/`warning` or the sidebar number, and is never raised as new. Absent from a complete run of its source, it closes by the normal rule with the ignore reason in the closing event. Stop Ignoring restores `reopened` when the last lifecycle event was a reopen, else `open`. Adding the text of an ignored hand-made issue returns it unchanged.
- Extension: Ignore opens an inline one-line reason field in the detail card and confirms inline; Stop Ignoring runs on its click. New Ignored segment, neutral status for ignored rows and cards, controls and inventory rows `issues.ignore` and `issues.unignore`.
- Review fix: the screen kept the reason field's marker after a successful ignore, so the field reopened with the old reason after Stop Ignoring.
- Tests: `test_issues` 37 pass (8 added: ignore, re-detect while ignored, close while ignored, unignore, refusals, add of an ignored manual issue, layout-1 migration, migration rollback); `test_contract_fixtures`, `test_l10n_hardcoded`, `test_l10n_t`, `test_cli_json_flags` pass (101 with `test_issues`). Extension `issues.kind`, `issues.controller`, `issues.screen`, `inventory`, `contract`, Problems, host, kit, sidebar, marker and style guards: 309 pass, 0 fail.
- Not verified: the Ignore flow in a real VS Code window and its screenshots in three themes; migration of a real layout-1 database written by the released build (covered by a synthetic layout-1 file only).

## Trend line

A follow-up slice adds a trend of opened and fixed issues per check to the Issues summary card (commit `ffffab2`).

- Built: an additive `trend` field on `issues list --json` (`issues.v1`) rather than a new subcommand, so the existing check kind reads it in the same call and no new control or inventory row is needed. Points `{checked_at, opened, fixed, open_total}`, oldest first, the newest 14 within 30 days. Read from the existing `events` table (`Store.project_events`, `sync.trend`/`trend_points`); no new table, no layout change. Contract, fixtures (`trend` in every `issues.*.json`, three points in `issues.ok.json`), hub catalog (`issues.summary.trend`, text output) and screen strings updated.
- Rules: a check is the group of events one sync wrote under one time stamp. Only sync-written events make a point (an automatic issue's `opened`, a `check_fired` reopen, a `check_passed` or `value_changed` close), told apart by action, reason and origin, never by the actor. `open_total` replays every event of the project, so ignores, unignores and hand changes between checks show in the next check's total; an ignored issue closed by a check counts as fixed.
- Extension: `trendView` (null below two points, malformed points dropped, bad counts read 0) and `IssuesState.trend`; the screen draws an inline SVG strip inside the summary card (bars up for opened, down for fixed, `--screen-fg` and `--screen-muted` only, no box or status marker of its own), with `role="img"`, the totals sentence as its name and shown under it, and per-bar tooltips. Fewer than two points: one plain neutral line.
- Limitation: a check that changed nothing writes no event, so it is not a point; the window therefore counts checks that changed the list, and the sentence says so. The style guide's "Show as table" alternative (6.3) is not provided; the sentence and tooltips are the text alternative.
- Tests: `test_issues` 44 pass (7 added in `TrendTests`: empty history, opened/fixed/open total per check, person actions, ignored issue closed by a check, the 14-check and 30-day window, CLI, damaged database); with `test_contract_fixtures`, `test_l10n_hardcoded`, `test_l10n_t`, `test_cli_json_flags`: 108 pass. Extension `issues.kind`, `issues.controller`, `issues.screen`, `inventory`, `style.guards`, `screens.kit`, `screens.host`, `contract`, `sidebar`, `problems.controller`, `problems.screen`: 290 pass, 0 fail (5 added); `suite`, `markers.screen`, `screens.status`: 56 pass.
- Not verified: the strip's look in three themes and at 380 px in a real VS Code window, bar contrast of `--screen-muted` against the card, and the trend against a real project's history.
