# WS18: Drive profiling: status and follow-ups

Hub plan 11.2 (drives differ; simple profiling chooses where to run the engines and where to keep cache
and similar data); requirement R22. Branch for follow-ups: `ws18-storage`.

## Stream status: storage profiler

Done at the time of writing (commit `68769bb`): `scripts/profile_storage.py`,
`scripts/.shared/hub/storage.py`, `scripts/.shared/hub/__init__.py`,
`scripts/.shared/hub/tests/test_storage.py`; suite `hub` in `scripts/test.py`; 23 tests pass. Run only
on temp folders so far.

### Placeholder: latest status

(To be updated on request.)

## Owns (from now on)

`scripts/profile_storage.py`, `scripts/.shared/hub/storage.py`, `scripts/.shared/hub/tests/test_storage.py`,
`changelog.d/ws18.md`. `scripts/.shared/hub/__init__.py` is frozen (contributor rules 7).

## Interface it provides

The saved profile JSON under `reports/` and the recommendation of one folder for engine model files and
one for cache and translation memory. Consumers: WS09 (backup root), WS11 (daemon paths), WS12 (TM
location, D20). The JSON schema is to be written down in this plan by follow-up task 1.

## Follow-up tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Document the profile JSON schema here and add a schema test | CLOUD | Test loads a fixture profile |
| 2 | Run the suite on the cloud interpreter (non-Windows paths have never run) | CLOUD | Counts recorded; non-Windows failures fixed or marked Windows-only with a reason |
| 3 | Owner runs `--list`, then `--dry-run`, then real folders | LOCAL | Owner reviews the recommendation |
| 4 | Verify SSD, HDD and bus detection and network share behavior on real drives | LOCAL | Results per drive recorded here |
| 5 | `--size-mib 512` run on the HDD for a fair sequential figure | LOCAL | Figure recorded |

## Windows-specific notes

Drive type and bus detection are Windows-only: LOCAL-VERIFY.

## Open items found

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
