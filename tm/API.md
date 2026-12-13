# saropa_tm API version 1 and transport

Status: implemented. The Python side is `scripts/.shared/hub/memory/tm_client.py` (tested against the
in-memory fake `scripts/.shared/hub/tests/_tmclient_fake.py`); the Dart service is `tm/` (WS12 tasks
2, 3 and 7, see [README.md](README.md)), tested against this document and checked against the Python
client over a real loopback socket on 2026-12-13. Hub plan sections 7.2, 7.3, 7.4 and 7.6 are the
source of every rule here.

## Who writes the database (decision D19, decided)

**Option A with B-ro reads** (owner, 2026-11-29). The Dart service `saropa_tm` is the only writer and
owns the Drift migrations; the Python core writes only through the calls below, after the hub
validators have passed the value; audits, reports and the dashboard open the file read-only
(`mode=ro`) and check `PRAGMA user_version`.

Every caller uses `TmClient`, which talks to a `Transport` (one method: `call(name, payload) -> result`),
so a second transport (for example a named pipe) changes no call, record, error code or test.

## Transport: loopback HTTP with a per-start token

Recommended over a named pipe because:

1. Python's standard library has an HTTP client (`http.client`); a Windows named pipe client needs
   `ctypes` or `multiprocessing.connection` with its own framing (no new dependency either way, but
   more Windows-only code to verify LOCAL).
2. Dart's `dart:io` has `HttpServer`; named pipes in Dart need FFI to the Win32 API (new work, plan
   section 16).
3. The service already hosts the saropa_drift_advisor HTTP server for `--inspect` (plan 7.2.1), and
   the daemon's dashboard server (WS11 task 8) uses the same security model, so one pattern covers
   all three.
4. The expected cost per call is one loopback round trip (about 1 ms, plan 7.2; unmeasured).

Rules, mirroring `scripts/.shared/daemon/server.py`:

| Rule | Detail |
|---|---|
| Address | `127.0.0.1` only; the service checks the bound address and refuses to start otherwise |
| Port | chosen by the OS at start (port 0), or a fixed port from the service's own flag |
| Discovery | the service writes `tm.service.json` in the hub folder (`%LOCALAPPDATA%\saropa-translate\`) once it listens, and removes it at a clean stop |
| Token | `secrets`-grade random, at least 32 characters, new at every start; sent in the `X-Saropa-TM-Token` header and compared in constant time; never in a URL, a log line or an error |
| Host check | `Host` must be `127.0.0.1:<port>` or `localhost:<port>`, else 421 (defeats DNS rebinding) |
| Methods | `POST /v1/<call>` only; anything else is 404 |
| Browser | no CORS headers are ever sent, so a web page cannot read answers or send the custom header |
| Body limit | requests over 8 MiB are refused (413); the client refuses answers over 32 MiB |

`tm.service.json` (`tm-service.v1`):

```json
{"schema": "tm-service.v1", "api": 1, "port": 47123, "token": "<at least 32 characters>",
 "pid": 1234, "started_at": "2026-12-01T10:00:00Z"}
```

The file holds the token, so it is readable only by the logged-on user (the hub folder's default
permissions; unverified, LOCAL-VERIFY on Windows). The client refuses a file with another schema, another API version, a port outside
1-65535 or a short token, and says "not running" when the file is absent.

## Envelope

Every answer is JSON:

```json
{"ok": true, "result": {...}}
{"ok": false, "error": {"code": "protected", "message": "row t12 is reviewed"}}
```

A success uses HTTP 200. An error uses the status below and always carries a `code`.

| Code | HTTP | When |
|---|---|---|
| `bad_request` | 400 | a field is missing or has the wrong type |
| `hash_mismatch` | 400 | `source_sha256` or `value_sha256` does not match its text |
| `bad_status` | 400 | `put` with `bad`, `parked` or an unknown status |
| `placeholder_mismatch` | 400 | the value's placeholder signature differs from the source's (plan 7.2 schema guard) |
| `unauthorized` | 401 | missing or wrong token |
| `not_found` | 404 | unknown id or call |
| `protected` | 409 | a `machine` or `validated` value would replace a `reviewed` or `manual` row |
| `value_marked_bad` | 409 | the value equals a row marked `bad` for that source and locale (plan 7.4 rule 5) |
| `too_large` | 413 | the request body is over 8 MiB |
| `wrong_host` | 421 | Host check failed |
| `writes_stopped` | 423 | row count fell more than 1% below the manifest; writes wait for the owner (plan 7.6) |
| `database_refused` | 503 | file missing, unreadable, failed `quick_check`, or unknown schema (plan 7.6); the service answers only `health` |
| `internal` | 500 | a defect in the service; the message names only the error type |

## Hashes and ids

Hashes are `sha256:<64 lowercase hex>` of the exact UTF-8 bytes, the same form as WS09's
`value_hash`. Ids are opaque strings of letters, digits, `_` and `-`, at most 64 characters.

## Calls

### `health`

Request `{}`. Result:

```json
{"api": 1, "service_version": "0.1.0", "schema_version": 1, "database_state": "ready",
 "writes_allowed": true}
```

`database_state` is `ready`, `refused` or `writes_stopped`. The client refuses any `api` other than 1.

### `lookup`

Request:

```json
{"source_sha256": "sha256:...", "context_key": "default", "locale": "de",
 "project": "saropa_lints", "share": "exact"}
```

`share` is the asking project's reuse mode for that locale (`exact` or `off`, from the
`projects[].settings.tm` setting, D21). Result:

```json
{"hit": {"id": "t12", "source_id": "s3", "context_key": "default", "locale": "de",
         "value": "Abbrechen", "value_sha256": "sha256:...", "status": "reviewed",
         "project": "contacts", "engine": null, "model": null, "prompt_version": null,
         "validator_version": "3", "level": "native_approved"},
 "bad_value_hashes": ["sha256:..."]}
```

Rules the service applies and the client re-checks:

- `hit` is the current row for (source, context, locale) with status `validated`, `reviewed` or
  `manual` (plan 7.4 rule 1), else `null`. A `validated` row whose `validator_version` is older than
  the client's is still returned; the client re-validates it before use (rule 1).
- with `share: "off"`, only rows whose `project` is the asking project can be the hit (rule 6).
- `bad_value_hashes` lists every value marked `bad` for that source and locale; the hit's value is
  never in it (rule 5). The pipeline rejects a model output whose hash is in the list.
- fuzzy matches and placeholder-name remaps (rules 3 and 4) are not in version 1; they arrive as a
  `suggestions` list in a later version and are never written directly.

### `put`

Request: every field of `PutRequest` plus both hashes.

```json
{"source_text": "{count} selected", "source_sha256": "sha256:...", "context_key": "default",
 "locale": "de", "value": "{count} ausgewählt", "value_sha256": "sha256:...",
 "status": "validated", "project": "contacts", "resource": "lib/l10n/app_en.arb",
 "key": "selectedCount", "validator_version": "3", "actor": "pipeline",
 "engine": "ollama", "model": "qwen3.5:9b", "model_digest": null, "prompt_version": "p4",
 "placeholder_mode": "masked", "level": "translated"}
```

Result `{"id": "t40", "created": true, "supersedes_id": "t12"}`.

- `status` is `machine`, `validated`, `reviewed` or `manual`. `bad` goes through `mark_bad`;
  `parked` is set by the service's corruption handling only.
- The same value for the same (source, context, locale) creates nothing: `created: false` and the
  existing id (idempotent by value hash, plan 7.6). The usage (project, resource, key) is still
  recorded or refreshed.
- A different value supersedes the current row (`supersedes_id`), except over `reviewed` or
  `manual` rows, which only `reviewed` or `manual` values replace (`protected`).
- An `events` row records every create and supersede with actor and reason; with a `level`, the
  event carries `level_from` and `level_to` (contract C12, task 7).

### `mark_bad`

Request `{"id": "t12", "reason": "wrong plural form", "actor": "reviewer"}`. Result
`{"id": "t12", "affected_usages": 3}`: how many usages hold that value now, which plan 7.5 turns into
change sets. `actor` is a role or reviewer label, never a person's real name.

### `usages`

Request `{"source_id": "s3"}`. Result:

```json
{"usages": [{"project": "contacts", "resource": "lib/l10n/app_en.arb", "key": "cancel",
             "context_key": "default", "active": true,
             "locale_values": {"de": "sha256:...", "fr": "sha256:..."}}]}
```

### `export`

Request `{"out_dir": "D:\\src\\saropa_translate_data"}` (absolute, outside the hub repository).
Result `{"files": ["de.jsonl", "fr.jsonl"], "rows": 12345}`: names relative to `out_dir`. Format
per plan 7.6: sorted JSONL per locale with `source, context, value, status, engine, model,
prompt_version`. The service updates `tm.manifest.json` after the export.

### `level_event` (added 2026-12-13, additive to version 1)

Request `{"project": "contacts", "record": {...}}`, where `record` is one `levels.v1` object exactly
as `hub.memory.levels.LevelStore` writes it to `levels.jsonl` (contract C12 history). Result
`{"id": "<record id>", "created": true}`; the same record id again answers `created: false` and stores
nothing. A record that is not a valid `levels.v1` object is `bad_request`. The service stores it in
`events` as `import-levels` does, so the history the hub keeps and the memory's history match.

## The manifest (`tm.manifest.json`, `tm-manifest.v1`)

Written by the service in the hub folder after each start and export; read by the Python settings
guard (`tm_settings.check_location`) and by the service's own row-count check.

```json
{"schema": "tm-manifest.v1", "database": "<hub folder>\\tm.sqlite",
 "rows": {"source_strings": 54920, "translations": 400000}, "user_version": 1,
 "updated_at": "2026-12-01T10:00:00Z", "last_export": {"at": "2026-12-01T09:00:00Z", "rows": 400000}}
```

While a manifest exists, a missing database file is an error everywhere: the service refuses to
start, and a settings change that points at an empty place is refused (WS12 task 8, plan 7.6).

## Schema version

The first Drift schema (task 2) is `PRAGMA user_version = 1`; task 7 made it 2 (`translations.level`
and the C12 history columns on `events`; columns added only). Python readers accept the versions in
`tm_client.READER_SCHEMA_VERSIONS`; a migration that changes what readers see adds its number there
in the same change. The versions are listed in [README.md](README.md).
