# saropa_tm: the translation memory service

Pure Dart (no Flutter). The only writer of the translation memory file `tm.sqlite` (decision D19); the
Python core and the extension read the file read-only (`hub.memory.tm_client.open_readonly`) and write
only through this service's API. The API and transport are specified in [API.md](API.md).

## Commands

```bat
cd tm
dart pub get
dart test
dart run bin\saropa_tm.dart serve  --hub <hub folder> [--database <file>] [--port <n>]
dart run bin\saropa_tm.dart check  --hub <hub folder> [--database <file>]
dart run bin\saropa_tm.dart import-levels --hub <hub folder> [--database <file>] --project <name> [--dry-run] <levels.jsonl>
```

The hub folder is `%LOCALAPPDATA%\saropa-translate` on Windows; it holds `tm.manifest.json` and, while
the service runs, `tm.service.json` (port and per-start token). The database defaults to `tm.sqlite`
there; the hub passes the location that `hub.memory.tm_settings` resolved. Exit codes: 0 done, 1
refused or failed (the reason is printed), 2 usage error.

`py -3 scripts\build.py test tm` runs `dart test` from the repository's test runner (skipped, and
reported as SKIPPED, without the Dart SDK or before `dart pub get`).

## Layout

| Path | What |
|---|---|
| `lib/src/schema.dart` | Drift tables and migrations; `schema.g.dart` is generated (`dart run build_runner build`) |
| `lib/src/opener.dart` | Opening with the loud-failure checks of hub plan 7.6 |
| `lib/src/store.dart` | The six API calls |
| `lib/src/levels_import.dart` | Import of WS09's interim `levels.jsonl` history |
| `lib/src/server.dart` | Loopback HTTP transport |
| `lib/src/hashes.dart` | SHA-256 (`sha256:<hex>`), no extra dependency |
| `test/fixtures/` | `schema_v<n>.sql` per earlier schema (migration tests), a synthetic `levels.jsonl` |

## Schema versions

| `user_version` | Change |
|---|---|
| 1 | `source_strings`, `translations`, `usages`, `usage_values`, append-only `events` |
| 2 | `translations.level` (contract C12) and the level history columns on `events` |

A new version adds a migration step in `schema.dart`, the fixture of the version before it
(`test/fixtures/schema_v<n>.sql`, checked by a test), and its number in `knownSchemaVersions` and in
`tm_client.READER_SCHEMA_VERSIONS` when readers can read it.

## Loud failure

The service refuses the file, creating and changing nothing, when it is missing while
`tm.manifest.json` exists, cannot be read as SQLite, fails `PRAGMA quick_check`, has an unknown
`user_version`, or lacks the tables; a refused service answers only `health` (`database_refused`). A
table more than 1% below the manifest's row count starts the service with writes stopped
(`writes_stopped`) and leaves the manifest as it was. An older schema is copied to
`tm.sqlite.v<n>.bak` before Drift migrates it.
