# Setup check

`translate.py setup check --json`. Exists today (`hub/setup/items.py`). Read only.

A list of items:

| Field | Type |
|---|---|
| `item_id` | string, stable; per-model items add `:<tag>` |
| `state` | `ok`, `fixable`, `instructions`, `unknown` |
| `detail` | catalog key of area `setup` (not text) |
| `params` | placeholder values for `detail` |
| `preview` | lines, one per change a fix makes; `[]` unless `fixable` |
| `instructions` | lines the person follows; `[]` unless `instructions` |
| `needs_admin` | boolean; such an item is always `instructions` |
| `facts` | optional; lines saying what the check read |
| `neutral` | optional, `true` on an `ok` item that only says something could not be checked |
| `download_bytes` | integer or null |
| `fix_kind` | `create_folder`, `write_setting`, `set_user_env`, `download_model`, `run_installer`, `start_ollama`, or null |

Exit `0` when no item needs action, `1` otherwise (document printed), `2` unreadable input.

The text for `detail` is `hub/l10n/locales/en/setup.json`.

`setup fix <item_id> [--expect TEXT]` applies one fix after a confirmation. With `--expect`, it is refused
unless TEXT equals the item's `preview` lines joined with one space (what a screen showed the person).
A refused or failed clicked fix also writes its reason to stderr.

## Fixtures

`setup-check.ok.json`, `setup-check.items.json`.
