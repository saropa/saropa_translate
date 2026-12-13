# WS12: the Dart translation memory service (tasks 2, 3 and 7)

**Status: Closed 2026-11-30.** Not owner work: the Dart SDK is on the PC (3.14.0), so an agent builds it. What it waits for is two owner decisions (D19 who writes the database, D22) and approval of the Drift and sqlite3 dependencies; those are listed in `bugs/human/README.md`. Remaining agent work is listed in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Plan: `plans/workstreams/ws12_tm_service.md` tasks 2, 3 and 7. The API they implement is
`tm/API.md` (task 1, merged with the Python client).

**Why:** these tasks are Dart (Drift) code. The cloud sessions have no Dart SDK (checked
2026-11-29: `dart` and `flutter` are not installed), so they need a local session with Dart on the
PC. Decision D19 (who writes the database) is still open; build on the plan 7.2 recommendation
(the service is the only writer, Python and the extension read with `mode=ro`) unless the owner has
decided otherwise by then. Tasks 4, 5 and 6 stay LOCAL in the plan and come after these.

## Task 2: Drift schema and migrations

Steps (in a local Claude Code session on the PC, with the Dart SDK on `PATH`):

1. Create the pure-Dart package under `tm/` (`tm/pubspec.yaml`, `tm/lib/`, `tm/bin/saropa_tm.dart`,
   `tm/test/`) with the tables of hub plan 7.3 and `PRAGMA user_version = 1` as the first schema.
   Adding Drift and `sqlite3` to `tm/pubspec.yaml` is a new dependency: ask the owner first
   (contributor rule 3.6).
2. Add a fixture database per schema version under `tm/test/fixtures/` and a migration test from
   each previous fixture.
3. Implement `serve` with the transport and the six calls of `tm/API.md`, including
   `tm.service.json` and `tm.manifest.json`.

```bat
cd tm
dart pub get
dart test
```

Pass: `dart test` passes, including a migration test per fixture; the Python suite
`py -3 scripts\build.py test hub` still passes (the client tests do not need the service).

## Task 3: loud failure

Add tests that the service refuses to start, and creates nothing, when the file is missing while a
manifest exists, is unreadable, fails `PRAGMA quick_check`, has an unknown `user_version`, or holds
more than 1% fewer rows than the manifest (that last case starts with writes stopped, error
`writes_stopped`).

Pass: each case exits with an error naming the reason; the folder holds the same files before and
after; `health` answers `database_refused` or `writes_stopped`.

## Task 7: quality levels (contract C12)

Add the `level` column next to `status` in `translations`, and `level_from`, `level_to`, actor and
reason on `events`, as migration 1 to 2 (or in version 1 if task 2 has not shipped yet). Import
WS09's interim `levels.jsonl` history from a synthetic fixture.

Pass: migration test from the version 1 fixture; the imported history count equals the line count
of the fixture file. If the schema version goes to 2, add 2 to
`tm_client.READER_SCHEMA_VERSIONS` in the same PR.

## Then, once the service runs on the PC

```bat
py -3 -c "import sys; sys.path.insert(0, r'scripts\.shared'); from hub.memory import tm_client; print(tm_client.connect().health())"
```

Pass: it prints `Health(api=1, ...)` with `database_state='ready'`. Also check that
`%LOCALAPPDATA%\saropa-translate\tm.service.json` cannot be read from another Windows user account
(LOCAL-VERIFY: the token lives there).

## Record

Paste the `dart test` summary and the `health` line in the project chat.
