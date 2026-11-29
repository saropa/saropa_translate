# scripts/ root reduced to build.py and translate.py

The `scripts/` root held about 15 separate entry scripts (checks, tests, validators, engine status,
models, storage profiling, benchmark, keys, PC profile, the WS07 hub CLI), each with its own path
setup and usage text, and the planned `scripts/saropa_translate.py` would have added another. The
root now holds `build.py` (repo checks and tests), `translate.py` (every translation tool as a
subcommand) and `README.md`. The completion review found five defects in that layout. They were
fixed, then hardened, and the menu gained group headings.

## Scope

Commits `218a727` (consolidation), `6d0204a` (`pc_profile` and `setup` rows, owner ruling R3),
`f3681ae` (changelog wording), the layout adaptations in merges `86cb474` and `d4c2cb8`, and the
conflict resolutions in merges `d6246ba`, `1163e32`, `0ab99c0`, `8334eda` and `2806476`, plus the
review fixes recorded here. Workstream code brought in by those merges is not part of this record.

## What the layout is

- `scripts/translate.py`: a `GROUPS` table (heading per group) and a `COMMANDS` table (name, kind,
  target, summary, gate, group, aliases) are the one source for the menu, the usage text and the
  dispatcher. Kinds: `file` (runs `scripts/.shared/commands/cmd_<name>.py` as `__main__`), `i18n`
  (`launch.run_i18n`), `models`, `storage`, and `hub` (`hub.cli.main`, with
  `--settings-dir`/`--ui-locale` moved in front of the subcommand by `hub_argv`). No command on a
  console opens a numbered menu; no console prints usage and exits 2 (owner ruling R3). The entry
  point sets no environment variable and relaxes no gate.
- `scripts/build.py`: modes `full` (check, then test), `check`, `test [suite ...]`; each step runs
  in a child with `-B`; a full build stops at the first failure and prints a summary. Exit codes 0,
  1 (checks), 2 (usage, an unknown suite included), 3 (tests). No arguments and no console runs the
  full build.
- `scripts/.shared/entry_console.py`: console detection (`GetConsoleMode` on Windows, so `NUL` is not
  a console) and menu argument splitting, shared by both entry points.
- `scripts/.shared/suite_table.py`: the test suite table, data only, read by `cmd_test.py` and
  `build.py`.
- The `cmd_` prefix on command files keeps `scripts/.shared/commands/` from shadowing library
  modules (`verify_locales`, the stdlib `test` package) if that folder ever lands on `sys.path`.

## Defects found in review and fixed

1. **Key shown by the menu echo.** The `translate.py` menu printed `Running: translate.py <cmd>
   <typed arguments>` verbatim, so a key typed into the `keys` arguments was printed in the clear,
   although `cmd_keys.py` refuses such an argument without repeating it (R26, P2). A first fix
   redacted key-shaped tokens and quoted the echo for pasting; it still let a short or unusual key
   through, and pasting depended on the shell (PowerShell expands `$` and backticks). Final design:
   `echo_line` prints the command name and the number of arguments, never their text, for every
   row; an unclosed-quote error does not repeat the typed line either. The cost: the menu no longer
   prints a line to paste for a repeat run (`build.py`'s menu still does; its arguments are only
   mode and suite names).
2. **`setup --settings-dir` ignored.** After `setup` became a `hub.cli` subcommand, the dispatcher's
   `--settings-dir` was parsed but setup reads only `--root`; checks read, and a confirmed fix wrote
   its C15 change request into, the default per-user hub folder. `hub.cli.fill_hub_root` now copies
   `--settings-dir` into the option a subcommand names in `HUB_ROOT_DEST` (setup: `root`) when that
   option is not given; an explicit `--root` wins. Done in the dispatcher so a new subcommand cannot
   forget it.
3. **Dashboard hint named a removed file.** `dashboard/strings.en.json` `pc.empty` told the user to
   run `scripts/pc_profile.py --write`; it now names `scripts/translate.py pc_profile --write`,
   matching `setup.cli.no_profile`.
4. **Mistyped suite reported as failing tests.** `build.py full hubb` ran every check, then the test
   runner's usage exit 2 became build exit 3. Suite names are now checked before any step (exit 2),
   from the command line and the menu. The suite table moved from `cmd_test.py` into
   `suite_table.py`, so `build.py` lists and checks the names without loading the runner, and help
   and the menu show the `daemon` suite the hand-typed list had missed.
5. **Quoted option values split on Windows.** Non-POSIX `shlex` split `--out="D:\my run"` into two
   arguments with the quotes kept. `split_args` now uses POSIX quote rules with the escape character
   turned off, so backslashes survive, a quoted value inside an argument stays one argument, and
   `"D:\tmp\"` keeps its closing quote. Behavior that follows from this and is now pinned by tests:
   `""` is an empty argument, `#` is data, quotes of either kind group words, `\` alone and UNC paths
   are kept, and an unclosed quote of either kind raises `ValueError`. Off Windows, normal shell
   rules apply (backslash escapes).

Smaller corrections: the `pc_profile` row comment sat above the `daemon` row after a merge; the
`hub_argv` comment about a trailing `--settings-dir` without a value now says what argparse reports
(unrecognized argument) and why the option is not moved in front (the subcommand name would be read
as its value); `scripts/README.md` gained the `levels`, `catalog_check`, `set`, `projects` and
`variants` rows, the full `hub/cli/` module list and the `daemon` suite; the `cmd_test.py` usage lists
`daemon`; WS01's remaining owner step names `py -3 scripts/build.py check`.

## Hardening guards

- `test_cli_dispatch.HubRootGuardTests`: walks every hub subparser (nested ones included) and fails
  when a subcommand has an option whose dest is in `hub.cli.ROOT_STYLE_DESTS` (`root`, `hub`,
  `hub_root`, `hub_dir`, `hub_folder`, `home`, `settings_root`) without naming it in `HUB_ROOT_DEST`;
  a second test checks the fill through `hub.cli.main`. Limit: it matches by dest name only.
- `test_entry_dispatch.ReadmeTableTests`: the `scripts/README.md` translate.py section must have one
  `###` heading per group, in `GROUPS` order, each holding that group's commands in `COMMANDS` order.

## Menu groups

The `translate.py` menu and `--help` list commands under headings: Checks, Engines and models,
Benchmarks, Keys and setup, Projects and audits, Translation and writes, Hub settings and daemon.
Each row names one group, the table keeps each group's rows together in `GROUPS` order, and a menu
number is the row's position in `COMMANDS`, so numbers run 1 to N down the screen and a name or
alias picks a row as before. The rows were reordered into groups, so a number remembered from the
earlier menu can now pick a different command. Tests: every command in exactly one known group,
no empty group, contiguous groups, headings in `--help` and the menu, pick by name and by alias.

Not fixed: merge `0ab99c0` carries the default subject "Merge remote-tracking branch 'origin/main'
into tmp/st-merge" with no body, against the repo's `type: description` commit rule; history is not
rewritten. Entry-point console text (menu prompts, headings, `build.py` messages) is plain English,
not routed through the hub l10n catalog, as before this work.

## Tests

`scripts/.shared/tests/test_entry_dispatch.py`: the echo shows no argument text for `keys` and for
other rows (a provider-shaped and a short fake key), the bare echo with no arguments, an unreadable
argument line not repeated; groups (above); README table; an unknown suite exits 2 with no step run
(command line and menu); help names every `suite_table.SUITES` entry; splitter edge cases on every
platform plus Windows backslash cases and the POSIX escape case. `scripts/.shared/hub/tests/
test_cli_dispatch.py`: the hub-root guard and fill.

Evidence (Windows, Python 3.14, `D:\Tools\Python\Python314\python.exe`): `test_entry_dispatch` 40 ran
OK (1 skipped: the POSIX-only case); `test_setup_cli` and `test_cli_dispatch` 24 ran OK.

`py -3 scripts/build.py full` exit 0 in 45.0 s: check PASS; tests tooling 66 (1 skipped), i18n 281
(5 skipped), bench 68, hub 1221 (3 skipped), models 67, daemon 161 (2 skipped), 0 failures.

## Open

- Owner check on a real Windows console: both menus (number, name, alias, blank, `q`, Ctrl+Z), the
  headings, and `translate.py setup check --settings-dir DIR` against a scratch hub folder.
- The hub-root guard recognizes root options by dest name only; a hub-root option under another
  name would pass it.
