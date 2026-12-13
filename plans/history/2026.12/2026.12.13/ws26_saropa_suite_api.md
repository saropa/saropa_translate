# WS26: Saropa Suite API (cross-compatible with Capture, Workspace, Lints, Drift, Chats)

> **Archived 2026-12-13.** Tasks 1-5 done. Remaining Windows check is in `bugs/human/WINDOWS_AND_REAL_CLIENT_CHECKS.md`.

Status: tasks 1-5 done (2026-11-30); task 6 LOCAL. Mode: CLOUD (Node) for the extension side; sibling
changes happen in their own repositories. Requested by the owner on 2026-11-30: be cross-compatible
with and fully integrated into the other Saropa extensions, with an "extra" Saropa-focused API like
the other tools have. Sits beside WS25 (the agent API): WS25 is for LLM agents, WS26 is for sibling
extensions.

## What the siblings already share (read 2026-11-30 from each repository's docs, changelog and code)

| Extension (id) | Public API from `activate()` | Joins in |
|---|---|---|
| Saropa Capture (`saropa.saropa-log-capture`; the Suite pack listed an unpublished `saropa.saropa-capture` until saropa-suite#1) | `SaropaLogCaptureApi`, `apiVersion: 2`: line and session events, `writeLine`, `insertMarker`, `registerIntegrationProvider`, `getDailySummary`, `getSignalDelta` | Envelope producer and consumer; deep links `saropaCapture.openSignal`, `saropaCapture.openSqlHistoryForFingerprint`; integration providers add session headers and sidecars |
| Saropa Lints (`saropa.saropa-lints`) | `SaropaLintsApi`: violations, run analysis, health score, `getDailySummary` | Envelope `lints.json`; `saropaLints.*` deep links |
| Saropa Drift (`saropa.drift-viewer`) | `getSessionSnapshot`, `apiVersion: 1`, `getDailySummary` | Owns the canonical Saropa Diagnostic Envelope (its plan 67, section 2); envelope `advisor.json`; `driftViewer.*` deep links |
| Saropa Workspace (`saropa.saropa-workspace`) | `apiVersion: 1`, `addBoardGroup(provider)` (Release Board groups from other extensions) | Consumer: the Suite daily report polls `getDailySummary` from a fixed `SUITE_TOOLS` list; suite recipes run sibling commands |
| Saropa Chats (`saropa.claude-chat-explorer`) | `ChatExplorerApi`, `apiVersion: 1`: `chatsForFile`, `tokensForChat`, `tokensForWork`, `listChats`, `getChat`, `listWork`, `getAccountUsage` (`docs/API.md`) | Read only; Workspace's board uses `chatsForFile` |
| Saropa Suite (`saropa.saropa-suite`) | none (an extension pack of the five above) | The marketplace bundle |

The shared conventions, followed by every sibling:

1. **API from `activate()`**, reached with `vscode.extensions.getExtension('<id>')?.exports`.
   `apiVersion` is a whole number, bumped only when an existing member changes shape or meaning;
   new members are additive; callers feature-detect.
2. **Daily summary** `getDailySummary(date: 'YYYY-MM-DD') -> {tool, date, headline, counts, trouble[], openCommand?} | undefined`,
   built lazily on call, `undefined` on a day with no data, `trouble[]` only failures with a
   deep-link `command` and `args`.
3. **Deep-link commands** are a public, never-renamed protocol: hidden from the palette when they
   take arguments, probed with `getCommands` before a sibling offers them.
4. **Saropa Diagnostic Envelope** files in `<workspace>/.saropa/diagnostics/<source>.json`:
   `{schemaVersion: 1, producer: {name, version}, generatedAt, diagnostics: [{id, source, severity: error|warning|info, category, title, detail?, ruleId?, location: {file (workspace-relative), line?}, fix?: {kind, title, command, args}, docUri?, commitSha?, timestamp?}]}`.
   Strings are localized by the producer; no absolute home paths; consumers ignore unknown fields
   but **drop a diagnostic whose `source` or `category` they do not know**.
5. Everything local, nothing transmitted; no activation cost (work happens on call).

None of the siblings has an MCP server or VS Code language-model tools yet. Workspace deferred one
(its `plans/deferred/DEFERRED_AGENT_DIRECT_CONNECTION.md`, owner decision 36 there): read tools plus
proposals that wait in a review list, the same shape as WS25's `ask` level.

## Design (decisions made here)

1. **Extension id** stays `saropa.saropa-translate` (publisher `saropa`, name `saropa-translate`):
   the id siblings hardcode, never renamed once published.
2. **`SaropaTranslateApi` from `activate()`, `apiVersion: 1`.** The extension already reads
   everything through the daemon client and the hub; the API is a thin read layer over it, built on
   call, never shown a token.

   ```ts
   interface SaropaTranslateApi {
     readonly apiVersion: 1;
     getDailySummary(date: string): Promise<SaropaDailySummary | undefined>; // tool: 'saropa-translate'
     getStatus(): Promise<TranslateStatus>;             // daemon state, current job, queue length
     listProjects(): Promise<TranslateProject[]>;       // registered projects, locales, coverage
     getProjectSummary(folder: string): Promise<TranslateProjectSummary | undefined>; // by workspace folder
     getFindings(folder: string, filter?: FindingFilter): Promise<TranslateFinding[]>;
     coverageForFile(file: string): Promise<CatalogCoverage | undefined>; // a catalog file: per-locale counts
     readonly onDidChangeStatus: vscode.Event<TranslateStatus>;
   }
   ```

   `counts` in the daily summary: `strings`, `missing`, `failed`, `outdated`, `translated`,
   `approved`, `jobsDone`, `gpuMinutes`. `trouble[]`: failed strings by cause, a stopped or failed
   job, setup gaps that block runs, catalogs edited by hand. `openCommand`:
   `saropaTranslate.openDashboard`. No member writes or queues; a sibling that wants a run uses
   the deep link below, which opens the extension's own Run screen for a person to click (rule
   D1, D36 `ask`).
3. **Deep-link commands (public, never renamed):** `saropaTranslate.openDashboard` (exists),
   `saropaTranslate.openFinding {project, key, locale?}`, `saropaTranslate.openProject {folder}`,
   `saropaTranslate.openPage {page, project?}`, `saropaTranslate.prepareRun {folder, locales?}`
   (opens the run preview; never starts it). Argument commands are hidden from the palette.
4. **Envelope producer.** After each audit, the extension writes
   `<project>/.saropa/diagnostics/translate.json` with `source: "translate"` and a new category
   `i18n`: one diagnostic per hard finding (missing placeholder, leaked mask, wrong plural, hand
   edit), `location.file` workspace-relative with the line of the key, `fix.command`
   `saropaTranslate.openFinding`. The hub writes nothing in a project folder except this file and
   its existing `.saropa-translate/` config. Off with the setting `saropaTranslate.writeEnvelope`.
5. **Envelope consumer.** The extension reads `lints.json` for hardcoded-string rules (strings
   that should be in a catalog) and shows them in the key scan (C17) as "not in a catalog yet",
   with Lints' own `fix`. Reading is tolerant: an unknown version is skipped.
6. **Capture integration provider.** When Saropa Capture is present, register an integration
   provider (`registerIntegrationProvider`, id `saropaTranslate`) that adds one session header line
   (app UI locale coverage for the project, last audit time) and, at session end, matches
   missing-translation lines in the log (Flutter's untranslated-message warnings, key-not-found
   messages) to catalog keys, as Capture signals that deep-link to `saropaTranslate.openFinding`.
7. **Workspace Release Board group.** Call `addBoardGroup` with id `saropaTranslate.languages`:
   one item per project and locale that has missing or failed strings, linking to the project
   page.
8. **Chats.** On a catalog finding of the "edited by hand" kind, ask `chatsForFile(catalog)` and
   name the Claude Code session that edited the file, with its resume link. Optional: show nothing
   when Chats is absent.
9. **Drift.** No data link: Drift is about databases. Translate only reads and writes the
   shared envelope, which Drift owns.
10. **Agents (WS25) and siblings meet in one place.** When siblings add MCP servers, tool names
    take a tool prefix (`saropa_translate_*`, `saropa_lints_*`) so one agent can load several; this
    WS25 server uses `saropa_translate_` from the start.

## Changes needed in the sibling repositories

Each is a small change in its own repository (one PR per repository). Done 2026-11-30 except the Suite
pack entry for Translate, which waits for publishing; see the status log.

| Repository | Change |
|---|---|
| saropa_drift_advisor (envelope owner) | Add `translate` to `DiagnosticSource`, `i18n` to `DiagnosticCategory`, `translate.json` to the file names, in the canonical section 2; additive, so `schemaVersion` stays 1 |
| saropa-log-capture, saropa_lints | Mirror the envelope addition in their local copies (`saropa-diagnostic-envelope.ts` and the Lints equivalent), or their parsers drop translate's diagnostics |
| saropa_workspace | Add `{id: "saropa.saropa-translate", name: "Saropa Translate"}` to `SUITE_TOOLS` in `commands/dailyReport.ts`; add suite recipes (Open the translation dashboard, Run an audit) |
| saropa-suite | Add `saropa.saropa-translate` to `extensionPack` and a README section, when the extension is published (WS19) |
| saropa-log-capture | Read the provider's sidecar `<log>.translate.json` (or meta `saropa-translate`) and show the missing keys as signals linking to `saropaTranslate.openFinding` |
| saropa-log-capture or saropa-suite | Observed while reading: Capture's manifest names `saropa-log-capture` while the Suite pack lists `saropa.saropa-capture` and Workspace polls `saropa.saropa-log-capture`. One of them is out of date; worth a check in that repository |

## Owns

- `extension/src/suiteApi.ts`, `extension/src/suiteDays.ts` (day journal and daily summary),
  `extension/src/deepLinks.ts`, `extension/src/envelope.ts`, `extension/src/suiteHost.ts` (the vscode
  wiring), `extension/src/siblings/` (Capture provider, Workspace board group, Chats lookup), their
  tests in `extension/test/unit/suite.test.ts`
- Small joins in files of other workstreams: `extension/src/extension.ts` (activate returns the API,
  events to the host), `extension/src/checks/kinds/project.ts` and `checks/types.ts` (the
  `not_in_catalog` field from lints.json), `extension/src/screens/tabs/problemsModel.ts` and
  `dashboard/strings/problems.en.json` (the "Not in a translation file yet" group)
- `extension/package.json` rows for the deep-link commands and `saropaTranslate.writeEnvelope`;
  the extension catalogs for every new string (WS21 rule)
- `API.md` section "Saropa Suite API"; `changelog.d/ws26.md`; `bugs/human/WS26_*.md`

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | `SaropaTranslateApi` from `activate()` with `getDailySummary` and the read members | CLOUD (Node) | [x] fake daemon client: summary for a day with data, `undefined` without; `apiVersion` 1; no member writes; no token in any answer |
| 2 | Deep-link commands | CLOUD (Node) | [x] each opens the right page with a fake panel; argument commands hidden from the palette; `prepareRun` never queues |
| 3 | Envelope producer and tolerant consumer | CLOUD (Node) | [x] round trip against the Capture envelope fixture shape; workspace-relative paths only; setting off writes nothing; higher `schemaVersion` skipped |
| 4 | Capture provider, Workspace board group, Chats lookup | CLOUD (Node) | [x] each against a fake sibling export; absent sibling changes nothing |
| 5 | Sibling changes (table above) | other repos | [x] one PR per repository (Drift #83, Capture #125, Lints #424, Workspace #72, Suite #1); [ ] Suite `extensionPack` entry after WS19 publish |
| 6 | Real Suite on the owner's PC | LOCAL | [ ] `bugs/human/WS26_SUITE_INTEGRATION.md`: Workspace daily report shows a Translate section, Capture shows the header line and signals, Lints hardcoded strings appear in the key scan |

## Dependencies

Tasks 1 and 2 first; 3 and 4 in parallel; 3 needs the Drift envelope change (task 5) before
siblings show translate's diagnostics, but writing the file does not wait for it.

## Sources (read 2026-11-30)

- saropa/claude-chat-explorer `docs/API.md`
- saropa/saropa_drift_advisor `doc/EXTENSION_API.md`, `plans/history/2026.07/2026.07.16/67-saropa-suite-integration.md`
- saropa/saropa-log-capture `src/api-types.ts`, `src/commands-suite.ts`,
  `src/modules/diagnostics/saropa-diagnostic-envelope.ts`, `plans/105_plan-saropa-suite-integration.md`,
  `plans/history/2026.07/2026.07.16/PLAN_suite_daily_summary_api.md`
- saropa/saropa_lints `extension/src/api.ts`, `VIOLATION_EXPORT_API.md`
- saropa/saropa_workspace `extension/src/commands/dailyReport.ts`, `extension/src/commands/boardOutside.ts`,
  `extension/src/recipes/suiteRecipes.ts`, `plans/deferred/DEFERRED_AGENT_DIRECT_CONNECTION.md`
- saropa/saropa-suite `README.md`, `package.json`

## Built (tasks 1-4), and what differs from the design above

- **Daily summary source.** The hub keeps no per-day record, so the extension keeps a day journal in
  its global storage (`suite-days.json`, 62 days): last project check and review counts per project
  per local day, and runs and daemon jobs that ended. `gpuMinutes` is the minutes of model runs
  started from the screens (translate, benchmark, review tabs) plus daemon jobs from first seen running
  to done (estimate: the poll interval bounds the error).
- **Trouble items** use `saropaTranslate.openPage {page, project, locale}`; `openPage` gained the
  object form beside its old page-id string.
- **"Catalogs edited by hand"** has no project-check.v1 kind, so the Chats lookup runs for every
  broken text (the findings a hand edit causes), in `getFindings` and in the envelope detail.
- **Workspace board items** cannot carry a command (Workspace keeps only https links), so each item
  names the project and language in plain text.
- **Capture** contributions are header, meta and sidecar; the missing-translation keys go to meta
  `saropa-translate` and a sidecar. Showing them as Capture signals is a Capture change (task 5 row
  added below).
- **Lints consumer** shows the strings in Audit > Problems as their own warning group
  (`not_in_catalog`), not in a separate key scan; `getFindings` returns them too. It keeps Lints'
  hardcoded-string rules (the three named in API.md, or any `i18n` rule with "hardcoded" in its id):
  the other `i18n` findings of the Localization pack are about code, not about a text missing from a
  catalog.
- **Capture id**: only `saropa.saropa-log-capture` (the Suite's `saropa.saropa-capture` was an
  unpublished duplicate, per the task 5 log).
- **Envelope** entries name the project, not its folder (no absolute path in the file);
  `openFinding` resolves a name or a path against the folders open in the window.

## Open items found

- Task 5 gains one row: saropa-log-capture, read `<log>.translate.json` (or meta `saropa-translate`) and
  show the keys as signals linking to `saropaTranslate.openFinding`.
- `extension/test/unit/review.controller.test.ts` "Import Corrections" fails on Linux on main as well
  (a Windows path in the expected text); not touched here.

## Status log

- 2026-11-30: proposal written after reading the six sibling repositories.
- 2026-11-30: task 5 sibling PRs merged. Drift Advisor saropa/saropa_drift_advisor#83 (canonical
  envelope: `translate`, `i18n`, `translate.json`; `saropaTranslate.` allowlisted; also fixed Drift's
  Capture lookup, which used the unpublished `saropa.saropa-capture`). Capture saropa/saropa-log-capture#125
  (parser accepts them). Lints saropa/saropa_lints#424 (Localization pack findings get category `i18n`, so
  task 3's consumer filters `lints.json` on `category == "i18n"`). Workspace saropa/saropa_workspace#72
  (`SUITE_TOOLS`, recipes `suite.translate.*`, boot step). Suite saropa/saropa-suite#1: the ID mismatch
  was the Suite's. `saropa.saropa-capture` is an accidental duplicate listing that was unpublished (Capture
  bug 127); Capture's real ID is `saropa.saropa-log-capture`. Owner checks:
  `bugs/human/WS26_SIBLING_REPOS_ON_REAL_PC.md`.
- 2026-11-30: tasks 1-4 built in the extension; 31 unit tests in `suite.test.ts`; PC checks in
  `bugs/human/WS26_SUITE_INTEGRATION.md`.
