# WS09: One write path, protected values and commit-time gates

Status: not started. Wave 3. Mode: CLOUD; LOCAL-VERIFY for Windows file semantics; LOCAL for hooks in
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

Hub plan 3.9-3.11, 6.6, 11, 11.1; `bugs/infra_cache_load_error_returns_empty_then_overwrites.md` (the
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
- `scripts/.shared/hub/cli/set.py`, `scripts/.shared/hub/cli/check.py`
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

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
