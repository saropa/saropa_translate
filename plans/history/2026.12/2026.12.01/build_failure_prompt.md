# build.py: Ignore, Retry or Abort on every failed step

Source: `docs/analysis/2026.12.01_entry_script_dead_ends.md`, build.py section.

## Changes

- `scripts/build.py`: on a console each failed step asks `[I]gnore [R]etry [A]bort` through
  `publish_console.ask_failure` (no default; end of input and Ctrl+C mean Abort). Retry reruns the
  step's child process. Ignore runs the next step, lists the step under "ignored failures" and keeps
  that step's exit code. Abort stops and marks the remaining steps NOT RUN. Without a console, with
  `CI` set, or with the new `--no-prompt` flag, nothing is asked and the build stops at the first
  failure with the same exit codes as before. Step lines show N of M, percent done, 12-hour start
  time and elapsed time, in color (plain under `NO_COLOR` or a pipe). The menu asks again after a
  wrong number, an unclosed quote or an unknown suite name.
- Skipped parts: `build.py` gives each step a notes file (`SAROPA_BUILD_NOTES`,
  `entry_console.add_build_note`). `cmd_test.py` records a skipped `extension` suite there, so the
  build reports `PASS, 1 SKIPPED (...)` and `PASSED WITH SKIPS`, never plain PASS.
- `cmd_test.py`: progress line per suite (percent, start time, elapsed) and a closing colored list of
  every suite with the failed and skipped ones named.
- `cmd_check.py`: per-check progress and a colored PASS or FAIL line per check, then a closing line
  that names the failed checks.
- `us_spelling.py`: the escape codes now follow `i18n/term_color` (`NO_COLOR`, terminal only).
- `cmd_package.py`: the shared once-a-second timer runs during the captured `.vsix` install (up to
  300 s) and the wait for the packaged extension to start (up to 240 s).
- Package safety: `build.py` never moves or writes a `.vsix`; `cmd_package.py` still deletes a
  refused file and moves only a file that passed every check, so an ignored package failure leaves
  nothing in the project root.

## Tests

`test_entry_dispatch.py` (52), `test_screens_cmd.py` (15), `test_cmd_test_npm.py` (6),
`test_us_spelling.py` (24), `test_check_console.py` (1), `test_package_check.py` (35): all pass
(one skip, Windows-only splitting rule elsewhere in the file). New cases cover retry, ignore,
abort, a typo and end of input at the prompt, the no-console stop, `--no-prompt` and `CI`, the notes
file, the skipped-suite status, menu typos, and a real child with a closed stdin that fails a step
without asking. `test_check_console.py` now closes stdin so a failed check could not ask a hidden
question while its output is captured.

## Open

- `publish_flow.run_build` runs `build.py` with the console inherited and does not pass
  `--no-prompt`, so a failed build step under `publish.py` asks in the child and then again in
  `publish.py`. Adding `"--no-prompt"` to that command line removes the double question.
- `publish_console.Run` prints a fixed `[publish]` tag, so `build.py` has its own step and summary
  printers; a tag parameter on `Run` would let both share one.
- `cmd_screens.py`: a retry takes every screenshot again; finished shots are not resumed.
- Unverified: an interactive run on a real console (colors, prompt) and a run on macOS or Linux.
