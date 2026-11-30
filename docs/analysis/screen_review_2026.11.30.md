# Screen review before the 0.2.1 release

Date: 2026-11-30. Scored against [UI_STYLE_GUIDE.md](../UI_STYLE_GUIDE.md) section 1.2 from screenshots only.

## How the screenshots were taken

- `scripts/build.py screens` with no options: 48 shots (8 tabs, dark, light and high contrast, 1280 and
  380 wide). Every tab shows its first-check state (skeleton rows and "Checking for the first time").
- `scripts/build.py screens --fixtures ...` per tab, dark theme, 1280 and 380 wide, for the states
  that carry content: Overview (results, attention, not approved), Engines (current, running),
  Problems (attention), Review (attention), Translate (ready, running, not approved), Reports
  (ready), Settings (success), Benchmark (success).
- All data is test fixture data (`my_app`, `sample_app`). No real project, path or key appears.

## Limits of this score

- Keyboard, focus and screen-reader checks (criterion 9) were not done: scored 1 on every tab.
- Criterion 1 (first use without docs) needs a new user; scored from the layout only.
- Click feedback and motion (criterion 10) cannot be seen in a still image; scored from the running
  states.

## Fixed during the review

- Overview: a partly refused repair said "1 safe fixes written". It now uses the singular for one
  fix (`extension/src/screens/tabs/overview.ts`, with a unit test).

## Ratings

Score out of 10 = total of 22 x 10 / 22, rounded down to one decimal.

| Tab | Total of 22 | Score | Evidence |
|---|---|---|---|
| Overview | 19 | 8.6 | One primary (Open 9 Broken Texts), status colors and icons on every language, chart with a table toggle; narrow width stacks cleanly |
| Problems | 18 | 8.1 | One primary with a number (Fix 2 Broken Texts), before-and-after per text; filter row is busy (5 chips, search, group) |
| Reports | 19 | 8.6 | Clear verdict headline, one primary (Export Report), past runs with status |
| Engines | 18 | 8.1 | Four-step flow with status per step; the engines list below the fold repeats Ollama |
| Settings | 18 | 8.1 | Saved-and-ready headline; chips for languages and kept words; no primary needed in the success state |
| Translate | 19 | 8.6 | One primary with a count, running bar with step, done of total, percent, elapsed and Stop; not-approved state offers Allow Changes inline |
| Review | 17 | 7.7 | One primary (Redo 2 Texts), but seven filter chips and a project picker above the list make the first step less obvious |
| Benchmark | 18 | 8.1 | One primary (Run Comparison) with the request count shown first; results with bars and pass status |

No tab reaches the 9.0 pass bar, mainly because criterion 9 is unscored. No screen was broken: no
blank page, raw error text, wrong theme color or horizontal scroll at 380 px was seen.

## Open findings (not fixed)

- First-check state: the header says "Checked 1 min ago" while the body says "Checking for the
  first time". The header time comes from the screenshot fixture frame, so a real first check may
  not show it; not confirmed.
- Engines (current state): the Ollama card in the flow and the Ollama row in the engines list say
  the same thing.

## README images

Four cropped dark-theme shots from the fixture runs went into `docs/images/` and the READMEs:
Overview (attention), Problems (attention), Translate (running), Engines (current). The VS Code
title bar and status bar were cropped off.
