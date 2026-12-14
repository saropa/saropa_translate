# Saropa Translate API

For developers and agent builders who want to drive the translation hub from code, a script, an
editor extension or an LLM agent. As of 2026-11-30.

| Surface | Status | Use it for |
|---|---|---|
| [1. Command line](#1-command-line) `scripts/translate.py` | Built | Scripts and shells; every hub feature |
| [2. Daemon loopback API](#2-daemon-loopback-api) `http://127.0.0.1:<port>/api/` | Built (WS11) | The live dashboard and the VS Code extension: status, report views, actions, job control |
| [3. Agent API (MCP)](#3-agent-api-mcp) `translate.py mcp` | Built (WS25); real-client checks open | Claude Code, Claude desktop, VS Code agents, Codex, Cursor |
| [4. Saropa Suite API](#4-saropa-suite-api) `getExtension('saropa.saropa-translate').exports` | **Planned** (WS26), not built | The other Saropa extensions: Capture, Workspace, Lints, Drift, Chats |

Rules that bind every caller are in [section 5](#5-rules-for-every-caller). The design behind each
surface is in [plans/](plans/README.md): WS07 (CLI), WS11 (daemon), WS13 (extension), WS25 (agents),
WS26 (Saropa Suite).

## 1. Command line

One entry point: `python scripts/translate.py <command> [args...]`. `translate.py --help` lists every
command with its gate; `translate.py <command> --help` shows that command's flags. With no command
on an interactive console, a numbered menu opens. The command table is `COMMANDS` in
[scripts/translate.py](scripts/translate.py).

Global options (before or after the command name): `--settings-dir DIR` (hub data folder, below)
and `--ui-locale TAG` (language of messages).

### Machine-readable output

| Command | Flag | Output |
|---|---|---|
| `status progress` | `--json` | Audit history per project |
| `doctor <project>` | `--json` | Config findings (WS06 rules) |
| `audit <project>` | (always) | Writes the audit JSON `audit.v1` (contract C5) into the hub data folder |
| `findings ...` | `--format json` (`md`, `csv`) | Findings of the last audit |
| `report <audit>` | `--format json` (`html`, `md`, `csv`) | Report data `report-data.v1`, written into `--out` |
| `levels list` | `--format json`, `--review-rows` (only the rows a review needs; counts stay whole) | Quality level per string and language (contract C12) |
| `keyscan <project>` | `--format json` | Two-way key scan (contract C17) |
| `setup check` | `--json` | Setup items (contract C16) |
| `run <project> --dry-run` | `--json` | Run estimate and every request; contacts no model |

### Exit codes

`0` done or nothing found, `1` findings or a refused value, `2` usage or config error. A command
that writes asks for a typed `yes` on an interactive console where its gate says so (`set`,
`keyscan remove`, `setup fix`, `projects approve`); without a console it refuses.

### Commands that write

Everything else is read only. Catalog values are written only through `commit_value` (contract C6),
which validates, backs up and records provenance.

| Command | Writes |
|---|---|
| `run` (alias `translate`), `redo run` | Translated values; needs the owner's go-ahead (section 4) |
| `set`, `import_overrides`, `variants`, `keyscan remove`, `levels --apply`, `redo restore`/`keep` | Catalog values or level history, through C6 |
| `projects add`/`approve`/`revoke` | The hub registry and a first `.saropa/translate/config.yaml` |
| `settings set` | Hub settings files (contract C15) |
| `manifest` | `manifest.json` only |
| `setup fix` | The PC, after a preview and a typed yes |

### Hub data folder

`--settings-dir`, else `SAROPA_TRANSLATE_SETTINGS_DIR`, else `%LOCALAPPDATA%\saropa-translate`, else
`~/.saropa-translate`. It holds the registry, settings, audits and `daemon/`.

## 2. Daemon loopback API

Started by `translate.py daemon serve` (exit code 3 when another helper already runs); `translate.py daemon stop` ends the running one, whoever started it, and `daemon status --json` reports `running` and `waiting_jobs` (jobs a person queued that wait for a helper). Code: [scripts/.shared/daemon/api.py](scripts/.shared/daemon/api.py)
(contract), `server.py` (server), `status.py` (status document). Clients: the dashboard
(`dashboard/js/data.js`) and the extension (`extension/src/daemonClient.ts`).

### Connecting

- **Loopback only.** The server binds `127.0.0.1` on a port the OS picks. Requests whose `Host` is
  not `127.0.0.1:<port>` or `localhost:<port>` get 421.
- **Session file** `<hub data folder>/daemon/session.json`, readable by the current user only:
  `{"schema": "daemon-session.v1", "url": "http://127.0.0.1:<port>", "port": <port>, "token": "<token>", "started_at": "<stamp>"}`.
  Refuse a file that names any other host.
- **Token** in the `X-Saropa-Session` header on every `/api/` request, never in a URL. A wrong or
  missing token gets 403 and changes nothing.
- Request bodies are capped at 1 MB.

### Routes

| Method | Route | Answer |
|---|---|---|
| GET | `/api/status` | Status document `jobs.v1` (below) |
| GET | `/api/view/<name>?<params>` | One `report-data.v1` view: `meta`, `overview`, `project`, `language`, `findings`, `levels`, `models`, `config`, `jobs`, `pc`, `setup`, `keyscan` |
| GET | `/api/strings?locale=<tag>` | The page catalog (UI strings) |
| POST | `/api/action` | One action (below), JSON body |
| POST | `/api/open_code` | A one-time code for `/open` (used by `translate.py daemon open`) |

### Status document `jobs.v1`

```json
{"schema": "jobs.v1", "generated_at": "<stamp>",
 "daemon": {"state": "idle | waiting | translating | paused | error",
            "reason": null, "reason_params": {}, "current": null,
            "model": null, "vram_bytes": null, "last_error": null},
 "jobs": [{"job_id": "j-...", "project": "contacts", "locales": ["fr"], "state": "...",
           "priority": 0, "window": "now", "position": 0, "done": 0, "failed": 0,
           "parked": 0, "total": 0, "started_at": null, "updated_at": null, "eta": null}],
 "alerts": [{"time": "<stamp>", "severity": "...", "code": "...", "params": {}, "text": "..."}]}
```

`reason` is a code; show it with the page catalog key `daemon.reason.<code>`.

### Actions

Body: `{"kind": "<kind>", ...fields}`. Never send `owner`: the daemon makes the owner record itself
after the token check, and refuses a body that carries one.

| Kind | Required fields | Optional |
|---|---|---|
| `levels.preview` | `action`, `filters` | |
| `levels.apply` | `action`, `filters`, `reason` | |
| `settings.change` | `request` | |
| `keys.set` | `engine`, `value` (never echoed back) | |
| `keys.delete` | `engine` | |
| `setup.apply` | `item_id`, `confirmed_by` (must be `"click"`) | |
| `keyscan.preview_remove` | `project`, `keys` | |
| `keyscan.remove` | `project`, `keys` | |
| `jobs.queue` | `project`, `locales`, `levels` (`missing`, `failed`, `outdated`), `window` (`now`, `idle`, `overnight`) | `keys`, `priority`, `limits` (`max_strings`, `max_gpu_hours`, `max_attempts`), `expires_at` |
| `jobs.cancel_idle` | none | Cancels the unfinished jobs the idle switch queued (job `origin` `idle_switch`; one the person pressed Run now on is kept). Answer: `canceled` (job ids). Sent when the switch is turned off. The helper also cancels such a job when its project is left out, loses Allow Changes or its language limit narrows, and drops waiting ones when it starts |
| `jobs.queue_idle` | none | One idle job per registered project that is included in background runs, allows changes, has no unfinished job and has missing texts. Answer: `queued` (`project`, `locales`, `job_id`) and `skipped` (`project`, `why`: `not_included`, `changes_not_allowed`, `already_queued`, `unreadable`, `nothing_missing`). One check runs at a time: an ask made during one is refused at once (`refused`, "already checking"). The check reads every project and can outlast a request: `GET /api/status` carries `idle_check` (`instance`, `running`, `finished`: checks ended, `result`: the last answer or null, `refused`: `agent_session` or null) |
| `jobs.run_now`, `jobs.pause`, `jobs.resume`, `jobs.cancel` | `job_id` | |
| `jobs.kill` | `job_id` | Force Stop a running job: its process tree ends at once and the job waits paused (reason `force_stopped`); resumable |
| `jobs.priority` | `job_id`, `priority` (whole number, 0 or more) | |
| `jobs.reorder` | `job_id`, `position` (whole number, 0 or more) | |
| `proposals.list` | | |
| `proposals.approve`, `proposals.reject` | `request_id` (an agent proposal, section 3) | |

Answer envelope:

```json
{"ok": true,  "kind": "<kind>", "result": {}}
{"ok": false, "kind": "<kind>", "error": {"code": "token | invalid | refused | not_found | unavailable", "problems": ["..."]}}
```

The daemon API is the owner's surface (ruling D27): the dashboard and the extension. It is not the
agent API; agents use section 3.

## 3. Agent API (MCP)

**Built (WS25, 2026-11-30).** Design and status: [plans/history/2026.12/2026.12.13/ws25_llm_access.md](plans/history/2026.12/2026.12.13/ws25_llm_access.md).
Code: `scripts/.shared/hub/mcp/`. The checks in real clients on the owner's PC are open:
[bugs/human/WS25_AGENT_CLIENTS.md](bugs/human/WS25_AGENT_CLIENTS.md).

### Server

`python scripts/translate.py mcp`: a Model Context Protocol server on stdio (JSON-RPC 2.0, one JSON
object per line), started by the agent's client and stopped when the client closes the pipe. No
port, nothing reachable off the PC. Standard library only. `translate.py mcp --list-tools` prints
the tools the agent access setting lists now.

Protocol revisions: `initialize` (the 2025-11-25 handshake, also 2025-06-18, 2025-03-26 and
2024-11-05) and `server/discover` (2026-07-28, stateless). A request whose `params._meta` names
a version the server does not speak (`io.modelcontextprotocol/protocolVersion`) gets error
`-32602` with the supported list. The 2026-07-28 field names are **unverified** against a real
client. Offered: tools, resources and prompts. Not offered: sampling, roots, logging, elicitation,
tasks, batches.

Each tool has an input schema and an output schema and returns structured JSON. Read and preview
tools return the same documents as the matching CLI command with `--json` (C5 audit, C16 setup
items, C17 key scan, `report-data.v1` views, the run estimate). The server never starts a model and
never reads the daemon's session token.

### Tools (21)

| Tier | Tools | Writes |
|---|---|---|
| Read | `hub_status` (includes the project list), `get_view` (the daemon views, models among them), `list_findings`, `explain_check`, `doctor`, `setup_check`, `key_scan`, `list_levels`, `jobs_status`, `read_catalog_entry`, `agent_request_status` | Nothing |
| Preview | `audit_project` (the audit JSON only), `preview_set_value`, `preview_variants`, `estimate_run`, `preview_setup_fix`, `preview_key_removal` | Nothing in any catalog |
| Act | `start_translation_job`, `set_value`, `make_variants`, `remove_keys` | Through C6 or the daemon queue, as the agent access setting allows |

Read and preview tools carry `readOnlyHint`; act tools carry `destructiveHint`, so the client asks
the user before each call. Setup fixes are preview only for agents: applying one stays a click or a
typed yes by the owner (WS22). Approving and blocking quality levels stay the owner's: there is no
agent tool for them.

What an act does:

- `start_translation_job` writes a request to the agent inbox. The daemon reads the inbox on each
  poll, checks the access level again for that project, and queues the job under an agent record
  (below) or refuses it with the reasons. `agent_request_status` answers what became of it.
- `set_value` and `remove_keys` write through `commit_value` (C6) with provenance actor `agent`
  (tier `llm_api`, a machine value). Approved, protected and blocked strings are refused, and no
  finding can be accepted. In the C12 transitions an agent writes and clears values like the engine.
- `make_variants` writes the rule-made English variants (WS24, no model).
- Writes go only into registered projects whose migration the owner approved (D30). No tool writes
  a US English source file.

### Resources and prompts

Resources (read only): `saropa://project/<name>/audit`, `saropa://project/<name>/report`,
`saropa://project/<name>/catalog/<locale>`. Prompts: `triage_project`, `explain_finding`,
`prepare_release_check`.

### Agent access setting (ruling D36)

Hub setting `shared.agents.access`, with an optional per-project override in the project's
`settings.agents` (`{"access": null | "<level>", "unattended": null | caps}`). Set it with
`translate.py settings set shared shared.agents.access ask` or on the Configuration page.

| Level | Read and preview | Act tools |
|---|---|---|
| `off` | No tools listed | No |
| `read` | Yes | Not listed |
| `ask` | Yes | Make a proposal; it runs when the user approves it |
| `user_directed` (default) | Yes | Act when the user asked; the client's approval prompt is the user's direction |
| `unattended` | Yes | Act without a person, within the project's caps; refused for a project without caps |

Unattended caps per project: `max_strings` (1 or more), `max_gpu_hours` (above 0, at most 24),
`window` (`idle` or `overnight`). No project has caps until the user sets them. A project's own
level wins over the shared one; `tools/list` shows the widest level of the hub and its projects,
and each call is checked against its own project's level. A settings file that cannot be read
counts as `read`: it never widens access.

An agent job runs in the daemon with its own owner record (`actor: "agent"`, `surface: "mcp"`,
`confirmed_by: "client_prompt"` or `"setting"` for unattended, the client's name, the level when
queued), passes admission, the daily cap and the job limits, and can be paused or canceled like any
other job. The level in force at admission decides, so lowering the setting stops queued agent
jobs. Job rows on the jobs page and the alerts carry the client's name, shown as given and trusted
for nothing. If the user picks "always allow" for an act tool in their client, `user_directed`
behaves like `unattended` for that client.

### Proposals (level `ask`)

Under `ask`, an act tool returns `{"status": "pending", "request_id": ...}` and writes a proposal.
The owner reviews it with the VS Code command "Saropa Translate: Review agent proposals", or through
the daemon actions `proposals.list`, `proposals.approve {request_id}` and `proposals.reject
{request_id}` (section 2). An approved job proposal becomes an ordinary owner job with the click
record; an approved write is carried out by the hub. A proposal card on the dashboard is not built.

Files under `<hub>/agents/`: `inbox/` (job requests), `proposals/`, `results/`, and `log.jsonl` (one
line per act or decision). File names are fresh ids (`a-` and 32 hex digits); records carry
registry names and locale tags, never a path.

### Clients

- **Claude Code:** a plugin in this repository (`integrations/claude/`, marketplace file
  `.claude-plugin/marketplace.json` at the root). Set the user environment variable
  `SAROPA_TRANSLATE_HOME` to the checkout, then `/plugin marketplace add saropa/saropa_translate`
  and `/plugin install saropa-translate@saropa-translate`. It starts the server and adds four
  skills, the slash commands `/translate-status` and `/translate-audit`, and a PreToolUse hook that
  refuses Edit and Write on a registered project's translation files (the US English source stays
  editable) and points at `set_value`.
- **Other agents:** the skill folders in `integrations/claude/skills/` use the open `SKILL.md`
  format, so Codex, Cursor and VS Code agents load the same folders; the server goes in the
  client's MCP config with the command in `integrations/claude/.mcp.json`.
- **VS Code (1.101 or later):** the extension hands the server to VS Code
  (`mcpServerDefinitionProviders`, listed as "Saropa Translate") and adds two editor tools
  (`languageModelTools`): `saropa_openFinding` (opens the catalog at a key) and `saropa_showPage`
  (opens a screen tab).
- **Claude desktop:** the server in `claude_desktop_config.json`
  ([integrations/claude/README.md](integrations/claude/README.md)). A one-click `.mcpb` bundle
  waits on WS19.

## 4. Saropa Suite API

Built in the VS Code extension (`extension/src/suiteApi.ts`, `suiteDays.ts`, `deepLinks.ts`, `envelope.ts`,
`suiteHost.ts`, `siblings/`). Design: [plans/history/2026.12/2026.12.13/ws26_saropa_suite_api.md](plans/history/2026.12/2026.12.13/ws26_saropa_suite_api.md).
It follows the conventions the other Saropa extensions already share, so Saropa Workspace's daily
report, Saropa Capture, Saropa Lints, Saropa Drift and Saropa Chats can use it the same way they use
each other.

### Getting the API

```ts
const ext = vscode.extensions.getExtension<SaropaTranslateApi>('saropa.saropa-translate');
const api = ext ? (ext.isActive ? ext.exports : await ext.activate()) : undefined;
if (api?.apiVersion === 1) { /* use it */ }
```

`undefined` when Saropa Translate is not installed; carry on without it. `apiVersion` changes only
when an existing member changes shape or meaning; new members are additive, so test for a member
before calling it.

### Members (version 1, read only)

| Member | Returns |
|---|---|
| `getDailySummary(date)` | The Suite daily summary for `YYYY-MM-DD` (local day): `{tool: 'saropa-translate', date, headline, counts, trouble[], openCommand}`, or `undefined` on a day with no data or a malformed date. `counts`: `strings`, `missing`, `failed` (broken texts), `outdated` (English changed since approval), `translated`, `approved`, `jobsDone` (runs and daemon jobs that finished), `gpuMinutes` (minutes of model runs and jobs). `trouble[]` (at most 10, `{label, detail?, command, args}`): a setup gap that blocks runs (today only), failed runs and jobs, broken texts per project and language. `openCommand`: `saropaTranslate.openDashboard` |
| `getStatus()` | `{state, reason, current: {project, locale} \| null, queue, model, jobs[]}`; `state` is `offline` when no daemon answers |
| `listProjects()` | Registered projects and open folders with translation files: `{name, folder, registered, checkedAt, source, texts, broken, warnings, missing, languages[]}` from the last project check |
| `getProjectSummary(folder)` | One project by its folder, adding `releaseReady`, `blockers`, `unused`, `approved`, `outdated`; `undefined` for an unknown folder |
| `getFindings(folder, filter?)` | Findings of the last project check, then texts Saropa Lints found in code (`kind: 'not_in_catalog'`), each with its deep link. `filter`: `severity[]`, `kind[]`, `locale`, `limit` (at most 1000). Broken findings carry `editedBy` (the Claude Code session that last edited the file) when Saropa Chats knows it |
| `coverageForFile(file)` | `{file, project, locale, isSource, languages[]}` for a catalog file: the source file lists every language, a language file its own; `undefined` for any other file |
| `onDidChangeStatus` | Event with the new `getStatus()` value when a poll sees a change |

The daily summary comes from a small day journal in the extension's own storage (62 days): the last
project check and review counts of each project per day, and the runs and daemon jobs that ended.

No member writes or starts a run. To ask for a run, use `saropaTranslate.prepareRun`, which opens
the run preview for a person to confirm.

### Deep-link commands (never renamed)

`saropaTranslate.openDashboard`, `saropaTranslate.openFinding {project, key, locale?, problemId?}`,
`saropaTranslate.openProject {folder}`, `saropaTranslate.openPage {page, project?, locale?}`,
`saropaTranslate.prepareRun {folder, locales?}`. `project` is a folder path or a project name (the
envelope names projects, never paths); it must be open in the window, otherwise a message offers to
open its folder. `page` is a screen tab (`overview`, `problems`, `reports`, `translate`, `review`,
`engines`, `settings`, `benchmark`). `openFinding`, `openProject` and `prepareRun` are hidden from the
command palette; `openPage` with no argument still offers its page picker.

### Saropa Diagnostic Envelope

After each project check, `<project>/.saropa/diagnostics/translate.json` in the shared envelope format
(`schemaVersion` 1, `source: "translate"`, category `i18n`, severity `error`, `ruleId` the problem
kind, workspace-relative `location` with the key's line, `fix.command` `saropaTranslate.openFinding`
with `[{project, key, locale, problemId}]`). One entry per broken text, at most 500. The file is
written only when its entries change, never created for a clean project, never written into a
protected project; turn it off with `saropaTranslate.writeEnvelope`. Translate also reads
`lints.json` (rules `avoid_hardcoded_strings_in_ui`, `avoid_hardcoded_locale_strings`,
`avoid_hardcoded_app_name`) and shows those texts in Audit > Problems as "Not in a translation file
yet". Siblings show translate's entries once their envelope copies list `translate` and `i18n`.

### With each sibling

- **Capture** (`apiVersion` 2): an integration provider `saropaTranslate` adds a session header line
  (clean share, languages, last check) and, at session end, the missing-translation keys the log named
  as meta `saropa-translate` and a sidecar `<log>.translate.json`, each with the `openFinding` link.
- **Workspace** (`apiVersion` 1): a Release Board group `saropaTranslate.languages` (project and
  language pairs with broken or missing texts, worst first, at most 20), and a section in the Suite
  daily report once its `SUITE_TOOLS` lists `saropa.saropa-translate`.
- **Chats** (`apiVersion` 1): broken texts name the Claude Code session that last edited their file,
  with its `claude --resume` command, in `getFindings` and in the envelope.
- **Lints, Drift:** the shared envelope.

## 5. Rules for every caller

1. **The hub is the only writer.** Never edit a catalog file directly; write through `set`,
   `import_overrides` or the agent API, which go through `commit_value` (C6).
2. **US English is the source** and is never written. en-GB and other English variants are
   translations (`variants`).
3. **Model runs need the go-ahead.** A real run starts only from the owner's terminal with the
   owner's go-ahead, from a job the owner queues, or from an agent job the agent access setting
   allows. Never set `SAROPA_TRANSLATE_OWNER_GO` in code, scripts, tests or config. The engine gate
   refuses any process with agent environment variables (`CLAUDECODE`, `CLAUDE_CODE_*`, ...).
4. **Never pose as another surface.** Do not read `daemon/session.json` to act as the extension.
5. **Keys are never shown.** API keys go in through `translate.py keys set` or `keys.set` and never
   come back in an answer, log or report.
6. **Loopback only.** Nothing listens off `127.0.0.1`.
