# Store rating request in the VS Code extension

The Saropa Translate extension had no rating request, so nothing invited a user to rate or review
it after real use. The objective was a non-modal request after successful runs, with a way to
postpone it or end it for good.

Proposal: `bugs/proposal_extension_rating_prompt.md` (status In Progress; release held).

## Behavior

- The request is due after 2 counted uses. A use is a run from a screen that ends with
  `phase === "done"`. Failed and stopped runs, automatic checks and runs the extension starts by
  itself do not count.
- The notification offers `Rate on Marketplace`, `Rate on Open VSX`, `Not now` and
  `Don’t ask again`, with links to the store page and the issues page.
- `Not now`, or closing the notification, brings it back 10 counted uses later, with no limit.
- The other three buttons end it for good. The two rate buttons also open the review page.
- If the page does not open, a message offers `Copy link`, followed by a confirmation.
- A second use arriving while the notification is open does not stack another one.
- Errors in the request are logged and do not change the run's result.

## Changes

| File | Change |
|---|---|
| `extension/src/ratePrompt.ts` (new) | Rules, URLs, stored keys and wording; no `vscode` import |
| `extension/src/extension.ts` | Creates the request and passes every run change to it |
| `extension/src/screens/protocol.ts` | `auto` on `RunState` |
| `extension/src/screens/runService.ts` | `auto` on the run request, copied to the run state; header comment updated |
| `extension/src/screens/tabs/review.ts` | The "Reading the backup" read is marked `auto` |
| `extension/test/unit/ratePrompt.test.ts` (new) | Tests of the request's rules |
| `extension/test/unit/review.controller.test.ts` | Checks which restore runs are marked `auto` |
| `extension/test/unit/screens.host.test.ts` | Checks that `auto` reaches every run state |
| `extension/test/unit/style.guards.test.ts` | Allows the exact opening "Finding Saropa Translate helpful?" |
| `extension/l10n/bundle.l10n.json` | Regenerated with the new strings |
| `extension/README.md` | Source table row for `ratePrompt.ts` |
| `extension/CHANGELOG.md`, `CHANGELOG.md` | Unreleased entries |
| `docs/UI_STYLE_GUIDE.md` | The rating request recorded as an accepted exception to the notification rule |
| `bugs/proposal_extension_rating_prompt.md` (new) | Proposal, decision and open checks |

The style guard exception is needed because "finding" is a banned word (style guide 3.3). Only the
exact opening is let through; the noun is still caught.

## Review fixes

- Runs the extension starts by itself are skipped; the backup read had counted as a use.
- A failed save of the final answer no longer stops the review page from opening.
- A failed clipboard write shows `The link could not be copied: {url}` instead of only logging.
- The publisher and extension name are defined once and the store URLs are built from them.

## Verification

- `npm run l10n` was run.
- `npm test`: 753 of 753 passed.
- Not tried in a running VS Code: the notification, its links and the browser opening.

## Release

Held until the Marketplace and Open VSX listings and a public issues page exist.

## Open items

- A click that starts several runs counts each of them, and preview runs count too, so one click
  can reach the threshold.
- The version lookup after an Ollama install or update, or after a model update download, also
  counts as a use.
- The encoding of the Marketplace review URL through `vscode.Uri.parse` is unchecked.
