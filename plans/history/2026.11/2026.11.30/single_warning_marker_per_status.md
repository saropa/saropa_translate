# One warning marker per status

The editor screens stacked warnings inside warnings: a yellow card held a row with its own "Needs attention" badge, which held a yellow confirmation bar with its own warning icon, so one fact was marked several times. Overview also showed Save to Project, or a suggestion card's button, beside its own open confirmation, offering the same action twice.

## What changed

- `dashboard/js/screens/kit.js`: `settleMarkers` walks a tab's panel and adds `kit-quiet` to every box, badge and toned warning icon whose status an outer box already marks at the same or a higher severity. A higher severity still shows. Green, checking, buttons and filter chips are left alone.
- A marked box shows its border and one badge (icon and word); a separate large icon beside the badge is quieted. A box with no badge keeps its icon.
- A quieted badge with its own word, or of a lower level than the box around it (`is-lower`: a yellow row in a red box), keeps the word as muted text. A repeat of the same level is hidden from sight only.
- A refused write's line keeps its red icon inside any group.
- `dashboard/js/screens/host.js`: markers are settled after each state delivery and, through a `MutationObserver` per panel, after a tab's own redraws.
- `problems.js`, `engines.js`, `review.js` and CSS: the Reported Bugs section, the Setup step chart and the Review backups header carry one marker for their group.
- `overview.js`: the triggering button is hidden while its confirmation is open.
- `engines.ts`, `engines.en.json`: the last setup step names the step that holds it back ("Fix this step first: Ollama.") in place of "the step marked Problem".
- `CHANGELOG.md`: entries under Unreleased.

## Defects found during verification and fixed

- A repeat badge removed with `display: none` also lost its word for screen readers.
- Hiding it with `position: absolute` let 200 badges escape a scrolling list: the page scroll height was 9679 px against content ending at 1089 px. The badge now stays in the flow at 1 px.
- The Setup step chart's new frame color was inherited by the "Waiting" badges, which then looked like warnings.
- Framed sections had no padding, so their text touched the border.
- The Reported Bugs header marker was an icon without a word.
- The Reported Bugs section kept its frame when there were no reports to show.
- A badge under a hidden element could take the box's one marker slot.
- Text rewrites walked the whole panel and each frame message walked every mounted tab.

## Guards

`extension/test/unit/markers.guards.test.ts` fails when a screen sheet paints with a warning or error color that is not on its list, when a screen script draws a warning-toned icon the walker does not count, or when a CSS rule beats the quiet style. Nothing is added at run time.

## Verification

- In `extension/`: `npx tsc -p .`, then `node --test` on the compiled `markers.screen`, `markers.guards`, `screens.kit`, `screens.host`, `screens.status`, `fold.screen`, `problems.screen`, `problems.controller`, `problems.fixtures`, `engines.screen`, `engines.controller`, `overview.screen`, `overview.controller`, `overview.kinds`, `review.screen`, `review.controller`, `review.model`, `settings.tab`, `translate.screen`, `reports.tab`, `benchmark.screen`, `pluralPreview`, `webviewHtml`, `style.guards`, `suite` and `pages` test files: 539 tests, 539 passed, 0 failed.
- `markers.screen` and `markers.guards` alone: 18 passed, 0 failed.
- Failure check on a temporary copy under `d:\tmp`: 18 unfixed or violating variants were introduced one at a time, and each made at least one test fail (18 of 18). The unchanged copy passed 38 of 38 in `markers.screen`, `markers.guards` and `problems.screen`.
- Headless Chrome with the real screen CSS, JavaScript and codicon font, and VS Code light and dark theme colors set by hand: the Setup step chart (three states), Reported Bugs (red and yellow), Review backups (red and yellow), headline, failure and unavailable boxes, mixed rows in a red section, a refused write and a 200-row scrolling list. Reported Bugs, Review and the chart used the repository's test fixtures, with report and backup rows varied by hand.

## Limits

- Not verified inside VS Code, in high contrast themes, or with a real screen reader. Screen reader behavior is inferred from the markup staying in the page.
- In the Setup step chart, the step that needs action has no colored box of its own: only its muted word and its button set it apart, and the last step names it.
- Headline titles remain colored text, inside the one marked box.
- Green headlines keep both the large icon and the badge.
- A hidden repeat badge still takes 1 px and one flex gap.
- The guards read sources with patterns. They do not see a warning drawn as a text character, an icon call whose options are passed as a variable, or a sheet that `screens.html` does not link. Colors listed in the guard are trusted as not being markers.
- Warning colors inside the translation editor preview, the stale model list line and the edit warning are listed as detail, not quieted.
