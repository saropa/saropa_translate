# WS09: One write path, protected values and commit-time gates

Status: CLOUD tasks 1-7 and 9 built (2026-11-29); task 8 LOCAL open. Wave 3. Mode: CLOUD; LOCAL-VERIFY for Windows file semantics; LOCAL for hooks in
other projects (each needs its migration approved). Branch: `ws09-write-path`. Plan phase 5 (the
Python part; the Dart memory service is WS12). Hub plan sections: 3.9 (one write path), 3.10 (gates),
3.11 (manual fixes), 6.6 (backup, atomic write), 8.5 (actions log and undo), 11 (per-project
`.saropa-translate/` files), 11.1 (invariants).

## Goal

`commit_value`: the only function in the hub that writes a catalog value. It validates, backs up,
writes atomically and records provenance; it refuses any value with a hard finding. Plus the stores
that protect human values (`protected.jsonl`), remember rejected outputs (`known_bad.jsonl`), and the
shrink-only baseline behind `check --staged` and `audit --fail-on new`.

## Read first

Hub plan 3.9-3.11, 6.6, 11, 11.1; `plans/history/2026.11/2026.11.29/infra_cache_load_error_returns_empty_then_overwrites.md` (the
failure mode the stores must not repeat).

## Rulings that bind it

Invariants 1-5, 10-12. D14: bad translations are removed (English fallback) and re-queued. D6: the hub
writes files and never commits. D18: `check --staged` goes into each project's pre-commit with no
bypass, during that project's approved migration. Manual and reviewed values are never overwritten by
the machine.

## Owns

- `scripts/.shared/hub/write/` (new: `commit.py`, `atomic.py`, `backup.py`, `baseline.py`)
- `scripts/.shared/hub/memory/` (new: `protected.py`, `known_bad.py`, `provenance.py`), except
  `memory/tm_client.py`, which WS12 owns
- `scripts/.shared/hub/cli/set.py`, `scripts/.shared/hub/cli/catalog_check.py` (the plan's `check`)
- `scripts/.shared/hub/tests/test_write_*.py`, `fixtures/write/`
- `changelog.d/ws09.md`

## Interface (contract C6)

```python
@dataclass(frozen=True)
class Provenance:
    tier: Literal["reviewed", "manual", "llm_api", "local_model", "legacy"]
    engine: str | None; model: str | None; model_digest: str | None
    prompt_version: str | None; validator_version: str; actor: str   # "owner", "engine", "import"

class RefusedWrite(Exception):
    findings: list[Finding]          # C2

def commit_value(project: ProjectRef, resource: ResourceRef, key: str, locale: str,
                 value: str | None, provenance: Provenance, *, run_id: str,
                 accept_finding: tuple[str, str] | None = None) -> CommitResult
```

`value=None` removes the key. `accept_finding=(finding_id, reason)` is the owner override from plan
3.11, stored in `protected.jsonl`. Disk bytes come from the adapter's `render` (C4); this module is the
only caller of file writes for catalogs.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Atomic write (temp file in the same folder, flush, fsync, `os.replace`) and per-run backup to a configurable root (default under `%LOCALAPPDATA%\saropa-translate\backups\`, overridable for tests and for the storage profile) | CLOUD, LOCAL-VERIFY | Tests in temp folders; a simulated crash between write and rename leaves the original intact |
| 2 | `protected.jsonl` and `known_bad.jsonl` stores: append-only, union-merge friendly, loud failure on an unreadable line (never start empty) | CLOUD | Corrupt-file test raises; incident fixture for invariant 3 (WS04) passes |
| 3 | `commit_value` with C2 validation, protected check, known-bad check, adapter render, atomic write, backup before the first write of a run | CLOUD | Golden `reject` records are refused; `reviewed` values are never overwritten; removal works |
| 4 | Run-end re-verify: re-read every changed value from disk and restore from backup on mismatch | CLOUD | Test tampers with a file mid-run and expects restore and a report line |
| 5 | Shrink-only baseline plus `check --staged` (audit of staged catalog files only, no model) and `audit --fail-on new` | CLOUD | A new damaged value fails even with old ones present; the baseline file can only lose entries |
| 6 | Source grep test: no catalog write in `hub/` outside `hub/write/` (plan 3.9) | CLOUD | Test fails when a fixture module writes a catalog directly |
| 7 | `set <project> <key> <locale> "<value>"` with `--accept-finding` | CLOUD | Damaged manual value refused with the reason |
| 8 | Install `check --staged` in a project's pre-commit | LOCAL | Only after the owner approves that project's migration (D18) |
| 9 | Quality levels (contract C12): level field per string, transition rules and allowed actors enforced in one module, append-only history (proposal `.saropa-translate/levels.jsonl` until WS12), removal of a `failed` value from the project file through `render` with the bad text kept in history (owner decision), `outdated` keeps the shipped value and drops approval | CLOUD | Every C12 transition row has a test; a disallowed transition or a missing reason is refused; undo adds a record and never deletes one |

## Dependencies and parallelism

Needs C2 (WS03 task 1) and C4 render (WS05 task 6). Tasks 1-2 can start as soon as WS01 lands.

## Windows-specific notes

`os.replace` fails on Windows when another process holds the target open (editors, VS Code watchers);
retry policy and error text must be tested on the owner's PC. `%LOCALAPPDATA%` does not exist in the
cloud: tests always pass an explicit root. LOCAL-VERIFY.

## Open items found

1. **`ProjectRef` lives in `hub.write.commit`** (C6 names it, nothing defined it): project name,
   root, WS07's validated `ProjectConfig` and the backup root; `ProjectRef.load(root)` reads the config
   through `hub.project_config`. The resource `profile` override, `parity_exceptions` and
   `identical_allowed` apply exactly as in WS07's audit.
2. **Additive C6 changes**: `RefusedWrite.reasons` (write-path causes without a C2 id: `blocked`,
   `protected`, `approved`, `english_copy`, `missing_file`, `unknown_key`, `source_locale`,
   `accept_refused`, `level_refused`) and a `reason=` keyword on `commit_value` (the C12 history reason
   for owner actions). No consumer (WS10, WS11, WS12) is merged yet. Later addition (WS07 open item 13):
   an `action_id=` keyword for bulk actions, and every write records the English hash
   (`source_hash_after` in `levels.jsonl`, `source_hash` in provenance) so `levels detect` finds
   strings whose English changed after a write.
3. **Invariant 1 rule `english_copy`**: a value equal to the English text is refused for every actor
   unless the config's `identical_allowed` covers the key; the owner can also keep one with
   `--accept-finding english_copy --reason`. Owner: confirm.
4. **Missing locale file**: `commit_value` refuses (`missing_file`) instead of creating the file, since
   creating a locale file is a migration step. Owner: decide whether the write path may create one.
5. **Starting level of a value with no history** is `translated` (C12 open point 11), `missing` when
   the key is absent.
6. **Level rows WS09 added beyond the C12 table** (each marked "WS09" in `hub/memory/levels.py`):
   `translated -> translated` (new machine value over a machine value), `outdated -> translated` by the
   owner (reason required), owner `clear` of a non-failed value to `missing` (reason required). The
   `remove_failed` row allows `owner` and `validator` while C12 open point 1 is undecided. Reject and
   re-approval of an outdated value are refused with C12 points 3 and 8.
7. **Owner over an approved value** is refused; the owner clears it first (C12 open point 5, the
   level of a manual value).
8. **Run-end restore writes no level record**: after a restore the level history still holds the
   written value's hash. The report line is the record until WS12's `events` table exists.
9. **`audit --fail-on new`** is WS07's command (merged without the option): it should call
   `hub.write.baseline.new_items` on its findings. Until then `translate.py check <project>` (without
   `--staged`) is the publish gate. `set` and the gate are rows of `scripts/translate.py`; the gate is
   named `catalog_check` there because `check` is the `build.py` step for repository checks, so the
   pre-commit line is `translate.py catalog_check <project> --staged`. Owner: confirm the name.
10. **Union merge needs a `.gitattributes` line per project**
    (`.saropa-translate/*.jsonl merge=union`, `.saropa-translate/provenance/*.jsonl merge=union`):
    added during each project's approved migration (LOCAL).
11. **Source scan allowlist** (`test_write_source_scan.py`): the current non-catalog writers (storage,
    model settings, key store, PC profile, setup log, the WS09 stores, WS07's JSON helpers and C5
    writer) and the `settings/` folder of WS07 (C15) are listed with reasons; calls to WS07's
    `write_json_atomic` and `append_jsonl` count as writes. A workstream adding a module that writes a file lists it there
    with its reason, or routes the bytes through `commit_value`.
12. **Backup retention**: nothing removes old run backups. Owner: choose a retention (a user setting
    under R32, for example 30 days).
13. **Undo of a file change** (plan 8.5, restore a value from the run backup through `commit_value`)
    is not built; `LevelStore.undo` reverses the level record only.

## Status log

- 2026-11-29: tasks 1-7 and 9 built on Linux, Python 3.13.18, merged with WS07 (CLI dispatcher,
  `hub.project_config`). Hub test files `test_write_atomic.py` (11), `test_write_stores.py` (16),
  `test_write_commit.py` (21, every golden record through `commit_value`, incidents 2, 5, C10, C11,
  T5), `test_write_levels.py` (13, every C12 row), `test_write_baseline.py` (14),
  `test_write_set_cli.py` (8), `test_write_source_scan.py` (4, incident T20): 87 tests.
  `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build.py test tooling bench hub models`: tooling 48,
  bench 37, hub 702, models 24, all passed; `python3 -B scripts/build.py check` passed. Measured by
  hand on Linux with real git in a temp repository: `translate.py set` refused a dropped `{0}` and
  wrote the fixed value with a backup; `translate.py catalog_check --staged` passed with nothing
  staged, blocked a staged damaged value (exit 1) and passed the staged fix. Unverified: Windows
  `os.replace` over a held file (retry 5 x 0.2 s), the `%LOCALAPPDATA%` backup default, the gate's
  time on real projects (LOCAL-VERIFY). Task 8 LOCAL.
- 2026-11-29: WS07 open item 13 done: write records carry `source_hash_after` (and the previous hash
  as `source_hash_before`), provenance records carry `source_hash`, and `commit_value` takes
  `action_id`. `test_write_commit.py` 23 (2 new, one runs WS07's `detect_outdated` on a changed English).
- 2026-11-30: status checked against the code (files and git history; tests not run). Tasks 1-7 and 9:
  modules and `test_write_*.py` present. Task 8 open: no install in any project is recorded
  (`translate.py guard` can now install the hook, after approval). Windows checks
  (`bugs/human/WS09_WRITE_PATH_ON_WINDOWS_AND_HOOKS.md`): no result recorded. Open item 9 is closed
  (`audit --fail-on new` is in `hub/cli/audit.py`, tested in `test_audit_run.py`). Open item 4:
  `hub/write/create.py` now creates a locale file as a separate step; `commit_value` still refuses.
  Open items 12 (backup retention) and 13 (restore from a run backup) are not built.
