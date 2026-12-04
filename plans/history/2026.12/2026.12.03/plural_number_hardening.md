# Plural forms with a fixed number: bounded retries, paused-run limits, digit rules, non-ARB `one`

Owner-approved follow-up to `need_to_narrow_where_the_error_is_file_lookups.md` and `need_pause_resume.md` (same day). Three hardening items and one feature.

## 1a. Request, check and retry agree; resends are bounded

- Cause: an ARB `=1` kept as it is because the count is written outside the plural (`{n} {n, plural, =1{file} ...}`) was asked for with the plain hint. A model that wrote "(1 файл)" failed `icu.exact_form_shared` only at the whole-string check, parked at once, and the same request went out again on every run (fixed seed, same answer).
- Request (`prompts/units.py`): `_kept_spread` finds such an `=N` (English keyword twins removed, as `_selectors` plans them) and its hint gets `NUMBER_OUTSIDE_HINT` ("write only the words, with no number"). Prompt version 6.
- Check (`validate/icu.py`): the finding's fix text in this case now reads "the number is written outside it, so write only the words, with no number" (`OUTSIDE_FIX`, `outside_case`), not "write it as 'one' with the number". MCP fix text and the plural preview sentence cover both cases.
- Retry (`translate/ladder.py` `_redo_shared`): when every hard finding of the assembled string is this number-outside case on a branch of the request, each such branch is asked once more with the defect line (`builder.EXACT_SHARED_LINE`, step 2 wording and temperature). A passing answer replaces the old one; otherwise the string parks as before. One extra call per flagged branch.
- Bound across runs (`translate/runner.py` `held_reason`): a text whose newest park has the same English hash, model and prompt version, reason `findings`, and only number-outside `icu.exact_form_shared` hard findings is not planned again. It is counted under `plural_number_held`, listed in `plan.held`, printed per text by the CLI (`engine.run.held_line`: write it by hand, or run that key alone to try once more), added to run-dry.v1 as `held`, and reported with the notice cause `plural_number_held` (run bar line and fix sentence, singular and plural). A run with `--key` is not held. `count_missing` (the Translate buttons' count) leaves held texts out. A damaged park store reads as no parks.

## 1b. Paused records from an earlier version

- Cause: before the first-args fix, a resumed run's paused record kept its already cut `--limit`, while `done` covers every part; Resume subtracted the first part twice. Also `resumeArgs` floored at 1, so a used-up limit still sent one more text.
- `PausedRun.v` is now 2 for records with first-started args. `readPaused` accepts 1 and 2 and passes every record through `migratePaused`: for a v 1 record with a limit, the texts left are `min(args limit, total - done)` (a part's total is the texts done before it plus the texts it planned, so for a limited run it is the limit first asked for), or `args limit - done` when no total was counted (exact for an uncut record, fewer for a cut one). The args get `done + left`, so `resumeArgs` gives exactly that. `loadPaused` writes migrated records back.
- `resumeArgs` floors at 0. `resume()` with a used-up limit starts no child: the run ends as done with "Every text this run was asked for is done."

## 1c. Digits across writing systems (`icu.own_number_at`, `_standalone`)

- Digits of every script are read (`\d`, `int`): Latin, Arabic-Indic, Persian, Bengali, Devanagari, full-width.
- With `standalone=True` (the repair) every run of value N must be a whole count on its own, or the result is empty (one doubtful digit refuses the text; before, a suffixed "1" was skipped and another "1" used). Refused: decimals and grouping (`.`, `,`, `٫`, `٬`, spaces, apostrophes), leading zeros, mixed-script runs, signs and units (`-1`, `#1`, `№1`, `$1`, `1%`, `x1`, `1/2`, `1:30`), any letter suffix ("1st", "1er", "1ʳᵉ", "1º", "1-й", "১ম"), CJK ordinal markers ("第1", "1番目", "1번째"), a period followed by more text ("1. Datei"), and a digit touching a placeholder or tag. Accepted: Bengali counters (`টি`, `টা`, `জন`, `খানা`, `খানি`) and Han, kana and Hangul counters ("1个", "1件", "1개").
- The check (`standalone=False`) still counts every digit of value N.

## 2. Non-ARB `one` from `=1` (`repair/fixes.py`)

- `_one_from_exact`: outside the Flutter profiles, a cardinal plural that lacks `one` gets `one{...}` built from its `=1` text with the single standalone digit 1 replaced by the count, in the syntax the block's `other` uses (`#` or `{n}`; else `#` where the profile has ICU `#`). Only when the language's `one` holds 1 by every table the hub has (`_one_is_one`: CLDR categories, the cover table, and the intl rule; Vietnamese is refused because intl has no `one`). Any other missing form still needs a wordless `other`; otherwise `repair.skip.plural_needs_words` and the value stays listed.
- Reached through the existing `plural_fix` (Problems repair and `translate.py repair`). No parser profile outside ARB has ICU kinds today, so no current project reaches this path; tests use a test-only profile.

## Review (code-review, medium) and corrections

- The Translate count still counted held texts: `count_missing` now applies `held_reason` with the run's model choice.
- The hint was missing when English held both `=1` and `one`: `_kept_spread` now strips the twin as `_selectors` does.
- The retry line said "write only the words" for every `icu.exact_form_shared`, which is wrong where the form must become its keyword: the line, the ladder retry and the hold now apply only to the number-outside case.
- Held texts could not be asked for again on purpose: a run for named keys skips the hold, and the CLI line says so.
- "1 texts were not sent again": a singular sentence was added.

## Tests

- New `scripts/.shared/hub/tests/test_plural_number_hardening.py` (22 tests): digit matrix in several scripts, refusals, check still counting every digit, placeholder neighbor; non-ARB `one` in Russian and French, refusals, Vietnamese, ARB unchanged; hint (with and without a keyword twin), retry line per case, finding wording, one retry that fixes it, bounded park when the model repeats; held plan, every condition that asks again, named keys, Translate count, CLI line and run-dry JSON, damaged park store.
- `extension/test/unit/runService.pause.test.ts`: `resumeArgs` floor 0; v 1 migration cases (never resumed, resumed once, no total, all done, no limit, v 2 untouched); an old kept record loads as v 2 and resumes with the corrected limit; a used-up limit ends as done with no child. `extension/test/unit/causes.test.ts`: the held notice on a clean run, singular wording.
- Results: every module in `scripts/.shared/hub/tests` (163 modules, 2,728 tests) passes except `test_engines_upgrade` (1 failure, the known failure since c2a3d274, not touched). Extension: `tsc -p .` clean, 1,560 of 1,560 unit tests pass, `l10n.js --check` up to date.

## Not verified

- No model run: the ladder retry and the hold were tested on the scripted fake backend only.
- The run bar notice and the done-on-Resume state were not checked on screen.
- No real non-ARB ICU catalog exists in the hub, so feature 2 is exercised only with a test-only profile.
