# Links, quiet buttons, Copy Path and Jobs rows

Row actions (Open Log, Pause, Stop, Show in Folder) become quiet buttons with an icon, foreground text and a toolbar hover fill, and the Activity row keeps title, status and controls on one line. Every Open Log, Open File and Open Folder action gets a joined, icon-only Copy Path twin, and the commit hook scans only staged locale catalogs.

## Engineering report

Range reviewed: 930fb77e (quiet buttons, Activity row layout, no repeated status detail), 2c31091c (hook scans staged catalogs only), 43d29a57 and 34b17322 (Copy Path beside every opener; joined icon-only pair), merge 2579f556. Review level: medium, no auto-fix.

Findings applied:
- host.js marked a copy as sent before the channel check, so a missing channel still showed "Copied". The mark is now set only after the message is posted.
- kit.js kept the first click's revert timer, which reset a second click's check icon early. The pending timer is now cancelled before a new one is set.
- The twin's accessible name was always "Copy Path". It now carries the opener's own name when it has one.
- Logs "Copy Path" beside Open Folder redrew silently when no log was chosen. It now sets the `copy_failed` note.
- `.kit-copy-pair` was not positioned, so its hidden label and status could widen the page. It is now `position: relative`.
- `kit.copy_path.title` was unused and is removed from `kit.en.json`.

Findings left as is (nits, no behavior fault in current callers): the copy twin of an expander opener runs the opener's expand step; the pair wrapper is returned instead of the button (benchmark.js already handles it); the hook's locale trigger is limited to `.json` catalogs, which are the only catalog format of this repository.

Tests added: two `--files` scope tests in `scripts/.shared/i18n/tests/test_project_mode.py` (unstaged bad catalog skipped, staged bad catalog still found, backslash path normalized) and one Copy Path accessible-name and timer test in `extension/test/unit/screens.kit.test.ts`.

Focused results: extension `screens.kit` 79/79, `screens.host` 64/64, `activity.screen` 33/33, `errorReport` 16/16, `review.screen` 57/57, `issues.screen` 39/39, `logs.tab` 16/16, `logs.other` 5/5. `test_project_mode` 32/32 and `test_locale_catalog_check` 29/29 (Python, isolated, one process per file). Two failures belong to other sessions' commits and were not touched: `style.guards` (banned phrase "exit code" in `checks/scheduler.ts`, from 5fd5da15) and `problems.screen` (group header carries two actions after the Keep All button of 92425d22).

UI rule 7.11: the touched lines change buttons only; no warning was added or changed. Existing warnings on Activity, Problems, Review and Issues keep their fixes, enforced by the passing screen tests. A full per-screen listing was not produced.
