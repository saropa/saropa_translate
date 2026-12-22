# Models tab: size rows, Downloaded grouping, visible fix for the slow-memory warning

Defect summary: a llama.cpp model with no size on the PC was grouped under Downloaded, and a size row's slow-memory warning hid its fix inside a tooltip, which breaks style guide 7.11 (every warning shows its fix visibly). A worse-than-default verdict warning could also appear with no next action at all.

## Scope

- Commit `ec63e141`: Downloaded grouping now requires at least one size on disk; size rows show the exact name with a quality suffix, a memory pill and one inline warning marker.
- Uncommitted follow-up in `dashboard/js/screens/tabs/benchmark.js`, `dashboard/strings/benchmark.en.json`, `extension/test/unit/benchmark.screen.test.ts`, `CHANGELOG.md`.

## Changes in the follow-up

- `smallerFix` draws a "Use a smaller size (<code>)" button in the size row. The target is the largest size after the slow one (sizes are listed best first) that is on this PC and whose memory need fits the free memory. The button reuses the `useSize` op. With no fitting size, including the smallest size, a plain sentence (`benchmark.size.no_smaller`) says what to do.
- The "Use a smaller size" target considers only sizes on this PC (`canUse`); a size not downloaded is never selected by it. The constraint is documented in the `smallerFix` comment and pinned by a test.
- When no size on this PC fits but a smaller not-downloaded size does, `smallerFix` draws "Download a smaller size (<code>, <GB> GB): it fits the free memory" for the largest such size. The button sends the existing per-size `download` op (`{ id }`, the same payload as the row's Download button); no backend change, and it never starts a download by itself. With nothing smaller fitting at all, the plain sentence stays. New string: `benchmark.size.download_smaller`.
- The warning tooltip keeps only the numbers; the "to fix it" wording was removed from `benchmark.size.slow_tip` and `benchmark.size.slow_tip_plain`.
- A yellow worse-than-default verdict with no tool-supplied next action now shows `benchmark.verdict.no_next`.
- New strings: `benchmark.size.smaller`, `benchmark.size.no_smaller`, `benchmark.verdict.no_next`.

## Review findings

- Defect fixed: the `no_next` sentence was drawn whenever the rating verdict was "fail", even when `verdictText` was empty and the warning itself was not drawn. It is now drawn only together with the verdict line (`level === "attention" && m.verdictText`).
- No missing why-comments found in the changed functions. All new l10n keys exist in `benchmark.en.json`.
- `benchmark.verdict.no_next` is pinned by a verdict-level test: shown for a failed rating with a verdict line and no next action; not shown with a next action, without a verdict line, or on a pass.
- `extension/test/unit/style.guards.test.ts` could not run: the `typescript` module is not installed in `extension/node_modules`, and `@types/node` is absent, so `npx tsc -p .` reports TS2688 (it still emitted the test output). Nothing was installed.

## Hardening

- Defect fixed: the "No smaller size on this PC fits the free memory" sentence of a non-chosen slow size had no refresh path, while the free-memory figure is a snapshot taken when the screen draws (also null when the tool gave none). Check Again now sits beside the sentence (existing `benchmark.action.check_again`, no new string).
- The free-memory read in `benchmarkModels.ts` `sizeRows` documents the snapshot behavior and the null case.
- New tests: a single-size model; the smallest of several sizes; unknown (null/undefined) free memory; unknown (null/undefined) need on smaller sizes; drawing never emits an op for the smaller-size fixes.

## Tests

- `benchmark.screen.test.js`: 47 of 47 pass (includes the smaller-size button, the on-this-PC-only constraint, the download-a-smaller-size button, the nothing-fits sentence and the `no_next` verdict test).
- `benchmark.tab.test.js`: 59 of 59 pass.
- `models.screen.test.js`: 15 of 15 pass.
- `style.guards.test.js`: 0 of 1, module `typescript` not found (environment).
- Test audit: other test files that mention the changed basenames (`engines.*`, `screens.collapsible`, `style.guards`) do not assert the changed strings.
- `scripts/build.py check`: PASS (syntax, US spelling, changelog, 8 static guards).

## Warnings on the Models tab and their visible fix

| Warning | Fix in the same card |
| --- | --- |
| Llama.cpp program needed | Program button (`programButton`) |
| Not enough free memory (model row) | Check Again |
| Not enough free disk space (model and size rows) | Open Engine button |
| Size not chosen, runs slower now | Use a smaller size (`<code>`) button, Download a smaller size (`<code>, <GB> GB`) button when only a not-downloaded size fits, or sentence "No smaller size on this PC fits..." with Check Again |
| Chosen size short of memory | Check Again |
| Models not checked as downloaded | Sentence with link to This PC > Engine, plus Check Again |
| Verdict worse than default | Next action from the tool, or the `no_next` sentence |
| Language approval pending | Open Languages button |
| Quick trial memory short | Check Again |
