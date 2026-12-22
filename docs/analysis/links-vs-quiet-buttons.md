# Links vs quiet buttons for text actions

Question (owner): link-styled actions (Jobs list "Open Log", consecutive link text) are hard to read when adjacent. Should they be low-priority (quiet) buttons, app-wide?

Status: analysis only. No code changed. Counts come from grep of `dashboard/js` and `dashboard/css` (the one source for the extension webviews and the standalone dashboard). Row-scoped counts that need a live DOM are marked unverified.

## 1. Answer

Yes for actions in rows and action groups; no for inline prose links and disclosure toggles.

The quiet tier already exists in effect but is drawn wrongly. In `dashboard/css/buttons.css` the "row action" rule draws every non-primary `.btn` inside `.kit-row`, `.kit-group-head`, `.ov-row`, `.engines-size` as link-colored text with 4 px padding, no icon-led shape, no separator. So a row's `Pause`, `Stop`, `Open Log` (and a `Copy Path` twin) all become blue words side by side. That is the defect. The cause is the row rule collapsing the secondary tier into link look, not the use of `kind: "link"`.

Recommendation: replace the row-action look with one quiet button look (foreground text + icon, no fill, no edge at rest, toolbar-hover fill on hover). Keep `.btn-link` for prose, navigation and toggles. No new class and no new tier name: edit the one existing row rule.

## 2. What exists today

Style guide 5.2 (`docs/UI_STYLE_GUIDE.md`), tiers:

| Tier | Class | Look | Use |
|---|---|---|---|
| Primary | `.btn` | blue | one per tab |
| Secondary | `.btn-secondary` | gray | every other standalone choice |
| Text/icon | `.btn-link` (kind `link`) | link-colored text | inline toggle, count, navigation (with `arrow-right`) |
| Text/icon | `.btn-text-action` (kind `text-action`) | same text look, runs an op | row op (Use This Size) |
| Text/icon | `.tool-btn` | toolbar icon, no fill, toolbar hover | icon-only |
| Row rule | `:is(.kit-row,.kit-group-head,.ov-row,.engines-size) .btn:not(.btn-primary)` | link-colored text | "Rows never carry boxed buttons" |

- No quiet/ghost text+icon button exists. The style guard bans it by name: `BANNED_VARIANTS` in `extension/test/unit/style.guards.test.ts` matches `*ghost*`, `icon-btn`, any `.btn-<other>`. "Quiet" appears in the guide only as the page tone.
- The row rule has a recorded reason (comment in `buttons.css`): owner complained of "many bordered buttons of equal weight" and "filled blue squares"; a 50-row Problems list drew about 200 boxed buttons. Any fix must not return to boxed buttons at rest.
- Copy Path twin already exists: `kit.button({ copyPath: true })` wraps the opener in `.kit-copy-pair` (`display: contents`) with a twin of kind `secondary` (or `link` if the opener is `link`). 56 call sites. In a row, both draw as links.
- Native look rule (owner memory): UI looks native unless the owner says otherwise. VS Code itself uses (a) links in prose (Settings "Edit in settings.json"), (b) toolbar/action-bar actions: text or icon, no fill at rest, hover fill (`--vscode-toolbar-hoverBackground`), (c) small gray buttons in notifications and chat. A no-edge action with hover fill is native; link-colored words side by side are not.

## 3. Survey

Scope: `dashboard/js/screens/**`, `dashboard/js/*.js`, `dashboard/css`, `extension/src`. The sidebar (`extension/src/sidebar.ts`) is a native TreeView: zero link-styled actions. Notifications use native toast buttons plus markdown path links (`extension/src/pathLinks.ts`): out of this app's styling.

### 3.1 Totals

| Item | Count |
|---|---|
| `kit.button(...)` call sites | 499 |
| of those `kind: "secondary"` | 260 |
| of those `kind: "link"` | 54 |
| of those `kind: "text-action"` | 2 (both `engines.js`) |
| `copyPath: true` sites (Open + Copy Path pair) | 56 |
| `el("a")` anchors: auto path link `.kit-pathlink` (kit.js:1647, one factory, count dynamic), `.engines-link` external link (engines.js:174), `.logs-path` (logs.js:120), standalone-dashboard nav (app.js:77, ui.js:156) | 5 sites |
| anchors drawn as the blue button (external download links) | 3 (engines.js:179, finish.js:649, translate.js:1949) |

### 3.2 The 56 link/text-action sites by category

| Category | Count | Where |
|---|---|---|
| (a1) Disclosure toggles (Explain, Show more, Show full, Fewer, history) | 16 | kit.js 2; brandWords.js 2; overview.js 5; problems.js 5; review.js 1; translate.js 1 |
| (a2) Navigation to another tab (`arrow-right`: Show in Problems, Open Translate) | 26 | problems.js 10; overview.js 3; website.js 3; reports.js 2; issues.js 2; frame.js 2; engines.js 1; finish.js 1; logs.js 1; review.js 1; translate.js 1 |
| (b) Open file or folder (`arrow-right` + file label) | 9 | activity.js 1; issues.js 1; languages.js 3; problems.js 1; review.js 2; translate.js 1 |
| (b) Row op drawn as text (`text-action`) | 2 | engines.js 1571, 2231 |
| (b) Header action drawn as link (Stop, frame.js:361) | 1 | frame.js |
| Unclassified (`languages.js:871`, `overview.js:559`) | 2 | |

Standalone Open Log / Open Report / Open File openers are not in this table: they are `secondary` plus `copyPath` (56 sites, engines.js 10, problems.js 15, translate.js 8, settings.js 4, overview.js 3, others 16). Outside a row they are the gray button; inside a row the row rule turns them into links.

### 3.3 Category (c): several adjacent text actions in one row

- Activity/Jobs row (`activity.js:184`, `.kit-row.activity-row .kit-actions`): `Pause`, `Stop`/`Force Stop`, `Resume`, `Open Log` as `secondary`, all drawn as link text in one line, directly under the pick line `Stopped contacts` + `Started in the background`. This is the owner's example: up to 4 same-color words, 8 px apart, no icon, no separator.
- Activity "log removed" slot (`activity.js:145`): one `link` per remaining log, adjacent open-file links.
- Problems rows (`problems.js`, 44 `secondary` sites, most in rows): the row rule comment records 4 to 5 actions per row.
- Review group headers/rows (`review.js`, 17 `secondary`), Issues rows (13), Engines size rows, Overview rows (`.ov-row`).
- Any `copyPath` opener inside a row: `Open Log` + `Copy Path` as two adjacent links.
- Row-scoped count of buttons inside the four row selectors: unverified (needs a live DOM query; static grep cannot tell row from card scope). Estimate bound: at most the 260 `secondary` + 56 `link` sites.

## 4. Weighing

| Factor | Links (today in rows) | Quiet buttons |
|---|---|---|
| Legibility | Adjacent same-color words fuse into a phrase ("Pause Stop Open Log"). Nothing marks word boundaries except a 4 px pad. | Icon + label per action is a distinct unit; hover fill shows the extent. |
| Scan-ability | Action vs navigation vs toggle all share one look. | Actions get icon + foreground color; links keep blue + `arrow-right`, so the two read differently. |
| Hit target | Text only; height `--row-height` (22 px) from the row rule but visible target is the word. | Same 22 px height; hover fill shows the whole target. At rest no edge, so the visible target is still small: icon enlarges it. |
| Focus | 1 px `--vscode-focusBorder`, `outline-offset: 2px` on `.btn` (vscode.css:34). | Same. |
| Contrast | `--vscode-textLink-foreground` (theme-defined; contrast not measured, unverified). | `--vscode-foreground` is the theme's main text color; same contrast as body text. |
| Not color-only | Link affordance is color alone at rest (underline on hover only). Fails the not-color-only rule at rest. | Icon shape + hover fill carry the affordance at rest. |
| Native look | Row-of-blue-words is not a native pattern. | Action-bar look is native (text/icon, no fill, toolbar hover). |
| Row density | Cheapest (no padding). | `padding: 0 var(--space-2)` plus 16 px icon adds about 24 px per action; at 320 px column width a 4-action row may wrap. Mitigation below. |
| "One container, one signal" | n/a | Passes: no edge, no box, no extra marker. A border or fill at rest would violate it and the "no boxed buttons in rows" ruling. |
| "No repeated text in cards" | n/a | Passes if the icon carries meaning and the label is not repeated in a tooltip. Copy twin icon-only keeps `Copy Path` as tooltip + accessible name only. |
| "Hide nothing" | n/a | Passes: nothing removed; the copy twin's label moves into tooltip and accessible name, which the rule permits. |
| Guard cost | None. | Guard `BANNED_VARIANTS` forbids a new class; recommended path adds no class. Changes needed: row-rule color/hover and one new guard assertion (section 7). |

Rejected alternatives:

- Bordered/gray buttons at rest in rows: reverses the recorded owner ruling ("many bordered buttons of equal weight"). Rejected.
- Keep links, add separators (middle dots) or underline at rest: fixes color-only, not grouping; dots are decor that repeats per row. Fallback only if the quiet look is refused.
- Convert every link: breaks inline prose (a quiet button inside a sentence breaks line flow) and loses the navigation cue. Rejected.

## 5. Rule

1. Link (`.btn-link`, kind `link`): stays for (a1) disclosure toggles, (a2) a lone navigation link on its own line (`arrow-right` carries the cue), and every link inside running prose (`.kit-pathlink`, `.engines-link`, `.logs-path`).
2. Quiet button: every non-primary action inside a row, group header, or action group of 2 or more adjacent controls. This covers `Pause`, `Stop`, `Resume`, `Open Log`, `Copy Path`, `Open Report`, `Show in Folder`, row fixes, and open-file links that stand in an action area (category b).
3. Gray secondary button: unchanged, for standalone card actions outside rows.
4. Two or more adjacent links in one container are never allowed: convert the group to quiet buttons (one tier per group; no mixing a link next to a quiet button in the same line).
5. An action that runs something is never a link (existing `text-action` rule). A navigation that opens a file in an editor gets the `go-to-file` icon; navigation to a tab keeps `arrow-right`.

## 6. Visual spec (tokens only, no raw hex)

Edit the existing row rule in `dashboard/css/buttons.css`; no new class.

| Property | Value | Why |
|---|---|---|
| Height | `var(--row-height)` (22 px) | already used |
| Padding | `0 var(--space-2)` (8 px) | was 4 px; gives a hover fill with air |
| Gap between buttons | `var(--space-1)` (4 px) via the container | fill edges stay apart |
| Fill, rest | `transparent` | no boxes (owner ruling) |
| Edge, rest | `1px solid transparent` | keeps focus and high contrast working, as now |
| Text | `var(--screen-fg)` (`--vscode-foreground`) | not link blue: separates actions from links |
| Icon | codicon 16 px, `var(--toolbar-icon-fg)` | non-color affordance at rest |
| Hover | background `var(--toolbar-hover-bg)`, no underline | native action-bar hover |
| Active | background `var(--toolbar-active-bg)` | native |
| Focus | existing 1 px `var(--screen-focus)` | unchanged |
| Disabled | `opacity: 0.4` | unchanged |
| High contrast | edge `var(--vscode-contrastBorder)` via existing high-contrast block | as `.tool-btn` |
| Font | `var(--text-body)` regular; row title stays semibold | weight hierarchy: title > action |

Default icons by action (kit already takes `icon`): Open Log `go-to-file`, Open Report `go-to-file`, Show in Folder `folder-opened`, Pause `debug-pause`, Stop `debug-stop`, Resume `debug-continue`, Copy Path `copy`.

### Copy Path companion

Yes, as a paired group. `.kit-copy-pair` today is `display: contents`; make it `display: inline-flex; gap: 0` and draw the pair as one segment: `Open Log` (icon + label) then `Copy Path` as an icon-only quiet button (`copy` icon, `title` and `aria-label` = "Copy Path"), sharing one hover extent per button with no gap. Reason: the twin is secondary to its opener; icon-only saves about 70 px per pair and removes the second blue word. Feedback ("Copied" for 1.5 s, "Not copied" when nothing was sent, currently a label swap in `withCopyPath`) must become: icon swaps to `check` for `COPIED_MS` and the `aria-live` status carries the words, so the click is never silent (rule: no silent async). Option kept open: keep the text label on the twin in wide containers (a container query at 360 px or wider shows the label).

## 7. Migration (ranked)

Rank by user pain and blast radius; each step is one commit. Paths relative to `d:\src\saropa_translate\`.

1. **Row rule** (`dashboard/css/buttons.css`, 1 rule + hover + high-contrast lines, plus `dashboard/css/vscode.css:53-54` padding stays for links). Changes every `.btn` in the four row scopes at once: Activity/Jobs, Problems (44 secondary sites), Review (17), Issues (13), Overview, Engines size rows. Covers the owner's example. Count affected: row-scoped subset of 260 secondary sites, unverified.
2. **Icons on row actions without one**: `dashboard/js/screens/tabs/activity.js:184` (`controlLabel(control)` buttons get Pause/Stop/Resume/Open Log icons); this is the part of the fix that supplies the at-rest cue. Then `problems.js`, `review.js`, `issues.js` row buttons (grep `kind: "secondary"` inside row builders). Count: 4 controls in Activity; others unverified until rows are listed.
3. **Copy pair** (`dashboard/js/screens/kit.js` `withCopyPath`, line 460-480; `dashboard/css/screens.css:1172` `.kit-copy-pair`): icon-only twin, `check` feedback, live status. Affects 56 `copyPath` sites at once; no per-site edit.
4. **Adjacent links to quiet** (rule 4): `activity.js:145` (logs-left list), `problems.js` link clusters (`3207`, `3222`, `3372` row areas), `review.js:942` (file list), `languages.js:537`. Count: about 9 open-file sites (category b), converted case by case.
5. **Stray action links**: `frame.js:361` header Stop (link kind running an op; move to `text-action` or quiet button), `engines.js:1571` and `engines.js:2231` (`text-action` in rows: already text, will follow the row rule).
6. **Leave alone**: 16 toggles, 26 navigation links, `.kit-pathlink`, `.engines-link`, `.logs-path`, standalone-dashboard nav anchors (`app.js:77`, `ui.js:156`), 3 blue anchor buttons, native TreeView.

Tests and docs to change with step 1:
- `extension/test/unit/style.guards.test.ts`: assert the row rule has no link color and no fill other than `transparent` / toolbar tokens; assert `.kit-copy-pair` is not `display: contents`.
- `docs/UI_STYLE_GUIDE.md` 5.2 item 3: replace "drawn as text (link color, no fill, no edge, underlined on hover)" with the quiet spec above; add the five-line rule from section 5. Update the header comment in `buttons.css`.
- `extension/CHANGELOG.md`: one bullet, "Fixed" group, in the open section.
- Screens tests in `extension/test/unit` that assert the copy twin's label text (`kit.copy_path`), if any: unverified.

## 8. Risks and open items

- Row width: a 4-action row plus icons may wrap in the 320 px Activity column; `.kit-actions` already wraps (`flex-wrap: wrap`, 8 px gap), so wrap is graceful; verify visually at the narrowest sidebar width.
- Text color change makes row actions less eye-catching than links. That is the intent (low priority). If the owner wants a stronger cue, add the icon color `--screen-link` only on hover, not at rest.
- Contrast of `--vscode-textLink-foreground` vs row hover fill, and of toolbar hover vs foreground, is theme-defined and not measured here: unverified.
- Which of 260 `secondary` sites are row-scoped: unverified; step 1 needs a DOM count per tab from the screens test fixtures (`extension/src/screens/fixtures.ts`) before sign-off.
- Style guide wording changes require owner approval of the new 5.2 text.
