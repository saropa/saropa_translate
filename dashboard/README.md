# Dashboard pages (WS08)

The reporting and configuration pages of the translation hub. One set of files serves these hosts
(ruling D26 and the WS13 shared-pages proposal):

| Host | How it loads the pages | Transport (`js/data.js`) |
|---|---|---|
| Static report (`translate.py report --format html`) | `hub.report.html_out` inlines every file into one `report.html` with the data embedded | `embeddedTransport`, never live |
| Live dashboard (WS11 daemon, loopback only) | the daemon serves this folder | `browserTransport` (the WS11 API below) |
| Extension tests | the real scripts run in a fake window; `extension/test/webviewTransport.js` sets `window.saropaTransport` | a `postMessage` transport answered by `extension/src/bridge.ts` |

## Files

| File | What |
|---|---|
| `index.html` | The shell. No visible text; `data-inline` marks the files the static report inlines |
| `css/tokens.css` | Every color, light and dark (explicit `data-theme` and the system preference) |
| `css/dashboard.css` | Layout; colors only through tokens; works at about 380 px, tables scroll in their own container |
| `css/components.css` | Component styles, state colors and motion; motion stops for reduced-motion users |
| `js/components.js` | Result tiles, coverage meters, progress bar, step tracker, activity log, job panel (usage note at the top) |
| `js/progress.js`, `css/progress.css` | The standalone Progress block: line chart over time, donuts of coverage, review states and engine mix (usage note at the top of the script; not on a page yet) |
| `strings.en.json` | Every visible string. A translation is `strings.<locale>.json` with the same keys; missing keys fall back to English |
| `js/i18n.js` | `t(key, params)` |
| `js/data.js` | The data layer and its transports; the only file that calls `fetch` |
| `js/ui.js` | DOM helpers; text is set with `textContent` only (audit values are untrusted) |
| `js/pages.js` | Overview, Project, Language, Findings, Quality levels, Key scan, Model choice, Configuration, Jobs and alerts, Logs, PC profile, Setup |
| `js/app.js` | Navigation, hash routes (`#/project/<name>`), theme toggle, boot |

## Data

Pages read the `report-data.v1` views built by `scripts/.shared/hub/report/` (Python). Every number,
share and state is computed there, once, so the pages, `report.md` and the CSV files agree. Shares are
floored to one decimal and only a present and clean set reads 100% (hub plan 4.4).

The Progress block takes its own view, `progress-view.v1`, printed by
`translate.py status progress <project> --json` from the history in `<hub folder>/history/`. It is not
one of the transport views below: the page that places the block passes the data in.

## Transport interface

```js
transport.live                      // true when actions can reach the hub
transport.load({view, params})      // Promise of one view; {strings: true, locale} for the catalog
transport.act({kind, ...})          // Promise of the action result
```

Views: `meta`, `overview`, `project {name}`, `language {locale}`, `findings`, `levels`, `models`,
`config`, `jobs`, `pc`, `setup`, `keyscan`, `logs`, `log {id, offset}`.

`logs` and `log` exist only on the live dashboard (the daemon answers them from the log folders,
`daemon/logs_view.py`; a static report has no logs). `logs` lists the newest logs of the hub's dated
reports folder, the tool's reports folder and each registered project's `reports` folder, newest first:
`{folders, hub_folder, logs: [{id, name, what, project, at, size, outcome, code, cause, path}]}`, with
`outcome` one of `done`, `failed`, `stopped`, `running`, `ended`, `unknown`. `log` answers one log by the
`id` the listing gave (never a path; an id not in the current listing is 404) from byte `offset`:
the listing fields plus `text`, the next `offset`, and `cut` (true when a first read of a long log starts at
its newest part), for a live tail. The Logs page reads an open running log every 2 s and the list every 5 s. A job row of the `jobs` view
carries `log_id` when its run wrote a log, so the Jobs page links to it (`#/logs/<id>`).

Actions the live pages send (answered by the daemon or the extension, never by a static report):

| `kind` | Fields | Answer |
|---|---|---|
| `levels.preview` | `action`, `filters` (C12 scopes, or `selection`) | `hub.report.levels.preview` result |
| `levels.apply` | `action`, `filters`, `reason` | `{queued, affected, refused, jobs}` (one `change` job per project writes through WS09; `queue` also queues translation jobs) |
| `settings.change` | `request` (a C15 change request) | `hub.settings.apply_change` result as `{status, problems}` |
| `keys.set`, `keys.delete` | `engine`, `value` (set only) | C13 `set_key` / `delete_key`; the value is never echoed |
| `setup.apply` | `item_id`, `confirmed_by: "click"` | C16 `apply` result |
| `keyscan.preview_remove`, `keyscan.remove` | `project`, `keys` | preview `{lines}`; removal `{queued, jobs, source_edits, text}`, a `change` job that writes through C6 (WS23) |
| `proposals.list`, `proposals.approve`, `proposals.reject` | `request_id` (approve and reject) | agent proposals (WS25, access level `ask`): `{proposals}`; a decision answers the result record (`state` `queued` with `job_id`, `done`, `refused` or `rejected`) |

Daemon routes (WS11 `scripts/.shared/daemon/api.py`, served by `server.py`): `GET /api/view/<name>?<params>`,
`GET /api/strings?locale=`, `POST /api/action`, with the session token in the `X-Saropa-Session`
header (plan 10.3). Each action is answered by `daemon/hub_backend.py` with the hub call in the table
above. A refused action answers `{ok: false, error: {code, problems}}` with an HTTP error status;
`browserTransport` rejects with an error carrying `code` and `problems`, and the pages show the
problems under the outcome line.
