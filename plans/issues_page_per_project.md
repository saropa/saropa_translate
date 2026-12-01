# Issues page per project

Status: Proposal in progress. Backend (database, sync, CLI, contract) built; extension work not started.

## Requirement (owner, final)

The tool keeps its own internal database of issues per project, so the same issue is never shown
or detected as new again. Not Markdown files, not files in any project, not `bugs/` folders. The
extension is public: nothing depends on the owner's private paths, on `bugs/qa_queue`, or on Saropa
names. Existing project bug files are not imported. `bugs/qa_queue`, `qa_queue.py`, `qa_ledger.py`
and `findings qa` stay as they are.

## Store

- One SQLite database (stdlib `sqlite3`, WAL) at `<hub root>/issues/issues.db`; hub root as
  everywhere (`--settings-dir`, `SAROPA_TRANSLATE_SETTINGS_DIR`, `%LOCALAPPDATA%\saropa-translate`,
  `~/.saropa-translate`).
- Tables `schema_version`, `counters` (next number per project, never reused), `issues` (one row per
  project folder id and signature) and `events` (append-only history).
- Signature: 16 hex of SHA-256 over source, rule, locale, resource, key (U+001F separator).
- A damaged or foreign database is an error, never an empty list. Project-relative paths only.
- Code: `scripts/.shared/hub/issues/` (`store.py`, `signatures.py`, `sync.py`, `values.py`).

## Sources

From each `project-check.v1` result: `texts` (per check kind and language), `settings`
(configcheck rule id, with `--doctor`), `unused` (per English file), `extra` (per language), `saved`
(per project). Manual issues through `issues add`. Job failures as a source: later task, not built.

## Lifecycle (done by the tool)

- First sighting: new issue, next number.
- Seen again while open: count, samples and last-seen time only. No duplicate, no new number.
- Close an automatic issue only when its source ran in this check, completely, and its signature is
  absent (`check_passed`). A source that did not run leaves it unchanged ("not rechecked since").
- A closed signature that reappears is reopened with the same number and an event row.
- Manual issues: closed by the tool when the named text's value changed and no check fires on it
  (`value_changed`); otherwise only by an explicit "mark fixed" (`issues close`, records who). The
  tool reopens one when a check fires on its text again. An automatic issue cannot be closed by hand.

## Built (backend)

- [x] Database, signatures, sync, value reader (`scripts/.shared/hub/issues/`).
- [x] CLI `issues list|sync|add|note|close --json` (`scripts/.shared/hub/cli/issues.py`), catalog
  `hub/l10n/locales/en/issues.json`, row in `scripts/translate.py` and `scripts/README.md`.
- [x] Sync hooked into the project check after the history point; failure is `issues_error` in
  `project-check.v1`, never a failed check.
- [x] Contract `docs/contracts/issues.v1.md`, fixtures, `project-check.v1` update.
- [x] Tests `scripts/.shared/hub/tests/test_issues.py` (synthetic data, temp tool folder).

## Later: extension work (not started)

- [ ] Issues tab on the Audit screen: status summary (open, reopened, closed; broken and warning
  chips with status colors), filter (status, source, severity), list grouped by source, detail card
  (title, samples with file and line links, history events, note, "Mark fixed" for manual issues
  only, inline confirm).
- [ ] Move the Reported Bugs chip and Close Fixed Reports to a developer-only card.
- [ ] Daemon view `issues` and actions (list, add, note, close) so the screen needs no per-click
  process.
- [ ] Extension check kind for issues, the tab, l10n strings and an inventory control per R34.
- [ ] Real-window screenshots of the tab (LOCAL).
- [ ] Job failures as a source.

## Open items found

- `list` returns every issue; a project with a long history may need paging in the daemon view.
