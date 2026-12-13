# `daemon-status.v1`

`translate.py daemon status --json` (developer screens only). Reads the status file; starts nothing.

Exit `0` (a helper that is not running is a normal result); `1` a damaged status file (nothing on
stdout).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"daemon-status.v1"` | |
| `running` | boolean | A helper is running now |
| `status` | object or null | The `jobs.v2` document last written (an older helper's `jobs.v1`; [jobs.v2.md](jobs.v2.md)) (`daemon/status.py`); null when there is none. When not `running` it is old |

`jobs.v1`: `schema`, `generated_at`, `daemon` (`state`: `idle`, `waiting`, `translating`, `paused`,
`error`; `reason`, `reason_params`, `current`, `model`, `vram_bytes`, `last_error`), `jobs`, `alerts`
(as in `extension/src/types.ts`).

## Fixtures

`daemon-status.running.json`, `daemon-status.stopped.json`.
