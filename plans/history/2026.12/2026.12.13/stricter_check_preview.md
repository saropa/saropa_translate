# Preview of a stricter check

> **Archived 2026-12-13.** Every task done; task 5 timing recorded below. The open point is carried by contract C12.

Status: built and on `main` (7921f9c; Review screen group 799fc29). Tasks 1-4 have code and tests
(`hub/tests/test_cli_levels_preview.py`, not re-run); task 6 is in `scripts/README.md` and the changelog.
Task 5 measured 2026-12-13 (see "Timing" below): every task is done.

## Problem

A new or tightened hard check changes verdicts on translations that are already stored. Today nothing lists those strings beforehand:

* `catalog_check` fails on every new hard finding outside the baseline, and the baseline can only shrink, so a project with a baseline meets the new check as a blocked commit or publish.
* `levels list` shows a value with no level history as `failed` as soon as it has a hard finding. A value with a recorded level keeps it; nothing rescans stored levels (`levels detect` covers changed English only).
* `import` and `set` refuse a value the new check rejects.

`VALIDATOR_VERSION` (`hub/validate/findings.py`) says the rules changed, not which strings are affected.

## Goal

A read-only command that lists, per project, the stored translations a stricter check fails, before the project runs the gate or changes any level.

## Command

A subcommand of the existing `levels` command (no new script):

```
translate.py levels preview <project> [--since VERSION] [--check ID ...] [--locale TAG ...]
                                      [--resource NAME ...] [--format md|csv|json]
```

* `--check ID`: report findings of the named hard checks.
* `--since VERSION`: report findings of every hard check added or tightened after that validator version.
* Neither: `--since` one below the current `VALIDATOR_VERSION`.
* A soft or unknown check id, or an unknown version, is a usage error.

## What a row holds

Resource, key, locale, current level, whether the level is recorded, provenance tier, check ids, finding detail, and what the stricter rules would do:

| Effect | Meaning |
|---|---|
| `gate` | `catalog_check` would fail: the finding is not in the baseline |
| `baselined` | the baseline already covers it |
| `level` | the string has no history, so `levels` already shows it as `failed` |
| `kept` | a recorded level stays as it is until something records a change |
| `protected` | a `manual` or `reviewed` value: the owner decides (accept the finding or replace the value) |

Totals per check, per locale and per effect come first, then the rows.

## Rules

* Read only: no catalog, store, baseline, level history or audit file is written. There is no `--apply`.
* No model, daemon, socket or download.
* The verdicts come from `hub.validate.validate` with the same context the gate builds (`hub.write.commit.validate_context`), so the preview and the gate cannot disagree. Owner-accepted findings are excluded the same way.
* An unreadable file or store stops the command; it never reads as "no findings".
* Allowed on any readable project, including unapproved and protected ones, because nothing is written.

Exit codes: 0 nothing would fail, 1 at least one string would, 2 usage, config or unreadable input.

## Design notes

* The validator holds only the current rules, so "newly failing" cannot be computed by running two versions. `hub/validate/findings.py` gets one table, check id to the version that added or last tightened it, and a test that every id in `HARD_IDS` is in it. A tightened check then reports all of its findings, including ones the older rule already raised; the `baselined` effect separates most of those.
* A rule that is not built yet is previewed by building it on a branch and running the preview from that branch before it merges.
* A loosened check needs no preview.

## Tasks and acceptance

| # | Task | Acceptance |
|---|---|---|
| 1 | Version table for hard checks | Test fails when a hard id has no version |
| 2 | Row collection and effects, in `hub/audit/` | One test per effect on a temporary project |
| 3 | `levels preview` with md, csv and json output; strings through `t()` | Tests for each format, each exit code and each usage error |
| 4 | Read-only proof | The project tree and hub folder are byte-identical after a run |
| 5 | Timing | Measured time on a generated catalog of at least 140,000 values is recorded; one pass over each file |
| 6 | `scripts/README.md` and changelog | Command listed with its gate, "none (read only)" |

## Timing (task 5, measured 2026-12-13)

Generated ARB project: 7,000 English keys (a third plain, a third with `{name}`, a third ICU plurals) in 20
languages, 140,000 stored values, 1,421 seeded defects (a dropped `{name}` or a trailing `??`). Cloud
session, 4 vCPU, Linux, Python 3.13.18; the throwaway script stayed outside the repository.

| Run (in one process) | Time | Rows | Exit |
|---|---|---|---|
| First run, `--since 1` (cold: every value validated) | 13.3 s and 14.1 s (two processes) | 9,332 | 1 |
| Later runs, default `--since` and `--since 1` (validation memo warm) | 1.2 s to 2.0 s | 0 and 9,332 | 0 and 1 |

A command-line call is one process, so the cold figure, about 14 s, is what a person waits. Each language
file was opened once. The English file was opened once per language (20 times) to see an edit since the last
read, and parsed once (`_SourceCache` in `hub/adapters/_catalog.py` keeps the parse while the bytes match).
Measured on the cloud machine, not the owner's PC: **measured** there, **unverified** on Windows.

## Open points

* Whether a recorded `translated` level should move to `failed` after a version change (contract C12 allows the `fail` transition; nothing performs it). Separate work, carried by contract C12 (`plans/history/2026.12/2026.12.13/contract_c12_quality_levels.md`, the `translated -> failed` row): the preview only reports.
