# Contributing

Adapted from the saropa_lints `CONTRIBUTING.md`; the Dart rule-authoring sections do
not apply here.

## Hard rules

1. **No translation, model run, model pull or download without the owner's explicit
   "run it" for that run.** The code enforces it: such actions need
   `SAROPA_TRANSLATE_OWNER_GO=run-it` set for that one run.
2. **Never run translation tests without cache isolation.** Every test file under
   `scripts/.shared/i18n/tests/` imports `_isolation` before any pipeline module.
   A new test must do the same. Run tests through `scripts/test.py`.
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
single `## Unreleased` changelog section.

## Layout

- `scripts/`: entry points only.
- `scripts/.shared/`: library modules (Saropa `.shared` convention). The folder is put
  on `sys.path`; modules import flat.
- `scripts/.shared/i18n/`: the translation pipeline ported from saropa_lints.
  `target_paths.py` owns every location and gate.
- `docs/PROVENANCE.md`: source of every copied file.

## Checks

```bash
py -3 scripts/check.py     # parse, US spelling, changelog
py -3 scripts/test.py      # unit tests with cache isolation
```

## Code

- Comment every function, conditional and fix with the reason.
- American English. Python for durable scripts.
- Add the change to the single `## Unreleased` section of `CHANGELOG.md`.

## Commits

`type: description` (feat, fix, refactor, docs, test, chore, perf, style) with a body.
No Co-Authored-By, no AI attribution, no emojis. Stage by explicit path.

## License

MIT, see [LICENSE](LICENSE).
