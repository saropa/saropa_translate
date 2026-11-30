# Code review of six commits

Snapshot, 2026-11-29. Read-only review of 5bb9c92, 7215487, 8bc18a6, fad7f6f, 83e934a and 3815acf as on `origin/main`.

Result: no real bugs or security holes found.

| Commit | Subject | Result |
|---|---|---|
| fad7f6f | Extension runs Python from a configured checkout | None found. `repoPath`, `pythonPath` and `dataPath` are machine-scoped; Python runs through `execFile` with an argument array and no shell; the owner go-ahead variable is removed from its environment; workspace folders are not used automatically; restricted-mode support is not declared. |
| 3815acf | Web view color, motion and job progress | None found. Report and project text reaches the page only through `textContent` or text nodes; no HTML parsing or `eval`; the content security policy was unchanged; the static report escapes closing tags. |
| 7215487 | Reordered ICU blocks | None found. Renamed, retyped, missing or extra blocks are still reported. Swapping two blocks with the same argument and type can only over-report. |
| 8bc18a6 | Plural forms | None found. Missing required forms are hard in the benchmark checker, matching the hub validator; the softer extra-form verdict covers only real category names. |
| 5bb9c92 | Benchmark false positives | None found. Unparsed or renamed ICU blocks still produce a hard finding. |
| 83e934a | Icon | None found. |

## Hardening note raised

The checkout-folder picker preselected an open workspace folder holding the two marker files without saying that Python from it would run. The sidebar work (1612577) was told to state this in the picker and confirmation.

## Unverified

- No tests were run by the review.
- Code added after these six commits was not reviewed.
