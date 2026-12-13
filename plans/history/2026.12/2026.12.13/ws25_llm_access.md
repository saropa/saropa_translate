# WS25: Let LLM agents drive the hub (MCP server, plugin, skills, VS Code)

> **Archived 2026-12-13.** Tasks 1-6 done. Remaining Windows check is in `bugs/human/WINDOWS_AND_REAL_CLIENT_CHECKS.md`.

Status: BUILT (2026-11-30). Tasks 1-6 (CLOUD) are done in this PR; task 7 (LOCAL, real clients) is
in `bugs/human/WS25_AGENT_CLIENTS.md`; task 8 waits on WS19. See "Built differently from the
proposal" below. Owner ruling D36 (2026-11-30, below):
agent access is a user setting with several levels, and by default a run or write the user directs
an agent to make is allowed. Mode: CLOUD for the server, plugin and skills; LOCAL
for the checks in real clients. Requested by the owner on 2026-11-30: expose the hub and the VS Code
extension to LLMs like Claude, with an API plus skills, plugins "and things like that".

## Goal

An agent (Claude Code, Claude in VS Code, Claude desktop, GitHub Copilot agent mode, Codex, Cursor)
can ask the hub everything a person can see on the dashboard, explain any finding, preview any fix,
and, when the user tells it to, start a translation run or write a value, as far as the user's
agent access setting (D36) allows. The hub stays the only writer (C6), and every agent job still
passes admission, the daily cap and the job limits. One server, one set of tools, every client.

## What exists today (read 2026-11-30)

| Surface | What an agent can use now | Gap |
|---|---|---|
| `scripts/translate.py` (one `COMMANDS` table, 34 commands) | Every command by shell. `status`, `findings`, `doctor`, `report`, `levels`, `keyscan`, `setup`, `run --dry-run`, `redo` and `import_overrides` have a JSON or `--format` output | Text output elsewhere; no tool descriptions; the agent must learn flags from `--help`; writes ask for a typed yes on a console, which an agent cannot (and must not) give |
| Daemon loopback API (WS11 `daemon/api.py`) | `GET /api/status`, `GET /api/view/<name>` (12 views), `POST /api/action` (levels, settings, keys, setup, keyscan, `jobs.*`) | Built for the dashboard and extension: per-session token from the session file, owner-only by design (D27). No agent surface |
| Run gates (`hub/engines/gate.py`, `daemon/schema.py`, `bench/gates.py`) | Refuse any model run or job when agent environment variables (`CLAUDECODE`, `CLAUDE_CODE_*`, ...) are present | This is correct and stays. It means an agent can never translate by itself today, only prepare |
| VS Code extension (WS13) | 24 commands in the palette | No `languageModelTools`, no MCP server provider, no chat participant; engine `^1.90.0` |

The hub is already well shaped for agents: every write goes through `commit_value`, every check has
an id and a reason, and most read commands already emit JSON. The work is a thin, typed front door,
not new hub logic.

## Options researched (state of the tools on 2026-11-30)

1. **MCP server (Model Context Protocol).** The common standard every client above speaks. Current
   spec revision 2026-07-28 made the protocol stateless: no `initialize` handshake (version and
   capabilities travel in `_meta`, servers answer `server/discover`), no sessions, elicitation
   replaced by multi round-trip results (`resultType: "input_required"`), tasks moved to an
   extension, roots, sampling and logging deprecated. Clients still widely speak 2025-11-25, so the
   server must answer both. Tools, resources and prompts are the stable core we need.
2. **Claude Code plugin.** A folder with `.claude-plugin/plugin.json` that bundles skills, slash
   commands, subagents, hooks and an `.mcp.json` that starts the MCP server. Installed from a
   marketplace file (`.claude-plugin/marketplace.json`); a private GitHub repository works as the
   owner's own marketplace.
3. **Agent Skills (`SKILL.md`).** Folders of instructions plus optional scripts, loaded only when
   relevant. An open format: the same skill folder works in Claude Code, the Claude apps, VS Code
   (Copilot), Codex and Cursor. This is where the "how to work with Saropa Translate" knowledge goes
   (audit first, explain findings, never hand-edit a catalog, US English is the source).
4. **VS Code, two ways.** (a) `contributes.mcpServerDefinitionProviders` plus
   `vscode.lm.registerMcpServerDefinitionProvider`: the extension hands VS Code the same MCP server,
   so any agent in VS Code gets the tools with no setup. (b) `contributes.languageModelTools` plus
   `vscode.lm.registerTool`: tools that live inside the extension and can touch the editor (open a
   finding at its line, show a dashboard page); VS Code always shows a confirmation for these, and
   `prepareInvocation` sets its text. A chat participant (`@saropa`) is Copilot-only and would
   duplicate the tools; not recommended.
5. **Claude desktop.** Takes the same MCP server through its config, or as a one-click `.mcpb`
   bundle (a zip with a manifest that starts a local server). Useful once the hub is installable
   without the repository (WS19).
6. **Other.** MCP Apps (interactive UI inside the chat) could reuse the dashboard pages later; it is
   an extension, not core, and client support is uneven. `AGENTS.md` / `CLAUDE.md` text in each
   project would mean editing other projects (contributor rule 3.1), so the plugin's skills carry
   that guidance instead.

## Recommendation

Build one MCP server inside the hub, and wrap it three ways: a Claude Code plugin (skills, commands,
a guard hook, the server), the same skills for other agents, and the VS Code extension handing the
server to VS Code. Desktop bundle later.

```
             Claude Code / Claude desktop / VS Code agents / Codex / Cursor
                                   |  MCP (stdio)
                       translate.py mcp   (hub/mcp/, stdlib only)
                 /                 |                      \
     hub library (read,       daemon loopback API      proposals queue
     preview, dry runs)       (status, views)          (owner approves by click)
```

### Design decisions (routine; made here)

1. **Entry point `translate.py mcp`**, a new `COMMANDS` row ("hub" group), module `hub/mcp/`.
   Transport stdio only: no new port, nothing reachable off the PC (keeps D27). The client starts it;
   it stops with the client.
2. **No new dependency.** The tool subset we need (tools, resources, prompts over JSON-RPC on stdio)
   is small, so it is written on the standard library and answers both 2025-11-25 and 2026-07-28
   (`initialize` when sent, `server/discover` and `_meta` otherwise). The official Python SDK would
   need the owner's permission (rule 3.6) and has churned with each spec revision.
3. **Tools call the hub library, not the shell.** Each tool is a function over the same code the CLI
   subcommand uses, returning the existing JSON shapes (C5 audit, `report-data.v1` views, C15
   settings, C16 setup items, C17 key scan). Structured output with an `outputSchema` per tool.
4. **Three tool tiers, marked with MCP annotations.**
   - *Read* (`readOnlyHint`): `hub_status`, `list_projects`, `get_view` (the 12 daemon views),
     `list_findings`, `explain_check` (check id to reason and fix advice from the validator
     catalog), `doctor`, `setup_check`, `key_scan`, `list_levels`, `list_models`, `jobs_status`,
     `read_catalog_entry` (one key across locales).
   - *Preview* (read-only, computes a change and writes nothing): `audit_project` (writes only the
     audit JSON in hub state, as the CLI does), `preview_set_value` (runs the `commit_value`
     validators without writing), `preview_variants`, `estimate_run` (the `run --dry-run`
     estimate), `preview_setup_fix`, `preview_key_removal`.
   - *Act* (`destructiveHint`, governed by D36): `start_translation_job`, `set_value`,
     `make_variants`, `remove_keys`, `apply_setup_fix`, `change_level`. Under `ask` they create a
     proposal instead of acting; under `read` they are not listed.
5. **Agent jobs run in the daemon, under their own record.** The MCP process never starts a model
   itself (it runs inside the agent's environment, where the engine gate still refuses). It queues
   a daemon job whose owner record is new: actor `agent`, surface `mcp`, `confirmed_by:
   "client_prompt"`, the client's name, and the setting level in force. `daemon.schema.check_owner`
   accepts that record only when D36's setting allows it. No tool sets `SAROPA_TRANSLATE_OWNER_GO`,
   and no tool reads the daemon session file to pose as the extension.
6. **Resources** for large read-only data: `saropa://project/<name>/audit`,
   `saropa://project/<name>/report`, `saropa://project/<name>/catalog/<locale>` (read only). Prompts:
   `triage_project`, `explain_finding`, `prepare_release_check`.
7. **Plugin lives in this repository** at `integrations/claude/` with a marketplace file at the
   repository root, so the owner installs it with `/plugin marketplace add saropa/saropa_translate`.
   Contents: the `.mcp.json` that starts `translate.py mcp`; skills `saropa-translate-audit`,
   `saropa-translate-fix-findings`, `saropa-translate-add-locale`, `saropa-translate-setup`; slash
   commands `/translate-status`, `/translate-audit`; and a **PreToolUse hook that blocks direct
   edits** to any file the hub lists as a catalog of a registered project, with a message pointing
   at `request_set_value`. That hook is the cheapest big win: it stops the hand-edited catalog
   values the bug queue is full of.
8. **Skills are written once** in `integrations/skills/` in the open `SKILL.md` format; the plugin
   references them, and the same folders work for VS Code and Codex.
9. **VS Code** contributes `mcpServerDefinitionProviders` (raise `engines.vscode` to the release
   that has it stable; the extension is private, so the bump costs nothing). Two
   `languageModelTools` only: `saropa_openFinding` (opens the catalog at the key) and
   `saropa_showPage` (opens a dashboard page). No chat participant.
10. **Spelling of tool output.** Tool descriptions and messages are UI strings: they go in the hub
    catalogs (WS21 rule), US English source.

## Agent access setting (owner ruling D36, 2026-11-30)

The owner's ruling: this is a menu with several options, and if the user directs an agent to launch
a translation, allow it. It is a hub setting (C15 `agents.access`), shown on the configuration
screens and in the extension, per hub with an optional per-project override.

| Level | Read and preview tools | Act tools (run, write, fix) |
|---|---|---|
| `off` | none: the MCP server lists no tools | none |
| `read` | yes | not listed |
| `ask` | yes | make a proposal; the job starts when the user clicks Approve in the extension or dashboard |
| `user_directed` **(default)** | yes | act when the user asked: the agent client's own approval prompt before the tool call is the user's direction |
| `unattended` | yes | act without a person, for scheduled or headless agents, within per-project caps (strings, GPU hours, window); off for every project until the user picks one |

How "the user directed it" is shown under `user_directed`: act tools carry `destructiveHint`, so
Claude Code, Claude desktop and VS Code ask the user before each call unless the user chose "always
allow" for that tool. The hub cannot see that prompt, so the setting screen says plainly that
"always allow" in the agent turns this level into `unattended` for that client. Every agent job is
labeled with the client name on the dashboard and in the toasts, can be paused or canceled like any
other, and counts against the same daily cap.

What this changes: D1 now reads "a job the owner queues or schedules, or one an agent queues at the
user's direction where the agent access setting allows it, is the user's go-ahead". Contributor rule
1 for sessions developing this repository is unchanged: it is about contributors, not product users,
and cloud sessions have no models anyway.

## Owns

- `scripts/.shared/hub/mcp/` (new: server, protocol, tools, resources, prompts)
- `scripts/.shared/hub/tests/test_ws25_*.py`, `scripts/.shared/hub/tests/fixtures/ws25/`
- `integrations/` (new folder: `claude/` plugin, `skills/`), `.claude-plugin/marketplace.json`
- `scripts/.shared/hub/l10n/locales/en/mcp.json`
- `changelog.d/ws25.md`, `bugs/human/WS25_*.md`
- One-line or small edits in other workstreams' files, listed in the PR: `scripts/translate.py` and
  `test_entry_dispatch.py` (command row), `daemon/api.py` and `daemon/queue.py` (WS11: `proposals.*`
  actions for `ask`; `schema.py` `check_owner` for the agent record), `hub/settings` (WS07, C15
  `agents.access`), `extension/package.json` and `extension/src/` (WS13: provider, two tools,
  proposal cards), `.saropa-translate/config.yaml` (catalog resource).

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | MCP protocol core on stdio: both spec revisions, tool and resource listing, errors | CLOUD | [x] round trip of `initialize`, `server/discover`, `tools/list`, `tools/call` against canned JSON; unknown method and bad version answered per spec; no socket opened |
| 2 | Read and preview tools over the hub library, with output schemas | CLOUD | [x] each tool on the hub fixture projects returns the documented shape; preview tools leave every file byte-identical; agent env vars present in the test, model gate still refuses |
| 3 | `agents.access` setting, agent owner record and act tools; proposal queue for `ask` | CLOUD | [x] each level lists and refuses the right tools; `check_owner` accepts the agent record only when the level allows; `unattended` refused for a project without caps; under `ask` a proposal is never a job until a click; records and proposals cannot carry a path |
| 4 | Skills and the Claude Code plugin with the catalog-edit guard hook | CLOUD | [x] plugin manifest and marketplace validate; hook blocks an edit to a registered catalog and allows other files; skills pass `claude plugin validate` where available (not available in the cloud: `test_ws25_plugin.py` checks the manifest, marketplace and skill front matter instead; the real install is task 7) |
| 5 | VS Code: MCP server provider and the two editor tools | CLOUD (Node) | [x] unit tests with a fake `vscode.lm`; provider returns one stdio definition pointing at the configured hub |
| 6 | Extension and dashboard show proposals with Approve and Reject | CLOUD (Node), visuals LOCAL | [x] built as the VS Code command "Review agent proposals" and the daemon actions `proposals.list`, `proposals.approve`, `proposals.reject`: tests of the pick list text and decision messages (`agents.test.ts`) and of approve and reject in the daemon (`test_daemon_agents.py`); an approved job becomes an owner job with the click record. Dashboard: an "Agent requests" card on the Jobs page (live pages only) lists each waiting request with its full value and Approve and Reject, tested in `extension/test/unit/pages.test.ts` (follow-up PR, 2026-11-30) |
| 7 | Real clients on the owner's PC | LOCAL | [ ] `bugs/human/WS25_AGENT_CLIENTS.md`: Claude Code plugin install, VS Code agent sees the tools, Claude desktop config, one proposal approved end to end |
| 8 | Claude desktop `.mcpb` bundle | CLOUD, later | [ ] after WS19 makes the hub installable outside the repository |

## Built differently from the proposal

1. **Skills live inside the plugin**, at `integrations/claude/skills/`, not in `integrations/skills/`
   (design decision 8). A Claude Code plugin is copied into Claude Code's cache, so it cannot
   reference a folder outside itself. Other agents (Codex, Cursor, VS Code) load the same folders.
2. **The guard hook names `set_value`**, the act tool's real name, not `request_set_value`.
3. **Setup fixes are preview only for agents** (`preview_setup_fix`; no `apply_setup_fix`): applying
   one stays a click or a typed yes by the owner (WS22). **`change_level` is not an agent tool**:
   approving and blocking levels stay the owner's. There are 4 act tools, 21 tools in all;
   `list_projects` and `list_models` are covered by `hub_status` and `get_view`.
4. **The dashboard proposal card is on the Jobs page.** Proposals are reviewed with the VS Code
   command "Saropa Translate: Review agent proposals" or the "Agent requests" card on the dashboard's
   Jobs page, both through the daemon actions `proposals.list`, `proposals.approve` and
   `proposals.reject`. The card came in a follow-up PR after the first build.

## Dependencies and parallelism

Task 1 first. Tasks 2, 4 and 5 then run in parallel. Task 3 touches WS07 and WS11; task 6
needs task 3 and touches WS13. Task 8 waits on WS19.

## Open items

1. The session-file token is readable by any process the owner runs, an agent's shell included, so
   an agent could still post `jobs.queue` as the extension. With D36 an agent has a legitimate,
   labeled path, so it has no reason to; a later fix could bind the extension's token to its
   process. Recorded, not solved here.
2. Which agent names a proposal shows ("Claude", "Copilot"): the MCP client sends its name; shown as
   given, never trusted for anything.

## Sources (read 2026-11-30)

- MCP changelog 2026-07-28: https://modelcontextprotocol.io/specification/2026-07-28/changelog
- VS Code MCP guide: https://code.visualstudio.com/api/extension-guides/ai/mcp
- VS Code Language Model Tool API: https://code.visualstudio.com/api/extension-guides/ai/tools
- Claude plugins directory: https://claude.com/plugins

## Status log

- 2026-11-30: proposal written after reading `translate.py`, the daemon API and gates, and the
  extension manifest (PR #49).
- 2026-11-30: owner ruling D36: agent access is a setting with levels `off`, `read`, `ask`,
  `user_directed` (default) and `unattended`; a user-directed agent run is allowed.
- 2026-11-30: built tasks 1-6 (CLOUD): `hub/mcp/` (server, 21 tools, access setting, requests,
  resources and prompts, guard), the daemon agent inbox and `proposals.*` actions, provenance actor
  `agent`, the Claude Code plugin in `integrations/claude/`, and the VS Code MCP server provider and
  editor tools. 59 Python tests pass (**measured**). Task 7 is in `bugs/human/WS25_AGENT_CLIENTS.md`;
  the dashboard proposal card and task 8 (after WS19) remain.
- 2026-11-30: the dashboard "Agent requests" card on the Jobs page is built (follow-up PR); task 8
  (after WS19) and the LOCAL checks remain.
