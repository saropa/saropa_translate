# WS13: VS Code extension: cross-project reporting and configuration

Status (2026-11-30): tasks 1-5 and 7 were built, and the whole plan is now superseded by `plans/history/2026.12/2026.12.13/extension_ux.md` and the screen rebuild (see the 2026-11-30 status log entry); task 6 is replaced by the rebuild's per-tab visual check, which is not finished; translation features are now on in `extension/src/features.ts`; nothing is verified inside a real VS Code by a recorded owner check. Wave 5 for daemon-backed features; the webview host and the read-only reporting
pages can start in wave 3 against fixtures. Mode: CLOUD for TypeScript code and unit tests if Node is
available in the session (not stated; unverified); the real Extension Development Host check is LOCAL.
Branch: `ws13-extension`. Plan phase 8. Hub plan sections: 6.8, 6.9, 8.2-8.4, 10.3, 10.4, D3, D26, D27.
Owner ruling R28.

## Goal

Web interfaces inside VS Code for both cross-project reporting and cross-project configuration, plus
the status bar and notifications. The extension is no longer only a thin status client, but it still
holds no translation logic: all logic stays in the Python core and the daemon (plan 11).

## Rulings that bind it

- R28 (owner, 2026-11-29). **Reporting**: all projects at once, and by project, language, key and
  quality level (C12); job progress and alerts; expected model quality (C11, R24). **Configuration**:
  per-project and shared settings: languages, models and versions, glossary and do-not-translate lists,
  job schedules and limits, storage locations, API keys as present or absent only with replace and
  delete (R26), plus the configuration-check findings (WS06).
- Hub settings files are the source of truth (contract C15). Writes into other projects follow the
  existing approval rules: bug stubs only (D35) until the owner approves that project's migration.
- D1 (owner-queued jobs are the go-ahead), D27 (run controls owner only, loopback, per-session token),
  R24 (measured quality only, "not tested" otherwise), R26 (no key ever shown).
- UI rules: no first-person voice, all strings through `l10n()` or the shared string catalog, design
  tokens for colors, both themes, about 380 px width, every action gives a visible outcome.

## Proposal: one set of pages for the browser and VS Code

**Proposal (owner to confirm):** the reporting and configuration pages are built once in `dashboard/`
(WS08) as HTML, CSS and plain JavaScript with no framework, and are loaded both by the browser (static
report, later the daemon at `127.0.0.1`) and by a VS Code webview. The pages talk to one small data
layer, `dashboard/js/data.js`, with two transports: `fetch` to the daemon in the browser, and a
`postMessage` bridge in the webview that the extension answers from the daemon or, without a daemon,
from files read-only. The extension adds only the webview host, the bridge, the status bar, toasts and
commands.

## Owns

- `extension/` (new): manifest, activation, status bar, toasts, commands, webview host with content
  security policy, the `postMessage` bridge (`extension/src/bridge.ts`), `l10n` bundles for the
  extension's own strings, tests.
- `changelog.d/ws13.md`

Does not own the pages (`dashboard/`, WS08), the settings library (`hub/settings/`, WS07), the daemon
API (WS11) or the key store (WS20).

## Data contracts it consumes

| Contract | What | Provider |
|---|---|---|
| C5 | Audit results per project, language, key | WS07 |
| C11 | Expected model quality (measured or vendor, else "not tested") | WS15, WS17 |
| C12 | Quality levels and level actions | WS09 (store), WS07 (CLI actions) |
| C13 | API key status only: present or absent; replace and delete | WS20 |
| C14 | PC setup profile and setup gaps | WS18 |
| C15 | Settings view and change requests (below) | WS07 |
| Daemon API | Job queue, progress, alerts, run controls | WS11 |
| C8 | Configuration-check findings | WS06 |

### Contract C15: settings (owned by WS07, `scripts/.shared/hub/settings/`)

Read view `settings.v1`:

```json
{"schema": "settings.v1",
 "shared": {"languages": [], "model_selection": {}, "glossary": [], "do_not_translate": [],
            "schedule": {}, "limits": {}, "storage": {}},
 "projects": [{"name": "...", "editable": false, "editable_reason": "migration not approved",
               "settings": {"locales": [], "glossary": [], "do_not_translate": [], "parity_exceptions": []},
               "config_findings": []}],
 "keys": [{"engine_id": "...", "status": "present"}],
 "source": {"shared": "hub settings folder", "projects": "per project"}}
```

Change request: `{"scope": "shared" | "project:<name>", "path": "settings.locales", "value": ...,
"reason": "..."}`. The settings library validates it, writes the hub settings file atomically, records
history (who, when, old, new, reason), and refuses a project write when `editable` is false; for such a
project it returns a change set the owner's session files as a bug (D35). Model selection is written
through `hub.models` settings (WS17); keys only through C13; schedules and limits are read by WS11.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Extension skeleton, `l10n` bundles, status bar states (idle, waiting with the blocking signal, translating n of m, paused, error) against a mocked daemon | CLOUD if Node present | Unit tests per state |
| 2 | Webview host loading the shared `dashboard/` pages with a strict content security policy; `postMessage` bridge implementing the `data.js` interface | CLOUD if Node present | Bridge tests with fixture C5, C11, C12, C14, C15 data |
| 3 | Read-only fallback without the daemon: reporting pages from the latest audit file and settings files | CLOUD if Node present | Fixture folder renders every reporting page |
| 4 | Configuration actions through the bridge: settings change requests (C15), level actions (C12), key replace and delete (C13), job controls (daemon API); every action shows its outcome; disabled with the reason when a project is not editable | CLOUD if Node present | Tests per action against mocks; a non-editable project never sends a write |
| 5 | Toasts and notifications for job success, failure and progress with the plan 8.2 limits | CLOUD if Node present | Rate-limit tests |
| 6 | Screenshots of every page and state in the Extension Development Host, both themes, about 380 px | LOCAL | Owner sees them |
| 7 | Host the WS08 language picker, setup screen and key-scan views in the webview; fix and remove actions go through the bridge with the same preview-then-click rule | CLOUD if Node present | Bridge tests: no action message is sent before the confirming click |

## Dependencies and parallelism

Tasks 1-3 need WS08 pages and fixture contracts only. Task 4 needs WS07 C15, WS09 C12, WS20 C13 and
the WS11 API. Independent of WS12.

## Windows-specific notes

A named-pipe transport to the daemon (if WS11 chooses it) is Windows-specific: LOCAL-VERIFY.

## Open items

1. Whether the shared-pages proposal is accepted (one set of pages for browser and webview).
2. Whether per-project settings live in each project's `.saropa-translate/config.yaml` (plan 11) with
   the hub as editor, or in the hub with a project copy; how migration approval is recorded (D30).
3. Whether the webview talks to the daemon directly or only through the extension bridge, and how the
   D27 session token reaches the webview.
4. Whether the extension may write without the daemon running.
5. Whether shared settings may be changed by anyone other than the owner (D27 makes run controls owner
   only; settings are not covered).
6. Where settings history is stored before the translation memory exists (WS12 blocked).

## Open items found

1. Open item 1 (shared pages): built that way. The webview loads `dashboard/` unchanged through
   `media/webviewTransport.js`; the extension needed one WS08 fix (PC profile page, list values).
2. Open item 3 (token): decided in code. The webview never holds the D27 token and makes no network
   request; only the extension reads `daemon/session.json` and talks to the daemon. A session file
   that names any host other than `127.0.0.1` is ignored.
3. Open item 4 (writes without the daemon): decided no. Without the daemon the pages are read only
   (the bridge refuses every action); the one exception is a setup fix, which runs the CLI in a
   terminal where `setup fix` asks for a typed "yes" (owner request, 2026-11-29).
4. Plan 6.9 open detail "whether the toast limits in 8.2 apply to job alerts": decided yes for
   batching and the hourly cap; job events (success, failure, 25/50/75%) skip the severity filter
   and have their own switch, `saropaTranslate.toast.jobs` (default on). Daemon alerts map error to
   hard, warning to soft, info to info.
5. The Jobs page (WS08) has no job-control buttons; job controls are in the extension's status menu
   (run now, pause, resume, cancel, priority, position). `jobs.queue` has no extension UI yet: it
   needs the scope and window form (plan 6.9 "Scope and reorder"), which belongs on the dashboard.
6. The plan 6.8 status file under `%LOCALAPPDATA%` and a named pipe are not used: the daemon serves
   `GET /api/status` on loopback (WS11), which the extension polls every 5 s.
7. Proposal: `scripts/build.py test` could run `npm test` in `extension/` when Node is present, so
   the extension tests join the local publish checks. Not done: `cmd_test.py` belongs to WS01.
8. The extension tests cannot start VS Code in the cloud (the VS Code download is blocked), so the
   integration test is LOCAL (bugs/human/WS13_EXTENSION_HOST_CHECKS.md).

## Status log

- 2026-11-29 (cloud, Linux, Node 22.23.5, Python 3.13.18): tasks 1-5 and 7 done, plus the setup
  check and fixes on consent (owner request). Evidence: `cd extension && npm test`: 124 tests, 124
  pass (status bar states, daemon client, bridge with fixture C5, C11, C12, C14, C15 data and every
  action kind, the non-editable and preview-first gates, read-only fallback rendering every
  reporting page, toast limits including 1,000 and 5,000 findings, webview policy, setup consent,
  API drift against `daemon/api.py`, l10n completeness). `scripts/build.py test hub tooling`: 1232
  ran, all pass; `scripts/build.py check`: pass. Measured: the real `translate.py report --format
  json` over a temp hub folder with the fixture audit gave a fresh bundle the fallback loads.
  Unverified: everything inside a real VS Code (LOCAL-VERIFY, bugs/human/WS13_EXTENSION_HOST_CHECKS.md).
- 2026-11-29: `extension/package-lock.json` tracked; the secret guard skips npm integrity-hash lines in
  files named package-lock.json only (owner approval). `build.py test hub tooling`: 1268 ran, all pass.
- 2026-11-30: checked against the code (files and git history; tests not run). The screen rebuild
  (`extension/src/screens/`, `checks/`, `sidebar.ts`, `statusBar.ts`, `notifier.ts`) supersedes:
  task 1 (status bar: rebuilt), task 2 (webview host and bridge: screen panels), task 3 (read-only
  fallback: project check), task 4 (configuration actions: the screen tabs), task 5 (toasts:
  rebuilt notifier), task 6 (screenshots: per-tab visual check and `build.py screens`, still open
  there) and task 7 (language picker, setup, key scan: Setup and Audit tabs). The old pages
  (`panel.ts`, `pagePanel.ts`, `pageSpecs.ts`) are still in the tree until the rebuild removes them.
  `bugs/human/WS13_*.md` describe the old UI. Still open elsewhere: queueing a job with scope and
  window (open item 5; background runs not ruled, O3), and `build.py test` running `npm test` (open
  item 7; `build.py package` runs it). Open items 5 and 6 of the first "Open items" list: unverified.
