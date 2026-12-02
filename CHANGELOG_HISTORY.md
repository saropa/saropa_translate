For the latest changes see [CHANGELOG.md](./CHANGELOG.md)

---

## [0.2.2] - 2026-11-30

This release makes the extension start again after 0.2.1 and fixes text counting on a fresh setup, the Flutter text list for apps that keep their files in lib/l10n, and failed checks that filled the Reports tab. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-2)

### Fixed

- Fixed 0.2.1 not starting ("Cannot find module './siblings/capture'"): the compiled `siblings`
  folder (`out/src/siblings`) was left out of the install file. Packaging now also checks that every
  module the code loads is in the install file, and starts the built install file once in a separate
  VS Code window with its own profile, refusing it when it does not activate or a tab does not open.
- Fixed Run > Translate saying "The texts to translate could not be counted" on a fresh setup with no
  model chosen. The texts are counted, the engine checklist says "No model is chosen", and its button
  Choose a Model opens Setup > Engines.
- Fixed the Flutter text list on Run > Translate, and `manifest` ("no app_*.arb files with strings in
  l10n"), failing for a Flutter app whose `l10n.yaml` names `arb-dir: lib/l10n`: the folder and
  English file now come from `l10n.yaml`. Without `--arb-dir` and `--template`, `manifest` reads them
  from `l10n.yaml` when `assets/l10n` holds no ARB files (the contacts layout is unchanged).
- Fixed a failing check running again on every tab switch and writing a new log into the project's
  `reports` folder each time, filling Audit > Reports. A check now reruns only when one of its own
  files changes, on Refresh, or a few minutes after it failed, and the same failure keeps one log.
- Fixed Setup > Settings telling an installed copy to run `python scripts/translate.py models table`,
  a path it does not have. "No model selected" now has a Choose a Model button that opens Setup >
  Engines.
- Fixed the no-model refusal naming `translate.py models select`, which does not exist; it now names
  `translate.py models choose <model> --version <tag>`.
- Fixed `qwen_status` stopping with UnicodeEncodeError when its output is piped on Windows.

### Updated

- Changed `run --dry-run --json` to count the strings of a language with no model chosen (model
  `null`) and name those languages in the new `no_model` field, instead of refusing the whole count.
  A real run still refuses. The MCP `estimate_run` tool gives the same count.

### Internal

- Added two guards to `build.py package`, so `publish.py` stops before any upload when either fails:
  every relative `require` in the built .vsix must resolve inside it, and the .vsix is installed into
  a throwaway VS Code profile (temporary `--user-data-dir` and `--extensions-dir`), started once and
  refused when it does not activate, a command it lists is not registered, or a screen tab does not
  open. `publish.py` preflight now needs VS Code's `code` command on PATH.

---

## [0.2.1] - 2026-11-30

The first Marketplace release: a user README with screenshots, Allow Changes before any write, model license reading, clearer unused-text lists, more accurate project settings notes, findings with their file and line, and a rating request. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-1)

### Added

- Ready for the VS Code Marketplace and Open VSX: a README for users (features, requirements,
  getting started, settings), a current description, categories and keywords, and links to the
  source and issue tracker. Developer notes moved to `DEVELOPMENT.md`, which is not packaged.
- Added four screenshots to the README (Audit overview, Problems, Translate running, Setup), taken
  from test data.
- Added Read Model Licenses to Setup > Engines, shown once a model is downloaded. It reads the files
  on this PC and says how many models were recorded and how many need a person to read the license
  (`models learn --json` on the command line).
- Added a store rating request: a notification after the 2nd successful run, with Rate on Marketplace,
  Rate on Open VSX, Not now and Don’t ask again. Not now, or closing it, brings it back 10 successful
  runs later; the other three end it for good. Failed and stopped runs, automatic checks and the
  backup preview a screen reads by itself do not count.
- Added the file and line of each finding to `health --json` (problems, unused texts, extra keys) and
  `catalog_check --format json`, found by the reader of each translation file; the line is null when
  the text is not in the file. The first check after updating reads every file once.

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
- Fixed extensions that ship only `package.nls.json` (a failing build) showing no missing languages.
  Overview now lists the manifest when the settings leave it out, with an Add to Settings button
  (`projconf change --op add-resource`), and Translate (`run`) creates the missing
  `package.nls.<language>.json` files with their first checked translation; its confirm bar says how
  many new files are made, and `--dry-run` lists them. The manifest is kept with every project
  language, also in an `extension/` subfolder.
- Fixed Overview's project settings notes and `doctor` reporting comments, printed hints, country data
  files, generated and minified files as problems (thousands of false locale-list notes on large
  apps), and missing some real ones: an Ollama start or model download through a variable,
  untranslated VS Code message text written on the line after its call, and checks run through
  another script.
- Fixed more `doctor` settings notes: a menu default that starts a translation is now found when a
  helper picks the default or a local wrapper runs the translation, and Chinese that falls back to
  Simplified through code logic (a Traditional check that misses a region, or matching by language
  only) is now reported. No longer reported: `num_ctx` for OpenAI-style addresses, multi-line
  command-line defaults, test fixture files, and lists of a service's or group's languages that are
  not copies of the project's language list.
- Fixed Audit > Problems listing texts the code may still read among the unused texts. They now have
  their own group, "Maybe still used", after "Unused texts". Each row shows a "Maybe used" badge, says
  why in plain words (a name the app builds while it runs, the name still in the code, or a check that
  found too little to trust) and what to do next, and links to the place to check when there is one.
  These rows never offer Remove, and the unused group's count and the Unused chip leave them out.
  Results from an older tool version have no reason, so their rows show the built-name reason.
- Fixed projects with only English never showing their unused texts (`health` skipped the scan).
  Overview's Only English card now counts them, names the texts that may still be read apart, and has
  Show Unused Texts; Problems lists them instead of the "Only English so far" card, and `health` gives
  them in `--json` (the uncertain ones apart and not counted) and in the text summary, each with its
  English file and line. With no other language there is no Remove button: each row opens the text in
  the English file to delete it by hand. That state still writes nothing, and `keyscan remove` there
  changes no file.
- Fixed Overview showing no project settings notes for a project with no translation files, only
  English, or a file that does not load. The notes now appear under those cards and under the failure
  card, with the worst note's color, border and icon and what to do next.
- Fixed `health` reporting `repairs: StopIteration` and offering no fixes when one language file
  serves several English files (`html_tm`); repeated rows of one text now all offer the fix.
- Fixed the screens and notifications showing raw command output (error lines, system messages). A
  failed run, check, comparison read, online lookup or report now says one fixed sentence; the raw
  text goes to the log file or the extension log.

### Updated

- Changed Test Drive Speed on Setup > Settings to check the folders first and ask before it writes,
  naming the test file size, the number of folders and any folder it skips. It now also says when a
  test file may be left behind. `profile_storage --dry-run` accepts `--json` (the test size and the
  skipped folders).

### Internal

- Fixed `build.py package` refusing the extension package over a drive path in a code comment in
  `pc_profile/model_store.py`; the comment now uses an accepted example path.
- Fixed the no-language-lists-in-code test flagging the shell/PowerShell file families and the
  Traditional Chinese region list in the settings check; both are allowed with their reasons.
- Added `scripts/publish.py`, the extension release ported from the saropa_lints release script:
  preflight (tools, Marketplace, Open VSX and GitHub sign-ins, clean `main`, free tag), `build.py
  full`, version and changelog headings, `build.py package`, VS Code Marketplace, Open VSX, commit,
  tag and GitHub release. `dry-run` (the default without a console) writes and uploads nothing;
  `full` runs without questions. Progress shows done of total, the start time and the elapsed time.
  A missing sign-in stops the run before any change, and token values are never printed.

---

## [0.2.0] - 2026-11-30

AI agents can now work with your projects within limits you set, and the VS Code extension has new Setup, Audit and Run screens.

### Added

- Added `translate.py mcp`, a server that lets AI agents (Claude Code, Claude desktop, VS Code agents, Codex, Cursor) read, preview and act on your projects, plus a Claude Code plugin and VS Code agent tools.
- Added the setting `shared.agents.access` (per project `settings.agents`): `off`, `read`, `ask`, `user_directed` (default) or `unattended`, which needs `max_strings`, `max_gpu_hours` and `window`. Agents never overwrite approved, protected or blocked strings.
- Under `ask`, agent requests wait for you to approve or reject them, on the dashboard's Jobs page or with "Saropa Translate: Review agent proposals".
- Added an optional Get Started walkthrough in the Run menu.
- Added to the screens: running Review across every project, restoring from a backup, and "Fails a newer check".
- Added Saropa Suite integration: an extension API, deep-link commands, links with the other Saropa extensions, and Audit > Problems entries for text that Saropa Lints finds written in code.
- The extension writes `.saropa/diagnostics/translate.json` after each project check; turn it off with `saropaTranslate.writeEnvelope`.
- Added `API.md`, describing the command line and local API.
- Added the commands `translate.py health`, `repair`, `render`, `lookup`, `projconf`, `guard`, `restore`, `engines` and `levels preview`, and `--all-projects` for `levels`.
- Added JSON output and progress lines to more commands.
- Added `translate.py findings qa-close` and more configuration checks.
- Engine keys can optionally come from `SAROPA_TRANSLATE_KEY_<ENGINE>` environment variables (setting `shared.keys_from_env`, off by default).

### Fixed

- Fixed the unused-text check reporting texts the code still uses, which "Remove Unused Text" would delete. Uncertain texts are now listed as "Maybe still used" and are never offered for removal.
- Fixed writes into read-only projects and into projects whose changes you had not approved, including logs and exports.
- Fixed setup advice that could lose data by moving or deleting a model store still in use, a program folder or a source project.
- Fixed `health --doctor` skipping the project settings check for some projects.
- Fixed an open editor blocking every background job.
- Fixed the background service misreading processor load, missing other programs' graphics memory use, and stopping with an error during a fullscreen app.
- Fixed errors and aborted runs when another program held the translation cache file open.
- Fixed "It's Fine" problems coming back at the next check.
- Fixed Review actions on the open folder being refused.
- Fixed commands such as `redo attention` refusing a project that `health` had found.

### Updated

- The VS Code extension now requires VS Code 1.101 or later.
- Rebuilt the VS Code extension's screens (Setup, Audit, Run), with status colors, notifications, live plural previews and a hover in Dart and TypeScript that shows every language of a text.
- Suspicious short label warnings are now one group that you can mark as fine or dismiss (also `translate.py findings accept|unaccept`).
- Prompts now give written ordinal forms (such as French `1er`) for more languages.
- Translation features are now on: job controls, setup check and Run Comparison are offered. A model run starts only from your click.
- Removed the old extension pages and the dashboard panel inside VS Code; `Open dashboard` and `Show findings` now open the new screens.
- Removed the settings `saropaTranslate.setup.onlyMissing` and `saropaTranslate.audit.openProblems`.
- The old check scripts (`verify_locales`, `check_locale_garbage`, `bad_translations`, `coverage_report`, `semantic_check`) now take a project folder instead of `SAROPA_TRANSLATE_TARGET`.
- The install file now includes the Python tool.
- Inline confirm buttons in the extension now replace typing "yes".
- One wording for letting the tool write a project's files: "Allow Changes" and "Stop Allowing Changes".
- The project check now reports more warnings, including extra keys missing from English, and runs faster.
- `translate.py daemon signals` now says whether a job could start and what blocks it; a job also waits when running programs cannot be read.
- `translate.py engines status` and `engines online` now show more version details; checking online for newer models is now on by default (`setup.onlineModelCheck`).
- Improved the screens' layout, wording and High Contrast display.

### Internal

- If you run the extension from a source checkout, run `npm ci --prefix extension` once, or it may fail to compile.

---

## [0.1.0] - 2026-11-29

The first build of the translation hub: translate with a local model, check and repair translation files, and review results.

### Added

- Added the translation hub, run through `translate.py` (menu or commands), with translation tools ported from saropa_lints. Model and machine translation runs need your go-ahead each time.
- Added project setup: `translate.py projects add|list|approve|revoke`, an optional `.saropa-translate/config.yaml` per project, and `settings show|set|history`. The tool writes only into projects you approve.
- Added support for ARB, VS Code, web and static JSON, translation memory HTML and TypeScript registry catalogs; unchanged entries keep their exact formatting.
- Added translation through a local Ollama model (`translate.py translate`, with `--dry-run`), using project glossaries. Strings that keep failing are set aside for review.
- Added validation that rejects damaged values (placeholders, plurals, markup, leaked prompts, wrong script) and notes minor fluency issues.
- Writes are backed up and recorded, and never overwrite protected or approved values with machine output; set values by hand with `translate.py set`.
- Added read-only checks: `audit` (with `--fail-on new`), `scan`, `findings list`, `findings qa`, `doctor --config` and reports in Markdown, CSV, JSON and HTML (`report`).
- Added `catalog_check` to block new problems against a baseline, including staged files, with `--fail-on-missing`, `--fail-on-orphans` and the `english_only` setting.
- Added quality levels per string (`translate.py levels`): approve, reject, block, queue and detect outdated translations.
- Added `translate.py redo` to find, preview, redo, compare, keep or restore translations made by older engines, and `status progress` for progress history.
- Added the unused and missing key scan (`translate.py keyscan scan|remove`).
- Added rule-made English variants (en-GB, en-AU, en-NZ, en-IE, en-CA) with `translate.py variants`, without a model.
- Added `translate.py import_overrides` for manual override files and `translate.py manifest` for ARB manifests.
- Added a background service for queued and overnight jobs that waits while the PC is busy, with a live local dashboard (`translate.py daemon`).
- Added dashboard pages for results, findings, settings, models, jobs and setup, in light, dark and high contrast themes.
- Added the VS Code extension's first private build, a `.vsix` install file made by `build.py package`, read only: dashboard and findings pages built from the newest audit of a saropa_translate checkout, chosen with a folder picker (an unset or wrong folder is reported). Its translation commands (job controls, setup check and fixes, notifications and the live dashboard) were built but turned off, and were turned on in 0.2.0.
- Added a setup check (`translate.py setup check|fix`, `pc_profile`) that can install or fix prerequisites only after you confirm, and `profile_storage` to choose drives.
- Added encrypted API key storage on Windows (`translate.py keys`); keys are redacted from logs and reports, and cloud engines are off per project unless `allow_cloud_engines` is set.
- Added model licenses, measured quality and per-language model choice (`translate.py models`).
- Added a shared translation memory client and its settings.
- Added model benchmarks (`translate.py bench_run`, `bench_report`, `bench_blind_export`, `bench_rescore`).
- Added translated interface text support for the tool itself, with English fallback.

### Fixed

- Fixed the `translate.py` menu showing an API key typed into its arguments in clear text.
- Fixed `bad_translations.py --purge` replacing the only good cache backup with a damaged cache.
- Fixed the upgrade mode reusing old NLLB and Google translations instead of re-translating them.

### Updated

- A translation cache or provenance file that cannot be read now stops with an error instead of being treated as empty and overwritten.
- A translation that loses or renames a placeholder is now rejected and the English kept.
- Stricter validation can show existing values as failed, and `catalog_check` fails on new problems outside the baseline.
- `catalog_check` now fails on a key defined by two TypeScript registry files of one bundle.
- `scripts/` now has two entry points: `translate.py` for translation tools and `build.py` for build, checks and tests. Former separate scripts are now `translate.py` commands.

### Internal

- Fixed a security alert (GHSA-g3hv-75wg-m249) in an extension development dependency.
