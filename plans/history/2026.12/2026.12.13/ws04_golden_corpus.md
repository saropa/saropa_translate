# WS04: Golden corpus and incident fixtures

> **Archived 2026-12-13.** Tasks 1-4 done. Remaining PC work is in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Status: tasks 1-4 done (2026-11-29); task 5 (LOCAL export) not started. Wave 1 (records) and wave 2 (runner). Mode: CLOUD for seed and synthetic records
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

1. **Incident ids are unverified against their source.** Plan 11.1 cites ids (5, 10, 12, C10, ...)
   from `research/translation_history_report.md`, which is git-ignored and absent in the cloud. Each
   fixture uses the first id 11.1 lists for its invariant (the others in `related_incidents`) and
   reproduces the failure from a tracked report in `plans/history/` or `bugs/` (`sources`). Whether
   that tracked report is the same incident as the research id is unverified; the owner's session
   can confirm or rename. Invariants 11 and 12 have no id in 11.1; they use T20 and T5 from plan 3.4.
2. **C3 additions.** Records gained an optional `context` object (`parity_exception`, `dnt_terms`,
   `known_bad_values`) because the two plan 3.12 accept rows, `dnt.count` and `known_bad` cannot be
   judged without it. Incident fixtures gained `outcome` (a token from a fixed list), `sources` and
   `related_incidents`. Both shapes are written down in the docstrings of `test_golden_schema.py`
   and `test_golden_incidents.py`.
3. **Plan 3.12 rows name no file or key**, so those fields are `null` on the 20 seed rows. The profile
   of each seed row is assigned from the WS02 list (log-capture and drift host `vscode_l10n`, drift
   web `web_json`, contacts `arb`, saropa.com `html_tm`); the WS05 adapters decide the real mapping.
4. **Five seed values are elided in the plan** with `…` (the two markup rows, both accept rows, and
   the voiceLex row that the plan says has 7 copies of `{name}`). The records keep the plan's bytes and
   say so in `note`; WS16 task 4 supplies the full values.
5. **Invariant 8 threshold.** Plan 11.1 says "refuse on a large drop" of the memory hit rate without a
   number; the fixture uses a drop from 3 of 3 to 0 of 3, which any threshold refuses. WS09 or the
   owner sets the number.
6. **Plan 3.12 path.** The plan gives `d:\src\saropa_translate\tests\golden\placeholders\`; the
   corpus is at the repository-relative `tests/golden/placeholders/`.

## Status log

- 2026-11-29: tasks 1, 2 and 4 built on branch `claude/project-thread-pu7xt2` (from the WS01 branch,
  PR depends on WS01 PR #1). Task 1: 20 plan 3.12 seed rows (18 reject, 2 accept). Task 2: 34
  synthetic rows (one reject and one accept for each of the 17 C2 hard ids) and 11 rows for the
  unseen forms (`%1$s`, `50%ige`, `{a.b}`, `{ name }`, `#`, nested select). 65 records in 10 class
  files. Task 4: 12 fixtures, one per invariant 1-12. Evidence: `PYTHONDONTWRITEBYTECODE=1 python3
  -B scripts/test.py tooling bench hub models` gave tooling 23, bench 34, hub 56 (golden schema 17,
  golden incidents 8, hub env 8, storage 23 with 1 skipped), models 24, all OK; `python3 -B
  scripts/check.py` passed; Python 3.13.18 on Linux. Task 3 (runner) waits for WS03.
- 2026-11-29: tasks 1, 2 and 4 merged (PR #2).
- 2026-11-29: task 3 built: `test_golden_verdicts.py` runs `hub.validate.validate` on all 65 records
  (65 of 65 get their stated verdict) and on the 3 invariant 12 incident candidates that state a
  finding (3 of 3). `test_golden_schema.py` now imports `HARD_IDS` and `SOFT_IDS` from
  `hub.validate` instead of a copy. Evidence: `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/test.py
  tooling bench hub models` gave tooling 23, bench 37, hub 372 (1 skipped, Windows-only), models 24,
  all OK; `python3 -B scripts/check.py` passed; Python 3.13.18 on Linux.
- 2026-11-30: checked against code at 347b092. Tasks 1-4: `tests/golden/placeholders/` (11 class
  files), `tests/incidents/` (12 fixtures) and `test_golden_*.py` present; hub suite run on Windows
  (Python 3.14), every test file passed. Task 5 open: no record with an `export:` origin, and the
  export it needs (WS16 task 4) is not done.
