# WS04: Golden corpus and incident fixtures

Status: not started. Wave 1 (records) and wave 2 (runner). Mode: CLOUD for seed and synthetic records
and the runner; LOCAL for exporting the full set of real damaged values. Branch: `ws04-golden`.
Plan phase 2. Hub plan sections: 3.12, 11.1 (invariants, one fixture per incident).

## Goal

A tracked corpus of real and synthetic values with the verdict every validator must give, plus one
fixture per historical incident, so a validator change that lets old damage through fails a test.

## Read first

Hub plan 3.12 (record schema and the 20 seed rows), 3.2 (forms not yet seen: `%1$s`, `#`, `{a.b}`,
`{ name }`, nested select), 11.1 (invariants with incident numbers); `plans/history/` (tracked incident
reports copied from saropa_lints; one fixture per incident).

## Rulings that bind it

Contributor rule 3.3: values copied from other projects need the owner's approval of the export. The
20 seed rows are already in the tracked plan, so they may be used. Anything else from real catalogs
comes through WS16 task 4 (LOCAL export, owner-approved).

## Owns

- `tests/golden/placeholders/<class>.jsonl` (new folder)
- `tests/incidents/<id>_<name>.json` (new folder)
- `scripts/.shared/hub/tests/test_golden_*.py`
- `changelog.d/ws04.md`

## Interface (contract C3)

One JSON object per line:

```json
{"project": "log-capture", "file": "l10n/bundle.l10n.de.json", "key": "...", "locale": "de",
 "english": "...", "value": "...", "profile": "vscode_l10n", "expected": "reject",
 "finding": "parity.count", "note": "dropped positional", "origin": "plan-3.12"}
```

`finding` is a C2 check id (WS03), or a prefix such as `parity.` when several are acceptable; for
`accept` rows it is `null`. `origin` is `plan-3.12`, `synthetic`, `incident:<id>` or
`export:<date>`. Synthetic rows use `project: "synthetic"`.

Incident fixture: `{"incident": "C10", "invariant": 3, "summary": "...", "setup": {...},
"expect": "..."}`, consumed by WS09 tests (write path) and WS14 (port).

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Write the 20 plan 3.12 seed rows as records, grouped into class files | CLOUD | Every row parses; `test_golden_schema.py` validates every file against C3 |
| 2 | Synthetic records for forms not seen in real data (plan 3.12 last paragraph) plus one accept and one reject per C2 hard check id | CLOUD | Each C2 hard id has at least one reject row |
| 3 | Runner: `test_golden_verdicts.py` calls `hub.validate.validate` on every record and asserts the verdict and finding | CLOUD | Passes once WS03 lands; until then marked skipped with the reason |
| 4 | Incident fixtures for invariants 1-12 (plan 11.1) from `plans/history/` reports | CLOUD | One fixture per invariant with the incident id it reproduces |
| 5 | Add records from the owner-approved export of real damaged values (WS16 task 4) | LOCAL then CLOUD | Owner approves the export first; rows carry `origin: export:<date>`; no personal data |

## Dependencies and parallelism

Tasks 1, 2 and 4 depend on nothing (C2 ids are listed in WS03; use them as written). Task 3 needs WS03.
Runs in parallel with WS02 and WS05.

## Windows-specific notes

None. Keep values byte-exact: write files with `ensure_ascii=False` and `\n` line ends.

## Open items found

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
