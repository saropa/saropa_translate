---
name: saropa-translate-fix-findings
description: Fix translation findings through the Saropa Translate hub (preview, then write through its checks, or queue a re-translation). Use when the user asks to fix broken, missing or outdated translations.
---

# Fix translation findings with Saropa Translate

Every change goes through the hub's write path, which runs every check, keeps a backup, records
who changed what, and refuses damaged values. A translation file is never edited by hand.

## What you may do

The user's agent access setting decides (`hub_status` shows it):

| Level | You may |
|---|---|
| `off` | nothing (no tools) |
| `read` | read and preview only |
| `ask` | propose: each change waits for the user's Approve click in the dashboard or VS Code |
| `user_directed` (default) | act when the user asked for it; the client asks the user before each call |
| `unattended` | act within the caps the user set per project |

Only act on what the user asked for. Writes go only to projects the owner approved (`editable`).

## Fixing one string

1. `read_catalog_entry` for the key: the US English and every language.
2. `explain_check` for the finding's check id.
3. Write a corrected value. Keep every placeholder (`{name}`, `%s`, `{0}`), ICU structure and
   do-not-translate term exactly as in the English; translate only the words.
4. `preview_set_value`: it must say `would_write: true`. If not, fix the value and preview again.
5. `set_value` with the same value. Approved, protected (written by a person) and blocked strings
   are refused: tell the user, do not work around it.

To remove a damaged value so the app shows English, call `set_value` with `value: null` and a
`reason`.

## Many strings, or a language the user wants translated

1. `estimate_run` for the project, locales and levels (`missing`, `failed`, `outdated`). It
   contacts nothing.
2. Tell the user the estimate. When they want it, `start_translation_job`. The background daemon
   runs it when the PC is free, within the daily cap; under `ask` it waits for Approve.
3. `agent_request_status` with the returned id, then `jobs_status`, to follow it.

You never run a model yourself, and you never set environment variables to get past a gate.

## Unused keys

`key_scan`, then `preview_key_removal` for one resource, then `remove_keys` when the user agrees.
The US English source keeps the keys; tell the user which English entries to delete.
