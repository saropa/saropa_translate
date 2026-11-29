# WS12: Translation memory service (Dart, Drift)

Status: blocked on owner decisions D19 (single writer), D20 (location and export repo), D21 (reuse
rules). Mode: CLOUD only if the cloud session provides a Dart SDK (not stated; unverified); native
SQLite on Windows, imports from real caches and the export repository are LOCAL. Branch:
`ws12-tm-service`. Plan phase 5. Hub plan section 7 (all), D3, D19-D21.

## Goal

A pure-Dart service `saropa_tm` that owns the translation memory SQLite file through Drift, is its only
writer, and serves lookups, puts, bad marks, usages and exports to the Python core over a local API.

## Read first

Hub plan 7.1-7.7.

## Rulings that bind it

D3 decided: Dart (Drift) translation memory service. D19, D20, D21 open: do not start tasks 2-6 until
the owner decides them. Invariants 3 and 4 (loud failure, backup before write).

## Owns

- `tm/` (new: Dart package, schema, migrations, importers, export, API)
- `scripts/.shared/hub/memory/tm_client.py` (Python client; the rest of `hub/memory/` is WS09)
- `scripts/.shared/hub/tests/test_tmclient_*.py`
- `changelog.d/ws12.md`

## Interface

Python client API (task 1 freezes it): `lookup(source_sha256, context_key, locale)`, `put(...)`,
`mark_bad(id, reason)`, `usages(source_id)`, `export(out_dir)`. Transport: loopback HTTP or named pipe
(task 1 proposes; plan 7.2 option A). Readers may open the file read-only (`mode=ro`, B-ro), checking
`PRAGMA user_version`.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | API and transport proposal plus the Python client against a fake server | CLOUD | Client tests with a stub; proposal recorded for the owner |
| 2 | Drift schema (plan 7.3) and migrations with fixture databases | CLOUD if Dart SDK present, else LOCAL | `dart test`: migration from each previous fixture |
| 3 | Loud failure (7.6): missing, unreadable, failed `quick_check`, unknown schema, row-count drop over 1% | CLOUD if Dart, else LOCAL | Corrupted-file test creates nothing |
| 4 | Importers with validation through the Python validators (7.6 import rules), dry run first | LOCAL | Owner approves each import; counts per status printed |
| 5 | JSONL export to the separate data repository (D20) and rebuild from export | LOCAL | Import then export yields byte-identical catalogs (7.7) |
| 6 | Read-only inspection through saropa_drift_advisor (7.2.1) | LOCAL | Owner checks in VS Code |
| 7 | Quality levels (contract C12): level column next to status in `translations`, `events` rows carry `level_from`, `level_to`, actor and reason; import of WS09's interim `levels.jsonl` history | CLOUD if Dart SDK present, else LOCAL | Migration test; imported history count equals the file |
| 8 | User settings (owner guidance R32): database location (default `%LOCALAPPDATA%\saropa-translate\tm.sqlite`, or the cache folder the drive profile recommends when the user applies it), export repository path (default: a `saropa_translate_data` folder next to the hub repository, chosen in the screen), cross-project reuse per project and locale (default: share exact hits, D21 recommendation) | CLOUD (settings and validation) | Settings tests; a changed location never creates an empty database over an expected one (plan 7.6) |

## Dependencies and parallelism

Blocked on D19-D21. Task 1 may start after WS09 task 3 defines how `commit_value` records values.

## Windows-specific notes

Native SQLite library setup for a desktop Dart CLI on Windows is new work (plan 16): LOCAL.

## Open items found

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
