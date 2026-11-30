# Saropa Translate for VS Code

The VS Code side of the Saropa translation hub. This build shows **audit reports only, read only**:
the dashboard and findings pages built from the newest audit of a saropa_translate checkout. It runs
no translation, and it offers no job control, setup fix, notification or live dashboard.

It holds no translation logic: every number and check comes from the Python core in the checkout,
through the read-only command `scripts/translate.py report`. Audits are made outside the extension
(`scripts/translate.py audit` in the checkout).

## Set up

The project is always the folder open in the VS Code window; it is never asked for. With several
folders open it is the folder of the active editor, else the first one with translation files.

1. An installed copy needs to know where the tool itself is (its saropa_translate download, not your
   project): command **Saropa Translate: Set the translation tool location**. A copy found among the
   open folders is offered. It runs Python from that folder, so use only a checkout you trust.
2. Python: the `saropaTranslate.pythonPath` setting; empty means `py -3` on Windows, `python3`
   elsewhere.
3. Hub data (audits, settings): the `saropaTranslate.dataPath` setting; empty means
   `SAROPA_TRANSLATE_SETTINGS_DIR`, then `%LOCALAPPDATA%\saropa-translate`.

Commands: **Open dashboard**, **Show findings**, **Refresh**, **Status menu**, **Set the
translation tool location**.

The notification, poll and setup-check settings apply only to builds with translation features.

## Page runs

A running page action shows its current step, done of total where the output says, the time elapsed
and a Cancel button. It ends with a summary. The full output, without color codes and secrets, is in
`reports/<date_time>_saropa_translate.log` under the open folder (the hub data folder when none is
open). The extension does not edit `.gitignore`; it says when git does not ignore that folder.
Audit runs show counts by severity, language and problem type.

There are no modal dialogs, terminals or output channels: confirmations are inline on the page, and
commands that need typing at your own console are shown for copying. Run audit asks nothing; the
first audit keeps the detected translation settings in the hub data folder, and **Save Project
Settings** (Settings page) is what writes them into the project.

## Build, test and package

```bat
cd extension
npm install
npm test                    :: compile, then the unit tests (Node's built-in runner)
npm run test:integration    :: a real Extension Development Host (downloads VS Code once; local)
cd ..
py -3 scripts/build.py package
```

`build.py package` compiles, tests and writes `extension/saropa-translate-<version>.vsix`, then
refuses the file if it holds anything outside the allowlist, a drive path or a secret.

Dev packages: `typescript`, `@types/vscode`, `@types/node`, `@vscode/test-electron`,
`@vscode/vsce`. The extension has no runtime dependency.

Test bundles in `test/fixtures/` and `media/error-bundle.json` are written by the Python core from
the report fixtures: run `extension/test/make_fixtures.py` after a change to the report views.

## Translation features flag

`src/features.ts`, `TRANSLATION_FEATURES`: `false` in this build. `true` turns the daemon status
poll, notifications, job controls, live dashboard, setup check and fixes back on.

## Web view style

Follow the [VS Code webview guidelines](https://code.visualstudio.com/api/ux-guidelines/webviews).

- Colors, fonts: `--vscode-*` theme variables only; check light, dark and both high contrast kinds.
- Buttons: Title Case labels, secondary by default, at most one primary per page
  (`PRIMARY_ACTION` in `src/pageRender.ts`); links only for navigation.
- Headings, field labels and messages: sentence case.
- Status lines pair color and motion with words or a mark, and stop moving under reduced motion.
- No style attributes, external files or new dependencies (content security policy).
- Sidebar pages are styled in `src/pageStyle.ts`; the dashboard inside VS Code in
  `dashboard/css/vscode.css`.

## Files

| File | What |
|---|---|
| `src/extension.ts` | Activation, commands, the tool location, reports, and the translation features |
| `src/features.ts` | The flag for translation features and the commands it hides |
| `src/runner.ts`, `src/runReport.ts`, `src/logFile.ts` | A streamed page run, its progress and summary, and its log file |
| `src/paths.ts` | Where the checkout and the hub data are |
| `src/statusBar.ts` | Status bar states and the hub catalog's reason words |
| `src/daemonClient.ts` | The loopback API client; the token stays in the extension |
| `src/bridge.ts` | The webview `postMessage` bridge and its gate |
| `src/fallback.ts` | Read-only pages from `translate.py report --format json` |
| `src/notifier.ts` | Notification limits and the events between two status documents |
| `src/setup.ts` | Setup check items, consent text, fix command lines |
| `src/pageRender.ts`, `src/pageStyle.ts` | The sidebar pages' markup and styles |
| `src/webviewHtml.ts`, `src/panel.ts` | The webview page with its content security policy |
| `src/contract.ts` | Daemon API names (a test checks them against `daemon/api.py`) |
| `media/webviewTransport.js` | The pages' data transport inside the webview |
| `l10n/bundle.l10n.json`, `package.nls.json` | Every user-facing string |
