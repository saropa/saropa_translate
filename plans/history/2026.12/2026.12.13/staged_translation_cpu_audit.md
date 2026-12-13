# Staged translation: every engine answer lands in a holding database, a CPU audit judges it, only passes are written

> **Archived 2026-12-13.** Built (aa7132e, holding database and loop checks; finish report `plans/history/2026.12/2026.12.11/staged_translation_and_commit_cleanup.md`).

Status: design, not built. No code changed by this plan.

Owner request: "we need better CPU-based auditing after every GPU translation. we should translate into a holding
area (database) and only if it passes do we migrate."

Reference report: `bugs/qa_queue/contacts_mt_all_adjacent_word_repeat_loops.md` (115 flagged values in contacts,
105 real loops such as Arabic "دبلن: دبلن" for "Dublin", 10 correct values a naive check misreads).

Rules every implementing agent repeats in its own briefs: translation tool only, build only what this plan says;
no new file or folder in the `scripts/` root (code goes in `scripts/.shared/`); no install, update or new
dependency (stdlib `sqlite3` only); no model run, pull, download or translation (tests use fake engines, never
`SAROPA_TRANSLATE_OWNER_GO`); `D:\src\contacts` and saropa_lints are read only; every test imports `_isolation`
first; focused tests only, by path (list below), never a whole folder; UI work reads `docs/UI_STYLE_GUIDE.md`
first (every warning has its fix in the same card, errors inline in the card with clickable paths, no modals);
every new CLI function gets a UI control and an `extension/src/inventory.ts` row; comment every function,
conditional and fix with the why; American English; changelog bullet in the open section.

---

## 1. What exists today (survey)

Engine answers reach a project's files through four writers, all ending in `hub.write.commit.commit_value`
(contract C6, the only catalog writer):

| Writer | File | Path of an answer |
|---|---|---|
| CLI run (`translate.py run`) | `hub/translate/runner.py` `execute` -> `_settle` | ladder answer -> `post_edited` -> `commit_value`, or `ParkingLot.park` |
| Daemon job | `hub/translate/jobs.py` `JobRunner.translate` / `commit` | ladder answer held in memory, then `commit_value` per locale |
| Preview accept (Compare Models) | `hub/translate/preview.py` `accept` | preview JSON in `<hub_root>/previews/` -> `commit_value(check_previous=True)` |
| Variety adapt pass | `hub/variants/adapt.py` `_write` | adapt checks -> `commit_value(check_previous=True)` |

CPU checks that already run, all through `hub.validate.validate` (C2, "the only judge of damaged"):

* Ladder (`hub/translate/ladder.py`): validates every unit and the whole string; a hard finding gets one retry
  with the defect named (`prompts/builder.defect_lines`), then the alternate mode, then a park.
* Write path (`commit._check_value` / `blocking_findings`): validates again with the project context (known bad,
  do-not-translate terms, accepted findings, English copy) and refuses hard findings; also the singular guard,
  protected/approved/blocked state, `check_previous`.
* Read-only audits of stored values: `hub/audit/run.py`, `hub/audit/levels.py` (`levels preview --since`),
  `catalog_check`, with hard verdicts cached in `hub/validate/memo.py` (SQLite, fingerprinted by validator code).
* Legacy i18n scanners (`i18n/bad_translations.py`, `i18n/check_locale_garbage.py`) were ported into
  `hub/validate/loops.py` and `garble.py`; nothing new to reuse there.

Holding/staging that already exists, none of it a database of engine answers:

* `parked.jsonl` (`hub/translate/parking.py`) in `<project>/.saropa/translate/`: answers the ladder or write path
  refused, with hold codes; read by `runner.held_reason`, run-dry.v1 `held`, Problems' held rows.
* Preview files (`hub/translate/preview_store.py`): kept answers of a preview run, JSON per model.
* SQLite files: `validate/memo.py` (hard-finding memo), `issues/store.py`, `memory/tm_client.py` (read-only
  reader of the TM service), `pc_profile/active_store.py`. None holds engine answers.

Gaps the owner's request names:

1. **Loops are soft.** `loop.repeat` (3+ repeats) and `loop.doubled` (2 copies) are soft ids (`validate/findings.py`
   `SOFT_IDS`), so the ladder never retries them and `commit_value` writes them. That is the whole root cause of
   the contacts report. `findings.py` freezes ids: "an existing id is never renamed or moved between hard and
   soft", so the fix is two new hard ids, not a move.
2. **No landing before the write.** A ladder answer exists only in memory until `commit_value`; a failed save,
   crash or killed daemon drops answers the GPU already produced ("Its answer is dropped unsaved",
   `runner.execute`).
3. **Verdicts are not kept.** Soft findings of written answers are not recorded anywhere; a held answer is never
   judged again when a check is loosened or fixed.

---

## 2. Design (one approach)

Every engine answer is written first into a per-project SQLite **holding database** in the tool's data folder.
A CPU **audit** (the write path's own judgment, no model) gives it a verdict and records every finding.
**Migrate** writes only passing rows, through `commit_value` with `check_previous=True`. Failures stay in the
database with a reason and one defined way out (retry, repair, review), and are mirrored to `parked.jsonl` so the
existing Problems rows, holds and run planning keep working unchanged.

```
engine answer ──stage──> pending ──audit──> passed ──migrate──> migrated (file written, Undo works)
                            │                 │  └─migrate refused──> refused (protected, approved, blocked ...)
                            │                 └─text on disk / English changed──> stale (string is to do again)
                            └──audit fails──> held ──> retry | repair | review   (park mirrored)
newer answer for the same string: older open rows -> superseded
```

The audit runs on the calling thread while the next model request is already running (the existing
`runner._Request` pipelining), so the GPU never waits for the CPU.

### 2.1 New hard checks (the report's loops)

Bump `VALIDATOR_VERSION` to `"13"` in `hub/validate/findings.py` with a comment line
`# 13: a word said twice in a row taking half the text or more (loop.echo) and a word or phrase said three or
more times in a row (loop.run) are hard`. Append `"loop.echo", "loop.run"` to the end of `HARD_IDS`; add both to
`HARD_CHECK_VERSIONS` as `"13"`. Map both to `GARBAGE` in `hub/health/kinds.py` beside `loop.repeat`.

**`loop.run` (hard)** in `hub/validate/loops.py`: `check` keeps its three patterns, but a `_WORD_LOOP` match
(one to three words repeated three or more times, English lacking the repeat) now returns
`finding("loop.run", ...)` instead of `loop.repeat`. `_CJK_LOOP` and `_CHAR_LOOP` keep returning soft
`loop.repeat`. The id `loop.repeat` stays soft; only the word case is reported under the new id.

**`loop.echo` (hard)**, new function `echo(en_text, value_text, locale, english="")` in
`hub/validate/garble.py`, reusing `_join_names`, `_tokens`, `_is_repeat`, `_bare`, `_real_double`, `_NO_SPACE`,
`_SENTENCE_END`, `language_of`. It fires when all hold:

1. The language has spaces (`language_of(locale) not in _NO_SPACE`); the value has no ICU (same gate as
   `doubled` in `validate/__init__.py`), and is read as `split_text` (spans become line ends).
2. English is no repeat: `_is_repeat(en_toks)` is false and English has no adjacent equal pair under the same
   tokenizer ("win-win negotiations" excuses "Gewinn-Gewinn-Verhandlungen"; "Go go" excuses its translation).
3. The value has an adjacent equal pair A, B (case-folded, NFC, combining marks kept inside the word) where the
   text between them holds only whitespace and the echo separators `: - – — / ( ) [ ] （ ） ·`. Echo tokens are
   split on whitespace and those separators; tokens with no letter are dropped (so "كبير 16×16" has no pair).
   A pair across a list separator (`, ، ; ؛ 、 ，`), a sentence end (`_SENTENCE_END`) or a line end (a span) is
   not adjacent (the Arabic-comma phrase lists).
4. The pair is not excused:
   * `_real_double(a, b_raw, lang)` (the language's own reduplication, "anak-anak");
   * acronym spelling: both tokens have at most two letters and English holds an all-capital word of 2 to 6
     letters (`[A-Z]{2,6}`) ("أخبار بي بي سي" for "BBC News");
   * a suffix on a span: the first token directly follows a line end, optionally after a hyphen
     ("{name}-কে কে টিউটর করে?" becomes "\n-কে কে ..." and `-কে` belongs to the placeholder).
5. Weight: the pair's word makes up half or more of the value's echo tokens (`count * 2 >= len(tokens)`), or the
   whole value is one phrase said twice (`_is_repeat(tokens)`).

Detail text: `f"the word {word!r} is said twice in a row"`. In `validate()`, call `_garble.echo` inside the
no-ICU block and append to `hard`; skip `_garble.doubled` when `loop.echo` or `loop.run` fired (one finding per
defect). `doubled` stays soft for the remaining two-copy cases (under half the text).

Expose the matched span for the repair: `echo_span(...) -> tuple[int, int, int] | None` (start of first copy,
end of first copy, end of the last copy in the value) and `loops.run_span(...)` the same for `_WORD_LOOP`; the
checks call these, so check and repair never disagree.

Reproducer verdicts the tests pin (from the report): flagged `ar` "دبلن: دبلن", "أفريقيا أفريقيا",
"انتاناناريفو-انتاناناريفو"; `bn` "ভিয়েনা ভিয়েনা", "মিডোরিনোহি (মিডোরিনোহি)"; `de` "Estland Estland"; `es` "Él/Él"
for "He/Him". Not flagged: `ar` "كبير 16×16", "أخبار بي بي سي", the four `voiceLex*` comma lists (build a sample
"كلمة، كلمة، أخرى" shape), `de` "Gewinn-Gewinn-Verhandlungen", `bn` "{name}-কে কে টিউটর করে?".

**Retry line**: in `hub/prompts/builder.defect_lines` add, for `ids & {"loop.echo", "loop.run"}`:
`"Your answer repeated the same word; write each word once unless the English repeats it."` Bump
`PROMPT_VERSION` in `hub/prompts/__init__.py` as its own comment requires for retry wording.

Every other mechanically detectable failure is already a hard id and keeps running in the same audit: empty,
placeholder parity and order, edge whitespace, line-break count, braces, ICU parse/skeleton/categories/selectors/
shared exact forms, mask residue and stray "?", prompt and think-token leaks, do-not-translate count, known bad
values, wrong script variant and foreign letters, invented phrases, mojibake, chat commentary, invented code,
typed "\n", invented tags, plus the write path's English copy, singular guard, protected/approved/blocked state,
and (new for staging) the text on disk or the English changing between answer and write. Soft checks
(`length.ratio`, `script.wrong`, `english.leftover`, `loop.repeat` CJK and letter runs, `loop.doubled` remainder,
label shape checks, `english.bracketed`, `english.word_kept`, `icu.categories_extra`) are recorded per row and
do not hold (owner decision D1). `semantic_check.py` (bge-m3) is a model run and is not part of the audit.

### 2.2 Holding database

New module `scripts/.shared/hub/translate/holding_store.py` (SQLite only; must not import `hub.adapters`, per
`hub/tests/test_write_source_scan.py`; add it to `NON_CATALOG_WRITERS` if the scan lists it, reason "holding
database of engine answers in the tool's data folder; never a catalog").

* File: `<hub_root>/holding/<safe_name(project)>.sqlite3` (`hub.write.backup.safe_name`, as `preview_store`).
  Never inside a project (a binary file in a project's git tree is wrong) and never in `.cache/`.
* `PRAGMA journal_mode=WAL`, `busy_timeout` 10 s, `PRAGMA user_version = 1`; a newer `user_version` is refused.
* Failures are loud, unlike the memo (this is not a cache): open, read or write errors raise `HoldingError`
  with the file path. A run refuses to start on it (`runner.RunRefused`) before any model call; the message names
  the file and the fix ("Set Aside" below). Never a silent direct write.

Schema:

```sql
CREATE TABLE answer (
  id              INTEGER PRIMARY KEY,
  run_id          TEXT NOT NULL,             -- run (or daemon job run) that produced it
  writer          TEXT NOT NULL,             -- 'run' | 'job' | 'preview' | 'adapt'
  owner_pid       INTEGER NOT NULL,          -- process that staged it ...
  owner_start     TEXT,                      -- ... and its start time (daemon.locks.process_start_time)
  resource        TEXT NOT NULL,             -- StringId.resource (resource ref path)
  resource_name   TEXT NOT NULL,
  key             TEXT NOT NULL,
  locale          TEXT NOT NULL,
  english         TEXT NOT NULL,
  english_hash    TEXT NOT NULL,             -- value_hash(english) when asked
  previous        TEXT,                      -- text on disk when planned (NULL: none)
  value           TEXT,                      -- text to write, after post_edited; NULL only for a ladder park with no answer
  commit_extra    TEXT NOT NULL DEFAULT '{}',-- JSON of the extra commit_value keywords (post_edited / adapt), as preview_row stores them
  provenance      TEXT NOT NULL,             -- JSON of dataclasses.asdict(Provenance)
  model           TEXT NOT NULL,
  model_digest    TEXT,
  prompt_version  TEXT NOT NULL,
  attempts        INTEGER NOT NULL,
  state           TEXT NOT NULL CHECK (state IN
                  ('pending','passed','held','migrated','refused','stale','superseded')),
  validator_version TEXT,                    -- VALIDATOR_VERSION of the last audit
  hard            TEXT NOT NULL DEFAULT '[]',-- JSON list of Finding.as_dict()
  soft            TEXT NOT NULL DEFAULT '[]',
  reason          TEXT,                      -- hold code, ladder reason or refusal reasons (stable codes, never prose)
  way_out         TEXT CHECK (way_out IN ('retry','repair','review')),
  suggestion      TEXT,                      -- repair candidate (collapsed loop), already re-validated
  created_at      TEXT NOT NULL,
  audited_at      TEXT,
  migrated_at     TEXT
);
CREATE INDEX answer_string ON answer(resource, key, locale);
CREATE INDEX answer_state  ON answer(state);
```

`HoldingStore` API (all writes in one transaction per call; the runner groups one request's answers per call):

* `open(hub_root, project) -> HoldingStore`; `path`.
* `stage(rows: Sequence[StagedAnswer]) -> list[int]`: inserts `pending` (or `held` for a ladder park) and marks
  older non-final rows of the same string `superseded`.
* `pending(mine_only: bool) -> list[Row]`: `pending` and `passed` rows; `mine_only=False` adds rows whose owner
  process is gone (`owner_pid`/`owner_start` checked with `daemon.locks.process_start_time`), never rows of a
  live other process.
* `set_verdict(id, state, validator_version, hard, soft, reason, way_out, suggestion)`.
* `set_migrated(id)`, `set_refused(id, reasons)`, `set_stale(id)`.
* `held(validator_older_than: str | None = None) -> list[Row]`.
* `counts() -> dict[str, int]`.
* `prune(keep_days=30)`: deletes `migrated`, `refused`, `stale`, `superseded` rows older than 30 days (constant
  `KEEP_DAYS`); `held` rows stay until superseded or stale. Called once per `open` for a run.
* `set_aside() -> Path`: renames a damaged file to `<name>.damaged-<utc stamp>.sqlite3` (never deletes) so a
  fresh one is created. Held answers are not lost: their parks are in `parked.jsonl`.

### 2.3 Audit and migrate

New module `scripts/.shared/hub/translate/holding.py` (imports `holding_store`, `hub.write.commit`,
`hub.validate`, `parking`; writes catalogs only through `commit_value`):

* `audit(project, row) -> Verdict`: `findings = validate(english, value, ctx)` with
  `commit.validate_context(...)`, then `commit.blocking_findings(project, ref, key, locale, value)` (project
  context, accepted findings, English copy) and `commit.singular_refusal(...)`. Pass = no blocking id and no
  singular refusal. Records soft findings either way. Uses the memo through `validate` as today.
* `migrate(project, store, row, run_id) -> (outcome, detail)`: `commit_value(..., value, Provenance(**json),
  run_id=run_id, expect_previous=row.previous, check_previous=True, **commit_extra)`.
  * ok -> `migrated`, outcome `WRITTEN`/`UNCHANGED` (same constants as `runner`);
  * `RefusedWrite` with `CHANGED_SINCE_PLAN` or `BASE_CHANGED`, or the English hash no longer matching ->
    `stale` (the string plans again as to do);
  * `SINGULAR_LOST` -> `held`, `runner.park_singular_kept(...)` as today;
  * any other reason -> `refused` with the reasons (protected, approved, blocked, missing file ...), outcome
    `REFUSED` as today.
* `settle(project, store, parking, item, result, run_id, create_missing, pool) -> (outcome, detail)`: the new body
  of `runner._settle`: stage, `post_edited`, audit, then migrate or hold. Same return values, so
  `RunReport`, `_print_item`, run logs and the Translate tab are unchanged.
* `hold(store, parking, row, verdict, ...)`: sets `held` and appends the park (`ParkingLot.park` with
  `REASON_FINDINGS`, the hard findings, `answer=row.value`, hold code from `parking.hold_of`), so Problems,
  `held_reason` and run-dry.v1 `held` see it exactly as an engine park today.
* `recover(project, store, run_id) -> list[(row, outcome, detail)]`: for `store.pending(mine_only=False)`: audit
  (again, under today's validator) and migrate. Also re-audits `held` rows with `validator_version` older than
  `VALIDATOR_VERSION`: a row that now passes migrates (still pinned by `check_previous` and the English hash); one
  that still fails gets its new findings recorded. No model is involved.

### 2.4 Failure paths (way_out)

Each held row gets exactly one `way_out`, decided in `holding.hold`:

* **repair**: hard findings are only `loop.echo` and/or `loop.run`, and `repair.fixes.collapse_repeat(value,
  locale)` yields a text with no hard finding. `suggestion` holds it. Park hold code `HOLD_REPEAT`
  (`"repeated_words"`, new in `parking.py`, added to `HOLD_CODES` and to `hold_of`: every hard finding is a loop
  id). A held repeat is not sent again until the English, model or prompt changes (the ladder already retried it
  with the defect named; the same request repeats the same loop).
* **review**: `HOLD_SINGULAR_KEPT`, `HOLD_NUMBER_OUTSIDE`, and loop holds with no clean suggestion. A person
  decides on Problems (Write by Hand, Accept as Is, Translate Again).
* **retry**: every other hold (structural damage, leaks, runaway, stall). No hold code, so the next run asks
  again exactly as an unheld park does today.

`collapse_repeat(value, locale) -> str | None` in `hub/repair/fixes.py`: uses `garble.echo_span` /
`loops.run_span`, keeps the first copy and removes the later copies with the separators between them
("دبلن: دبلن" -> "دبلن", "মিডোরিনোহি (মিডোরিনোহি)" -> "মিডোরিনোহি", "X X X" -> "X"); returns None when no span. The
caller re-validates; a result with any hard finding is dropped (way_out becomes review). It is never written
without a person's click: "Él/Él" collapses to "Él", which is wrong for "He/Him".

Wiring of the ways out to existing screens:

* `runner._held_draft`: `HOLD_REPEAT` returns the park's suggestion as the Write by Hand start, so one Save on
  Problems writes the repaired text through `set` (validated by `commit_value` like any owner write). The park's
  `answer` stays the model's answer; the suggestion goes in a new additive park field `suggestion` (schema stays
  `parked.v1`, older records lack it, documented in the module docstring like the other additive fields).
* `parking.accept_held_refusal` and `cli/set.py --accept-held`: also accept `HOLD_REPEAT`, writing the model's
  answer with `accept_finding=(<the one loop id>, "accepted as written on Problems")` (refused, with its own
  `ACCEPT_*` code, when both loop ids are present). This is the escape for a correct text the check misreads.
* Translate Again (`run --key`) is unchanged; its answer supersedes the held row.

### 2.5 Writer changes

* `hub/translate/runner.py`: `execute(..., holding: HoldingStore | None = None)`. A real run (keep is None)
  requires it; `_settle` becomes a call to `holding.settle`. Preview runs (`keep`) do not stage: a preview
  already writes nothing, and its accept stages (below). `_keep` is unchanged (it already judges with
  `blocking_findings`, which now includes the loop checks).
* `hub/cli/run.py` `run` / `run_models`: open the store with `holding_store.open(hub_root, project.name)` before
  the model loads; a `HoldingError` ends the run with the plain sentence and clickable path. Before planning, call
  `holding.recover` under the run's id and print/emit its outcomes like run outcomes, so answers left by a killed
  run are written before the plan counts strings as to do (nothing is sent twice).
* `hub/translate/jobs.py`: `JobRunner._state` opens the store; `translate` stages each `ok` answer (writer
  `job`) and keeps the row id per key; `commit(job, locale, values)` audits and migrates those rows (refused keys
  reported as today). The job start calls `holding.recover`. A daemon killed between translate and commit leaves
  `pending` rows that the next job or run of the project writes.
* `hub/translate/preview.py` `accept`: stages the preview's rows (writer `preview`) and runs audit + migrate per
  row instead of calling `commit_value` directly; `stale` maps to the preview's existing `stale` skip.
* `hub/variants/adapt.py` `_write`: only the branch that writes a new model text stages (writer `adapt`,
  `commit_extra` = `base_text`, `expect_previous`; provenance tier `adapted`) and migrates; the prune and
  revalidate branches (no new model text) are unchanged.

### 2.6 CLI

New hub subcommand `scripts/.shared/hub/cli/holding.py`, registered as a `Command` row in
`scripts/translate.py` (group "writes"; editing the entry script is allowed, no new root file):

```
translate.py holding <project> [--json]       status: counts, waiting rows, held rows (read only)
translate.py holding <project> --write         audit + write waiting answers now (holding.recover); no model;
                                               approved project, backup and Undo as any run
translate.py holding <project> --set-aside     move a damaged holding file aside and start a new one
```

`--json` prints `holding.v1` (new contract `docs/contracts/holding.v1.md`):
`{schema, project, file, counts: {pending, passed, held, migrated, refused, stale, superseded},
waiting: [{resource, key, locale, model, created_at}], held: [{resource, key, locale, reason, way_out,
findings, suggestion}], error: {code, message, file} | null}`. `--write` prints run outcomes and returns the run
id for Undo (`restore <project> --run ID --apply`).

All strings through `t()` with keys in `scripts/.shared/hub/l10n/locales/en/engine.json` (plus the `ar` file the
l10n tests require), no first person, no command ids or raw paths in prose.

### 2.7 UI

Read `docs/UI_STYLE_GUIDE.md` first. No new tab, no modal.

* **Translate tab, run card**: a new read-only check kind (`extension/src/checks/kinds/holding.ts`, runs
  `holding <project> --json` automatically with spinner, like the other kinds). When `counts.pending +
  counts.passed > 0` from a stopped process, the project's run card shows one warning line "{n} translated texts
  were not saved before the last run stopped" with its fix button **Save Them Now** (`holding.write`, gate
  `write`, inline result in the same card with Undo). When `error` is set, the card shows what failed, why, the
  clickable file, and the fix button **Set Aside and Start Fresh** (`holding.set_aside`). The Translate button
  stays usable after the fix; a run also recovers waiting texts by itself.
* **Problems tab**: held repeat rows come from run-dry.v1 `held` (park mirror), as held rows do now
  (`problemsModel.buildHeldRows`): detail sentence from `HOLD_REPEAT` ("The model wrote the same word twice"),
  Write by Hand opened with the suggestion, Accept as Is, Translate Again. Add `HOLD_REPEAT` beside
  `HOLD_SINGULAR_KEPT` in `problemsModel.ts`; run-dry.v1 `held[].draft` carries the suggestion.
* `extension/src/inventory.ts`: rows `holding` (control: auto, by the holding check), `holding.write`
  (control, translate tab), `holding.set_aside` (control, translate tab).

Warnings added and their fixes (for the hand-over list): unsaved texts -> Save Them Now; holding file unreadable
-> Set Aside and Start Fresh; held repeat row -> Write by Hand (prefilled), Accept as Is, Translate Again.

### 2.8 Existing translations

* Nothing already written is changed, moved or deleted by this work. The holding database starts empty; there is
  no import of existing values, parks or previews.
* `parked.jsonl`, preview files and run backups keep their formats and readers; parks gain one optional field.
* Stored values that the new hard checks fail (the contacts loops, any other project's) are found by the
  existing read-only `levels preview --since 13` (Review screen's stricter-check group) and `audit`. They are
  fixed through existing ways: Retranslate (`run --level failed`, whose answers now go through holding), Edit,
  or accepting a finding. Contacts already collapsed its 105 loops itself; its 10 correct values are excused by
  the rules in 2.1.
* `catalog_check` fails on new hard findings outside a project's baseline, and the baseline only shrinks, so a
  project with leftover stored loops would meet a blocked commit or publish. See D2.

---

## 3. Owner decisions

* **D1. Soft findings do not hold.** Recommended: hold only on hard findings (now including `loop.echo` and
  `loop.run`); record every soft finding on the row and keep routing soft findings to Review as today. Holding
  on soft findings would hold large numbers of correct texts (`length.ratio`, `english.leftover` are noisy) and
  leave them in English.
* **D2. Rollout of the two new hard checks.** Recommended: before merging, run the read-only
  `translate.py levels preview <project> --since 13 --check loop.echo --check loop.run --format json` on every
  registered project and report counts per project; then merge. Stored loops become failed texts that block
  `catalog_check` until repaired or retranslated, which is the point of the request.

---

## 4. Work order (each step is one agent; steps 1-2 can run in parallel)

1. Checks: `findings.py`, `loops.py`, `garble.py` (`echo`, `echo_span`), `validate/__init__.py`,
   `health/kinds.py`, `prompts/builder.py` + `PROMPT_VERSION`, `repair/fixes.py` (`collapse_repeat`).
2. Store: `holding_store.py` and its tests.
3. Flow: `holding.py`, `parking.py` (`HOLD_REPEAT`, `suggestion`), `runner.py`, `jobs.py`, `preview.py`,
   `adapt.py`, `cli/run.py`, `cli/set.py`.
4. CLI and contract: `cli/holding.py`, `scripts/translate.py` row, `docs/contracts/holding.v1.md`,
   run-dry.v1 note for `held[].draft` of `HOLD_REPEAT`, l10n keys.
5. UI: `checks/kinds/holding.ts`, Translate run card, `problemsModel.ts`, `inventory.ts`.
6. Docs: `scripts/README.md` (holding command), `docs/HAZARDS_AND_SAFETY.md` (answers are staged before any
   write), `CHANGELOG.md` open section (user-facing under Added/Fixed; tooling under Internal).

## 5. Tests (focused; run only these paths)

New:

* `scripts/.shared/hub/tests/test_validate_loop_hard.py`: every reproducer row of 2.1 (flagged and not flagged,
  exact report values and locales); English repeat excuses; reduplication (`id` "anak-anak"); ICU values skipped;
  `loop.run` for "Linea Linea Linea" and `loop.repeat` still soft for CJK and letter runs; one finding per defect
  (no `loop.doubled` beside `loop.echo`); `echo_span`/`run_span` match the check.
* `scripts/.shared/hub/tests/test_holding_store.py`: schema and `user_version`; refused newer version; stage
  supersedes older rows; state transitions; `pending(mine_only=False)` skips a live other process and takes a dead
  one; `prune` keeps held rows; damaged file raises `HoldingError` naming the path; `set_aside` renames, never
  deletes.
* `scripts/.shared/hub/tests/test_holding_flow.py` (fake engine, temp project): ok answer staged then migrated
  with Undo backup; loop answer held with `HOLD_REPEAT`, suggestion, park mirrored; ladder park staged as held;
  failure between stage and migrate then `recover` writes it once; English changed -> stale; text on disk changed
  -> stale; protected text -> refused; held row re-audited under a newer validator version migrates; a holding
  error refuses the run before any engine call.
* `scripts/.shared/hub/tests/test_holding_jobs.py`: `JobRunner` with `backend_factory` fake: translate stages,
  commit migrates, a killed job's rows are recovered at the next job start.
* `scripts/.shared/hub/tests/test_cli_holding.py`: `--json` matches `holding.v1`; `--write` writes and prints the
  run id; `--set-aside`; refusal for an unapproved or protected project.

Extended (existing files):

* `scripts/.shared/hub/tests/test_repair_fixes.py`: `collapse_repeat` cases from the report, None without a span.
* `scripts/.shared/hub/tests/test_validate_soft.py`, `test_validate_garble.py`, `test_validate_golden.py`,
  `test_validate_contract.py`: word loops now `loop.run`; version 13 entries.
* `scripts/.shared/hub/tests/test_held_reasons.py`, `test_accept_held_pins.py`: `HOLD_REPEAT` hold, draft,
  Accept as Is with the loop finding accepted.
* `scripts/.shared/hub/tests/test_run_preview.py`: accept goes through holding; stale skip unchanged.
* `scripts/.shared/hub/tests/test_variants_adapt.py`: adapt's new-text branch staged and migrated.
* `scripts/.shared/hub/tests/test_engine_ladder.py`: loop findings get the retry line.
* `scripts/.shared/hub/tests/test_write_source_scan.py`: passes with the new modules.
* `extension/test/unit/problems.held.test.ts`, `extension/test/unit/translate.controller.test.ts`,
  `extension/test/unit/translate.screen.test.ts`, `extension/test/unit/inventory.test.ts`.

## 6. Done means

All tests above pass by path; `holding <project> --json` on a registered project reads an empty store without a
model; the D2 counts are reported to the owner; the QA report stays open for the tool's QA engine to resolve (it
is not closed by hand).
