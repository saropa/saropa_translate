# `jobs.v2` and `job.v2`

The background helper's status document (`GET /api/status`, `status.json`; `daemon/status.py`) and the job record
it queues (`daemon/schema.py`), from `plans/history/2026.12/2026.12.13/activity_page_and_queue.md` section 5.2. One queue holds every kind of
work, so a job names its kind, and progress is worked out once in Python for every reader (the extension, the
browser dashboard, the CLI).

Readers accept `jobs.v1` and `jobs.v2`: every v2 field is additive, so an older helper's document still reads.

## Job record `job.v2`

The `job.v1` fields (`job_id`, `created_at`, `owner`, `scope`, `priority`, `window`, `limits`, `expires_at`,
`origin`), plus:

| Field | Type | Meaning |
|---|---|---|
| `kind` | string | `strings` (the helper's in-process worker), `translate`, `redo`, `compare`, `speed_test`, `trial`, `meaning_check`, `download_model`, `remove_model`, `install_engine`, `after_run`, `commit`, `change` (a click that writes project files without a model; its child gets no go-ahead), `adapt` (regional texts adapted by the model) |
| `label` | string or null | Plain words naming the job (display only, at most 200 characters) |
| `command` | object or null | `{script, args}` for every kind but `strings`: `script` is `translate` (scripts/translate.py, the only script a job may run), `args` 1 to 200 arguments without control characters, passed as argv, never through a shell |
| `consent` | object or null | The go-ahead: `{by, surface, at}`; `by` is `click` (dashboard, extension), `terminal` (cli), `schedule` (any owner surface) or `agent` (mcp), and `surface` must equal the owner record's. A `jobs.queue_job` records `click` by default; it may ask for `schedule` (a step the owner set to run by itself, such as the steps after translation), whose child gets no owner go-ahead. A `strings` job stores no `consent`; its status row reports `{by, at}` from its owner or agent record (`schedule` for the idle switch). Null: a child job waits for the owner's Allow This Run |
| `log` | string or null | The job's dated log (`log_layout.py`) |
| `result` | object or null | What the ended job did (verdict, counts, next action, backup id for Undo This Run). The counts (`written`, `held`, `failed`, `words`, `languages`, the `run_tally` causes) cover every part of a paused and resumed job |
| `chain` | string or null | The id of the job this one follows (an after-run step behind its translation) |
| `run_order` | number or null | Additive. A waiting row's place in the order jobs will really run: queued places are rearranged so clicks that pass a blocked head come first and jobs waiting out a back-off last; a paused row keeps its place. Null for a running or ended job; an older helper omits it |
| `goes_ahead` | boolean | Additive. True for a click that runs before a job which cannot start yet |
| `run_now_helps` | boolean or null | Additive. False where the row's wait cannot be skipped by `jobs.run_now`; null where not judged |
| `reason_text` | string or null | Additive. Why a queued job is not running, in plain words with the numbers ("Waiting for memory: 7.99 GB free, needs 8.0 GB"); for a job paused by the helper's stop, why the whole line is stopped, which job holds it and what Resume Line will start. Null when nothing waits; an older helper omits it |

A `job.v1` record reads as kind `strings`; a `kind` field on a v1 record is ignored. For a kind other than
`strings`, `scope.project` may be null (tool-wide work such as a download), `scope.locales` may be empty, and
`levels` and `keys` are unused. The helper still writes `job.v1` for kind `strings`, so a journal stays readable by
an older helper until another kind is queued.

`result` rides on the final `job_state` journal record; progress is never journaled.

## Status document `jobs.v2`

`schema` is `"jobs.v2"`; `generated_at`, `daemon` and `alerts` are as in `jobs.v1` (`extension/src/types.ts`).
Each job row keeps every `jobs.v1` field and adds:

| Field | Type | Meaning |
|---|---|---|
| `kind` | string | The job's kind (`strings` for a v1 record) |
| `label` | string or null | As in the record |
| `consent` | object or null | `{by, at}` of the go-ahead |
| `chain` | string or null | As in the record |
| `result` | object or null | As above, once the job ended |
| `progress` | object | `{done, total, item, pace}`. `strings`: texts finished of the job's count, `item` `{locale, key}` of the text in work. Other kinds: what the child reported (Contract C-A). `pace` is `{per_minute, ends_at}` only while running, after 3 items and 10 seconds (style guide 6.2), else null |

`position` is the job's place in the line (0 is next); ended jobs carry 0.

## Actions (`POST /api/action`)

| Kind | Fields | What it does |
|---|---|---|
| `jobs.queue_job` | `job_kind`, `command`; optional `project`, `locales`, `label`, `chain`, `priority` | Queues a `job.v2` job of a kind that runs a child. The request's click is its go-ahead (`consent.by` `click`); a request never carries its own owner record or consent. Answer: `{job_id, state, position}` |
| `jobs.pause` | `job_id`; optional `after_language` (boolean) | Pause; with `after_language` a running translation finishes the language under way first (reason `after_language`) |
| `jobs.kill` | `job_id` | Force Stop: only for a running job (anything else is refused). Ends that job's process tree at once (no clean point is waited for; other jobs are untouched) and leaves the job paused with reason `force_stopped`, so `jobs.resume` continues it. Finished texts stay finished; the text in flight is lost and done again on resume. Answer: `{job_id, state}`. An older helper refuses the kind as unknown |
| `jobs.resume_line` | none | Resume Line: every job paused because the helper stopped under it (reason `helper_closed`) waits in its place again. Answer: `{resumed: [job_id]}` |

## Waiting reasons added

`daemon.reason` `line_held` (jobs that were running when the helper stopped wait, with the whole line, for Resume
Line) and `consent` (the next job has no go-ahead yet: Allow This Run).
