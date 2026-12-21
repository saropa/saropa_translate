# local-main-superseded compared with origin/main

Read-only comparison made 2026-12-21. Branch `local-main-superseded` is local only (never pushed) and holds 20
commits (not 19) dated 2026-12-14, on merge base `02e8d8e2` (docs: changelog entry for brand layer and label rule
fixes). origin/main has 196 commits past that base.

## Method

- `git cherry -v origin/main local-main-superseded`: 4 commits patch-equivalent on main (`-`), 16 not (`+`).
- Each commit's subject searched on origin/main (`git log --grep --fixed-strings`); 17 of 20 have a same-subject
  commit on main with the same author date. Their changed `+`/`-` lines were compared line by line.
- The 3 commits with no same-subject commit were checked symbol by symbol (`git log -S`, `git grep` on origin/main).
- Every line the branch adds (merge base to tip) was checked against origin/main's version of the same file.
  What is left (under 200 lines across 28 files) is code main rewrote later: the same function, string key or
  guard exists on main in a newer form (examples below).
- `git merge-tree --write-tree origin/main local-main-superseded`: 21 files conflict (CHANGELOG.md,
  CHANGELOG_HISTORY.md, problems.js, problems/languages strings, the three analysis docs, handover.v1.md,
  l10n bundle, checks/kinds brands/handover/index, checks/types.ts and more). Every conflict is an older copy
  against main's newer one.

## Commit by commit

Verdict: (a) present on main, same or reworked; (b) superseded by a different design; (c) missing and wanted.

| Branch commit | Subject | Verdict | Evidence on origin/main |
|---|---|---|---|
| 0fe3d080 | brands list, switch-off, switch-on, forget commands with --json | a (same) | patch-equivalent: a5f95cf2; `hub/spans/brand_view.py` present |
| 60099e6a | handover Undo keeps first backup, brand Undo after a real change, translator retry | a (same, split) | bde81f3e holds the fix; the branch commit also creates `brandWords.ts` and `problemsHandover.ts`, which main created earlier in a9ffdd45 and ecec9f6b |
| be8fee9a | regenerate l10n bundle | a | 1e3df6f0 (generated file; main regenerated it many times since) |
| cd94e3b7 | changelog: handover Undo, brand Undo, translator retry | a (same) | 7569605c, identical lines |
| 012ebd7f | end-to-end Brief for AI Tool test; refused-Undo file link | a (same) | 548b802c, identical lines; `test_handover_e2e.py`, `docs/analysis/handover_e2e.md` |
| a34ad47b | brand override file never read by a case-variant name; brand contracts | a (same, then reworked) | 68894086, identical lines; guard rewritten later in `brand_list.py` (comment "the guard compared path.resolve().name ...") |
| 2a499c72 | name the masked brand term in the prompt (prompt version 13) | a (same, then reworked) | de4ace48, identical lines; `PROMPT_VERSION = "13"` in `hub/prompts/__init__.py`, brand wording in `prompts/catalog.py`, `test_prompt_named_terms.py`. Main later moved the Index-Translate adapter into the single hub profile set `hub/prompts/profiles.py` (4362f772) and added `PLAIN_TEXT_SAME_AS` held-text policy (460aa299) |
| 1afba9b0 | changelog: named brand terms | a (same) | 2777dfaf |
| cac58f78 | guard rule repairs to their stated span (span_guard.py) | a (same, then reworked) | patch-equivalent: 83327e86; then 3c53feb3 (whole brand term, cached word sets; `violation(..., *, brands)` signature), e551c3a9 (stale translations refused) |
| e5cc30c9 | changelog: span guard | a (same) | 989963a3 |
| ef680e83 | Running badge on Projects rows, projects count pill | a (same) | 8ace8d50 (differs by one blank changelog line) |
| 2c8658dc | accept a Translate start while another project's job runs | a (same, then reworked) | patch-equivalent: e9b8842a; queue position logic later moved to `extension/src/jobBehind.ts` (`behindOf`) |
| 73a7f867 | changelog: queued Translate starts | a (same) | 501bcc45 |
| cae80ebc | checker exemptions no longer hide glued, kept or repeated English | a (same) | b95987f9, identical lines |
| 91a1b0e9 | per-job Force Stop (jobs.kill) | a (same) | patch-equivalent: 771aac38; `"jobs.kill"` in `daemon/api.py`, `daemon/hub_backend.py` (`queue.force_stop`), `extension/src/contract.ts` |
| 1c6b2efd | publish resume recognizes a partial release | a (same) | 2553fea5, identical lines |
| c93a2097 | handover check warnings always name a fix button that exists | a (reworked) | ef2960ee "every handover check warning has a button that is really offered": the same open_file fallback in `hub/handover/check.py` (rule 7.11 comment), extended with open_folder and deleted-file handling |
| 6d6def2a | saropa_lints in the tm package, generated analysis options | a (same) | ba55c3ea (same files; `rule_repair_grammar_check.md` arrived on main in e551c3a9 instead) |
| bef2898a | fixability and grammar-check analyses | a | the one changed line (row 28 of `docs/analysis/rule_repair_grammar_check.md`) is on main word for word |
| e9194a9f | Problems guided Fix This Language, brand words on Languages, brand and handover checks | a (reworked) | squash of work main holds as separate commits: fba96678 (Fix This Language), a948a8a9, 2c6f7af5, d52547fd (guided fixes), a9ffdd45 (Brand words), ecec9f6b and 8363e7b4 (Brief for AI Tool card and check kind), 90fc39dd (`checks/kinds/brands.ts`). On main `problemsGuided.ts` exports `guidedView`/`guidedStart` with a scope argument, `makeBrief`/`checkBrief`/`undoBrief` return `StepEnd`, `checks/types.ts` lists `brands` and `handover`. The branch's CHANGELOG opens `0.10.0`; main is at `0.13.0` Unreleased |

No commit is (b) as a whole: every branch change landed on main, and main's later designs (hub prompt profiles in
`hub/prompts/profiles.py`, `jobBehind.ts`, the reworked span guard and handover check) build on it.

## Missing and wanted

None. No (c) item found.

Strings the branch has that main reworded on purpose (main's wording governs): `problems.brief.list_failed`
(main drops the "Press Refresh" tail) and `languages.brands.tool_where` (main points to This PC > PC Settings).

## Recommendation

Delete `local-main-superseded`. Merging it would bring 21 conflicts and only older copies of code main has
since improved; cherry-picking any one commit would reintroduce superseded code. Keeping it as an archive adds
nothing: every commit has a counterpart on main named in the table above.

## Not verified

- Whether the branch's tests pass: not run (comparison only).
- Lines main rewrote were judged by matching function names, string keys and later commit subjects, not by
  reading each later rewrite in full.
