# Sidebar Translate section order

The sidebar's Translate section listed Activity before Translate, while the Translate screen orders its tabs Translate, Activity, Review, Commit, Website. Commit 5b28f6d4 sorts the sidebar rows by `protocol.SECTION_TABS`, so one source defines the order on both surfaces.

## Scope

B (extension). Files: `extension/src/sidebarModel.ts` (`sections()` sorts each section's entries by `SECTION_TABS` rank; an unlisted tab sorts last, stable), `extension/src/sidebar.ts` (comment), `extension/test/unit/sidebar.test.ts`, `docs/UI_STYLE_GUIDE.md` (rule 2.1 and the Activity entry wording), `CHANGELOG.md` (Internal).

## Review

- Correctness: the sort is stable and non-mutating (copies `entries`). Consumers of `sections()` (`sidebar.ts` view lookup by `view`/`id`, `extension.ts` quick pick) do not depend on row index. No defect found.
- Architecture: `SECTION_TABS` is the single source of tab order; the hard-coded order in `sections()` is now only a fallback. Compliant.
- Performance: sorts five rows or fewer per section on each call; negligible.

## Test audit

- Covering file: `extension/test/unit/sidebar.test.ts`. The new test "every sidebar section lists its rows in the screen's tab order" and the updated label-order assertion pass.
- One assertion unrelated to the order change failed: the `showRunning` source match used `\n` and never matched CRLF line ends in a Windows checkout of `extension.ts`. Fixed with `\r?\n` and a comment.
- Run: `npx tsc -p .` then `node --test out/test/unit/sidebar.test.js`: 49 pass, 0 fail. `tsc` reports one error in `src/screens/tabs/logs.ts` (file outside this change); it still emits and the sidebar tests run.

## Warnings on the touched sidebar and Translate rows (rule 7.11)

- Blocked Translate row (first step in two to four words, e.g. "Start Ollama first"): fix is the click, which opens the home where the fix button sits; the tooltip carries the full sentence. Has its fix.
- Activity row spinner, Projects count, Commit count, Check problem badge: plain information, not warnings. No fix needed.
- Warnings without a fix: none.

## Outcome

Order matches on both surfaces and a test holds every section to `SECTION_TABS`. No open items.
