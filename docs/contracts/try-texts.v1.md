# `try-texts.v1`

The result of `translate.py try <project> --json` (`scripts/.shared/hub/cli/try.py`). The "Try {count} Texts" card reads it.

```jsonc
{
  "schema": "try-texts.v1",
  "project": "my_app",
  "per_language": 5,
  "at": "2026-12-22T14:03:00+01:00",
  "stopped": false,
  "final": true,
  "summary": "Translation works for all 9 languages. Meaning is not judged.",
  "languages": [{
    "locale": "de", "name": "German",
    "verdict": "works|problems|does_not_work|not_tested",
    "reason": null,          // no_model, not_downloaded, load_failed, server_down, stopped, timed_out,
                             // made_by_rules, no_texts, file_unreadable, bad_english, error
    "detail": null,          // the failure's own line, or the unreadable file
    "passed": 5, "tried": 5, "planned": 5,
    "model": "qwen3.5:9b",
    "rating": 8.4,           // out of 10 for this model and language, or null (no rating measured)
    "items": [{"key": "save", "english": "Save", "value": "Speichern", "passed": true}]
  }]
}
```

- With `--partial` each line of stdout is a whole document; lines with `final: false` carry the `items` of the finished languages, and a language not yet finished reads `not_tested` / `stopped`. The last line is the newest.
- `texts_omitted: true`: the result (or the output so far) was too large for the helper to keep, so every `items` is empty.
- A refused go-ahead prints `{"schema": "try-texts.v1", "code": "no_go_ahead", "summary": "..."}` with exit 7.
- English and answers are cut at 200 characters.
