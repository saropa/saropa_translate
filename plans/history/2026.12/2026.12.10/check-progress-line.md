# Progress line of a running check

The header of a running check read "Checking: Reading the stored id texts (347 of 24) · 0:45   Checked 1 hour ago". The count passed its total, the language was shown as a code, "Checking:" was doubled with the step's own verb, and the time of the previous check stood beside the running one.

## Finish Report (2026-12-10)

### Cause

- `hub/audit/levels.py` looped over English files, then languages, and counted one progress step per pair. The total counted language files only. saropa.com splits its English over many catalogs, so the count ran far past the total.
- The progress label was built from the language tag.
- The header always prefixed "Checking:" and drew "Checked {time}" during a recheck.

### Changes

- The language is the outer loop in `collect` and `preview`, across all resources: one progress step is one language. `collect` buffers rows per resource, English file and language file, so row order is unchanged. A narrowed preview counts only the languages it opens.
- The label names the language, using the project's own name for it when set, and falls back to the tag.
- The header shows the step, counts and time spent, without the last check's time.
- The Translate header takes its "Checked {time}" from the check behind the waiting-text count (`TabController.freshness`). Before, it used the `project` check, so an old count could sit under a recent time.
- The first-check card names a check that reports no step as "Checking for the first time: <name>", without a second "Checking:" (`Activity.name`).
- An unreadable language file is recorded once, not once per English file, and gives no rows.

### Performance

The loop order changes how often the four-entry parse cache of the JSON adapters is hit. Measured on synthetic data of 42 English catalogs, 24 languages and 100 keys per catalog, 1,008 reads each:

| Order | JSON parses | Time |
|---|---|---|
| English file outer (before) | 2,058 | 39.0 s |
| Language outer (after) | 1,056 | 3.8 s |

Each large language file and its made-by file are parsed once instead of once per catalog. English catalogs are kept in their own cache (below). File bytes are read from disk on every call in both orders.

### Follow-up changes

- One check time per screen. `kit.headline` no longer draws a time, so no tab can repeat the header's. Where an older result is shown after a failure, it carries "Last good check" with its time (Translate, Issues and Finish gained it; Finish had been showing the failed attempt's time). When a check other than the headline's fails, the header shows the failure and keeps "Checked {time}" (`failed.keepTime`).
- `TabController.freshness` is a function. Translate names the project check for a project with nothing to translate and before the first count ends; Issues names the issues check. A check that cannot run (no Python, no open folder) gives the header the prerequisite check's time (`Scheduler.blockedBy`).
- Progress counts languages across resources. While a language takes several reads, the label names the English file, at most twice a second ("Reading German translations for home.en.json"). No second counter.
- Review's merged line counts languages instead of the sum over its reads. It follows the slowest read still running, and the count never goes back.
- An unreadable language file drops all its rows even if only one English file fails against it. All current adapters fail such a file against every English file (checked by reading each `read`). An English file that breaks or disappears mid-read is fatal.
- Preview rows equal in file, ID and language are ordered by resource and English file position.
- English catalogs have a cache limited to 16 MiB of file content (a parsed file measured about 11 times its size). A new file displaces only files unused for 5 minutes, so a project larger than the limit still reuses what fits.
- The daemon's retry reason is "the translation engine did not answer; trying again", which fits the status menu heading. The French and Arabic texts of that reason are older than the English.
- `sidebar.test` forbade any Output channel, which style guide 2.6 requires one of. The test now allows exactly that one and forbids opening it.
- `kit.header.activity_time` is not added to `kit.ar.json`: strings made only of placeholders are left out of the Arabic files and fall back to English.

### Tests

- Python, one process per file, 388 tests passing: `test_cli_levels` (29), `test_cli_levels_preview` (32), `test_redo` (36), `test_duplicate_keys` (30), `test_saropa_com_support` (12), `test_progress` (16), `test_plural_literal_keyword` (15), `test_adapters_html_tm` (10), `test_adapters_arb` (6), `test_adapters_contract` (13), `test_adapters_render` (20), `test_adapters_ts_registry` (9), `test_adapters_vscode` (15), `test_adapters_web_static` (4), `test_adapters_protocol` (3), `test_l10n_hardcoded` (11), `test_engines_commands` (28), `test_health` (58), `test_repair_cli` (19), `test_daemon_schema` (22).
- Extension, 1,463 tests passing across 38 files, each run by path.
- Failing before and after these changes: `steps.guard` (Review actions without `stepped()`), 4 cases of `test_l10n_config` (`logs.en.json` is not a configured resource), 1 case of `test_cli_run_locale` (project reported as not registered).
- `scripts/build.py check` passes. The extension string bundle is up to date.

### Warnings on the touched screens

No warning was added.

| Screen | Warning | Fix beside it |
|---|---|---|
| Every header | Check failed | Try Again or the cause's button; Open Log |
| Every header | Window out of date | Reload Window |
| Translate | Headline while work is blocked or waiting | Translate, the engine's button or Allow Changes |
| Translate | Count failed | Count Again, Open Log, the cause's button |
| Problems | Broken, warning, missing, unused headline | The tab's fix buttons |
| Problems | Held texts; texts in code | Edit; Open in Code |
| Problems | Check failed | Try Again, Open Log |
| Review | Held-back headline; read failed | Redo and row actions; Try Again, Open Log |
| Reported issues | Broken or warning headline; list not updated | The issue's button; Update Issue List |
| Finish | Git read failed | Try Again |
| Reports | Release blocked or not checkable | The next-step button |
| Projects | Idle runs cannot start; read failed | Open Settings; Try Again, Open Log |
| Compare Models | Incomplete results | The next-step button |
