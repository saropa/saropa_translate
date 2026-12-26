# Setup > Languages sections

Setup > Languages was dense: the language list, the Add controls and the project fixes were all drawn open. They are now the closed sections Selected Languages, Add New Languages (with the language lists inside) and Fixes Needed (fix button at the top of its card), with the Save to Project bar outside every section.

## Finish Report (2026-12-26)

Scope: VS Code extension and dashboard screen; no Python change. Commits under review: c2976ce6 (its message describes other work), e66a45fa and 1d654fea.

### Change

- The three sections above, each with a count and remembered as opened by the person. Change Languages buttons elsewhere open the language sections.
- The Save to Project bar has its own line and left edge; the Fixes Needed card lines up with its section; the "click the refresh icon" sentence is gone.

### Defects found in review, now fixed

- A warning section closed by hand showed no fix button, including the files section.
- A header fix button ran with its section closed, so no progress was visible.
- A go-to request was used up by the loading page, leaving the sections closed.
- A go-to request replayed after Setup was closed and reopened, reopening sections the person had closed. The page now tells the host (`focusDone`), and request numbers are counted apart so a later one is not ignored.
- Fixes Needed vanished after a failed check with no language listed.
- Open Languages on Problems and Issues, and the `Setup > Languages` link in the "Only English so far" sentence, opened with the language sections closed.

### Warnings on Setup > Languages

| Warning | Fix in the same card |
| --- | --- |
| No language chosen | Add a Language |
| Competing language list files | Choose list file |
| Unreadable language list | the sentence saying what to change |
| Literal text in package.json | Fix Literal Text (read-only project: edit by hand) |
| Texts file not listed | Add to settings, or Add All |
| Changes not allowed | Allow Changes (switch) |
| No English file, or files problem | Choose English File and the file rows |
| Old project data | Allow Changes, or the buttons and sentences in that part |
| Added words (brand names) status | its header fix |
| Check failed | Try Again, log link |

### Verification

`npx tsc -p .` and `node --test` per file: languages.density 29, languages.tab 47, languages.legacy 18, languages.brands 24, languages.format 7, overview.screen 50, overview.controller 71, project.settings 34, screens.collapsible 17, screens.kit 85, webviewHtml 6, inventory 21, issues.screen 39, issues.controller 67, problemsPanel 34, problems.screen 87, problems.controller 125, reports.tab 51, translate.screen 102; all passed. `scripts/build.py check` passed. The screen was not rendered in VS Code.

## Finish Report (2026-12-26), section links and hardening

Scope: VS Code extension, dashboard screens, the Python link helper and three hub sentences.

### Section links

`[words](tab:ID#section)` opens a screen with that collapsed section open (`?project=NAME` before `#`; documented in docs/UI_STYLE_GUIDE.md 7.23). The dashboard, notices, tooltips, the `vscode://` address (`?section=`) and the terminal and report renderer read it. The request travels once, as a `section` host message after the tab's state, so nothing is replayed and nothing is redrawn: an open list inside a section stays. A section whose data is not read yet is waited for, until the person clicks or presses a key. It replaces the Languages-only focus state, `focusDone` and the `tab:languages:languages` form. Links and buttons that name a place on Setup > Languages name the exact section; step messages now point at After Translating, where steps are allowed and run.

### Hardening

- `kit.fold` hides its header fixes while open on every open and close, and opens the section when one is pressed, so a tab cannot omit either.
- An old-project-data row marked as a warning always says what to do. Old-data and Brand words warnings each have a test for their fix.

### Defects found in review, now fixed

The terminal and report renderer printed `#section` links as raw markup; a go-to was dropped before its section's data arrived; step messages led to a page without the steps; two buttons opened Languages with every section closed.

### Verification

Real Chrome (throwaway CDP script, `d:/tmp/lang_harness2/run.js`): mouse clicks and Enter and Space on headers, header fix buttons, go-to for every section, a link click, no script errors. The native drop-down popup itself cannot be observed headless; the list element and its value are unchanged.

