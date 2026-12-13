# WS08: Reports, dashboard and shared web pages (browser and VS Code)

> **Archived 2026-12-13.** CLOUD tasks done; live actions superseded by the extension screens. Remaining PC work is in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Status: CLOUD tasks 1-4, 4b and 6-11 built 2026-11-29; live wiring (open items 5 and 6) done 2026-11-29; task 5 and the live-action check LOCAL. Wave 3. Mode: CLOUD; screenshots LOCAL unless the cloud session has a headless
browser (unverified). Branch: `ws08-reports`. Plan phase 3 (static), later phase 7 (live, WS11). Hub
plan sections: 10.1-10.5, D26.

## Goal

Render the audit JSON (C5) as static HTML, Markdown and CSV: completeness and validity per project and
locale, findings, and the configuration check. The same templates are served live by the daemon later.
Owner ruling R28 adds cross-project reporting and configuration pages inside VS Code; under the
shared-pages **proposal** in WS13 these pages are built once here and loaded by both the browser and the
VS Code webview through one data layer (`dashboard/js/data.js`) with two transports (daemon `fetch`,
webview `postMessage`).

## Read first

Hub plan 10 (pages, themes, 380 px, empty and error states, "never round to 100%" in 4.4); WS07 C5
contract.

## Rulings that bind it

D26 (static first, live later, loopback only). R28 (reporting and configuration pages, see WS13). Owner ruling R24 (expected quality per model on the
configuration screen, measured numbers only; WS17). Plan 4.4: reports never round to 100% and never call
machine output "correct". UI rules: no first-person voice, strings in a catalog, colors as tokens with
light and dark themes, works at about 380 px.

## Owns

- `dashboard/` (new: templates, reporting and configuration pages, CSS with tokens, string catalog
  `dashboard/strings.en.json`, data layer `dashboard/js/data.js`)
- `scripts/.shared/hub/report/` (new package: renderers)
- `scripts/.shared/hub/cli/report.py` (the `report` subcommand)
- `scripts/.shared/hub/tests/test_report_*.py`, `fixtures/report/`
- `changelog.d/ws08.md`

Name note: the old `report` collision (plan 11) is gone: the benchmark command is
`bench_report` (`scripts/.shared/commands/cmd_bench_report.py`), and `hub.report` is imported qualified.

## Interfaces

Consumes C5 (audit), C11 (model quality, through `hub.models`, WS17), C12 (levels), C13 (key status
only), C14 (PC profile and setup gaps), C15 (settings view and change requests, WS07) and the daemon API
(WS11); no adapter, no catalog, no database. Provides `render(audit: dict, fmt:
Literal["html", "md", "csv", "json"], out: Path) -> list[Path]`.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Hand-written C5 fixtures: populated, empty (no projects), error (unreadable audit) | CLOUD | Fixtures validate against the C5 schema test from WS07 (or a local copy of it until WS07 lands) |
| 2 | Markdown and CSV renderers (one row per project and locale; one per finding) | CLOUD | Snapshot tests; numbers equal the fixture exactly; no value shows 100% unless all keys are present and clean |
| 3 | HTML Overview, Project, Language and Findings pages (plan 10.4) with light and dark tokens and a theme toggle, tables scrolling in their own containers | CLOUD | HTML validates (stdlib `html.parser` well-formedness test); no raw hex outside the token block |
| 4 | `report` subcommand module | CLOUD | Needs WS07 dispatcher |
| 4b | Model choice page (configuration screen): each model and engine choice with its expected quality from `hub.models.quality_for` / `quality_summary` (contract C11, WS17). Rules from the owner: only measured numbers, each with source test, date, sample size and domain; vendor scores labeled "vendor"; a choice with no result shows "not tested"; the owner's example figures (80%, 70%) are illustrative and never appear as data; per language where measured | CLOUD | Fixture registry with measured, vendor-only and untested models renders all three cases; a record without sample size is never shown; no hard-coded percentages in templates |
| 5 | Screenshots of every page, both themes, 1280 and 380 px, populated, empty and error states, saved to `reports/screenshots/` and shown to the owner (plan 10.5) | LOCAL | Owner sees them; report numbers equal `audit` output for the same data |
| 6 | Quality levels (contract C12): views and filters by level at every scope; action buttons (queue, clear, approve, reject, block, unblock) with a count preview and visible outcome, wired to the daemon API once WS11 serves it; static reports show level counts per project and locale | CLOUD | Fixture with every level renders; static pages show no action buttons |
| 7 | API key controls (contract C13, WS20): per engine that needs a key, show only present or absent, with replace and delete; never render, log or prefill a stored key | CLOUD | Fixture with a fake key: page source never contains it |
| 8 | `data.js` data layer with the browser transport and a fixture transport; the webview transport is WS13's bridge implementing the same interface | CLOUD | Every page renders from the fixture transport; no page calls `fetch` directly |
| 9 | Configuration pages (R28): shared and per-project settings (languages, models and versions, glossary and do-not-translate lists, job schedules and limits, storage locations), API keys present or absent with replace and delete, configuration-check findings; a non-editable project shows why and offers no write | CLOUD | Fixture C15 views: editable, non-editable, error; change requests match C15 |
| 10 | Job progress and alerts page, PC profile and setup gaps page (C14) | CLOUD | Fixtures per state; point-in-time values labeled with their time |
| 11 | Language picker (WS21 task 3: `settings.shared.languages`, default `["fr"]`; `settings.ui_locale`), setup screen from C16 (WS22: each item with its preview, a fix button only after the preview, instructions for admin items, download size shown before a model download), key-scan views from C17 (WS23: missing, unused, possibly used, undetermined, with the explicit remove action and its preview) | CLOUD | Fixtures per state; no language list in templates; no fix acts without the click |

## Dependencies and parallelism

Tasks 1-3 depend only on the C5 contract text in WS07. Task 4 needs WS07 task 2. Queue, ETA and run
control pages wait for WS11.

## Windows-specific notes

None.

## Open items found

(Contributor appends here.)

1. **Branch.** The cloud session could push only to its assigned branch (`claude/project-thread-mvvohx`,
   not `ws08-reports`).
2. **Headline number (plan 4.4).** The pages and reports show `present` as a count and a "clean share":
   keys present with no finding of any severity, over the total, rounded down to one decimal. That is the
   only share shown, so 100% appears only when every key is present and clean. Owner: confirm, or say
   whether soft findings should count against "clean".
3. **One page, hash routes.** The plan 10.4 pages are views of one `dashboard/index.html`
   (`#/overview`, `#/project/<name>` and so on), so the static report is a single offline file and the
   webview loads one document. Every number is computed in Python (`hub.report`) and the JavaScript only
   lays it out (no second implementation of the rules).
4. **Data shapes this workstream proposes until their owners define them** (in `hub.report`):
   `report-data.v1` (the page bundle), `levels.v1` (C12 strings with levels; WS09 should confirm or
   replace), `jobs.v1` (daemon status; WS11 task 1 should confirm or replace). The daemon routes and the
   action kinds the live pages send are listed in `dashboard/README.md` for WS11 and WS13.
5. **C11 API bound (resolved 2026-11-29).** The model choice page reads
   `hub.models.model_quality.quality_for` (WS17). `hub.models` has no package file, so the module is
   bound directly. WS17 vendor records carry a published value and `source_ref` and no counts; the
   page shows them as published ("not published" sample size) and drops only measured records without
   a sample. Each row names its model version, and approximate counts read "about".
6. **Live actions wired (resolved 2026-11-29).** Every action goes through the WS11 server
   (`/api/action`) to `daemon/hub_backend.py`. Tested end to end over a real temp hub with two
   registered fixture projects (`daemon/tests/test_daemon_live_actions.py`) and clicked in headless
   Chromium against a running `LiveServer`. Found and fixed: key removal raised on every call (a
   missing name and a backup root that needed `LOCALAPPDATA`); the count before a level action on
   ticked strings ignored the selection; refusals reached the page as a bare "failed" (`data.js` now
   keeps the error envelope's problems). The audit (WS07 `audit`) now writes the C17 `key_scan` block,
   without which the key scan page and its removal had no data. Setup fixes stay mocked in the cloud
   (they change Windows settings); the PC check is `bugs/human/WS08_LIVE_DASHBOARD_ACTIONS.md`.
7. **Overview fields not in C5.** Locale status (`auto`/`draft`/`off`), last run and the next scheduled
   window have no source yet; the Overview says they appear on the live dashboard.
8. **Task 5 evidence from the cloud.** The cloud session has a headless Chromium (Playwright). It rendered
   every page in both themes at 1280 and 380 px for the populated, empty and error fixtures with no
   console warning, no missing string and no page-wide horizontal scroll. Those screenshots are not saved
   to `reports/screenshots/` (git-ignored, owner's PC); task 5 stays LOCAL for the real data.

## Status log

(Contributor appends dated lines here.)

- 2026-11-29 (cloud, Python 3.13.18, Linux): tasks 1, 2, 3, 4, 4b, 6, 7, 8, 9, 10 and 11 built (static
  side and view models; live wiring per open items 5 and 6); task 5 LOCAL. Evidence:
  after merging main (scripts consolidated into `translate.py` and `build.py`),
  `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build.py full` exit 0: check passed, all five suites
  1227 tests passed (70 new in `test_report_*.py`). `report` is registered as a `translate.py` command
  (one row, plus the dispatch test's expected set and `scripts/README.md`), and `report/render.py` is
  listed in WS09's `NON_CATALOG_WRITERS` (it writes report files, never a catalog). Browser check: headless Chromium,
  12 routes x 2 themes x 2 widths for populated, empty and error reports, plus a live fixture-transport
  run of the level, key, setup, key-scan and model actions (the typed key never appeared in the page).
  Unverified: the pages inside a VS Code webview (WS13), the daemon transport (WS11), Windows
  `os.replace` of an open report file (LOCAL-VERIFY).
- 2026-11-29 (cloud, Python 3.13, Linux): open items 5 and 6 done (see above). Evidence:
  `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build.py full` exit 0 (check and every suite passed;
  13 new tests in `daemon/tests/test_daemon_live_actions.py`, plus report and audit tests). Browser:
  headless Chromium against a running `LiveServer` with the real `HubBackend`: level queue (preview
  15, applied 15, 4 jobs), model choice (saved), key add and delete (row status updates, value never
  in the page), key removal (1 removed, source file listed), no console warning. Unverified: the same
  clicks on Windows with the real hub folder and DPAPI (LOCAL, bugs/human file above).
- 2026-11-30: checked against code at 347b092. Tasks 1-4, 4b and 6-11: `hub/report/`,
  `hub/cli/report.py`, `dashboard/` and `test_report_*.py` present; a text search finds no
  `fetch(` call in `dashboard/`; hub suite run on Windows (Python 3.14), every test file
  passed. The browser checks were not repeated (unverified). Open, no recorded result: task 5
  (`bugs/human/WS08_REPORT_SCREENSHOTS.md`) and the live-action check
  (`bugs/human/WS08_LIVE_DASHBOARD_ACTIONS.md`).
