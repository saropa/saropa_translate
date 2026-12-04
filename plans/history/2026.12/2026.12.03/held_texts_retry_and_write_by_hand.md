# Held texts: retry paths, the contacts count, and Write by Hand

Owner-approved follow-up to `held_texts_hardening.md` (same date). Closes its two known limits on retrying held texts, explains the contacts `icu.exact_form_shared` count change, and adds a Write by Hand shortcut on held rows.

## Hardening

1. **Every remaining text held (`cli/run.py`).** A real run whose plan had no texts to send ended "Nothing to translate" before any model step, so an updated model (same tag, new digest) never got its held texts back. With held texts, `_held_go` now checks both gates of a real run: the project's approval (`_common.write_refusal`) and the owner go-ahead for that run (`GoAhead.owner_run`). With both, the run goes to `_dispatch`; `run_models` reads each model's digest from the local model list without loading it and loads a model only to send what it releases, capped by the room left under `--limit` (`_room`). Without either gate nothing is contacted and the run ends exactly as before (held notice, "Nothing to translate", exit 0), so a missing go-ahead is not turned into an error. When nothing is released the run still says "Nothing to translate" and records no progress point.
2. **Background helper (`translate/jobs.py`).** Daemon jobs recorded `model_digest` but treated held texts as "not planned". `JobRunner._state` now adds `_released(plan, backend)`: for each model with held texts, `runner.release_held` with the digest read through `_known_digest` (any failure reads as unknown, which keeps the hold). The job was queued by the owner or an allowed agent and its backend already carries that go-ahead; nothing starts on its own. No extra cap is needed: held texts are already in the job's item list (level rows), and the worker applies `limits.max_strings` to that list.

## The contacts count: 167 against 171

Not a code change and not a change in the contacts files. The two reports counted different things with the same check on the same files: `need_to_narrow_where_the_error_is_file_lookups.md` counted values (167), `held_texts_hardening.md` counted findings (171). Re-run read only on `D:\src\contacts\lib\l10n` with the current code: 167 values, 171 findings. The 4 extra findings come from values with two flagged plural blocks:

| Language | Key | Flagged blocks |
| --- | --- | --- |
| fr | `continentSectionSubtitleCountriesContacts` | `countryCount:=1`, `contactCount:=1` |
| ru | `continentSectionSubtitleCountriesContacts` | `countryCount:=1`, `contactCount:=1` |
| uk | `continentSectionSubtitleCountriesContacts` | `countryCount:=1`, `contactCount:=1` |
| uk | `filterTipHidden` | `hidden:=1`, `shown:=1` |

Not false positives: the fr and ru values are English copies with `=1{1 country}` and `=1{1 contact}`, which Flutter also shows for 0 (French) or 21 and 31 (Russian); each block is its own defect. No fix was made. The contacts working tree has uncommitted ARB edits from its own work; they do not explain the difference (values and findings were counted on the same working tree).

## Feature: Write by Hand

- Held parks keep the model's rejected whole answer (`parked.jsonl` field `answer`; the ladder puts it in result meta `answer` on a park on findings; the park stores it only when `hold` is set, null otherwise).
- `icu.without_fixed_number(value, locale, profile)` removes, from each `=N` text flagged by `icu.exact_form_shared` in its number-outside case, every digit run of that number (`own_number_at`, the check's own reading) and one space beside it: `{n} {n, plural, =1{(1 файл)} ...}` becomes `{n} {n, plural, =1{(файл)} ...}`. None when there is no answer, it does not parse, the profile is not a Flutter one, or nothing is flagged that way.
- run-dry.v1 `held[].draft` carries it. The extension reads it (`HeldText.draft`, null for anything but a non-empty text); a held row with a draft gets the action `handEdit` after Edit (`RowView.draft`).
- On the screen, Write by Hand opens the row's existing Edit field with the draft and one muted line: "Starts from the model's answer with the fixed number taken out. Fix the words, then Save Text." Opening sends nothing; only Save Text sends the `edit` op, which shows Edit's inline confirm before `set` runs. A field already open keeps what was typed. Without a draft the row has Edit alone.

### Warnings on the touched screen (Audit > Problems, held rows) and their fixes

| Warning | Fix in the same card |
| --- | --- |
| Not sent again (group) | Each row's Edit, Write by Hand (when a draft exists) and Translate Again; the group sentence names Edit (always present) and Translate Again only when model runs are allowed |
| Translate Again wrote nothing (held back again) | "Write it with Edit": the row's Edit button |
| Translate Again wrote nothing (other cause) | The cause's own fix sentence |
| Translate Again failed | The run's reason line |
| Write by Hand note | Neutral info, not a warning |

## Tests

- `test_plural_number_hardening.py`: 46 tests (10 new): answer in ladder meta on a park and not on ok; park keeps the answer only when held; held row draft (Russian ARB, German none, no answer none); draft helper cases; held-only run without gates contacts nothing; held-only run with gates sends on a new digest and not on the same one (progress point only when sent); limit room with no planned text; daemon release by digest (new, same, unknown) and on a failing digest read.
- `problems.held.test.ts`: draft parsing, `handEdit` only with a draft, Write by Hand saves only through Edit's confirm. `problems.screen.test.ts`: Write by Hand opens the field with the draft and note and sends only on Save Text; no Write by Hand without a draft; the `problems.button.handEdit` string.
- Python: 79 affected hub and daemon modules run one at a time with the isolated cache and no owner go-ahead, 1,585 tests; 78 modules pass, `test_engines_upgrade` fails as before this work.
- Extension: `tsc -p .` clean; 1,588 of 1,588 unit tests pass; `l10n.js --check` up to date.
- Review: the change set was reviewed by hand against the touched files only (the clone's diff also holds five earlier changes); no defect left open.

## Known limits

- The daemon releases by digest only; a step-down to a smaller model inside a job does not release held texts (the CLI run does).
- A held-only run with both gates builds the Ollama backend and reads the model list once per model with held texts; with Ollama stopped the digest is unknown and the texts stay held without a message saying the check could not be made.
- Write by Hand is not checked on screen in VS Code, and no real model answer has gone through it.
