# Key list

`translate.py keys list --json`

A list, sorted by `engine`:

| Field | Type | Meaning |
|---|---|---|
| `engine` | string | Engine id of the key store (`deepl`) |
| `stored` | boolean | A key is stored. **Never a key, or any part of one** |
| `needs_key` | boolean | The model table says this engine needs one |

Lists every engine that needs a key and every engine with a stored key. `[]` when there is neither.

Exit `0`; `1` the key store cannot be used on this system (Mac, Linux): nothing on stdout, one line
on stderr, and the screen says keys are not available.

## Fixtures

`keys-list.ok.json`, `keys-list.empty.json`.
