# Publish readiness survey

Snapshot, 2026-11-29. Read-only. Since this survey, the owner chose a private install file as the first build (R33), and `build.py package`, a checkout-folder setting and an icon were added (fad7f6f, 83e934a), and a sidebar (1612577). Several blockers below are therefore closed.

## What "publish" meant then

- No first build, MVP or first-release scope was defined in the files read. The hub plan was read in part.
- The only defined publication was a later phase (`plans/workstreams/ws19_public_release.md`, R23): repo public, added to saropa_suite, page on saropa.com, started only on the owner's word.
- No Marketplace, Open VSX, PyPI or GitHub release target was named. The repo was private, with no release and no tags.

## Blockers found, in dependency order

| # | Blocker | Who | State then |
|---|---|---|---|
| 1 | Choose the target and scope | owner | none |
| 2 | Uncommitted work in `scripts/.shared/hub/` | its session | present |
| 3 | A current full `build.py` pass | agent | recorded runs predated the merges |
| 4 | Windows and real-project checks in `bugs/human/` | owner | code built, live behavior unverified |
| 5 | Extension never compiled or installed in this checkout | agent or owner | source and unit tests existed |
| 6 | An installed VSIX did not carry the Python hub | owner decides, agent builds | no bundling or install path |
| 7 | VSIX packaging files and script | agent | missing |
| 8 | Store listing and screenshots | agent writes, owner approves | missing |
| 9 | Publish script and release versioning (CI declined) | agent | missing |
| 10 | Public release only: license and notices review, outside-user README, remove hard-coded paths, history scan | agent, owner approves | not started |
| 11 | Default model and placeholder mode wait on the benchmark | owner | harness built; no default model |

- Item 11 gates a release only if the first build translates with a default model.
- Translation memory: `tm/` held only `API.md`; the Dart service was not built.
- Stale status text in `README.md` and `plans/README.md` said built parts were not built.
- No `pyproject.toml` or `setup.py`.
- Present: root `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, issue templates, extension localization files.

## Owner-only actions

- Name the target and open the release phase.
- Run the `bugs/human/` checks.
- Say "run it" for model downloads, the benchmark and the pilot.
- Confirm access to the Marketplace publisher and its token.
- Approve the license text, README and listing; decide history-scan findings.
- Change repo visibility and approve the saropa_suite and saropa.com edits.

## Unverified

- Publisher account status.
- Whether translation memory or a translation default is required for a first release.
