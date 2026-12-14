# Error handling audit

Owner demand: errors are trapped and reported everywhere non-trivial. The facility is `extension/src/errorReport.ts` (reportError, safe, safeHandler, safeCommand, installGlobalSafetyNet) and `extension/src/safeSpawn.ts`; the page twin is `kit.reportError` in `dashboard/js/screens/kit.js`.

Method: a heuristic scan of `extension/src` and `dashboard/js` (first pass, not a proof). A site counts as trapped when it sits inside a `try { }` block or within six lines of `.catch(`, `safe*(` or `reportError(`. A trapped site can still swallow its error silently (an empty `catch`); the ones that handle tool output are listed under Gaps in the Python and hub section. Event listeners are DOM or editor callbacks: counted per file, not listed by line.

## Totals

Re-scan of `extension/src` (every `.ts` file outside `test/`), run after the long-tail pass. Method: a line scanner (throwaway script, not committed) that skips comment lines, matches one regular expression per category, and counts a site as trapped when it sits inside an open `try { }` block or when `.catch(`, `safe(`, `safeHandler(`, `safeCommand(`, `safeSpawn(`, `safeCall(`, `traced(` or `reportError(` appears within six lines before or after it. The same scanner on the tree before this pass gave 388 sites and 68 flagged, so the two numbers compare. The dashboard (`dashboard/js`) is not part of this scan: its groups G7 and G8 were closed earlier and are unchanged.

A flagged site is not always open: the scanner cannot see a trap that sits behind a named wrapper, in a promise executor or in the registry. Every one of the 50 flagged sites is listed with its disposition under "Flagged by the re-scan"; none is an untrapped failure path.

| Category | Sites | Flagged (before) | Flagged (now) |
|---|---|---|---|
| command | 3 | 0 | 0 |
| webview message handler | 1 | 0 | 0 |
| op/screen handler | 27 | 23 | 24 |
| child process | 7 | 2 | 2 |
| fs read/write | 99 | 3 | 3 |
| network | 1 | 1 | 1 |
| timer/scheduler | 28 | 10 | 7 |
| event listener | 60 | 22 | 6 |
| JSON.parse | 36 | 0 | 0 |
| promise chain w/o catch | 15 | 4 | 4 |
| void promise | 114 | 3 | 3 |
| **All** | 391 | 68 | 50 |

Note on op handlers: the `handle(op, args, ctx)` sites are reached through `screenPanel.dispatch` (one try/catch that reports with the stack and draws the card line), and every tab controller is wrapped once in `screens/tabs/registry.ts` (`wrapTab`), so no tab op can fail unseen; the scanner flags them because the wrapper is not within six lines of each definition. The first-pass table (558 sites, 187 untrapped, `extension/src` and `dashboard/js` together) is retired: its regular expressions are not recoverable, so its numbers cannot be compared with this scan.

### Flagged by the re-scan (50 sites, all trapped or not a failure path)

- op/screen handler, 24: 22 tab `handle` definitions and nested `overview.handle` / `issuesTab.handle` / `problems.handle` calls (all inside the `wrapTab` registry wrapper, `screens/tabs/tabTrap.ts`); `screens/tab.ts:442` interface member (no body); `bridge.ts:123` (its own try/catch answers the page and reports unexpected failures).
- child process, 2: `checks/types.ts:112` interface member; `logFile.ts:85` `runRule` (the only caller `isProtectedFolder` catches, reports a failure other than the rule's exit 3, and answers "protected" when unsure).
- fs read/write, 3: `daemonClient.ts:50` (the read sits in the function's try); `extension.ts:744` (`pageStrings` catches a missing or damaged fragment itself); `logFile.ts:200` (`mkdirSync` throws on purpose, every caller reports it in its own card).
- network, 1: `daemonClient.ts:97` `http.request` inside the Promise executor (a throw rejects, `DaemonClient.call` turns it into the offline HubError that the screens report).
- timer/scheduler, 7: `checks/scheduler.ts:931` and `:933` (`watch` is a `safeHandler` constant); `checks/watch.ts:23` (interface member); `extension.ts:3071`, `hover.ts:249` and `siblings/chats.ts:45` (a bare `resolve`, no body to fail); `processTree.ts:191` (the default timer factory; every callback handed to it is a `safeHandler`).
- event listener, 6: `daemonClient.ts:102`, `:115`, `:124`, `:126`, `:134` (each body is a try/catch that rejects the request, or is `reject` itself); `services/helper.ts:302` (`take` is a `safeHandler` constant).
- promise chain w/o catch, 4: `extension.ts:469` and `:3068` (two-argument `then`, the rejection handler answers); `screens/runService.ts:2166` (two-argument `then` ends with `endQueued`); `siblings/chats.ts:46` (two-argument `then`, the rejection is reported).
- void promise, 3: `checks/kinds/review.ts:134` (`Promise.allSettled` never rejects); `logFile.ts:85` (a synchronous call, not a promise); `screens/tabs/settings.ts:2613` (`void (await ...)` is awaited).

## Wired in this change (phase 2)

- Every registered VS Code command (`extension.ts` start(): `register`, the open-path link, the suite commands) goes through `safeCommand`.
- Screen messages: `onDidReceiveMessage` through `safeHandler`; the op and message dispatch catch in `screens/screenPanel.ts` reports with the full stack (the card text is unchanged); a page `clientError` reports through the facility with the page stack.
- Run spawn: `screens/runService.ts` reports a failed run end (spawn failure, bad exit, timeout) with command, exit code and stderr tail (quiet: the run card and its one failure notification already tell the person).
- Check child: `checks/scheduler.ts` runCheckChild reports spawn failure, timeout and overflow; the run call, lock-poll timer and repeat timer are trapped.
- Helper service: `services/helper.ts` reports a failed start (thrown and error event) and an error exit with the output tail (quiet: the Translate card shows the outcome and its fix).
- Hub command runner (`extension.ts` runner): spawn failure, timeout and over-large output reported with command and stderr.
- Timers in `extension.ts`: status poll, toast flush, status bar tick and sidebar tick trapped.
- `notifier.ts` NoticeGate: a notification that fails to show is reported.
- Global safety net: `installGlobalSafetyNet(process, ...)` in start(): unhandledRejection and uncaughtException that name this extension's own folder. Page side: window `error` and `unhandledrejection` in `dashboard/js/screens/host.js` now send the page stack and context.

## Python and hub side: how failures reach the extension

Channels: stderr lines `saropa-cause: {json}`, `saropa-progress:`, `saropa-refusal:` (parsed by `progressLine.ts`, worded by `causes.ts`); the exit code; JSON on stdout; the daemon's HTTP JSON error envelope (`envelope.ts`, `daemonClient.ts` HubError). Run children and the helper also write a live log (LiveLog).

Confirmed: a run that ends with a non-zero exit, a spawn failure or a timeout now reaches reportError with the stderr tail (runService.ts). A check child's spawn failure, timeout and overflow reach it (scheduler.ts). A helper start failure or error exit reaches it (helper.ts). The hub runner's spawn failure reaches it (extension.ts runner).

Gaps (non-zero exit or malformed output that is swallowed with no report; owner of each: follow-up group in the list below):
- `extension/src/screens/runService.ts` parseJson: unreadable stdout stays `null` with no report on purpose (most runs print prose, so a report per run would be noise); a hub crash is the exception: the crash envelope is read (see "Hub output" below) and a run that ends with exit code 70 reports the hub's plain words.
- CLOSED `extension/src/checks/scheduler.ts:135`: stdout that is not JSON still becomes `null`, and now reports `check output not json` (quiet, warning) with the command, exit code and the head of the output.
- CLOSED (G2) `extension/src/setup.ts` parseItems reports non-JSON or wrong-shaped output with its head (log only; the setup card is the notice).
- CLOSED `extension/src/checks/kinds/prereq.ts:23` and `:51`: an unreadable probe line reports `prereq probe parse`, an exit-0 answer of the wrong shape `prereq probe shape`, a start failure or bad exit `prereq probe exit` (all quiet: the Python card says it).
- CLOSED (G2) `extension/src/daemonClient.ts` reports a non-JSON body with its head; a 2xx answer with an unreadable body is now a HubError `bad-answer`, not `null`.
- CLOSED `extension/src/services/render.ts:186` and `services/lookup.ts:166`: an unreadable reply line still goes to `deps.log` and now also reports `render reply parse` / `lookup reply parse` with the head of the line.
- CLOSED (G2) `extension/src/extension.ts` `reportExit` is the one central check of a hub command exit code and stderr tail; the report command (exit 0 and 1 are answers) and the setup check use it.
- CLOSED `extension/src/screens/tabs/reviewModel.ts` jsonOf: a document that does not parse reports `review attention output` (quiet, warning) with the head of the output.
- CLOSED (G2) `logFile.ts` isProtectedFolder reports a probe that failed for a reason other than the rule exit 3, with its stderr tail. `screens/tabs/reports.ts:168`: child processes outside safeSpawn (non-zero exit and stderr are not reported). CLOSED: `git/gitCli.ts:61` (missing, timeout and a synchronous spawn throw report; a plain non-zero exit is an answer git callers read), `services/processes.ts:30` (failure and unreadable output report), `services/lookup.ts:145` (spawn throw, child error and a non-zero close report).
- Python side: the helper and CLI print the cause line, then exit with a code; there is no JSON error envelope on stdout for a CLI command that crashes before printing a cause (a Python traceback reaches only stderr). A traceback is kept in the run's log and the stderr tail of the entry; nothing parses it into a cause.

## Follow-up groups (long tail, one agent each)

| Group | Files with untrapped sites | Untrapped (excluding event listeners) |
|---|---|---|
| G2 extension/src top level (extension, suite, statusBar, logFile, ...) | 8 | 0 (closed) |
| G3 extension/src/screens (host, services, run, confirm) | 4 | 0 (closed) |
| G4 extension/src/screens/tabs | 0 | 0 (closed) |
| G5 extension/src/checks | 5 | 0 (closed) |
| G6 extension/src/services, git, siblings | 10 | 0 (closed) |
| G7 dashboard/js/screens/tabs | 15 | 0 (closed) |
| G8 dashboard/js (all) | 11 | 0 (closed) |

G3, G5 and G6 are closed: every listed site is wrapped with `safe`, an explicit catch or `reportError`; the declarations `screens/tab.ts:442` and `checks/types.ts:96` are interface members (no body to trap; their callers `act()`, the dispatch and `runCheckChild` are trapped), `review.ts:133` is `Promise.allSettled` (never rejects). Event listeners in these folders: every listener body is now trapped (see Remaining long tail).

Order of value: G2 (extension.ts has about 70 `void promise()` calls), G3, G5, G6, G4 (one op `handle` per tab: wrap with safeHandler at the registry so all 15 tabs are covered at once), then G7 and G8 (use `kit.reportError` in each catch and `.then` chain).

## Remaining long tail

Closed in this pass (`extension/src`):

- Event-listener bodies of every child process: `services/helper.ts` (`take`, `error`, `exit`, `spawn` and the stop command's listeners, the settle timer, the restart exit), `safeSpawn.ts` (data, error, close, stdin and the timeout timer), `checks/scheduler.ts` (stdout, progress, error, close, the progress and result listener fan-out that used to swallow a throwing listener, the watchdog), `screens/runService.ts` (error, close, stdin, taskkill), `services/lookup.ts` (stderr, stdin, error, close), `services/render.ts` (stderr, error, and a stdin error listener that did not exist), `processTree.ts` (every listener of the table reader and the killer), `daemonClient.ts` (response data, end and error, request timeout). Each body goes through `safeHandler` or a try/catch with a distinct context; a body that must settle a promise has an `onError` that settles it, so a throw cannot leave a run, check, start or request hanging.
- Floating promises: `extension.ts` `recoverFollowers`, `suiteHost.ts` envelope write, `languages.ts` pick source (the catch used to swallow), `projects.ts` idle runs retry (logged only), `checks/watch.ts` debounce flush.
- Child processes outside `safeSpawn`: every one reports its own failure (`runService`, `scheduler` check child, `helper`, `lookup`, `render`, `gitCli`, `processes`, the hub runner in `extension.ts`, `logFile` `isProtectedFolder`); none is silent. They are not moved into `safeSpawn` because they stream output or live for a long time, which `safeSpawn` (one run, collected output) does not model.

Nothing is left open in `extension/src`. Quiet is used where a card or toast already tells the person (run end, check card, helper card); a body that has no card of its own is not quiet.

Intentionally untrapped (a failure is the expected, harmless result and a report would be noise):

- `Intl` constructor and format calls that fall back to the default locale.
- `localStorage` reads and writes in the dashboard (private mode and quota errors); the page keeps working without them.

## Hub output: the crash envelope

`extension/src/hubCrash.ts` reads both shapes of a hub crash (fixtures in `extension/test/unit/hubCrash.test.ts`):

- CLI (exit code 70): `crashFromText(stdout)` / `crashFromValue(json)` give `what`, `why`, `todo`, `detail`, the hub's errors-log path and the exit code.
- Daemon HTTP 500: `envelopeError` keeps `error.cause` on `HubError.crash` and puts the plain sentence first in `problems`, so the card and the notification show it; `DaemonClient.call` also logs the reference and log path.
- `reportError` words any thrown `HubError` that carries a crash with the hub's what / why / todo and lists the hub's log as a path, unless the caller gave its own words.
- Consumers: `runService` (the run's cause, summary and log entry), `checks/scheduler.ts` (cause detail and log entry), `extension.ts` report command and setup check (the toast reads the crash sentence and the hub's todo instead of the last stderr line), and `reportExit` (the central hub-command exit report).

## Per file counts (flagged by the re-scan)

Only files with a flagged site are listed; each flagged site is explained under "Flagged by the re-scan" above. The dashboard rows are from the earlier groups and unchanged.

| File | command | webview message handler | op/screen handler | child process | fs read/write | network | timer/scheduler | event listener | JSON.parse | promise chain w/o catch | void promise |
|---|---|---|---|---|---|---|---|---|---|---|---|
| extension/src/bridge.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/checks/kinds/review.ts |  |  |  |  |  |  |  |  |  |  | 1 |
| extension/src/checks/scheduler.ts |  |  |  |  |  |  | 2 |  |  |  |  |
| extension/src/checks/types.ts |  |  |  | 1 |  |  |  |  |  |  |  |
| extension/src/checks/watch.ts |  |  |  |  |  |  | 1 |  |  |  |  |
| extension/src/daemonClient.ts |  |  |  |  | 1 | 1 |  | 5 |  |  |  |
| extension/src/extension.ts |  |  |  |  | 1 |  | 1 |  |  | 2 |  |
| extension/src/hover.ts |  |  |  |  |  |  | 1 |  |  |  |  |
| extension/src/logFile.ts |  |  |  | 1 | 1 |  |  |  |  |  | 1 |
| extension/src/processTree.ts |  |  |  |  |  |  | 1 |  |  |  |  |
| extension/src/screens/runService.ts |  |  |  |  |  |  |  |  |  | 1 |  |
| extension/src/screens/tab.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/after.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/benchmark.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/finish.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/issues.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/languages.ts |  |  | 6 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/overview.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/problems.ts |  |  | 2 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/projects.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/reports.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/review.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/settings.ts |  |  | 1 |  |  |  |  |  |  |  | 1 |
| extension/src/screens/tabs/tabTrap.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/translate.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/translators.ts |  |  | 2 |  |  |  |  |  |  |  |  |
| extension/src/screens/tabs/website.ts |  |  | 1 |  |  |  |  |  |  |  |  |
| extension/src/services/helper.ts |  |  |  |  |  |  |  | 1 |  |  |  |
| extension/src/siblings/chats.ts |  |  |  |  |  |  | 1 |  |  | 1 |  |
| dashboard/js/screens/tabs/activity.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/after.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/engines.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/finish.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/issues.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/languages.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/logs.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/overview.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/problems.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/projects.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/reports.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/review.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/settings.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/translate.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/tabs/website.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/app.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/components.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/data.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/pages.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/progress.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/benchParts.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/frame.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/host.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/kit.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/screens/pluralPreview.js |  |  |  |  |  |  |  |  |  |  |  |
| dashboard/js/ui.js |  |  |  |  |  |  |  |  |  |  |  |

## Untrapped sites by file (file:line)

### G2 extension/src top level (extension, suite, statusBar, logFile, ...)

Closed: every site below is now trapped (`void safe(...)`, `safeHandler` on listeners and timers, try/catch with `reportError` on file and parse failures, `reportExit` on hub command exits). Left as listed, with the reason in a code comment: bridge.ts handle (its own try/catch answers the page and now reports unexpected failures), daemonClient.ts request (a rejection becomes the HubError that the screens report), safeSpawn.ts timer (the callback's only call sits in a try), errorReport.ts listeners (the safety net itself), hover.ts delay (a bare resolve), extension.ts pause delay (a bare resolve), logFile.ts logPath mkdir (throws on purpose; every caller reports it in its card). The list is kept as the record of what was found.

**extension/src/bridge.ts**
- extension/src/bridge.ts:122 [op/screen handler] `async handle(message: unknown): Promise<BridgeAnswer | null> {`

**extension/src/daemonClient.ts**
- extension/src/daemonClient.ts:48 [fs read/write] `export function readSession(file: string, read: (f: string) => string = (f) => f`
- extension/src/daemonClient.ts:81 [network] `const req = http.request(call.url, { method: call.method, headers, timeout: call`

**extension/src/extension.ts**
- extension/src/extension.ts:142 [child process] `execFile(file, args, { env, timeout: timeoutMs, maxBuffer: MAX_OUTPUT, windowsHi`
- extension/src/extension.ts:179 [void promise] `available: (on) => void vscode.commands.executeCommand("setContext", CAPTURE_LOG`
- extension/src/extension.ts:286 [void promise] `openLog: (file) => void this.openFile(file),`
- extension/src/extension.ts:320 [fs read/write] `fs.mkdirSync(path.dirname(file), { recursive: true });`
- extension/src/extension.ts:321 [fs read/write] `fs.writeFileSync(file, body, "utf8");`
- extension/src/extension.ts:325 [fs read/write] `fs.mkdirSync(path.dirname(file), { recursive: true });`
- extension/src/extension.ts:336 [fs read/write] `remove: (file) => { fs.rmSync(file, { force: true }); } }, () => this.data(), ()`
- extension/src/extension.ts:365 [void promise] `set: (key, value) => void context.globalState.update(runService.${key}, value)`
- extension/src/extension.ts:374 [void promise] `fallbackNotice: (text) => void vscode.window.showWarningMessage(text),`
- extension/src/extension.ts:386 [void promise] `poll: () => void this.refresh(false),`
- extension/src/extension.ts:397 [void promise] `poll: () => void this.refresh(false),`
- extension/src/extension.ts:413 [void promise] `set: (key, value) => void context.globalState.update(screenKept.${key}, value)`
- extension/src/extension.ts:468 [void promise] `writesEnded: () => { void this.autoCommit.attempt(); this.afterRun.startPutOff()`
- extension/src/extension.ts:478 [void promise] `set: (id, open) => void context.globalState.update("screenFolds",`
- extension/src/extension.ts:650 [fs read/write] `return repo ? pageStrings(dashboardFolder(repo), vscode.env.language, (f) => fs.`
- extension/src/extension.ts:788 [void promise] `void vscode.window.showInformationMessage(t("Saropa Log Capture has no log yet. `
- extension/src/extension.ts:865 [void promise] `post: (message) => void panel.webview.postMessage(message),`
- extension/src/extension.ts:931 [void promise] `void vscode.commands.executeCommand("setContext", openedContext(id), true);`
- extension/src/extension.ts:956 [void promise] `void vscode.commands.executeCommand("setContext", openedContext("translate"), tr`
- extension/src/extension.ts:1209 [void promise] `void vscode.commands.executeCommand("setContext", MULTI_LANGUAGE_RUN_CONTEXT, on`
- extension/src/extension.ts:1218 [void promise] `void vscode.commands.executeCommand("setContext", PAUSE_AFTER_LANGUAGE_CONTEXT, `
- extension/src/extension.ts:1234 [void promise] `void this.rate.runChanged(run);`
- extension/src/extension.ts:1267 [void promise] `actions.unshift({ label: t("Open Log"), run: () => void this.openFile(file) });`
- extension/src/extension.ts:1273 [void promise] `actions.push({ label: t("Do not show again"), run: () => void this.stopRunNotice`
- extension/src/extension.ts:1293 [void promise] `actions.push({ label: t("Open Log"), run: () => void this.openFile(file) });`
- extension/src/extension.ts:1332 [fs read/write] `list: (folder) => fs.readdirSync(folder),`
- extension/src/extension.ts:1459 [void promise] `void vscode.window.showInformationMessage(t("No log has been written yet."));`
- extension/src/extension.ts:1470 [fs read/write] `.flatMap((folder) => logFiles(folder, (dir) => fs.readdirSync(dir)));`
- extension/src/extension.ts:1491 [void promise] `void vscode.window.showInformationMessage(t("No repair log has been written yet.`
- extension/src/extension.ts:1501 [void promise] `void vscode.window.showInformationMessage(t("No log has been written yet."));`
- extension/src/extension.ts:1510 [fs read/write] `fs.mkdirSync(folder, { recursive: true });`
- extension/src/extension.ts:1533 [void promise] `void vscode.window.showInformationMessage(t("No report yet. This project has not`
- extension/src/extension.ts:1539 [fs read/write] `fs.mkdirSync(out, { recursive: true });`
- extension/src/extension.ts:1567 [void promise] `void vscode.window.showWarningMessage(linkNotification(${failed} ${t("Open the `
- extension/src/extension.ts:1568 [promise chain w/o catch] `this.projectFolder()), ...(file ? [open] : [])).then((choice) => {`
- extension/src/extension.ts:1570 [void promise] `void this.openFile(file);`
- extension/src/extension.ts:1699 [void promise] `void vscode.window.showInformationMessage(t("Canceled; nothing changed."));`
- extension/src/extension.ts:1708 [void promise] `void vscode.window.showWarningMessage(t("That page does not exist. Open Saropa T`
- extension/src/extension.ts:1794 [void promise] `void vscode.window.showWarningMessage(found`
- extension/src/extension.ts:1796 [promise chain w/o catch] `: t("The Saropa Translate tool is not located yet. This is the tool's own folder`
- extension/src/extension.ts:1814 [void promise] `void vscode.window.showInformationMessage(t("Canceled; nothing changed."));`
- extension/src/extension.ts:1841 [void promise] `void vscode.window.showInformationMessage(t("Canceled; nothing changed."));`
- extension/src/extension.ts:1846 [void promise] `void vscode.window.showInformationMessage(linkNotification(t("Saropa Translate t`
- extension/src/extension.ts:1966 [void promise] `void vscode.commands.executeCommand("setContext", BUNDLED_CONTEXT, this.toolBund`
- extension/src/extension.ts:1970 [void promise] `void vscode.commands.executeCommand("setContext", TRANSLATION_CONTEXT, TRANSLATI`
- extension/src/extension.ts:1991 [void promise] `void this.refresh(false);`
- extension/src/extension.ts:2044 [void promise] `void this.gitApi();`
- extension/src/extension.ts:2058 [timer/scheduler] `const timer = setTimeout(() => {`
- extension/src/extension.ts:2065 [void promise] `void this.captureLog.connect();`
- extension/src/extension.ts:2218 [void promise] `void vscode.window.showInformationMessage(t("No agent proposal is waiting."));`
- extension/src/extension.ts:2224 [void promise] `void vscode.window.showInformationMessage(t("Canceled; nothing changed."));`
- extension/src/extension.ts:2232 [void promise] `void vscode.window.showInformationMessage(t("Canceled; nothing changed."));`
- extension/src/extension.ts:2278 [void promise] `void this.refresh(false);`
- extension/src/extension.ts:2333 [void promise] `void this.autoRestartRefusedHelper();`
- extension/src/extension.ts:2341 [void promise] `void this.idleRuns.tick(doc);`
- extension/src/extension.ts:2346 [void promise] `void vscode.window.showInformationMessage(t("Status refreshed: {state}.", { stat`
- extension/src/extension.ts:2388 [void promise] `void this.refresh(false);`
- extension/src/extension.ts:2404 [void promise] `stop: (jobId) => void this.sendJobAction({ kind: "jobs.cancel", job_id: jobId },`
- extension/src/extension.ts:2451 [promise chain w/o catch] `.then(() => vscode.window.showInformationMessage(t("Automatic actions are paused`
- extension/src/extension.ts:2482 [void promise] `void vscode.window.showInformationMessage(t("Alerts are back on: new wrong trans`
- extension/src/extension.ts:2497 [void promise] `void vscode.window.showInformationMessage(t("No per-language counts were reporte`
- extension/src/extension.ts:2516 [void promise] `void this.openFile(run.log);`
- extension/src/extension.ts:2542 [void promise] `void vscode.window.showInformationMessage(notice.text, ...actions.map((a) => a.l`
- extension/src/extension.ts:2549 [void promise] `void vscode.window.showInformationMessage(t("Path copied: {path}", { path }));`
- extension/src/extension.ts:2626 [void promise] `refresh: () => { void this.refresh(false); },`
- extension/src/extension.ts:2713 [void promise] `void vscode.window.showInformationMessage(t("Done: {job}.", { job: label }));`
- extension/src/extension.ts:2715 [void promise] `void this.refresh(false);`
- extension/src/extension.ts:2720 [void promise] `void this.refresh(false);`
- extension/src/extension.ts:2764 [void promise] `void vscode.window.showWarningMessage(linkNotification(${text} ${t("Open the lo`
- extension/src/extension.ts:2765 [promise chain w/o catch] `this.projectFolder()), ...(file ? [open] : [])).then((choice) => {`
- extension/src/extension.ts:2767 [void promise] `void this.openFile(file);`
- extension/src/extension.ts:2778 [promise chain w/o catch] `void vscode.window.showWarningMessage(attentionText(attention, t), ...buttons).t`
- extension/src/extension.ts:2778 [void promise] `void vscode.window.showWarningMessage(attentionText(attention, t), ...buttons).t`
- extension/src/extension.ts:2780 [void promise] `void this.fixSetupItem();`
- extension/src/extension.ts:2786 [void promise] `void vscode.window.showInformationMessage(t("The translation setup is ready."));`
- extension/src/extension.ts:2811 [void promise] `void vscode.window.showInformationMessage(t("No setup item can be fixed with a c`
- extension/src/extension.ts:2817 [void promise] `void vscode.window.showInformationMessage(t("Canceled; nothing changed."));`
- extension/src/extension.ts:2824 [void promise] `void vscode.window.showInformationMessage(t("Canceled; nothing changed."));`
- extension/src/extension.ts:2833 [void promise] `void vscode.window.showInformationMessage(result.text || t("The setup fix was ap`
- extension/src/extension.ts:2841 [void promise] `void vscode.window.showErrorMessage(linkNotification(result?.text || (error && i`
- extension/src/extension.ts:2844 [void promise] `void this.checkSetup(false);`
- extension/src/extension.ts:2869 [timer/scheduler] `pause: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),`
- extension/src/extension.ts:2929 [void promise] `void vscode.window.showErrorMessage(t("The background helper could not be restar`
- extension/src/extension.ts:2934 [void promise] `void vscode.window.showInformationMessage(t("The background helper was restarted`
- extension/src/extension.ts:2957 [void promise] `void this.helperUp();`
- extension/src/extension.ts:2995 [void promise] `void show(linkNotification(outcome.text), ...(fix ? [fix.label] : [])).then((pic`

**extension/src/hover.ts**
- extension/src/hover.ts:247 [timer/scheduler] `await new Promise<void>((resolve) => { deps.timers.setTimeout(() => resolve(), H`

**extension/src/logFile.ts**
- extension/src/logFile.ts:80 [child process] `void execFileSync(file, args, { windowsHide: true, timeout: 10_000, stdio: "igno`
- extension/src/logFile.ts:80 [void promise] `void execFileSync(file, args, { windowsHide: true, timeout: 10_000, stdio: "igno`
- extension/src/logFile.ts:184 [fs read/write] `fs.mkdirSync(folder, { recursive: true });`

**extension/src/safeSpawn.ts**
- extension/src/safeSpawn.ts:129 [timer/scheduler] `timer = setTimeout(() => {`

**extension/src/suiteHost.ts**
- extension/src/suiteHost.ts:99 [fs read/write] `fs.mkdirSync(storage, { recursive: true });`
- extension/src/suiteHost.ts:100 [fs read/write] `fs.writeFileSync(path.join(storage, JOURNAL_FILE), body, "utf8");`
- extension/src/suiteHost.ts:267 [void promise] `void vscode.window.showWarningMessage(this.deps.t("This link does not name a tex`
- extension/src/suiteHost.ts:278 [void promise] `void vscode.window.showWarningMessage(this.deps.t("This link does not name a pro`
- extension/src/suiteHost.ts:291 [void promise] `void vscode.window.showWarningMessage(this.deps.t("This link does not name a pro`
- extension/src/suiteHost.ts:311 [void promise] `void vscode.window.showInformationMessage(this.deps.t("The project {project} is `
- extension/src/suiteHost.ts:312 [promise chain w/o catch] `...(exists ? [open] : [])).then((pick) => {`
- extension/src/suiteHost.ts:314 [void promise] `void vscode.commands.executeCommand("vscode.openFolder", vscode.Uri.file(project`
- extension/src/suiteHost.ts:324 [void promise] `void this.join();`
- extension/src/suiteHost.ts:325 [void promise] `this.disposables.push(vscode.extensions.onDidChange(() => void this.join()));`

### G3 extension/src/screens (host, services, run, confirm)

**extension/src/screens/protocol.ts**
- extension/src/screens/protocol.ts:553 [JSON.parse] `return text.length <= MAX_COMMAND_ARGS ? JSON.parse(text) as unknown[] : null;`

**extension/src/screens/runService.ts**
- extension/src/screens/runService.ts:1702 [timer/scheduler] `outputTimer = setTimeout(() => {`
- extension/src/screens/runService.ts:1975 [timer/scheduler] `forced = setTimeout(() => finish(null), 5000);`
- extension/src/screens/runService.ts:2005 [timer/scheduler] `timer = setTimeout(() => halt("timeout"), limit);`
- extension/src/screens/runService.ts:2134 [promise chain w/o catch] `return queue.submit(submit).then(async (sent) => {`

**extension/src/screens/screenPanel.ts**
- extension/src/screens/screenPanel.ts:340 [void promise] `message: (raw) => void this.message(section, raw),`
- extension/src/screens/screenPanel.ts:356 [op/screen handler] `await this.act(ctx, () => this.controller(tab).handle(op, undefined, ctx));`
- extension/src/screens/screenPanel.ts:383 [void promise] `void this.message(sectionOf(tab), { type: "confirm", tab, confirmId: token });`
- extension/src/screens/screenPanel.ts:527 [void promise] `void this.deps.executeCommand(SHOW_RUN_COMMAND, run.id);`
- extension/src/screens/screenPanel.ts:531 [void promise] `void this.deps.runs.resume(run.id);`
- extension/src/screens/screenPanel.ts:612 [JSON.parse] `if (this.lastWriting !== "null" && stoppedWriting(JSON.parse(this.lastWriting), `
- extension/src/screens/screenPanel.ts:768 [void promise] `void this.deps.runs.resume(m.runId);`

**extension/src/screens/tab.ts**
- extension/src/screens/tab.ts:442 [op/screen handler] `handle(op: string, args: unknown, ctx: TabContext): Promise<void>;`

### G4 extension/src/screens/tabs (closed)

- All 15 tabs: `registry.ts` wraps every controller once (`wrapTab` in `screens/tabs/tabTrap.ts`). An op or confirm that throws is logged with `tab <id> op <op>` (quiet), the tab's busy state is released (`onFailureRelease`: engines parts, issues), and the error is rethrown so the host's dispatch catch draws the card line and raises the one notification. This closes every `handle` site and the nested `overview.handle` / `issuesTab.handle` calls (languages, problems, reports, translate), which run inside the wrapped `handle`.
- Void promises: `engines.ts` focus scan, `issues.ts` history read on open and `problems.ts` automatic language re-read go through `safe` and draw the failure in their own card (scan row, history note, language failure line with Try Again).
- Temp-file and folder hooks (`overview.ts`, `problems.ts`, `problemsFailed.ts`, `reportsInclude.ts`, `review.ts`) go through `traced`: the failure is logged with the paths, then rethrown to the clicked card.
- `reports.ts` `openInBrowser` runs the opener through `safeSpawn`; a failed opener is logged with command and stderr and the Reports card shows its line.

### G5 extension/src/checks

**extension/src/checks/kinds/prereq.ts**
- extension/src/checks/kinds/prereq.ts:51 [child process] `const probe = await ctx.exec(["-c", PROBE]);`

**extension/src/checks/kinds/review.ts**
- extension/src/checks/kinds/review.ts:133 [void promise] `void Promise.allSettled(Object.values(pending).filter((part) => part !== null));`

**extension/src/checks/scheduler.ts**
- extension/src/checks/scheduler.ts:150 [timer/scheduler] `const timer = setTimeout(() => {`

**extension/src/checks/types.ts**
- extension/src/checks/types.ts:96 [child process] `exec(args: string[]): Promise<CliResult>;`

**extension/src/checks/watch.ts**
- extension/src/checks/watch.ts:22 [timer/scheduler] `setTimeout(fn: () => void, ms: number): unknown;`
- extension/src/checks/watch.ts:28 [timer/scheduler] `setTimeout: (fn, ms) => setTimeout(fn, ms),`
- extension/src/checks/watch.ts:98 [timer/scheduler] `this.handle = this.timers.setTimeout(() => this.flush(), this.delayMs);`

### G6 extension/src/services, git, siblings

**extension/src/git/autoCommit.ts**
- extension/src/git/autoCommit.ts:229 [void promise] `void this.attempt();`
- extension/src/git/autoCommit.ts:240 [void promise] `void this.attempt();`
- extension/src/git/autoCommit.ts:432 [void promise] `void this.attempt();`

**extension/src/git/gitCli.ts**
- extension/src/git/gitCli.ts:61 [child process] `execFile(gitPath, args, { cwd, env, windowsHide: true, timeout: options?.timeout`

**extension/src/services/afterRunAuto.ts**
- extension/src/services/afterRunAuto.ts:165 [void promise] `void this.prepare(folder);`
- extension/src/services/afterRunAuto.ts:168 [void promise] `void this.runAuto(folder, "written");`
- extension/src/services/afterRunAuto.ts:233 [void promise] `void this.prepare(folder);`
- extension/src/services/afterRunAuto.ts:239 [void promise] `void this.runAuto(folder, wait.when ?? "after");`
- extension/src/services/afterRunAuto.ts:271 [void promise] `void this.runAuto(folder);`
- extension/src/services/afterRunAuto.ts:287 [void promise] `void this.prepare(folder);`

**extension/src/services/alwaysRemoveBroken.ts**
- extension/src/services/alwaysRemoveBroken.ts:87 [void promise] `void this.pass(data.project.name);`

**extension/src/services/helper.ts**
- extension/src/services/helper.ts:340 [void promise] `void pending.finally(() => { this.pending = null; });`
- extension/src/services/helper.ts:351 [void promise] `(this.deps.kill ?? ((c) => void c.kill()))(child);`
- extension/src/services/helper.ts:366 [timer/scheduler] `const timer = setTimeout(resolve, 10_000);`
- extension/src/services/helper.ts:385 [void promise] `void this.stop();`

**extension/src/services/lookup.ts**
- extension/src/services/lookup.ts:110 [timer/scheduler] `const timer = this.deps.timers.setTimeout(() => {`
- extension/src/services/lookup.ts:145 [child process] `const child = this.deps.spawn(context.python[0], args,`

**extension/src/services/processes.ts**
- extension/src/services/processes.ts:30 [child process] `execFile("powershell.exe", ["-NoProfile", "-NonInteractive", "-Command", READ_PR`

**extension/src/services/render.ts**
- extension/src/services/render.ts:269 [timer/scheduler] `return (this.deps?.setTimer ?? ((f: () => void, t: number) => setTimeout(f, t)))`

**extension/src/siblings/captureLog.ts**
- extension/src/siblings/captureLog.ts:164 [void promise] `void this.connect();`

**extension/src/siblings/chats.ts**
- extension/src/siblings/chats.ts:44 [timer/scheduler] `const timer = setTimeout(() => resolve(fallback), ms);`

### G7 dashboard/js/screens/tabs

Closed: every catch, timer, promise chain and handler reports through `kit.reportError` (screens) or `SaropaData.reportFailure` (browser dashboard) and draws the failure in its own card (`kit.showError`, `kit.guard`, `kit.guardTick`, `kit.listen`, `ui.guard`, `ui.showFailure`).

**dashboard/js/screens/tabs/activity.js**
- dashboard/js/screens/tabs/activity.js:194 [timer/scheduler] `timer = root.setInterval(function () { ctx.op("tail"); }, TAIL_MS);` (closed)

**dashboard/js/screens/tabs/engines.js**
- dashboard/js/screens/tabs/engines.js:95 [promise chain w/o catch] `clip.writeText(text).then(done, failed);` (closed)

**dashboard/js/screens/tabs/logs.js**
- dashboard/js/screens/tabs/logs.js:162 [timer/scheduler] `timer = root.setInterval(function () { ctx.op("tail"); }, ms);` (closed)

**dashboard/js/screens/tabs/problems.js**
- dashboard/js/screens/tabs/problems.js:1436 [timer/scheduler] `root.setTimeout(function () { if (focusNote === shownNote) { focusNote = null; d` (closed)

**dashboard/js/screens/tabs/projects.js**
- dashboard/js/screens/tabs/projects.js:301 [timer/scheduler] `root.setTimeout(function () { restoreFocus(busy); }, 0);` (closed)

**dashboard/js/screens/tabs/settings.js**
- dashboard/js/screens/tabs/settings.js:534 [promise chain w/o catch] `clip.writeText(copyText || text).then(function () { say("settings.copied"); }, f` (closed)

### G8 dashboard/js (all)

Closed with G7. Event listeners are counted per file in the table below and are all guarded now; the Intl and localStorage catches that fall back to a plain value are expected failures and are not reported.

**dashboard/js/app.js**
- dashboard/js/app.js:118 [promise chain w/o catch] `pages.routes[route.name](layer, route.params, meta).then(function (node) {` (closed)
- dashboard/js/app.js:146 [promise chain w/o catch] `return layer.strings(doc.documentElement.lang || "").then(function (strings) {` (closed)
- dashboard/js/app.js:149 [promise chain w/o catch] `}).then(function (meta) {` (closed)

**dashboard/js/components.js**
- dashboard/js/components.js:304 [timer/scheduler] `root.setTimeout(function () {` (closed)
- dashboard/js/components.js:310 [promise chain w/o catch] `Promise.resolve().then(fn).then(again, again);` (closed)

**dashboard/js/data.js**
- dashboard/js/data.js:58 [JSON.parse] `return JSON.parse(node.textContent);` (closed)
- dashboard/js/data.js:122 [promise chain w/o catch] `.then(function (response) {` (closed)
- dashboard/js/data.js:126 [promise chain w/o catch] `return response.json().then(function (body) {` (closed)

**dashboard/js/pages.js**
- dashboard/js/pages.js:173 [promise chain w/o catch] `return layer.view("overview").then(function (view) {` (closed)
- dashboard/js/pages.js:201 [promise chain w/o catch] `return Promise.all([layer.view("project", { name: params[0] }), layer.view("leve` (closed)
- dashboard/js/pages.js:238 [promise chain w/o catch] `return Promise.all([layer.view("language", { locale: params[0] }), layer.view("l` (closed)
- dashboard/js/pages.js:352 [promise chain w/o catch] `return layer.view("findings").then(function (view) {` (closed)
- dashboard/js/pages.js:416 [promise chain w/o catch] `return layer.view("levels").then(function (view) {` (closed)
- dashboard/js/pages.js:494 [promise chain w/o catch] `layer.act({ kind: "levels.preview", action: action, filters: scope() }).then(fun` (closed)
- dashboard/js/pages.js:504 [promise chain w/o catch] `.then(function (done) {` (closed)
- dashboard/js/pages.js:575 [promise chain w/o catch] `return layer.view("models").then(function (view) {` (closed)
- dashboard/js/pages.js:603 [promise chain w/o catch] `value: { model: m.model_id, version: v.tag }, reason: "" } }).then(function (res` (closed)
- dashboard/js/pages.js:630 [promise chain w/o catch] `.then(function (res) { holder.replaceChildren(settingsOutcome(res)); },` (closed)
- dashboard/js/pages.js:739 [promise chain w/o catch] `layer.act({ kind: "keys.delete", engine: row.engine }).then(function (res) {` (closed)
- dashboard/js/pages.js:758 [promise chain w/o catch] `layer.act({ kind: "keys.set", engine: row.engine, value: value }).then(function ` (closed)
- dashboard/js/pages.js:769 [promise chain w/o catch] `return layer.view("config").then(function (view) {` (closed)
- dashboard/js/pages.js:865 [promise chain w/o catch] `layer.act({ kind: kind, request_id: p.request_id }).then(function (res) {` (closed)
- dashboard/js/pages.js:882 [promise chain w/o catch] `return layer.act({ kind: "proposals.list" }).then(function (res) {` (closed)
- dashboard/js/pages.js:930 [promise chain w/o catch] `return layer.view("jobs").then(function (view) {` (closed)
- dashboard/js/pages.js:1009 [promise chain w/o catch] `return layer.view("jobs").then(function (next) {` (closed)
- dashboard/js/pages.js:1030 [promise chain w/o catch] `return layer.view("pc").then(function (view) {` (closed)
- dashboard/js/pages.js:1067 [promise chain w/o catch] `return layer.view("setup").then(function (view) {` (closed)
- dashboard/js/pages.js:1107 [promise chain w/o catch] `layer.act({ kind: "setup.apply", item_id: item.item_id, confirmed_by: "click" })` (closed)
- dashboard/js/pages.js:1120 [promise chain w/o catch] `return layer.view("keyscan").then(function (view) {` (closed)
- dashboard/js/pages.js:1196 [promise chain w/o catch] `layer.act({ kind: "keyscan.preview_remove", project: projectName, keys: chosen }` (closed)
- dashboard/js/pages.js:1201 [promise chain w/o catch] `layer.act({ kind: "keyscan.remove", project: projectName, keys: chosen }).then(f` (closed)
- dashboard/js/pages.js:1285 [promise chain w/o catch] `return layer.view("log", { id: row.id, offset: String(offset) }).then(function (` (closed)
- dashboard/js/pages.js:1403 [promise chain w/o catch] `return layer.view("logs").then(function (view) {` (closed)
- dashboard/js/pages.js:1451 [promise chain w/o catch] `return layer.view("logs").then(function (next) {` (closed)

**dashboard/js/screens/frame.js**
- dashboard/js/screens/frame.js:283 [timer/scheduler] `checkTimer = root.setInterval(tickActivity, RUN_TICK_MS);` (closed)
- dashboard/js/screens/frame.js:609 [timer/scheduler] `? root.setInterval(function () { kit.refreshTimes(screen); }, TIME_TICK_MS) : nu` (closed)

**dashboard/js/screens/host.js**
- dashboard/js/screens/host.js:481 [promise chain w/o catch] `fonts.load("16px codicon").then(function (faces) {` (closed)
- dashboard/js/screens/host.js:537 [webview message handler] `root.addEventListener("message", onMessage);` (closed)
- dashboard/js/screens/host.js:551 [timer/scheduler] `root.setTimeout(boot, 0);` (closed)

**dashboard/js/screens/kit.js**
- dashboard/js/screens/kit.js:89 [timer/scheduler] `root.setTimeout(fn, ms);` (closed)
- dashboard/js/screens/kit.js:1461 [timer/scheduler] `const timer = setTimeout(function () { if (note.remove) { note.remove(); } }, NO` (closed)
- dashboard/js/screens/kit.js:2149 [promise chain w/o catch] `clip.writeText(command).then(function () { say("kit.copy.done"); }, refused);` (closed)

**dashboard/js/screens/pluralPreview.js**
- dashboard/js/screens/pluralPreview.js:280 [promise chain w/o catch] `ctx.service("render", request).then(function (reply) {` (closed)
- dashboard/js/screens/pluralPreview.js:302 [timer/scheduler] `timer = root.setTimeout(send, delay);` (closed)

