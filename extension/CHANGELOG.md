# Saropa Translate extension changes

Find, translate and check the translation files of your projects in VS Code, with a local model on this PC.

**VS Code Marketplace** — [marketplace.visualstudio.com/items?itemName=saropa.saropa-translate](https://marketplace.visualstudio.com/items?itemName=saropa.saropa-translate)

**Source** — [github.com/saropa/saropa_translate](https://github.com/saropa/saropa_translate)

**Tool changes** — [CHANGELOG.md](https://github.com/saropa/saropa_translate/blob/main/CHANGELOG.md)

<!-- MAINTENANCE NOTES -- IMPORTANT --

    Format: Keep a Changelog (https://keepachangelog.com/en/1.1.0/); versioning: SemVer.

    Headings: the open section is headed "Unreleased" (one only; the pre-commit hook and
    publish.py read it). A release is "X.Y.Z" with no date, the heading publish.py writes. A
    section is published only when its git tag vX.Y.Z exists (git tag -l vX.Y.Z).

    Overview: every section opens with one plain-language line for users, then
    [log](https://saropa.com/developers/saropa-translate/changelog/<major>.x/#vX-Y-Z),
    the open section included. Untagged older versions with no link stay as they are.

    Groups, in this order: ### Added, ### Fixed, ### Updated, then ### Internal for changes no
    user would notice (the same groups as the root CHANGELOG.md). Sections are separated by a --- line.

    Published version: "version" in package.json.
-->

---

## Unreleased

Screens are calmer: sections fold, each warning is marked once, and fixable setup steps are yellow instead of red. Allow Changes and its new Disallow Changes are one click each and work when you click them. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-3)

### Added

- Added collapsible sections to every screen. The main status and the next step stay open; the rest
  starts closed, each header showing a count and a status color and icon. What you open or close is
  kept across rechecks, reopening the screen and restarting VS Code.

### Fixed

- Fixed the Setup check's Fix buttons appearing to do nothing: the question, the progress and the
  outcome (done, or why not, with Open Log) now show in the item's own row, and a failed fix is also
  written to the extension log. A click refused because of AI agent variables now says so.
- Fixed "Whether Ollama is running could not be checked" when another extension adds an AI agent
  variable to VS Code: the status read no longer needs a go-ahead.
- Fixed a setup problem being shown twice: the step's command and buttons are now in the step itself,
  and the separate "Next step" panel is gone.
  A stopped Ollama shows on its step card, with the command, Copy and Start Ollama.
- Fixed the model list flagging an upgrade on several rows: only the suggested model is marked, the
  model in use just says "in use", and each row states its status once.
- Fixed Try on 20 Texts, Start Ollama and other confirmed actions being refused as an AI agent
  session when the Claude Code extension was active in the same window: it adds
  `CLAUDE_AGENT_SDK_VERSION` to every extension's environment. A confirmed click no longer passes
  that one variable on; all other agent variables are still passed on and refused.
- Fixed a stopped model action showing only "The run did not finish": the screen now says why
  and what to do, including when Ollama is not running.
- Fixed Allow Changes needing two clicks: its first click only opened an inline question with a
  second Allow Changes button. Allow Changes is now one click on Overview, Translate, Review, the
  Problems notice and the developer project list, and an allowed project shows that it is with a
  one-click Disallow Changes. A spinner shows while the change runs, then the result.
- Fixed Allow Changes being refused as an agent session ("never given from an agent session") when
  the owner clicked it, because VS Code's process had inherited agent variables. For a clicked
  approval or disallow only, the variables the tool's guard reads are left out of that one run.
  Terminals, other commands and anything not started by a click keep them, and are still refused.
- Fixed a refused Allow Changes showing "The run did not finish" twice (top bar and card) with no
  reason. The result is shown once, beside the button, with the tool's own reason and Open Log.
- Fixed warnings stacked inside warnings on every screen. A warning or error is now marked once, by
  the outermost card or section that has it; rows, lines and confirmation bars inside it are drawn
  plain, and a badge with its own word ("Not installed") keeps the word as text. An error inside a
  yellow card still shows red. The Setup check, the Problems report list, the Setup step chart and
  the Review backups list now carry one marker for the group instead of one per row. Screen readers
  still hear the status word of each row.
- Fixed Overview offering Save to Project and a suggestion card's button twice while their own
  confirmation was open.

### Updated

- Changed the Setup model list: models too big for the graphics card, and models not on this PC with
  no known fit or test result, are in closed "Too big for this card" and "Other models" groups. The
  model in use and the suggested one stay in view.
- Changed Problems and Review to open only the first group of their lists. A filter or search on
  Problems opens the matching groups.
- Changed Setup to show red only for real failures (a check that did not finish, unreadable
  translation files, a damaged model file, missing tool files). Ollama stopped or not installed, a
  missing model and other fixable or not-yet-set-up items are now yellow warnings, on the step, the
  headline, the engine row, the tab badges and the sidebar.

---

## 0.2.2

This release makes the extension start again after 0.2.1 and fixes text counting on a fresh setup, the Flutter text list for apps that keep their files in lib/l10n, and failed checks that filled the Reports tab. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-2)

### Fixed

- Fixed 0.2.1 not starting ("Cannot find module './siblings/capture'"): the compiled `siblings`
  folder was left out of the install file. Packaging now also checks that every module the code
  loads is in the install file, and starts the built install file once in a separate VS Code window
  with its own profile, refusing it when it does not activate or a tab does not open.
- Fixed Run > Translate saying "The texts to translate could not be counted" on a fresh setup with no
  model chosen. The texts are counted, the engine checklist says "No model is chosen", and its button
  Choose a Model opens Setup > Engines.
- Fixed the Flutter text list on Run > Translate failing for a Flutter app whose `l10n.yaml` names
  `arb-dir: lib/l10n`: the folder and English file now come from `l10n.yaml`.
- Fixed a failing check running again on every tab switch and writing a new log into the project's
  `reports` folder each time, filling Audit > Reports. A check now reruns only when one of its own
  files changes, on Refresh, or a few minutes after it failed, and the same failure keeps one log.
- Fixed Setup > Settings telling an installed copy to run `python scripts/translate.py models table`,
  a path it does not have. "No model selected" now has a Choose a Model button that opens Setup >
  Engines.

---

## 0.2.1

The first Marketplace release: a user README with screenshots, Allow Changes before any write, model license reading, clearer unused-text lists and a rating request. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-1)

### Added

- Ready for the VS Code Marketplace and Open VSX: a README for users (features, requirements,
  getting started, settings), a current description, categories and keywords, and links to the
  source and issue tracker. Developer notes moved to `DEVELOPMENT.md`, which is not packaged.
- Added four screenshots to the README (Audit overview, Problems, Translate running, Setup), taken
  from test data.
- Added Read Model Licenses to Setup > Engines, shown once a model is downloaded. It reads the files
  on this PC and says how many models were recorded and how many need a person to read the license.
- Added a store rating request: a notification after the 2nd successful run, with Rate on Marketplace,
  Rate on Open VSX, Not now and Don’t ask again. Not now, or closing it, brings it back 10 successful
  runs later; the other three end it for good. Failed and stopped runs, automatic checks and the backup preview a screen reads by itself do
  not count.

### Fixed

- Fixed Audit > Overview saying "1 safe fixes written" when one fix went in and others were refused.
- Fixed Audit > Overview and Run > Translate offering buttons that were then refused for a project
  whose changes are not approved yet. Both now show Allow Changes in the headline (it asks inline
  first) and leave out the buttons that would write the project until it is allowed. Previews, links,
  exports and removing bad saved translations stay. A project the tool never changes says so.
- Fixed translate.json and the "Open finding" agent tool opening the wrong line for some texts (an
  ARB text named first in a description, a nested name used twice, a name written with escapes). The
  line now comes from the project check; without one, the file opens at the top and says so, and a
  language file that does not exist yet is reported as such.
- Fixed extensions that ship only `package.nls.json` showing no missing languages. Overview now lists
  the manifest when the settings leave it out, with an Add to Settings button, and Translate creates
  the missing `package.nls.<language>.json` files; its confirm bar says how many new files are made.
- Fixed Overview's project settings notes reporting comments, printed hints, country data files, generated
  and minified files as problems (thousands of false locale-list notes on large apps), and missing some
  real ones: an Ollama start or model download through a variable, untranslated VS Code message text
  written on the line after its call, and checks run through another script.
- Fixed Audit > Problems listing texts the code may still read among the unused texts. They now have
  their own group, "Maybe still used", after "Unused texts". Each row shows a "Maybe used" badge, says
  why in plain words (a name the app builds while it runs, the name still in the code, or a check that
  found too little to trust) and what to do next, and links to the place to check when there is one.
  These rows never offer Remove, and the unused group's count and the Unused chip leave them out.
  Results from an older tool version have no reason, so their rows show the built-name reason.
- Fixed projects with only English never showing their unused texts. Overview's Only English card now
  counts them, names the texts that may still be read apart, and has Show Unused Texts; Problems lists
  them instead of the "Only English so far" card. With no other language there is no Remove button:
  each row opens the text in the English file to delete it by hand.
- Fixed Overview showing no project settings notes for a project with no translation files, only
  English, or a file that does not load. The notes now appear under those cards and under the failure
  card, with the worst note's color, border and icon and what to do next.

### Updated

- Changed Test Drive Speed on Setup > Settings to check the folders first and ask before it writes,
  naming the test file size, the number of folders and any folder it skips. It now also says when a
  test file may be left behind.

---

## 0.1.0

First private build: audit reports, read only.

- Dashboard and findings pages built from the newest audit of a saropa_translate checkout.
- The checkout is chosen with a folder picker; an unset or wrong folder is reported.
- No translation commands: no job control, setup fix, notifications or live dashboard.
