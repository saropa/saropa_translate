# Changelog

Saropa Translate is the translation hub for Saropa projects: the `translate.py` command line and the VS Code extension find, translate and check translation files with a local model.

**VS Code Marketplace** — [marketplace.visualstudio.com/items?itemName=saropa.saropa-translate](https://marketplace.visualstudio.com/items?itemName=saropa.saropa-translate)

**Source** — [github.com/saropa/saropa_translate](https://github.com/saropa/saropa_translate)

**Extension changes** — [extension/CHANGELOG.md](./extension/CHANGELOG.md)

<!-- MAINTENANCE NOTES -- IMPORTANT --

    Format: Keep a Changelog (https://keepachangelog.com/en/1.1.0/); versioning: SemVer.

    Headings: the open section is headed "Unreleased" (one only; the pre-commit hook, build.py
    check and publish.py read it). A release is "[X.Y.Z] - YYYY-MM-DD", the heading publish.py
    writes. A section is published only when its git tag vX.Y.Z exists (git tag -l vX.Y.Z).

    Overview: every section opens with one plain-language line for users, then
    [log](https://saropa.com/developers/saropa-translate/changelog/<major>.x/#vX-Y-Z),
    the open section included. Untagged older versions with no link stay as they are.

    Groups, in this order: ### Added, ### Fixed, ### Updated, then ### Internal for changes no
    user would notice. Sections are separated by a --- line.

    Published version: "version" in extension/package.json.
-->

---

## Unreleased

Screens are calmer, with sections that fold and amber for fixable setup steps; only one model upgrade is suggested, model clicks are no longer wrongly refused, and Allow Changes is one click. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-3)

### Added

- Added collapsible sections to every screen of the extension. A closed section's header warns of
  problems inside it, and what you open or close is remembered across rechecks and restarts.

### Fixed

- Fixed fixable or not-yet-set-up states showing red on the Setup screens: they are now amber
  warnings on the steps, headline, tab badges and sidebar, and red is only for real failures.
- Fixed the Ollama problem being shown twice: it is now on its step card, with the command,
  Copy and Start Ollama, and the separate "Next step" panel is gone.
- Fixed model trial and update clicks (such as Try on 20 Texts) being refused as an AI agent session:
  the Claude Code extension's `CLAUDE_AGENT_SDK_VERSION` variable leaked into them. Clicked runs now
  drop that one variable, and a refused or failed model action says why and what to do.
- Fixed an upgrade being flagged on three cards: only one upgrade is suggested, and each card states
  its status once.
- Fixed the extension's Allow Changes needing two clicks and being refused as an agent session when
  the owner clicked it; it is now one click, with a one-click Disallow Changes once allowed (details
  in `extension/CHANGELOG.md`). The Python approval guard is unchanged.

### Updated

- Changed the model list to hide models too big for the graphics card, and others of no use on this
  PC (not downloaded, with no known fit or test result), in closed sections that show their counts.
- Changed `engines pull`, `trial`, `remove` and `ollama` to give a `summary` in `--format json` and
  `jsonl` output when refused or failed, naming agent variables or a stopped Ollama and the fix.

---

## [0.2.2] - 2026-11-30

This release makes the extension start again after 0.2.1, counts texts for languages with no model chosen yet, and finds Flutter files kept in lib/l10n. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-2)

### Fixed

- Fixed the 0.2.1 extension package missing `out/src/siblings` (it did not activate); details in
  `extension/CHANGELOG.md`.
- Fixed the no-model refusal naming `translate.py models select`, which does not exist; it now names
  `translate.py models choose <model> --version <tag>`.
- Fixed `manifest` failing with "no app_*.arb files with strings in l10n" for a Flutter app whose
  `l10n.yaml` says `arb-dir: lib/l10n`. Without `--arb-dir` and `--template`, the folder and English
  file come from `l10n.yaml` when `assets/l10n` holds no ARB files (the contacts layout is unchanged).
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

The first Marketplace release: writes wait for your Allow Changes, project setting notes are more accurate, findings carry their file and line, and a release script publishes the extension. [log](https://saropa.com/developers/saropa-translate/changelog/0.x/#v0-2-1)

### Added

- Added `models learn --json`: how many models had a license recorded and how many need a person.
- Added the file and line of each finding to `health --json` (problems, unused texts, extra keys) and
  `catalog_check --format json`, found by the reader of each translation file; the line is null when
  the text is not in the file. The first check after updating reads every file once.

### Fixed

- Fixed the extension's Overview and Translate tabs refusing writes into a project whose changes are
  not approved: they now offer Allow Changes first (details in `extension/CHANGELOG.md`).
- Fixed many false and missed project settings notes in `doctor`.
- Fixed more `doctor` settings notes: a menu default that starts a translation is now found when a
  helper picks the default or a local wrapper runs the translation, and Chinese that falls back to
  Simplified through code logic (a Traditional check that misses a region, or matching by language
  only) is now reported. No longer reported: `num_ctx` for OpenAI-style addresses, multi-line
  command-line defaults, test fixture files, and lists of a service's or group's languages that are
  not copies of the project's language list.
- Fixed `health` reporting `repairs: StopIteration` and offering no fixes when one language file
  serves several English files (`html_tm`); repeated rows of one text now all offer the fix.
- Fixed VS Code extensions with only `package.nls.json` (a failing build) going unreported: the
  manifest is kept with every project language, also in an `extension/` subfolder; settings that leave
  it out get a note and `projconf change --op add-resource`; `run` creates the missing locale files
  with their first checked translation (`--dry-run` lists them).
- Fixed `health` skipping the unused-text scan for projects with only English. Those projects now get
  their unused texts in `--json` (with the uncertain ones apart and not counted) and in the text summary,
  each with its English file and line and the next step: delete it by hand. That state still writes
  nothing, and `keyscan remove` there changes no file.
- Fixed the screens and notifications showing raw command output (error lines, system messages). A
  failed run, check, comparison read, online lookup or report now says one fixed sentence; the raw
  text goes to the log file or the extension log.

### Updated

- Changed `profile_storage --dry-run` to accept `--json` (the test size and the skipped folders).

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
- Added the VS Code extension: sidebar, status bar, notifications, job controls and a `.vsix` install file (`build.py package`).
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
