# Saropa Translate extension: development notes

The user-facing description is `README.md` (it ships in the .vsix and is the Marketplace page).
This file is for working on the extension; `.vscodeignore` keeps it out of the package.

The extension holds no translation logic: every number, check and write comes from the Python
core, through `scripts/translate.py` and `scripts/build.py`, or through the background helper when
it runs. A model run starts only from a click on its confirm button.

## Tool location

An installed copy runs the tool bundled in `tool/` (copied by `build.py package`). A run from
source (F5) uses the checkout; command **Saropa Translate: Set the translation tool location**
points it at another one. It runs Python from that folder, so use only a checkout you trust.

## Build, test and package

```bat
cd extension
npm ci
npm test                    :: compile, then the unit tests (Node's built-in runner)
npm run test:integration    :: a real Extension Development Host (downloads VS Code once; local)
cd ..
py -3 scripts/build.py package
```

`build.py package` compiles, tests and writes `saropa-translate-<version>.vsix` in the repo root
(built in `extension/`, moved to the root only after every check passes), and
refuses the file if it holds anything outside the allowlist, a drive path or a secret, if a
relative `require` in its compiled code names a file it does not hold, or if it does not activate
when installed into a throwaway VS Code profile (temporary `--user-data-dir` and
`--extensions-dir`; needs VS Code's `code` command on PATH). A new folder under `src/` must be added
to `.vscodeignore` and the allowlist in `scripts/.shared/commands/cmd_package.py`; a unit test
fails until it is.

`CHANGELOG.md` in this folder is generated: `tools/changelog.js` copies the repo root
`CHANGELOG.md` here (`npm run changelog`), and npm's `vscode:prepublish` runs it before every
`vsce package`. The copy is git-ignored; edit the root file only. `build.py package` refuses a
`.vsix` without it.

Release: `py -3 scripts/publish.py dry-run`, then `py -3 scripts/publish.py full`
(see the docstring of `scripts/publish.py`).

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
