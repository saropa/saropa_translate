# WS12: Translation memory service (Dart, Drift)

Status: D19 decided 2026-11-29 (Dart service as the only writer, read-only readers); D20 and D21 are
user settings with defaults (task 8). Mode: CLOUD only if the cloud session provides a Dart SDK (not stated; unverified); native
SQLite on Windows, imports from real caches and the export repository are LOCAL. Branch:
`ws12-tm-service`. Plan phase 5. Hub plan section 7 (all), D3, D19-D21.

## Goal

A pure-Dart service `saropa_tm` that owns the translation memory SQLite file through Drift, is its only
writer, and serves lookups, puts, bad marks, usages and exports to the Python core over a local API.

## Read first

Hub plan 7.1-7.7.

## Rulings that bind it

D3 decided: Dart (Drift) translation memory service. D19 decided: the service is the only writer.
D20 and D21 are settings (task 8). Invariants 3 and 4 (loud failure, backup before write).

## Owns

- `tm/` (new: Dart package, schema, migrations, importers, export, API)
- `scripts/.shared/hub/memory/tm_client.py` (Python client; the rest of `hub/memory/` is WS09)
- `scripts/.shared/hub/memory/tm_settings.py` (task 8 settings and the location guard)
- `scripts/.shared/hub/tests/test_tmclient_*.py` and `scripts/.shared/hub/tests/_tmclient_fake.py`
  (the in-memory fake service)
- `bugs/human/WS12_*.md`
- One-line hooks in WS07's `hub/settings/fields.py` (the `tm` sections) and `hub/settings/store.py`
  (the location guard on `tm` and `storage` changes), as WS11 did for `daemon`
- `changelog.d/ws12.md`

## Interface

Python client API (task 1 freezes it): `lookup(source_sha256, context_key, locale)`, `put(...)`,
`mark_bad(id, reason)`, `usages(source_id)`, `export(out_dir)`. Transport: loopback HTTP or named pipe
(task 1 proposes; plan 7.2 option A). Readers may open the file read-only (`mode=ro`, B-ro), checking
`PRAGMA user_version`.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | API and transport proposal plus the Python client against a fake server (done 2026-11-29) | CLOUD | Client tests with a stub; proposal recorded for the owner |
| 2 | Drift schema (plan 7.3) and migrations with fixture databases | CLOUD if Dart SDK present, else LOCAL | `dart test`: migration from each previous fixture |
| 3 | Loud failure (7.6): missing, unreadable, failed `quick_check`, unknown schema, row-count drop over 1% | CLOUD if Dart, else LOCAL | Corrupted-file test creates nothing |
| 4 | Importers with validation through the Python validators (7.6 import rules), dry run first | LOCAL | Owner approves each import; counts per status printed |
| 5 | JSONL export to the separate data repository (D20) and rebuild from export | LOCAL | Import then export yields byte-identical catalogs (7.7) |
| 6 | Read-only inspection through saropa_drift_advisor (7.2.1) | LOCAL | Owner checks in VS Code |
| 7 | Quality levels (contract C12): level column next to status in `translations`, `events` rows carry `level_from`, `level_to`, actor and reason; import of WS09's interim `levels.jsonl` history | CLOUD if Dart SDK present, else LOCAL | Migration test; imported history count equals the file |
| 8 | (done 2026-11-29) User settings (owner guidance R32): database location (default `%LOCALAPPDATA%\saropa-translate\tm.sqlite`, or the cache folder the drive profile recommends when the user applies it), export repository path (default: a `saropa_translate_data` folder next to the hub repository, chosen in the screen), cross-project reuse per project and locale (default: share exact hits, D21 recommendation) | CLOUD (settings and validation) | Settings tests; a changed location never creates an empty database over an expected one (plan 7.6) |

## Dependencies and parallelism

D19-D21 settled. Task 1 may start after WS09 task 3 defines how `commit_value` records values.

## Windows-specific notes

Native SQLite library setup for a desktop Dart CLI on Windows is new work (plan 16): LOCAL.

## Open items found

1. **D19 decided (owner, 2026-11-29): option A with B-ro reads.** The Dart service is the only
   writer; Python and TypeScript read the file with `mode=ro`. This is what task 1 built. The
   owner's session updates `docs/OPEN_ITEMS.md` D19, plan 7.2 and R18 (read-only for workstreams).
   Every caller still goes through the `Transport` protocol in `tm_client.py`.
2. **Transport decided as loopback HTTP** with a per-start token in `tm.service.json`, the WS11
   dashboard model, over a named pipe (reasons in `tm/API.md`). Named pipes stay possible as a
   second transport.
3. **Task 8 default order for the database.** `shared.tm.database`, then `tm.sqlite` in
   `shared.storage.tm`, then in `shared.storage.cache` (the drive profile's folder, as the task
   says), then the hub folder. Applying a new cache folder after a database exists is refused by
   the guard until the file is copied there: the alternative (the cache setting silently not
   moving the database) would make `storage.cache` mean two things.
4. **Version 1 has no fuzzy suggestions or placeholder-name remaps** (plan 7.4 rules 3 and 4).
   They arrive as a `suggestions` list in a later API version; nothing writes them directly.
5. **WS22 setup reads `paths.cache`, C15 stores `shared.storage.cache`.** `hub/setup/checks.py`
   builds the storage fix as `paths.cache`, while the C15 view has `shared.storage.cache`. WS12
   reads the C15 field. The two should name one setting (WS22 or WS07 owner).

## Status log

- 2026-11-29: tasks 1 and 8 done in the cloud (Python 3.13.18, Linux). Task 1: `tm/API.md` (API
  version 1, transport, envelope, error codes, manifest), `hub.memory.tm_client` with
  `HttpTransport`, `connect` and `open_readonly`, tested against `_tmclient_fake.py`. Task 8:
  `hub.memory.tm_settings`, the `tm` shared and project sections in C15, and the location guard.
  Tests: `test_tmclient_api` 29, `test_tmclient_http` 11, `test_tmclient_readonly` 6,
  `test_tmclient_settings` 21. Tasks 2, 3 and 7 need the Dart SDK (none in the cloud): written up
  in `bugs/human/WS12_DART_TM_SERVICE.md`. Unverified: Windows paths and file permissions of
  `tm.service.json` (LOCAL-VERIFY).
- 2026-11-29: D19 decided by the owner: Dart service as the only writer, read-only readers. No
  code change; tasks 2, 3 and 7 stay LOCAL (Dart SDK) as in `bugs/human/WS12_DART_TM_SERVICE.md`.
- 2026-11-30: status checked against the code (files and git history; tests not run). Tasks 1 and 8:
  `tm/API.md`, `hub/memory/tm_client.py`, `tm_settings.py` and `test_tmclient_*.py` present. Tasks
  2-7 open: `tm/` holds only `API.md` (no Dart package). Open item 5 is closed in code:
  `hub/setup/c15.py` maps `paths.cache` to `shared.storage.cache`.
