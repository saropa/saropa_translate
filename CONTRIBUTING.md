# Contributing

Adapted from the saropa_lints `CONTRIBUTING.md`; the Dart rule-authoring sections do
not apply here.

## Hard rules

1. **No translation, model run, model pull or download without the owner's explicit
   "run it" for that run.** The code enforces it: such actions need
   `SAROPA_TRANSLATE_OWNER_GO=run-it` set for that one run.
2. **Never run translation tests without cache isolation.** Every test file under
   `scripts/.shared/i18n/tests/` imports `_isolation` before any pipeline module.
   A new test must do the same. Run tests through `scripts/build.py test`.
3. **Other projects are edited only after the owner approves that project's
   migration.** The one exception is the bug stub in a project's `bugs/`
   (`bugs/ISSUE_REPORT_GUIDE.md`). saropa_lints is read-only;
   `target_paths.is_protected` refuses it as a target or output.

## Setup

```bash
git config core.hooksPath .githooks
```

The hooks reject AI attribution trailers, block force-added AI-agent material
(`.claude/`, `CLAUDE*.md`, handovers, `research/`), enforce US English spelling and a
single open changelog section
(`## [X.Y.Z] - Unreleased`).

## Layout

- `scripts/`: three entry points and a README only: `translate.py` (translation tools),
  `build.py` (checks and tests) and `publish.py` (extension release).
- `scripts/.shared/`: library modules (Saropa `.shared` convention). The folder is put
  on `sys.path`; modules import flat.
- `scripts/.shared/commands/`: command files (`cmd_<command>.py`) run by the entry points;
  `scripts/.shared/hooks/`: git hook helpers.
- `scripts/.shared/i18n/`: the translation pipeline ported from saropa_lints.
  `target_paths.py` owns every location and gate.
- `docs/PROVENANCE.md`: source of every copied file.

## Checks

```bash
py -3 scripts/build.py           # full build: checks, then tests (menu on a console)
py -3 scripts/build.py check     # parse, US spelling, changelog
py -3 scripts/build.py test      # unit tests with cache isolation
py -3 scripts/translate.py       # numbered menu of the translation tools
```

## Code

- Comment every function, conditional and fix with the reason.
- American English. Python for durable scripts.
- Add the change to the single Unreleased section of the root `CHANGELOG.md`, the only changelog
  edited by hand. `extension/CHANGELOG.md` is a generated, git-ignored copy; never edit it.

## Commits

`type: description` (feat, fix, refactor, docs, test, chore, perf, style) with a body.
No Co-Authored-By, no AI attribution, no emojis. Stage by explicit path.

## License

MIT, see [LICENSE](LICENSE).
