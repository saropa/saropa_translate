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
| `download_bytes` | integer or null |
| `fix_kind` | `create_folder`, `write_setting`, `set_user_env`, `download_model`, `run_installer`, `start_ollama`, or null |

Exit `0` when no item needs action, `1` otherwise (document printed), `2` unreadable input.

The text for `detail` is `hub/l10n/locales/en/setup.json`.

## Fixtures

`setup-check.ok.json`, `setup-check.items.json`.
