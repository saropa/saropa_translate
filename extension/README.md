# Saropa Translate for VS Code (WS13)

The VS Code side of the translation hub: status bar, notifications, job controls, the shared
dashboard pages in a webview, and the setup check with fixes on consent. It holds no translation
logic (hub plan 11): every number, check and write comes from the Python core, through the daemon's
loopback API (WS11) or, without the daemon, through read-only `translate.py` commands.

## Build and test

```bat
cd extension
npm install
npm test                    :: compile, then the unit tests (Node's built-in runner)
npm run test:integration    :: a real Extension Development Host (downloads VS Code once; LOCAL)
code --extensionDevelopmentPath="%CD%"   :: run it from source
```

Dev packages (owner-approved, 2026-11-29): `typescript`, `@types/vscode`, `@types/node`,
`@vscode/test-electron`. Nothing else ships; the extension has no runtime dependency.

Test bundles in `test/fixtures/` and `media/error-bundle.json` are written by the Python core from
the WS08 fixtures: `python3 extension/test/make_fixtures.py` after a change to the report views.

## Files

| File | What |
|---|---|
| `src/extension.ts` | Activation, commands, the status poll, toasts, the setup check and fixes |
| `src/statusBar.ts` | Status bar states (pure) and the hub catalog's reason words |
| `src/daemonClient.ts` | The loopback API client; the token stays in the extension (D27) |
| `src/bridge.ts` | The webview `postMessage` bridge and its gate (C12, C13, C15, C16, WS23 rules) |
| `src/fallback.ts` | Read-only pages without the daemon (`translate.py report --format json`) |
| `src/notifier.ts` | Plan 8.2 toast limits and the events between two status documents |
| `src/setup.ts` | Setup check items, consent text, fix command lines |
| `src/webviewHtml.ts`, `src/panel.ts` | The webview page with its content security policy |
| `src/contract.ts` | Daemon API names (a test checks them against `daemon/api.py`) |
| `media/webviewTransport.js` | The pages' data transport inside the webview |
| `l10n/bundle.l10n.json`, `package.nls.json` | Every user-facing string (`vscode.l10n.t`) |

## Settings

`saropaTranslate.repoPath`, `dataPath` and `pythonPath` locate the hub (defaults: the folder above
this extension, `%LOCALAPPDATA%\saropa-translate`, `py -3`). `statusPollSeconds` (5),
`toast.minSeverity` (hard), `toast.batchMinutes` (10), `toast.maxPerHour` (3), `toast.jobs` (on),
`corruption.pauseAutomaticActions` (off) and `setup.checkUpdates` (on) are in the Settings UI.
