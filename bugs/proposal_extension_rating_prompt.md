# PROPOSAL: The VS Code extension asks for a store rating

**Status: In Progress**

<!-- Status values: Open → Accepted → In Progress → Closed (or Declined) -->

Created: 2026-11-30
Type: Tooling

## Summary

Add a rating request to the Saropa Translate extension (`extension/`): a notification after
real use, with two rate buttons, Not now and Don’t ask again. Same behavior as the sibling
implementation in `d:\src\claude-chat-explorer\src\ratePrompt.ts` (wiring:
`ratePromptUi.ts` beside it). Both are read-only references.

## Motivation

Ratings and reviews help other developers find the extension. The extension has no rating
prompt or rating request (searched `extension/` for rating, store URL and button texts; the
matches elsewhere in the repo are translation data for other projects).

## Behavior

### Identity (from `extension/package.json` and `package.nls.json`)

| Item | Value |
|---|---|
| Display name | `Saropa Translate` (`%extension.displayName%`) |
| Publisher, name | `saropa`, `saropa-translate` |
| Listing | `https://marketplace.visualstudio.com/items?itemName=saropa.saropa-translate` |
| Marketplace review | `https://marketplace.visualstudio.com/items?itemName=saropa.saropa-translate&ssr=false#review-details` |
| Open VSX review | `https://open-vsx.org/extension/saropa/saropa-translate/reviews` |
| Issues | `https://github.com/saropa/saropa_translate/issues` |

`package.json` has no `bugs` field; the issues URL is `repository.url` without `.git`, plus
`/issues`.

### Wording

Message (one string; the two URLs are placeholders `{url}` and `{issuesUrl}`, filled with the
listing and issues URLs):

```
Finding Saropa Translate helpful? A quick rating or review helps other developers find it, and it really motivates the people building it. Every one counts! If it could be more helpful, please raise an issue report. [View the store page]({url}) · [Report an issue]({issuesUrl})
```

Buttons, in this order: `Rate on Marketplace`, `Rate on Open VSX`, `Not now`,
`Don’t ask again` (typographic apostrophe, U+2019).

Failure strings: `The review page could not be opened.` (button `Copy link`), then
`Review link copied.`, or, when the clipboard write fails, `The link could not be copied: {url}`
(`{url}` is the review page address).

### When it shows (the rule in the reference)

- A counter of distinct successful uses is kept in `globalState`.
- The prompt is due when `useCount >= 2 + deferrals * 10`. It is checked only right after a
  new use is counted.
- `Not now`, or closing the notification without a button: `useCount` is set back to the
  threshold just answered (`2 + deferrals * 10`, using the old `deferrals`), then `deferrals`
  goes up by 1. The next prompt is 10 new uses later. There is no limit on how many times it
  returns.
- `Rate on Marketplace`, `Rate on Open VSX` or `Don’t ask again`: `dismissed = true` is
  stored first, then the review page opens (`Don’t ask again` opens nothing). After that,
  nothing is counted or shown again.
- If the browser does not open (false or a throw): log the URL, show the failure message with
  `Copy link`, and confirm after copying.
- While one use is being processed or its notification is unanswered, further uses in that
  window are ignored (in-memory flag, released in `finally`).
- Before writing a `Not now` result: write nothing if `dismissed` is now true, or if the
  stored `deferrals` is already greater than `deferrals + 1`.
- A stored counter that is not a finite number reads as 0.
- The handler never throws or rejects; errors are logged. The caller does not await it.

No other safeguards: no cross-window markers, no date or clock handling, no setting, no
command.

### What counts as a use (proposed)

One user-started run from a Saropa Translate screen that ends with `phase === "done"`
(exit code 0).

- Hook: `runChanged(section, run)` in `extension/src/extension.ts`, which receives every
  `RunState` from `RunService` (`src/screens/runService.ts`). Call the prompt when
  `run.phase === "done"`, whether or not the screen is visible.
- `failed` and `stopped` runs do not count. Activation, automatic checks, opening a screen
  and status polling do not count.
- Runs the extension starts by itself do not count. They are marked `auto` on the run request,
  carried on `RunState`, and skipped by `RatePrompt.runChanged`. The only such run is the
  "Reading the backup" read in `extension/src/screens/tabs/review.ts`.
- All successful runs count alike, including small ones (a re-check, an undo).
- Each run has a random id and reaches `done` once, so every successful run is distinct. The
  reference's stored list of seen ids (`rate.seen`, capped at 500) exists because a chat can
  be resumed again; it is not needed here.
- State keys: `saropaTranslate.rate.dismissed`, `saropaTranslate.rate.useCount`,
  `saropaTranslate.rate.deferred`.

### Implementation notes

- Keep it standalone: `extension/src/ratePrompt.ts` with the rules, URLs, keys and wording,
  no `vscode` import, with injected state, show, open, copy, log and translate functions. Wire
  it in `extension.ts` (or a small `ratePromptUi.ts`) with `context.globalState`,
  `showInformationMessage`, `env.openExternal`, `env.clipboard.writeText`, the existing
  `this.log` channel and the existing `t` (`extension.ts`, `const t: Translate`).
  `canCount` from the reference has no equivalent here; drop it.
- Non-modal. A test forbids `modal: true`, `createTerminal` and `createOutputChannel` in
  `src/`.
- Call `showInformationMessage` directly, not `NoticeGate`: the gate keeps only the newest
  waiting notice, so it can drop one. Consequence: when a run ends with its screen hidden,
  the run-ended notification and the rating request can both appear.

### Localization

- `npm run l10n` (`extension/tools/l10n.js`) collects only string literals passed to a call
  named `t(...)` or `x.t(...)`. The reference's pattern `d.tr(RATE_STRINGS.message)` would be
  missed. Name the injected function `t` and pass each English string as a literal.
- Run `npm run l10n` to regenerate `extension/l10n/bundle.l10n.json`; do not hand-edit it.
  `test/unit/contract.test.ts` fails when it is out of date.
- The extension ships English only (`bundle.l10n.json`, `package.nls.json`); no translated
  bundle needs updating.
- **No machine translation, model run, pull or download without the owner saying "run it"
  for that specific run.**
- New files are not in the allow-list of `test/unit/style.guards.test.ts`, so these strings
  must pass the banned-word and no-time-estimate checks.

### Introducing executable code

`extension/package.json` in the repo has `"main": "./out/src/extension.js"` and no `browser`
entry, so this change adds no first executable code relative to the current source. Before
release, check the manifest of the published version, if one exists: if it has neither
`main` nor `browser`, adding code triggers VS Code's "introduces executable code" update
confirmation, and the owner must be told first. The repo shows a private build only
(`"private": true`, version 0.1.0, `extension/CHANGELOG.md`: "First private build").

### Other files to update

- Root `CHANGELOG.md`: the single Unreleased section. It is the only changelog edited by hand;
  `extension/CHANGELOG.md` is a generated copy (git-ignored), written at package time.
- `extension/README.md`: add the new source file to the source table.
- `build.py package` allows `out/src/*.js`, so a new file directly in `src/` ships with no
  allow-list change.
- Comment every function and condition with the reason (repo rule).

### Acceptance criteria

1. No prompt after the 1st successful run; the prompt appears after the 2nd.
2. Failed and stopped runs, activation and automatic checks never count.
3. Message and the four buttons match the wording above exactly, in order.
4. Both links in the message and both rate buttons use the URLs in the table.
5. `Not now` or closing: the next prompt is exactly 10 successful runs later, repeatedly.
6. Either rate button or `Don’t ask again`: never shown again, including after a restart.
7. A failed browser open offers `Copy link` and confirms the copy.
8. A second successful run while the notification is open does not stack another one.
9. An error in the prompt does not change the run's result, summary or notification.
10. Unit tests in `extension/test/unit/` drive `ratePrompt.ts` with fakes and cover 1, 2
    (non-`done` phases at the hook), 5, 6, 7 and 8. No test starts a real run or model.
11. `npm test` passes in `extension/`, including the bundle and style guard tests.

### Unverified

- Whether a Marketplace or Open VSX listing exists for `saropa.saropa-translate` (not checked
  online). The repo shows no publish step. Without listings the links and buttons lead
  nowhere.
- Whether `https://github.com/saropa/saropa_translate/issues` is reachable by the public.
  `plans/PLAN_translation_hub.md` (D2) records the remote as private, with public release
  under WS19.
- Whether any published version of the extension exists, and its manifest.
- The VS Code behavior has not been tried in this extension.

### Open for the owner

- Release timing: ship only once the listings and a public issues page exist (proposed), or
  earlier.
- `docs/UI_STYLE_GUIDE.md` limits notifications to new serious problems and runs ending
  unseen, "never for routine results". This request is a new kind of notification and needs
  the owner's acceptance as an exception, noted in the guide.

## Alternatives Considered

- Count distinct projects or distinct days instead of runs: more state, and a user with one
  project would never reach the threshold when counting projects.
- Count screen opens: not evidence that anything worked.
- Show it through `NoticeGate`: can be dropped while waiting.

## Decision

Accepted by the owner on 2026-11-30; implemented with tests, not released.

- Release: do **not** publish or package a release until the Marketplace and Open VSX listings and a
  public issues page exist. This proposal stays here (In Progress) until then.
- The rating notification is an accepted exception to the notification rule of
  `docs/UI_STYLE_GUIDE.md`, noted there.
- The required message starts "Finding ...", and "finding" is a banned word (style guide 3.3):
  `extension/test/unit/style.guards.test.ts` lets that exact opening through, and nothing else.
- Code: `extension/src/ratePrompt.ts`, wired in `extension/src/extension.ts`; tests in
  `extension/test/unit/ratePrompt.test.ts`.
- Not tried in a running VS Code: the notification, its links and the browser opening.
- Still to check before release: the items under Unverified and the published manifest (Introducing
  executable code).

## Commits
