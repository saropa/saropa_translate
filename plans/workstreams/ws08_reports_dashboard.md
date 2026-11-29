# WS08: Reports, dashboard and shared web pages (browser and VS Code)

Status: not started. Wave 3. Mode: CLOUD; screenshots LOCAL unless the cloud session has a headless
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

## Status log

(Contributor appends dated lines here.)
