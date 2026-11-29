# Dashboard pages (WS08)

The reporting and configuration pages of the translation hub. One set of files serves three hosts
(ruling D26 and the WS13 shared-pages proposal):

| Host | How it loads the pages | Transport (`js/data.js`) |
|---|---|---|
| Static report (`saropa-translate report --format html`) | `hub.report.html_out` inlines every file into one `report.html` with the data embedded | `embeddedTransport`, never live |
| Live dashboard (WS11 daemon, loopback only) | the daemon serves this folder | `browserTransport` (proposal for the WS11 API below) |
| VS Code webview (WS13) | the extension loads this folder and sets `window.saropaTransport` | WS13's `postMessage` bridge with the same three calls |

## Files

| File | What |
|---|---|
| `index.html` | The shell. No visible text; `data-inline` marks the files the static report inlines |
| `css/tokens.css` | Every color, light and dark (explicit `data-theme` and the system preference) |
| `css/dashboard.css` | Layout; colors only through tokens; works at about 380 px, tables scroll in their own container |
| `strings.en.json` | Every visible string. A translation is `strings.<locale>.json` with the same keys; missing keys fall back to English |
| `js/i18n.js` | `t(key, params)` |
| `js/data.js` | The data layer and its transports; the only file that calls `fetch` |
| `js/ui.js` | DOM helpers; text is set with `textContent` only (audit values are untrusted) |
| `js/pages.js` | Overview, Project, Language, Findings, Quality levels, Key scan, Model choice, Configuration, Jobs and alerts, PC profile, Setup |
| `js/app.js` | Navigation, hash routes (`#/project/<name>`), theme toggle, boot |

## Data

Pages read the `report-data.v1` views built by `scripts/.shared/hub/report/` (Python). Every number,
share and state is computed there, once, so the pages, `report.md` and the CSV files agree. Shares are
floored to one decimal and only a present and clean set reads 100% (hub plan 4.4).

## Transport interface

```js
transport.live                      // true when actions can reach the hub
transport.load({view, params})      // Promise of one view; {strings: true, locale} for the catalog
transport.act({kind, ...})          // Promise of the action result
```

Views: `meta`, `overview`, `project {name}`, `language {locale}`, `findings`, `levels`, `models`,
`config`, `jobs`, `pc`, `setup`, `keyscan`.

Actions the live pages send (answered by the daemon or the extension, never by a static report):

| `kind` | Fields | Answer |
|---|---|---|
| `levels.preview` | `action`, `filters` (C12 scopes, or `selection`) | `hub.report.levels.preview` result |
| `levels.apply` | `action`, `filters`, `reason` | `{affected}` (WS09 writes) |
| `settings.change` | `request` (a C15 change request) | `hub.settings.apply_change` result as `{status, problems}` |
| `keys.set`, `keys.delete` | `engine`, `value` (set only) | C13 `set_key` / `delete_key`; the value is never echoed |
| `setup.apply` | `item_id`, `confirmed_by: "click"` | C16 `apply` result |
| `keyscan.preview_remove`, `keyscan.remove` | `project`, `keys` | preview `{lines}`; removal through C6 or a change set (WS23) |

Proposed daemon routes for `browserTransport` (WS11 task 1 decides): `GET /api/view/<name>?<params>`,
`GET /api/strings?locale=`, `POST /api/action`, with the session token in the `X-Saropa-Session`
header (plan 10.3).
