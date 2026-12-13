# WS03: Validators

> **Archived 2026-12-13.** CLOUD tasks done. Remaining PC work is in `bugs/human/HUB_ON_REAL_PROJECTS_PC_CHECKS.md`.

Status: CLOUD tasks 1-7 and 9 done (PR #5 and the PR after it); task 8 is LOCAL. Wave 2 (starts when WS02 task 1 is merged). Mode: CLOUD (precision sampling is
LOCAL). Branch: `ws03-validate`. Plan phases 1-2. Hub plan sections: 3.2 (mask forms list), 3.7
(ICU), 3.8 (multiset parity), 3.10 (hard and soft findings), 4.1 (fluency checks), 8.1.

## Goal

Pure functions that compare an English source with a translated value and return findings. They are
the only judge of "damaged" in the hub: the write path (WS09), audit (WS07), golden corpus (WS04) and
benchmark re-scoring (WS15) all call them.

## Read first

Hub plan 3.7, 3.8, 3.10, 3.12; `docs/DAMAGED_CATALOG_COUNTS.md` (what each damage class looked like);
`scripts/.shared/bench/checks.py` and `bench/gates.py` (the benchmark's minimal checks; start from them,
do not import them).

## Rulings that bind it

D17 thresholds are for the benchmark, not for validators. Plan 3.9: validators never repair (no
append, no strip). Plan 3.8: allowed differences are config (`parity_exceptions`), never heuristics.

## Owns

- `scripts/.shared/hub/validate/` (new package: `__init__.py`, `findings.py`, `parity.py`, `icu.py`,
  `cldr_plurals.py`, `residue.py`, `leaks.py`, `brands.py`, `script.py`, `loops.py`, `format.py`)
- `scripts/.shared/hub/tests/test_validate_*.py`, `scripts/.shared/hub/tests/fixtures/validate/`
- `changelog.d/ws03.md`

## Interfaces

Consumes C1 (`hub.spans`, WS02). Provides **C2**:

```python
@dataclass(frozen=True)
class Finding:
    check_id: str                 # stable id from the list below; never renamed once merged
    severity: Literal["hard", "soft"]
    detail: str                   # one line, English, names the span and counts
    span_kind: str | None = None
    expected: int | None = None
    actual: int | None = None
    branch: tuple[str, ...] = ()  # ICU branch path, empty outside ICU

@dataclass(frozen=True)
class ValidateContext:
    locale: str
    profile: str                          # WS02 profile name
    dnt_terms: tuple[str, ...] = ()
    parity_exception: bool = False        # key matched a config parity_exceptions pattern
    known_bad_values: frozenset[str] = frozenset()

def validate(english: str, value: str, ctx: ValidateContext) -> list[Finding]
def is_hard_clean(findings: Sequence[Finding]) -> bool
VALIDATOR_VERSION: str                    # bump on any behavior change (stored with every value)
```

Check ids (hard): `empty`, `parity.count`, `parity.pair_order`, `parity.whitespace_edge`,
`parity.newline_count`, `brace.imbalance`, `icu.parse`, `icu.skeleton`, `icu.categories`,
`icu.hash_count`, `icu.keyword_translated`, `residue.mask`, `residue.qmark`, `leak.prompt`,
`leak.think_token`, `dnt.count`, `known_bad`, `script.variant`, `script.foreign_letters`,
`invented.phrase`. Soft: `length.ratio`, `script.wrong`,
`english.leftover`, `loop.repeat`, `label.infinitive`, `icu.categories_extra`.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | `findings.py` with C2; open a small PR first so WS04, WS07 and WS09 can code against it | CLOUD | `test_validate_contract.py` |
| 2 | Multiset parity (3.8): `Counter` by kind and exact bytes, outside ICU and per branch; paired spans nest as in English; edge whitespace and newline count | CLOUD | Plan 3.12 rows "dropped positional", "duplicated token", "dropped token", "markup pair moved" reject with `parity.*`; the two `accept` rows pass when `parity_exception` is set |
| 3 | Residue: every internal mask form in plan 3.2, fragments included (`PH0__`, `ПХ0`, `Bqavkz`, `ZZ0ZZ`, `XBQ..VKZ`, `<B0>`, U+FDD0/1), and `⁇` only where English lacks it | CLOUD | Plan 3.12 residue rows reject; English that legitimately contains `⁇` passes |
| 4 | ICU validation (3.7 items 3-6) with a CLDR plural-category table for the 24 target locales plus `he` in `cldr_plurals.py` | CLOUD | Plan 3.12 "ICU collapsed" rejects; translated `select` keyword rejects; added `few`/`many` for `ru` accepted when compared against English `other` |
| 5 | Check the CLDR table against CLDR `plurals.xml` (also a benchmark follow-up, WS15 task 5 uses the result) | CLOUD if `github.com/unicode-org/cldr` raw files are reachable from the session, else LOCAL | No CLDR file is committed (a new asset needs permission); the PR names the CLDR version read and lists every difference, and the table is corrected |
| 6 | Leaks and think tokens (phrase list from plan 3.10 including back-translations `厳格なルール`, `엄격한 규칙`, "Strict rules"); `dnt` count in Latin script | CLOUD | Plan 3.12 prompt-leak rows reject |
| 7 | Soft checks: length ratio 0.3-3.0, wrong script share, leftover English words, repetition loops, infinitive button labels (es, fr, it, pt) | CLOUD | One positive and one negative fixture each; all return `severity="soft"` |
| 8 | Precision sample: at least 50 hand-checked flagged values per class from real catalogs (plan 3.13) | LOCAL | Precision per check id recorded in this plan; classes under 98% stay report-only |
| 9 | Quality levels (contract C12): a hard finding on a stored `translated` value moves it to `failed`; approved levels only get the finding (C12 transitions table); expose the transition as data, never write it | CLOUD | Tests per C12 row that names the validator as actor |

## Dependencies and parallelism

Needs WS02 task 1 (model) to start, WS02 tasks 2-3 to finish. Task 1 unblocks WS04 task 3, WS07, WS09.

## Windows-specific notes

None.

## Open items found

(Contributor appends here.)

- 2026-11-29, task 5 (CLDR check). Source: `unicode-org/cldr` tag `release-49` (CLDR 49, the latest
  release tag; equal to `main` on 2026-11-29), `common/supplemental/plurals.xml` and `ordinals.xml`,
  read in the cloud session, not committed. Every cardinal and ordinal row in `cldr_plurals.py`
  equals CLDR 49 for the 24 target locales, `en` and `pt-PT` (scripted comparison, 0 differences).
  Difference from the benchmark table `scripts/.shared/bench/icu.py` `CLDR_CARDINAL` (1 of 24 rows):
  `vi` is `one, other` in CLDR 49 (CLDR 48 and the benchmark: `other` only). For WS15 task 5.
  The benchmark has no ordinal table; `cldr_plurals.ORDINAL` is new.
- Decision for the owner: `many` for `es`, `fr`, `it` and `pt` is not required. ICU picks it only for
  multiples of a million and compact or exponent numbers, and older catalogs never have it. Required,
  every plural in these four languages would become a hard finding and, under C12, ship as English.
  Recommendation: keep it optional. To make it required, empty `cldr_plurals.OPTIONAL_CARDINAL`.
- Owner ruling: a missing plural or ordinal form the language needs fails; an extra unused form
  (Japanese `one`) is noted (soft `icu.categories_extra`), not failed.
- Plan detail: a category whose numbers are all covered by explicit selectors is not required
  (German `=1{...}` covers `one`, which is exactly 1 in German; Russian `=1` does not cover `one`,
  which also takes 21 and 31). The coverage sets come from the CLDR 49 `@integer` samples, counting
  integers only.
- Plan detail: `#` count is exempt in `=N` branches, the same as the plural argument (plan 3.7 item 5),
  and is checked in a `select` nested inside a plural, where `#` still stands for the number.
- C12 cases with no rule, left unchanged and marked `open_rule` in `levels.outcome`: a hard finding
  on an `outdated` value, and the starting level of a clean import (C12 open point 11).
- Task 9 lives in `validate/levels.py`, a file the "Owns" list does not name. It sits inside the
  owned package.
- The parser's selector pattern is ASCII only, so a select key translated into non-ASCII letters
  (`männlich`) gives `icu.parse`, not `icu.keyword_translated`. Both are hard. Owner of the pattern:
  WS02.

## Status log

(Contributor appends dated lines here.)

- 2026-11-29: task 1 done. `findings.py` and `__init__.py` (contract types only); `test_validate_contract.py` 15 tests pass (`python3 -B -m unittest test_validate_contract`, Python 3.13.18, Linux).
- 2026-11-29: tasks 2-7 and 9 done. `validate()` plus `parity.py`, `residue.py`, `icu.py`,
  `cldr_plurals.py` (CLDR 49), `leaks.py`, `brands.py`, `script.py`, `loops.py`, `format.py`,
  `levels.py`. The golden corpus passes: all 67 rows in `tests/golden/placeholders/` get the expected
  verdict, and every hard id has a reject row (`test_validate_golden.py`). New tests:
  `test_validate_parity` 15, `_residue` 7, `_icu` 23, `_leaks` 11, `_soft` 11, `_levels` 9,
  `_golden` 2 (78 in total). `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/test.py tooling bench hub models`:
  tooling 23, bench 37, hub 302, models 24 ran, all passed (exit 0). `python3 -B scripts/check.py`
  passed. Python 3.13.18, Linux. Task 8 (precision sample) is LOCAL.
- 2026-11-30: checked against code at 347b092. Tasks 1-7 and 9: `hub/validate/` and
  `test_validate_*.py` present; hub suite run on Windows (Python 3.14), every test file passed. Task 8
  open: no precision figures recorded (`bugs/human/WS03_PRECISION_SAMPLE.md`).
