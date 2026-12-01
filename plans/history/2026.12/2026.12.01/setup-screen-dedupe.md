# Setup screen: repeated text removed

The Setup (Engines) screen stated the same fact more than once: the header verdict beside its status pill, the model tag beside the model name, the upgrade sentence beside the upgrade action, an OK pill beside a finished run's own status border, and the log path beside the Open Log button. Each fact now appears once per card, and the shared run bar in `frame.js` drops its duplicate OK pill and printed log path for every tab.

## Changes per file

- `dashboard/js/screens/frame.js`: ended runs draw no status pill; a clean finish without its own summary hides the label; the log path line is never printed (Open Log stays). Failures, stops and runs with a summary keep their text.
- `dashboard/js/screens/tabs/engines.js`: the header pill carries the verdict word and the heading is "Setup steps"; the raw model tag is hidden when the heading names the model.
- `dashboard/strings/engines.en.json`: `old_detail` emptied, "Show the Suggestion" becomes "Show", Files detail "Source language X; N languages.", Ready detail "Run > Translate starts a translation."
- `extension/test/unit/screens.kit.test.ts`: run-log assertion pins the hidden path line.
- `extension/test/unit/engines.screen.test.ts`: model card pins size shown and raw tag absent.
- `CHANGELOG.md`: one bullet under the open section's Updated group.

## Review findings

- No removed key: all keys remain, only values changed; no other locale files exist in `dashboard/strings/`; the l10n bundle is generated from `src/` only.
- `kit.run.log_label` is still used by `kit.js` and `translate.js`.
- No defects found.

## Tests run

`npx tsc -p .` (clean), then `node --test` on engines.screen, screens.kit, settings.tab, reports.tab, benchmark.tab: 228 pass, 0 fail. `node tools/l10n.js --check`: up to date.

## Unverified

- Visual rendering of the run bar on non-Setup tabs (no browser check).
- Empty `old_detail` rendering relies on the existing empty-detail skip in `detailLine`; no dedicated test.

## Follow-up

- `dashboard/strings/engines.en.json`: `engines.node.files.found_detail` split into `.one` and `.other` ("1 language" / "N languages"); `engines.js` `detailLine` selects the form through `kit.tp` for that node only.
- `dashboard/strings/kit.en.json` and `dashboard/js/screens/frame.js`: a clean finish without a summary shows "Done in 0:12" (or "Done" with no start time) in the run label; the separate Elapsed text is hidden for that case so the time appears once. Failures, stops and runs with a summary are unchanged.
- Tests added: Files sentence for 1 and 8 languages and the empty `old_detail` skip (`engines.screen.test.ts`); clean finish with and without a start time (`screens.kit.test.ts`).
- Per-card "last checked" time: not added. The Engines flow card already shows "Checked ..." from `view.checkedAt` and the header shows the same time; the node view models carry no per-card timestamp, so the feature has no data source.
- Tests run: `npx tsc -p .` clean; `node --test` on engines.screen, screens.kit, settings.tab: 186 pass, 0 fail.
- Unverified: visual rendering in a browser.

## Follow-up 2

- Per-card check time added. `extension/src/screens/tabs/engines.ts`: `FlowNode.checkedAt` is stamped in `buildView` from the check each step reads (Ollama and Model from the engine check, Files from the project check, Ready none); a failed check stamps its last-good time. No new polling or background work.
- `dashboard/js/screens/tabs/engines.js`: `staleLine` draws "Checked 2 min ago" on a card only when its time is older than the header's `view.checkedAt`. Equal, newer, missing or unreadable times draw nothing, so the fact is never shown twice.
- No new strings: the existing `kit.header.checked` template and `kit.relTime` are reused; the plural forms come from `kit.time.min` and `kit.time.hour`.
- Tests added in `engines.screen.test.ts`: older card shows the line; equal card shows none; missing time shows none.
- Unverified: visual rendering in a browser.

## Follow-up 3

- Review of the per-step time found three defects, all fixed. (1) A failed check showed its last-good time as "Checked N min ago", which read as a passed check: `FlowNode.checkFailed` is set from the source result and the line then reads "Last successful check N min ago" (`engines.node.last_good`); the failure card and the chart's failed status are unchanged. (2) Header and card times under one minute apart (clock skew, one refresh stamped twice) produced a spurious line: `STALE_MIN_MS` (60 s) in `engines.js` now suppresses it, and a card time newer than the header also draws nothing. (3) Unreadable or missing times were already skipped; a test now covers an unparseable string. Ready carries no time by design and is covered by a test.
- Recheck button added: `FlowNode.recheckCard` (op `recheckCard`, arg `kind` of `engines` or `project`) renders beside the stale line only. The handler in `engines.ts` whitelists the kind and calls `ctx.requestCheck`, the same read-only scheduler check that runs automatically; it starts no script, online lookup, download, Ollama or translation. The existing `recheck` op was not reused because it runs an online version lookup. The button uses the kit's busy spinner; the redraw with the new time (or the failure card) clears the line. Strings `engines.action.recheck_card` and `engines.node.last_good` in `engines.en.json`.
- Tests added: `engines.screen.test.ts` (skew, future time, unreadable time, failed wording, button only on stale cards, click posts `recheckCard`, none on fresh, missing-time or Ready cards); `engines.controller.test.ts` (steps carry their check time, failed engine check stamps last-good time with the flag, `recheckCard` requests only the named check and runs no script).
- Clean rebuild: `extension/out` deleted, `npx tsc -p .`, then `node --test` on engines.screen, screens.kit, reports.tab, settings.tab: 251 pass, 0 fail; engines.controller: 66 pass, 0 fail. `node tools/l10n.js --check`: up to date.
- Unverified: visual rendering in a browser; the button spinner clearing on a check that fails with no redraw.
