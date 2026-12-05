# Progress lines (contract C-A), version 1

From a Python child to the extension, while it works.

## When

Only when the child's environment has `SAROPA_PROGRESS=json`. Any other value, or none, writes
nothing.

## Form

One line on **stderr** per update:

```
saropa-progress: {"v":1,"step":"read_locale","label":"Reading German","done":3,"total":8,"item":"de"}
```

The prefix is `saropa-progress: ` (with the one space). The rest of the line is one JSON object in
ASCII (non-ASCII characters are `\u` escapes), so it never contains a line break. Lines without the
prefix on stderr are ordinary text. The final result is the JSON document on stdout, not a line here.

## Fields

| Field | Type | Present | Meaning |
|---|---|---|---|
| `v` | integer | always | `1` |
| `step` | string | always | Stable id of the step for code; `""` when the command names none |
| `label` | string | always | Text to show, in the UI language |
| `done` | integer, 0 or more | only when known | Units finished |
| `total` | integer, 0 or more | only when known | Units in all. **Absent: the bar is indeterminate** |
| `item` | string | only when there is one | Current item (a language tag, a text ID) |
| `words` | integer, 0 or more | only when the command counts them (`run` step `translate`) | English words of the finished units, for words per minute |
| `languages` | integer, 1 or more | only on a translation run (`run` step `translate`) | Languages not finished yet, the one under way included; a screen offers Pause After This Language only above 1 |
| `key` | string | only on a translation run's line for a finished text (`run` and `redo run`, step `translate`) | The finished text's ID, for the run panel's current-text line (UX redesign W7) |
| `run` | string | only on a translation run that writes (`run` and `redo run`, not `--preview`) | The backup run id of this run or resumed part; Undo This Run restores every part named (`restore --run`, `redo restore --run`) |

No time or time estimate is sent: the screen works out speed and the expected end itself from `done`,
`total`, `words` and its own clock. `done` and `total` count the current step; a new `step` may
restart them. There is no "finished" line: the process exit ends progress.

## Refused model load

Written by `run` and `redo run` when a model is not loaded, one line per model tried:

```
saropa-refusal: {"v":1,"code":"vram","model":"qwen3.5:9b","need_bytes":7087696462,"free_bytes":7029653504,"card":"NVIDIA GeForce RTX 3070"}
```

| `code` | Meaning | Extra fields |
|---|---|---|
| `vram` | Too little free graphics memory | `need_bytes` (model plus spare), `free_bytes`, `card` |
| `vram_unknown` | Free graphics memory could not be read | none |
| `not_pulled` | The model is not downloaded | none |
| `not_resident` | Loaded partly on the CPU, then unloaded | none |
| `load_failed` | Ollama could not load it | none |

A `vram` line may also carry `apps` (`[{"name":"Firefox","bytes":609222656}]`, the apps the person can
close, largest first, enough to cover the shortfall) and `apps_enough` (false: closing apps cannot
cover it, `apps` is empty). Both are absent when per-app memory cannot be read.

A `not_resident` or `load_failed` line carries `"measured_dropped": true` when a measured loaded size
had admitted that load; the size is no longer used.

A reader ignores codes it does not know. Helper: `hub.cli._common.refusal(code, model, facts)`.

## Failure cause

Why a command failed, stopped, or ended well with nothing written. Written on **stderr**:

```
saropa-cause: {"v":1,"code":"file_unreadable","file":"l10n/app_de.arb","line":3,"detail":"invalid JSON"}
```

`v` and `code` are always present. Facts are present only when known: `detail` (one line of the error,
never a traceback), `file`, `line`, `module`, `model`, `need_bytes`, `free_bytes`, `card`, `written`,
`left`, `count`, `project`. The codes, triggers, words and fixes are listed in
`docs/analysis/run_failure_causes.md`; the list itself is `hub.causes.CODES`.

A command may send more than one line. The reader takes a refused load first, else the last line
whose code is not `unknown`. A line with an unknown code is worded from its `detail`. A successful
exit shows only `all_held`, `writes_refused`, `plural_number_held`, `none_included` and `none_registered`
(the last two: `scan` chose no project, so nothing was checked; the exit code stays 0). `plural_number_held` is sent only by a run
that finished well (or had nothing to send), and a failed exit never shows it as its cause, even when the tool
sent it. Helper: `hub.causes.report(code, **facts)`.

## Step ids

| Command | Steps, in order |
|---|---|
| `health` | `detect`, `read_source`, `read_locale`, `settings` (with `--doctor`), `unused` (the slowest, last before saving), `save` |
| `repair` | `read_locale`, `write` (with `--apply`) |
| `run`, `redo run` | `plan`, `translate` |
| `variants` | `plan`, `write` |
| `audit` | `read_locale` |
| `report` | `build` |
| `bench_run` | `load`, `compare` |
| `bench_report`, `bench_rescore`, `bench_blind_export` | `read`, `write` |
| `bench_speed` | `load`, then `speed` (texts done of total); `--report`: `read`, `write` |

A reader accepts step ids it does not know and shows the `label`.

## Python helper

`hub.cli._common.progress(label, done=None, total=None, item=None, step="")`. It never raises on a
closed stderr.

## Fixture

`progress.health.json`: a JSON list of lines as they appear on stderr, in order, including one
ordinary (non-progress) line and one indeterminate step.
