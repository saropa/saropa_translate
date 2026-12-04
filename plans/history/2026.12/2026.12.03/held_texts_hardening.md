# Held texts: hardening and the Problems list

Owner-approved follow-up to `plural_number_hardening.md` (same date). Two parts: four hardening fixes to how the run holds back ("sets aside") a text whose model wrote a fixed number into a shared plural form, and a list of those texts on Audit > Problems.

## Hardening

1. **Stable hold code.** Held texts were recognized by matching the end of the check's message (`icu.OUTSIDE_FIX`), so rewording that message would restart resending every held text. Parks now carry `hold: "plural_number_outside"` (`parking.hold_of`, `parking.hold_in`). Records written before this change have no `hold` field; they are still read by matching the frozen copy `parking.LEGACY_OUTSIDE_FIX`, which must never follow later rewording. The C2 `Finding` dataclass is unchanged (its field order is pinned).
2. **Pause versus model failure (`cli/run.py`).** Two cases were reproduced with tests that failed before the fix: values put back by the run-end check (`values_restored`) during a pause, and before a pause that came between models, were hidden behind "paused". Both now set `failed_stop`, so the run reports the stop with its reason. A server error before a pause sets it too (a guard test; it passed before as well).
3. **Model digest.** Parks record `model_digest` from the backend's run meta (Ollama `/api/tags`, local and read-only; already read during a run). `runner.held_reason` compares digests only when both the park and the run know one; otherwise the tag decides, which keeps the hold (the safe side). After a model loads, `runner.release_held` sends held texts whose park came from another tag (a step-down stand-in) or another digest. A model whose every text is held is checked through `_loaded_digest` without loading and is loaded only when a text is released. Releases are capped by the room left under `--limit`.
4. **Failed run cause.** The `plural_number_held` notice was sent before the model step, so a crash after it showed "texts were not sent again" as the failure reason. It is now sent only when the run ends `EXIT_OK`, and the extension's `SUCCESS_ONLY_CODES` keeps it out of failure causes even from an older tool.

## Problems list

- run-dry.v1 `held` rows carry `english`, `file`, `line` (1-based, from the adapter's `key_lines`, null when unknown) and `why` (the hold code). The extension already runs `run --dry-run --json` as the `flutter` check after every project check; Problems watches it (never runs it) and parses `held` (`heldTexts`).
- New row kind `plural_held`, group `warning:plural_held` ("Not sent again"), after the other warnings. Each row: file and line, why (with the model's display name), Edit, and Translate Again when model runs are allowed.
- Translate Again opens an inline confirm; only its click runs `run <project> --locale L --resource=FILE --key=PATTERN` with the owner go-ahead. `exactKeyPattern` brackets `*`, `?` and `[` because keys are fnmatch patterns; `--resource` (new, `Filter.resources`) keeps the same ID in another file out of the run.
- After it: a failure shows the run's reason; a run that wrote nothing shows a warning with its fix (`all_held`: "Write it with Edit"; any other cause: its line and fix); a clean run says it was sent.
- A held text is one row: the project check's row for the same file, ID and language is hidden and its group count drops.
- The `plural_number_held` run notice now says each text is listed under Problems and carries Open Problems.

### Warnings on the touched screen (Audit > Problems) and their fixes

| Warning | Fix in the same card |
| --- | --- |
| Not sent again (group) | Each row's Edit and Translate Again; the group sentence names only the buttons the rows have (Edit alone when model runs are off) |
| Translate Again wrote nothing (held back again) | "Write it with Edit": the row's Edit button |
| Translate Again wrote nothing (other cause) | The cause's own fix sentence |
| Translate Again failed | The run's reason line (bad tone; the run bar keeps its log) |
| Run notice "texts were not sent again" (run bar) | Open Problems button |
| Plural card, approval notice | Unchanged: existing buttons (Fix, Allow Changes) |

## Results

- Python, every hub and i18n test module run one at a time with a temporary cache and no owner go-ahead: 189 of 190 modules pass; `test_engines_upgrade` fails as before this work. `test_plural_number_hardening` 36 tests, `test_engine_followups` 46 tests.
- Extension: `tsc` clean, 1,583 of 1,583 unit tests pass, `l10n.js --check` up to date.
- Read-only dry run on `D:\src\contacts` (working-tree status unchanged before and after): `plural_forms --preview` 454 texts to change in 5 files, 56 left for a hand edit; `icu.exact_form_shared` 171 (bn 2, fa 2, fil 1, fr 7, hi 3, pt 17, ru 61, uk 78), counted by validating each ARB value directly. The earlier report gave 167; the cause of the difference of 4 was not investigated.

## Known limits

- A project whose only remaining texts are held ones exits "Nothing to translate" before any model step, so its model's digest is not checked until another text needs translating or Translate Again is used.
- The daemon jobs path records `model_digest` but does not release held texts.
- The Translate counts still leave held texts out; Translate Again on Problems is the path to send one.
- Not checked on screen and not run against a real model or digest.
