# WS13: screenshots of the VS Code extension (task 6)

**Status: Closed 2026-11-30.** Obsolete for the old pages. New screens are screenshotted by agents from fixture data (`build.py screens`, D:\tmp\st_wt\visual_shots); that proves layout only. The owner's look at real data in a real VS Code window is in `bugs/human/EXTENSION_ON_REAL_PC.md`.

Plan: `plans/history/2026.11/2026.11.30/ws13_extension.md` task 6 (LOCAL). Hub plan 6.8: a change is done only when
seen in the Extension Development Host in both themes and at about 380 px.

**Why:** the cloud tests ran every dashboard page in a stand-in DOM through the real webview
transport and bridge, but nobody has seen the pages in a real VS Code webview, with VS Code's themes,
fonts and content security policy, or the status bar and notifications.

**Prerequisite:** Node 22 and VS Code on the PC. Once:

```bat
cd extension
npm install
npm run compile
```

Then start the Extension Development Host from the `saropa_translate` folder:

```bat
code --extensionDevelopmentPath="%CD%\extension"
```

A VS Code window opens with the extension loaded from source (after a code change: `npm run
compile` in `extension\`, then Developer: Reload Window). The extension finds the repository as the
folder above `extension`, and the hub data folder as `%LOCALAPPDATA%\saropa-translate`.

## Steps

Save each screenshot to `reports\screenshots\ws13\` as `<page>-<theme>-<width>.png`.

1. **Without the daemon.** The status bar (bottom left) reads "Translate: not running". Click it:
   the status menu opens. Choose **Open dashboard**. The pages show the latest audit, marked
   "static", with no action buttons. Screenshot every page (Overview, one Project, one Language,
   Findings, Quality levels, Key scan, Model choice, Configuration, Jobs and alerts, PC profile,
   Setup) in **Light+** and **Dark+** (File > Preferences > Theme > Color Theme).
2. **At about 380 px.** Drag the dashboard editor narrow (or split the editor three ways) until it is
   about 380 px wide. Screenshot Overview, Findings and Configuration in both themes. Tables scroll
   inside their box; the page itself does not scroll sideways.
3. **With the daemon.** In a terminal: `py -3 scripts\translate.py daemon serve`. Within 5 seconds
   the status bar changes to "Translate: idle" (or waiting, with the reason). The open dashboard
   reloads and is marked "live". Screenshot Configuration and Setup in both themes.
4. **Status bar states.** Screenshot the status bar for each state you can reach: idle, waiting (for
   example while the PC is in use), translating "n of m" (an owner-queued job), paused (pause it from
   the status menu), error, not running (stop the daemon).
5. **A notification.** Queue a tiny job and let it finish (or fail): one notification appears with
   the buttons Show findings, Snooze 24 h and Pause automatic actions. Screenshot it.
6. **Theme check.** In the dashboard, the theme toggle cycles system, light, dark. On "system" the
   page follows VS Code's theme (dark VS Code theme, dark page). Note the result: whether the
   webview's "system" follows VS Code's theme is unverified.

## Pass

Every page renders in both themes with no text in the key form (like `page.config`), no missing
colors, nothing cut off at 380 px; the status bar text matches each state; the notification has the
three buttons.

## Record

Paste "WS13 screenshots saved" (or what looked wrong, with the file name) into the project chat.
