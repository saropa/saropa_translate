# Allow Changes click feedback, one approval message, one border

The Allow Changes and Disallow Changes buttons gave no visible response until the full re-audit finished, the approval was reported twice (the approval row and a green result line), and status cards drew a full outline in addition to the colored left edge. The first and third are fixed in the shared approval row and card styles; the duplicate message was fixed on Overview only and remained on Problems, Review, Reports and Translate until this change.

## Defect

- Click feedback: the card kept showing "not approved" and the old button label until the whole Review re-audit returned.
- Duplicate message: a successful change showed the approval row's new state and a green "Changes to X are allowed" line.
- Borders: the approval rows drew a bordered status pill inside a card that already carried a status outline.
- Parity: Problems, Review, Reports and Translate still added the green success line after a successful change.

## Change

- `dashboard/js/screens/kit.js`: the button label becomes Allowing... or Disallowing... on the click and while the switch is busy; the rows use a plain icon.
- `extension/src/screens/approval.ts`: `approvedNow` flips the screen when the write succeeds and drops the override when a newer Review result arrives.
- `dashboard/css/screens.css`: status-framed cards keep only the colored left edge.
- `extension/src/screens/tabs/overview.ts`: success shows no result line; a refusal still shows its reason.
- Same rule applied to `problems.ts`, `review.ts`, `reports.ts` and `translate.ts`: success adds no line or note; a refusal keeps its reason and log.
- CHANGELOG bullet under Fixed.

## Tests

Command (from `d:\src\saropa_translate\extension`): `npx tsc -p .` then `node --test out/test/unit/<file>.test.js` per file.

| File | Tests | Pass | Fail |
|---|---|---|---|
| overview.controller | 39 | 39 | 0 |
| screens.kit | 62 | 62 | 0 |
| screens.status | 10 | 10 | 0 |
| translate.screen | 46 | 46 | 0 |
| translate.controller | 40 | 40 | 0 |
| review.controller | 43 | 43 | 0 |
| review.screen | 27 | 27 | 0 |
| problems.controller | 36 | 36 | 0 |
| problems.screen | 30 | 30 | 0 |
| project.settings | 21 | 21 | 0 |
| reports.tab | 35 | 35 | 0 |
| problems.fixtures | 1 | 1 | 0 |

Assertions changed to the new behavior: problems.controller (notice is null after a successful allow), review.controller (notice is null and the switch reads Allow Changes after a disallow), translate.controller (approvalDone stays empty after success). `tsc` reports one type error in `extension/src/screens/tabs/enginesBlobs.ts` (outside this change); output is still emitted and the tests above ran against it.

## Warnings on touched screen with their fixes

- Approval needed ("changes not allowed yet"): Allow Changes button in the same row.
- Read-only project: neutral info icon with a sentence; nothing can be allowed, so it is info, not a warning.
- Refused change: the tool's reason inline in the same card, with Open Log when a log exists.

## Known gaps

- Race: a Review check that started before the write and lands after the click's success drops the override, so the row can show the old state until the requested re-audit answers.
- Reports has no controller test covering the approval note after a successful change (unverified).
- Settings keeps its own approval path (`projconf`) and does not read `approvedNow`.
- Not verified: the Allowing... label, plain icons and single left edge in the real VS Code webview and in the dashboard browser page.
