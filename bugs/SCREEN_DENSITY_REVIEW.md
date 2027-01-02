# Every screen is too dense: review of the last month's pull requests

Status: fixed in code; the check on a real project is open (`bugs/human/SCREEN_DENSITY_PC_CHECKS.md`)
Logged: 2027-01-02
Reported by: the owner

## Problem

The owner has to ask again and again for sections to be collapsed, reorganized and simplified. The tool is hard to use,
and only a minority of its buttons are needed.

## Finding

The complaint is correct, and the cause is how the work was done.

- **Each change added a button, a card or a section to a screen, and removed nothing.** Of the 26 reviewed pull
  requests that touched screen code, one removed more than it added (#25).
- **When the owner asked for less, the answer was another fold.** #46, #47 and #54 folded content one screen at a time.
  The controls stayed, and the next pull request added more beside them.
- **Nothing measured it.** The style guide asked for "about six controls" in a section, and no test checked a whole screen.
- **Pull requests are only part of it.** Most of the growth came from direct commits and merges: 345 changes on the main
  line touched the screens since 2026-12-02. Reviewing pull requests alone would have missed it.

### Growth in one month (source count)

Places in each screen's code that draw a button, on 2026-12-02 and on 2027-01-02 before this work.

| Screen | Then | Now |
|---|---:|---:|
| Problems | 33 | 115 |
| Translate | 17 | 54 |
| Translate home (Overview) | 31 | 51 |
| Engine | 27 | 49 |
| Settings | 33 | 43 |
| Review | 30 | 42 |
| Issues | 18 | 27 |
| Reports | 11 | 13 |
| Models | 7 | 11 |

Screens added in the same month: Languages (29), For Translators (23), Commit (21), After (19), Projects (12),
Website (12), Brand Words (11), Activity (8), Status (7), Logs (4). Problems also went from 1 fold to 14.

### What each pull request added

Lines added and removed in the screen code only.

| Screen | Pull requests |
|---|---|
| Activity | #20 (+284) new view, #23 (+48), #27 (+34) translation memory status, #56 (+5/-5), #59 (+12/-5) |
| Problems | #19 (+59/-1) Removed translations card, #37 (+94/-1) Failed translations card, #43 (+14/-6), #44 (+18/-2), #45 (+43/-3), #47 (+28/-2) fold, #48 (+8) |
| Commit | #22 (+75/-2) findings gate |
| Engine | #3 (+47/-3) llama.cpp card |
| Settings | #9 (+4/-1), #46 (+47/-6) attention list, #56 (+24), #58 (+2/-2) |
| Status | #54 (+46/-30) folds, #61 (57 lines) parts of each total and the AI export |
| Languages | #9 (+13/-2), #59 (+3/-2) |
| Translate | #12 (+18/-2), #25 (+12/-92) the one that removed |
| Review, Reports, Overview | #19 (+2), #22 (+2), #22 (+8/-1) |
| For Translators, Website, Models, Projects, Logs, After | direct commits, no pull request |

#26, #28, #35, #55 and #63 changed the frame or a few lines. They added no section.

## Measured: before and after

241 screen states from the tests' sample data, drawn in Chromium at 1280 x 800, before any click. Each cell is the median state,
with the fullest state in brackets. The same states were drawn with both versions. "Controls" counts buttons, inputs
and section headers together.

| Screen | Buttons before | Buttons after | Sections before | Sections after | Numbers before | Numbers after | Controls before | Controls after |
|---|---|---|---|---|---|---|---|---|
| For Translators | 277 (352) | 1 (102) | 8 (8) | 8 (8) | 190 (252) | 8 (152) | 338 (402) | 9 (153) |
| Commit | 4 (7) | 1 (5) | 6 (8) | 2 (8) | 6 (8) | 3 (7) | 11 (16) | 4 (14) |
| Reports | 7 (10) | 3 (9) | 8 (9) | 1 (10) | 10 (16) | 2 (9) | 12 (16) | 3 (17) |
| Review | 6 (8) | 1 (5) | 3 (3) | 2 (3) | 15 (19) | 11 (16) | 11 (17) | 3 (10) |
| Helper | 4 (6) | 2 (5) | 2 (2) | 2 (2) | 193 (195) | 5 (5) | 14 (16) | 4 (7) |
| Models | 0 (4) | 0 (4) | 7 (12) | 2 (3) | 9 (21) | 2 (6) | 7 (16) | 2 (7) |
| Website | 2 (7) | 2 (7) | 8 (8) | 4 (9) | 9 (16) | 7 (17) | 9 (16) | 5 (17) |
| Projects | 7 (11) | 5 (8) | 1 (2) | 1 (2) | 4 (6) | 4 (6) | 7 (11) | 5 (8) |
| Engine | 3 (6) | 2 (5) | 6 (8) | 4 (5) | 9 (14) | 7 (12) | 5 (8) | 2 (5) |
| Languages | 1 (11) | 1 (11) | 6 (12) | 3 (13) | 7 (10) | 4 (11) | 6 (16) | 3 (17) |
| Status | 5 (7) | 4 (6) | 4 (5) | 4 (5) | 7 (10) | 7 (10) | 9 (10) | 7 (9) |
| Translate | 1 (18) | 1 (18) | 5 (6) | 3 (7) | 7 (19) | 7 (17) | 5 (22) | 3 (20) |
| Activity | 0 (6) | 0 (4) | 4 (5) | 3 (3) | 3 (6) | 2 (5) | 4 (10) | 2 (6) |
| Problems | 4 (15) | 3 (14) | 2 (6) | 2 (7) | 7 (27) | 7 (29) | 5 (19) | 4 (19) |
| Issues | 0 (22) | 0 (16) | 0 (7) | 0 (8) | 2 (31) | 2 (27) | 0 (28) | 0 (20) |
| Settings | 2 (25) | 2 (20) | 2 (23) | 2 (23) | 3 (32) | 3 (32) | 5 (46) | 5 (41) |
| After | 0 (6) | 0 (5) | 5 (7) | 5 (7) | 2 (11) | 2 (11) | 5 (10) | 5 (10) |
| Project settings | 3 (8) | 3 (8) | 1 (1) | 1 (1) | 1 (7) | 1 (7) | 5 (13) | 5 (13) |
| Logs | 5 (10) | 3 (6) | 1 (2) | 1 (2) | 5 (7) | 5 (7) | 5 (10) | 3 (6) |

Many sample states are small (loading, empty, one problem), so the medians are lower than a real project shows. The
fullest states stay near where they were: they are the ones in which a warning opens its section, or a person opened a list.

## What changed

- **One hamburger menu per screen**, in the header beside Refresh (owner ruling, 2027-01-02). A screen shows the actions of the
  workflow: translate, clean up, hand over by file path, report, commit. Every other button and section is in the menu.
  Nothing was deleted. Choosing a section opens it on the page; closing it puts it back in the menu. A dot on the
  menu says that something in it needs attention. When the next step is in such a section, the section opens by itself.
- **List rows** keep their main action. The others are in the row's "..." menu.
- **A number opens what it counts.** On Status, Translate and the language list, "N left" and each of its parts open
  exactly those texts. Each reason on Reports that blocks a release opens exactly the texts behind it.
- **For Translators** shows one line per language, and a language opens on click.
- **Review** keeps an active filter above the list as one line that says how many filters are on.
- **Fixed on the way:** the question of the engine output test did not appear on Engine, because its place on the page
  was treated as belonging to another part.

## Repeated and unneeded text (second owner request, 2027-01-02)

241 recorded screen states were drawn in a browser, and every line that stands twice on one screen was listed.

- **Said once now:** the reason a project's settings are off (it stood up to six times in one section), what an
  assistant may do on its own (three times), "Saved in VS Code's settings." (on every row of a group), the number of
  sections that need attention (in the list and again right below it), the counts of a checked brief (twice in a row),
  and what a model download is (in the sentence, a line and the button).
- **Behind an (i) now:** about 35 paragraphs that explain what a section is, how it counts or where a value is kept.
  They keep their words. Results, warnings, reasons and next steps stay in words. Rule: UI style guide, "Info mark".
- Measured on the same states, in visible words on average: Website 116 to 65, Logs 53 to 33, Projects 54 to 36,
  Project settings 51 to 34, Settings 94 to 79. The other screens changed by 3 words or less, because their
  explanations are in sections that start closed.

## The limit that stops it from growing back

`extension/test/unit/densityBudget.ts` holds a limit for each screen: controls, sections, and controls on one list row.
It is checked on every state that any screen test draws, before a click, so it also covers states with warnings. No
screen may pass 9 controls, 6 sections, 4 controls on a row, or 1 blue button. A change that adds a button to a full
screen fails the extension tests, which `scripts/build.py test` and the package step of `scripts/publish.py` run. No CI workflow was added.

The limit counts differently from the table above: list rows have their own limit, and a question after a click, or a
run's progress line, is not counted.

## Known gaps

- Settings and Project settings keep their number of settings. Only the extra buttons on each setting moved into its menu.
- Problems and Issues have the same number of controls in most states. Their secondary cards moved into the menu.
- Status says how many texts a background job set aside. That number opens nothing, because Problems has no filter that lists
  exactly those texts.
- All measurements use sample data. The check on a real project is in `bugs/human/SCREEN_DENSITY_PC_CHECKS.md`.
