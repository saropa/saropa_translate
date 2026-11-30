# Saropa Translate for VS Code

The VS Code side of the Saropa translation hub: three screens (Setup, Audit, Run) over the project
open in the window, with checks that run by themselves.

It holds no translation logic: every number, check and write comes from the Python core, through
`scripts/translate.py` and `scripts/build.py`, or through the background helper when it runs.
A model run starts only from a click on its confirm button.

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

Commands: the sidebar entries open the screens. **Open dashboard** opens Audit > Overview and
**Show findings** opens Audit > Problems; **Open report in browser** (Audit menu) shows the report, or
the live page while the background helper runs.

## Runs

A run shows its current step, done of total where the output says, the time elapsed and a Stop
button, then a summary. The full output, without color codes and secrets, is in
`reports/<date_time>_saropa_translate.log` under the open folder (the tool's own folder for engine and
PC work and for a read-only project). The extension does not edit `.gitignore`.

There are no modal dialogs, terminals or output channels: confirmations are inline on the screen.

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
`@vscode/vsce`. The one runtime dependency is `@vscode/codicons` (VS Code's icon font).

Test bundles in `test/fixtures/` are written by the Python core from the report fixtures: run
`extension/test/make_fixtures.py` after a change to the report views.

## Translation features flag

`src/features.ts`, `TRANSLATION_FEATURES`: `true`. `false` builds a reports-only copy without the
daemon status poll, notifications, job controls, live page, setup check and fixes.

## Screen style

`docs/UI_STYLE_GUIDE.md`. The screens are `dashboard/screens.html` with `dashboard/js/screens/` and
`dashboard/css/`; the extension loads the page once and updates it by messages.

## Files

| File | What |
|---|---|
| `src/extension.ts` | Activation, commands, the tool location, and the translation features |
| `src/features.ts` | The flag for translation features and the commands it hides |
| `src/screens/` | The screen host, run service, confirmations and one controller per tab |
| `src/checks/` | The read-only checks that run by themselves |
| `src/sidebar.ts`, `src/sidebarModel.ts` | The sidebar entries, counts, options and menus |
| `src/inventory.ts` | Every command-line function and how a screen reaches it |
| `src/logFile.ts` | The log file of a run |
| `src/ratePrompt.ts` | The store rating request: when it shows, its wording and links, what each answer stores |
| `src/paths.ts` | Where the checkout and the hub data are |
| `src/statusBar.ts` | Status bar states and the hub catalog's reason words |
| `src/daemonClient.ts` | The loopback API client; the token stays in the extension |
| `src/bridge.ts` | The gate for actions sent to the background helper |
| `src/fallback.ts` | The Python command, child environment and screen strings |
| `src/notifier.ts` | Notification limits and the events between two status documents |
| `src/setup.ts` | Setup check items, consent text, fix command lines |
| `src/webviewHtml.ts` | The screen page with its content security policy |
| `src/contract.ts` | Daemon API names (a test checks them against `daemon/api.py`) |
| `l10n/bundle.l10n.json`, `package.nls.json` | Every user-facing string |
