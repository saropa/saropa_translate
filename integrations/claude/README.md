# Saropa Translate for Claude Code (WS25)

A Claude Code plugin that hands the hub to Claude: the MCP server `translate.py mcp`, four skills,
two slash commands and a guard against hand-edited translation files. What Claude may change is
the user's agent access setting `agents.access` (off, read, ask, user_directed by default,
unattended; ruling D36), shown on the Configuration page.

| Part | File | What it does |
|---|---|---|
| MCP server | `.mcp.json` | Starts `py -3 %SAROPA_TRANSLATE_HOME%\scripts\translate.py mcp` on stdio |
| Skills | `skills/*/SKILL.md` | Audit, fix findings, add a locale, check the setup |
| Commands | `commands/translate-status.md`, `commands/translate-audit.md` | `/translate-status`, `/translate-audit <project>` |
| Guard | `hooks/hooks.json`, `hooks/guard_catalog_edit.py` | Refuses Edit and Write on a registered project's translation files, pointing at `set_value` |

## Install (owner's PC)

1. Set the user environment variable `SAROPA_TRANSLATE_HOME` to the saropa_translate checkout
   folder (the plugin is copied into Claude Code's cache, so it finds the hub through this).
2. In Claude Code: `/plugin marketplace add saropa/saropa_translate` (or the local checkout
   folder), then `/plugin install saropa-translate@saropa-translate`.
3. `/mcp` lists `saropa-translate`; `/translate-status` answers.

The checks for this are in `bugs/human/WS25_AGENT_CLIENTS.md`.

## Other agents

The skill folders use the open `SKILL.md` format: Codex, Cursor and VS Code agents can load the
same folders. Any MCP client can start the server with the command in `.mcp.json`. In VS Code, the
Saropa Translate extension registers the server itself (no setup).

## Claude desktop

Add to `claude_desktop_config.json`:

```json
{"mcpServers": {"saropa-translate": {"command": "py",
  "args": ["-3", "D:\\src\\saropa_translate\\scripts\\translate.py", "mcp"]}}}
```

(Use the checkout's real folder.) A one-click `.mcpb` bundle waits on WS19 (the hub installable
without the repository).
