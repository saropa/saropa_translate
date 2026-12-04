# BUG: Status bar "Recent checks" chart renders as a solid white block

**Status: Open**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-03
Area: Tooling
File: `extension/src/statusBar.ts` (line ~164, `sparkline`)
Locales: all
Severity: Low

---

## Summary

In the VS Code extension's status bar tooltip, the "Recent checks: {chart}" line shows eight
full-height blocks that merge into one solid white rectangle. The line should show a readable
trend, or not be shown when it has no shape to show.

Observed tooltip lines (owner's screenshot):

```
Saropa: checking
Checking
Click to open Overview.
Same as at the check before
Recent checks: ████████
Checked 9:27 PM
```

---

## Attribution Evidence

The code is in `extension/`, so the grep covers that directory instead of `scripts/`.

```bash
grep -rn "sparkline" extension/src extension/test
# extension/src/statusBar.ts:164:export function sparkline(counts: number[]): string {
# extension/src/statusBar.ts:172:  return counts.length < 2 ? "" : t("Recent checks: {chart}", { chart: sparkline(counts) });
# extension/test/unit/statusBar.test.ts:5:import { ..., sparkline, statusModel, Trend } from "../../src/statusBar";
# extension/test/unit/statusBar.test.ts:238:    assert.equal(sparkline([0, 7, 14]), "▁▅█");
# extension/test/unit/statusBar.test.ts:239:    assert.equal(sparkline([0, 0]), "▁▁");
```

---

## Reproducer

Output of the body of `sparkline` copied into a `node -e` one-liner (Node v25.2.1). No model
run, no test suite run. The table columns are replaced: the input is a list of problem counts.

| Counts (oldest first) | Produced | Expected |
|---|---|---|
| `[5,5,5,5,5,5,5,5]` | `████████` | A flat series that reads as a chart, or no chart line |
| `[1,1,1,1,1,1,1,1]` | `████████` | Same |
| `[1000,990,980,970,960,950,940,930]` | `████████` | A visible downward trend, or the numbers |
| `[100,93,100,93,100,93,100,93]` | `████████` | A visible difference between 100 and 93 |
| `[100,92,100,100,100,100,100,100]` | `█▇██████` | (shows where the first lower block starts) |
| `[0,0,0,0,0,0,0,0]` | `▁▁▁▁▁▁▁▁` | (readable) |

The stored counts behind the screenshot: unverified. The "Same as at the check before" line
shows that the latest change is 0; it says nothing about the six earlier counts.

---

## Root Cause

`sparkline` (`extension/src/statusBar.ts` lines 163-167) scales each count against the series
maximum, from zero:

```ts
const top = Math.max(1, ...counts);
return counts.map((c) => BARS[Math.round((c / top) * (BARS.length - 1))]).join("");
```

- `BARS` has eight levels, so a count gets `█` (index 7) whenever `c / top >= 6.5 / 7`
  (about 0.9286).
- Any series of equal non-zero counts therefore renders as all `█`, whatever the value
  (1 and 5000 look the same).
- A series whose counts all lie within about 7.1% of the maximum also renders as all `█`,
  so real changes of that size are not drawn.
- The characters are joined with no separator, and in the screenshot the eight full blocks
  form one rectangle with no visible bar boundaries.

`Trend.observe` (lines 210-227) keeps the last `HISTORY` (8) counts, one per new check time,
and `chartLine` (lines 170-173) draws them whenever there are at least two. Neither one skips
a flat series.

The comment on line 163 states the intent of zero-based scaling: "so a small change does not
look like a cliff". The all-full output is the other side of that choice.

Test coverage (`extension/test/unit/statusBar.test.ts` lines 231-240): `sparkline` is asserted
for `[0, 7, 14]` and `[0, 0]` only. No assertion covers equal non-zero counts or counts close
to the maximum. The "keeps the last eight counts" test checks the stored history of 3 to 10,
not its drawing.

---

## Suggested Fix

- In `chartLine`, return `""` when all counts are equal; the trend line already says "Same as
  at the check before" for the latest pair.
- For unequal counts that still collapse to one level, either scale between the series minimum
  and maximum with a floor on the range (so a change of 1 in 1000 stays small), or replace the
  chart with text such as first and latest count.
- Keep the full block out of the scale (use `▁` to `▇`) so adjacent top bars do not fill the
  whole line height.
- Add assertions for `[5,5,5]`, a near-maximum series, and the tooltip for a flat history.

---

## Changes Made

None.

---

## Tests Added

None.

---

## Commits

None.

---

## Environment

- saropa_translate commit: `baf3fa79`
- Python version: not involved (TypeScript extension code)
- Ollama version / model tag (if relevant): not involved
- Consumer project and target path (if relevant): unverified
