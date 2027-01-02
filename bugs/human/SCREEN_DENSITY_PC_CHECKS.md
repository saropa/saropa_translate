# PC checks: fewer buttons and sections on every screen

Work: `bugs/SCREEN_DENSITY_REVIEW.md`. Unit tests and sample data cover the screens in the cloud; these steps check them in VS Code on
a real project. An agent on the PC runs these. No model run is needed. Install the new build first.

- [ ] Status: each project shows its total left with its parts. Click each part: the list that opens holds exactly that number.
- [ ] Status: Export for AI and Import Filled File are visible without opening a menu.
- [ ] Translate: the numbers after "left" each open a list of exactly that many texts.
- [ ] Translate, a language's "N left": opens that language's texts, and the count matches.
- [ ] Reports: with a broken text in the project, each blocking reason opens exactly the texts it counts.
- [ ] Commit: message, language files and Commit show. Push, Source Control and the checks are in More.
- [ ] Review: choose a language in More tools > Filter. One line above the list says "1 filter", and More tools stays closed.
      Clear it: the line goes back into More tools.
- [ ] For Translators: one line per language; opening one shows its texts.
- [ ] Engine: run the output test. Its question appears on the page.
- [ ] Open each screen's More section, switch tabs and come back: it is as you left it.
- [ ] At a window about 400 px wide, no screen scrolls sideways.

Record the outcome: tick the boxes here, and write each failure into `bugs/SCREEN_DENSITY_REVIEW.md` under "Known gaps".
Delete this file when every box is ticked.
