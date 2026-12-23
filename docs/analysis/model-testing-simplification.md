# Testing a model: what exists, and a simpler design

## Summary

- No single action today shows that translation works for all of a project's languages.
- Closest: **Compare** with "Texts of {name}". It writes nothing, but covers one language and 20 texts, and only texts still waiting.
- 17 things test, check, compare, rate or time a model, under different verbs and measures.
- No result changes the model by itself. Only a person's click (**Use This Model** and relatives) does.
- Plan: one action, **Try {count} Texts** (a few texts in every project language, nothing saved), with a verdict and next step per language.
- Everything else stays, under one verb per purpose: Try, Compare, Time, Rate.

Status: approved. Built: the **Try {count} Texts** action (step 1 and the button on both tabs). Also built: the merges and renames of section 4.2 (steps 4-7). "Texts a minute where known" in row 9 appears only where a model's check record holds it (llama.cpp); the speed timing records no model. Not built from step 6: no group named "Test settings" (those choices stay under "Other settings"), and `semantic_check --limit` and `--out` have no control on a screen. A try result has no **Use These {count} Translations**: owner ruling, a try never saves anything. The sections below describe the code before any of it was built; no model was run. Facts come from reading code on 2026-12-22. Items not proven from code are marked **unverified**.

Short paths used below: `strings/` = `dashboard/strings/`, `screens/` = `dashboard/js/screens/`, `ext/` = `extension/src/screens/`.

The model screen is **This PC > Models**, headed "Which model should translate?" (`strings/benchmark.en.json:121`). Code comments still call it "Setup > Models" or "Compare Models".

## 1. Inventory

"Writes" means writes to a project file.

### 1.1 Actions that run a model

| # | On screen (English string) | Where | Code | What it does | Texts, languages | Writes | Result | What the user does next |
|---|---|---|---|---|---|---|---|---|
| 1 | "Compare", with "Texts" = "40 sample texts" (`benchmark.en.json:158`, `:123`) | Models, top card | `screens/tabs/benchmark.js:548`, `ext/tabs/benchmark.ts:604` | `bench_run` on the ticked models, after a count and a question "Send {count} requests to models on this PC?" | 40 texts x each ticked model. One language from the picker, German unless changed. Picker offers only the test set's languages | No | Table "Translated wrongly", "Quality checks" ("Passed", "Not passed", "Not complete") | "Use This Model" |
| 2 | "Compare", with "Texts of {name}" (`:124`) | Models, top card | `ext/tabs/benchmarkTrial.ts:246` | `run <project> --preview --limit 20 --model TAG`, once per ticked model | 20 of the project's waiting texts, one language | No, until "Use These {count} Translations" | Each model's translations; "{ok} ready to use, {held} held back" | "Use These {count} Translations" (Undo), "Use This Model" |
| 3 | "Try on 20 Texts", section "Try one model against the one in use" (`:165`, `:183`) | Models > Advanced | `screens/tabs/benchmark.js:940`, `ext/tabs/benchmarkTrial.ts:296`, `scripts/.shared/hub/engines/actions.py:241` | `engines trial`: chosen model and the model in use translate the same sample | 20 texts: 5 each in German, Arabic, Japanese, Chinese (`model_registry.json` `trial_locales`). Not the project's languages | No | "{model} passed {new} of {total} texts; {current} passed {old} of {total}." | "Use This Model" |
| 4 | "Test every sample text in every language" (`:178`), then "Compare" | Models > Advanced, "Full-size test" | `screens/tabs/benchmark.js:921`; `scripts/.shared/commands/cmd_bench_run.py` | `bench_run --size full` | Test set languages (24, `scripts/.shared/bench/locales.py:11`). Request count shown before the run | No | "Rating {value}/10" per model and language; "Compared with {default}" (wins, losses, same) | "Use This Model", "Add Ratings to Models" |
| 5 | Tick a size, then "Compare" (`:148` "Compare" tick) | Models, under a model | `screens/tabs/benchmark.js:324`, `:596` | `bench_run --quant`: the same model at two sizes | As row 1 | No | "Result for the sizes compared": "better", "worse", "about the same" | "Use This Model" |
| 6 | Tick "Other settings" variants, then "Compare" (`:175`) | Models > Advanced | `screens/tabs/benchmark.js:908` | Same model run another way, or a larger build | As row 1 | No | As row 1 | As row 1 |
| 7 | "Developer choices", then "Compare" (`:56`) | Models > Advanced, developer option only | `screens/tabs/benchmark.js:1012` | Other `bench_run` flags | As chosen | No | As row 1 | As row 1 |
| 8 | "Run Speed Test", "Test One Request at a Time" (`:83`, `:85`), section "Speed test" (`:70`) | Models | `screens/benchParts.js:81`, `ext/tabs/benchmarkSpeed.ts:195` | `bench_speed`: times several requests at once and several texts per request | 40 test texts (or every one), one language, German unless changed | No | "Texts per minute", "Failed", "Worded differently", "Wrong meaning"; "Fastest without more failed texts: ..." | Change texts per request by hand on This PC > PC Settings |
| 9 | "Check This Model" (`engines.en.json:105`), section "Model checks". Also runs by itself after a download | Models | `screens/tabs/engines.js:1670`, `ext/tabs/enginesChecks.ts:163`, `scripts/.shared/hub/engines/install_checks.py:258` | `engines check-model`: memory fit, load time, speed, card/CPU split, use of CPU | Speed uses one short German sentence, 3 times (`install_checks.py:56`) | No | Green/yellow/red headline, for example "{name} fits this PC and runs on the card."; "{rate} tokens a second" | The fix named in the card, or "No action needed." |
| 10 | "Check Meaning with Model" (`problems.en.json:515`, `translators.en.json:10`) | Check > Problems and For Translators | `ext/tabs/problems.ts:3502`, `:3729` | `semantic_check` with `bge-m3` (not the translating model): how close each translation is to its English | Existing translations of the languages picked | No | A list of the lowest matches. Advisory | Edit or redo a text |
| 11 | "Translate {count} Texts" (`translate.en.json:113`), optionally with texts ticked in "Preview Texts" (`:128`) | Translate home | `ext/tabs/translate.ts` | The real translation | All waiting texts, or the ticked ones | **Yes** (backup, "Undo This Run") | Translations, held-back texts | Review, Commit |

### 1.2 Actions that run no model, but read as testing

| # | On screen | Where | Code | What it does | Result and next step |
|---|---|---|---|---|---|
| 12 | "Preview Requests" (`benchmark.en.json:164`), "Preview Speed Test" (`:84`) | Models | `ext/tabs/benchmark.ts` `count`, `ext/tabs/benchmarkSpeed.ts:162` | `--dry-run`: counts requests, contacts nothing | "{count} requests would be sent." Press the run button |
| 13 | "Make Judging Sheets", "Write Report" (`:4`, `:5`, speed `:86`, `:87`), section "Rate meaning and share results" | Models > Advanced, speed details | `screens/tabs/benchmark.js:992`, `ext/tabs/benchmark.ts:846` | A table a person fills in, then a report that counts it | Fill the sheet, write the report |
| 14 | "Score Results Again" (`:6`) | Models > Advanced | same | `bench_rescore`: applies today's checks to old answers | New scores; original unchanged |
| 15 | "Show Scores on Engine" (`:7`) and "Add Ratings to Models" (`:296`) | Models > Advanced, and the results card | `ext/tabs/benchmark.ts:846`, `:894` | Both run `models quality-import`: one imports scores, the other ratings | Both display on Models. The first is named for the wrong screen |
| 16 | "Try {version} in Models" (`engines.en.json:116`), upgrade card line "Trial: {version} passed {new} of {total} texts..." (`:163`) | Models, upgrade card | `ext/tabs/engines.ts:524` | Opens row 3 with the model chosen; runs nothing | "Make {version} the Default" (`:117`) |
| 17 | "Translated wrongly", "Good meaning", "Rating", "not tested", "Open Compare Models", "Run Compare Models to get a rating." (`engines.en.json:271`, `:272`, `:289`, `:617`, `:616`) | Model rows | `screens/tabs/engines.js:942` | Shows stored measurements | Tick "Compare", press "Compare" |

Also: the walkthrough step "Compare models (optional)" (`extension/package.nls.json:89`) opens the screen. The browser dashboard has a "Model choice" page with measured records and "Choose {tag}" (`dashboard/js/pages.js:582`, `:609`); how a user reaches it was not traced (**unverified**). "Translation readiness" (`translate.en.json:354`) checks the setup without running a model. "Test Drive Speed" tests a disk, not a model.

### 1.3 Command line (`scripts/translate.py`)

| Command | Same as | Not reachable from the UI |
|---|---|---|
| `run <project> --preview --limit N [--model TAG] [--locale X]` | row 2 | Any limit other than 20; several languages at once |
| `engines trial [--old] [--new] [--size 20,50,100] [--locale ...]` | row 3 | Sizes 50 and 100; choosing the languages |
| `engines check-model TAG` | row 9 | none |
| `bench_run` | rows 1, 4 to 7 | none found |
| `bench_speed` | row 8 | `--set`, `--port`, `--wait-gpu-minutes` |
| `bench_blind_export`, `bench_report`, `bench_rescore` | rows 13, 14 | none found |
| `models quality-import`, `quality-undo` | row 15 | none |
| `semantic_check` | row 10 | `--limit`, `--out` |
| `nllb_status --probe` | none | Not offered, by standing ruling |

### 1.4 Overlaps and different words for the same thing

- **Same job, four ways**: rows 1, 2, 3 and 11 each answer "how well does this model translate?". Rows 1 and 2 share one button and do different runs.
- **Verbs**: "Compare", "Try", "Test", "Check", "Trial", "Run", "Preview". "Preview" means both "count requests" (row 12) and "translate without writing" (row 2). "Check" means both loading a model (row 9) and reading files.
- **Pass/fail**: "passed {new} of {total}", "Translated wrongly", "held back", "Passed / Not passed / Not complete", "Rating x/10", "Good meaning", "Wrong meaning".
- **Speed**: "tokens a second" (row 9), "Texts per minute" (row 8), "seconds for a typical request" (row 1 reasons).
- **Sizes of a test**: 40 sample texts, 20 project texts, 20 sample texts over 4 languages, full size.
- **Two buttons, one command**: "Show Scores on Engine" and "Add Ratings to Models".

### 1.5 What feeds the model choice

The automatic choice is by graphics card size and model family, with no quality ranking (`scripts/.shared/hub/models/model_choice.py:5`).

| Result | Effect on the choice |
|---|---|
| Rows 1 to 7 | None until a person clicks "Use This Model", "Use This Size" or "Make {version} the Default" |
| Model checks (9) | Only whether a model too big for the card may load partly on the CPU |
| Speed test (8) | None. Informs a setting changed by hand |
| Ratings, scores (15) | Shown on model rows and the upgrade card. Do not change the choice |
| Judging sheets, report, rescore (13, 14) | None until imported, then display only |
| Meaning check (10) | None |

## 2. Is there one action that shows translation works for all of a project's languages?

**No.**

- **Compare** with "Texts of {name}" is closest. It translates real project texts and writes nothing. Missing: it takes one language (`ext/tabs/benchmarkTrial.ts:246`), and its levels are only missing, failed and outdated (`scripts/.shared/hub/translate/runner.py:71`), so a fully translated language has nothing to show.
- On the command line, `run <project> --preview --limit 20` without `--locale` does not spread the 20: the limit caps the total (`runner.py:409`), so the first language takes it.
- The test set behind the sample comparisons and ratings has 24 languages (`bench/locales.py:11`, `:13`). Greek and Bulgarian are not among them, so a project with them cannot get a rating for them.
- "Translate {count} Texts" does cover every language, but it is the real run, not a small test.

## 3. A new user's three questions

### "Does translation work on my PC?"

Today: open Translate; finish the setup checklist; then either press Translate (writes files), or find This PC > Models, choose "Texts of {name}", tick a model, pick a language, press Compare; or look for "Model checks" further down.

Confusion: the checklist says ready but nothing has been translated; "Compare" does not sound like "see if it works"; one model is enough to "compare"; "Check This Model" reports speed, not translation; one language proves nothing about the others.

### "Which model should I use?"

Today: a model is already chosen by card size. On Models: tick models, Compare, read a table, press Use This Model. Or Advanced > Try on 20 Texts. Or read the upgrade card.

Confusion: nothing says the chosen model is a fine answer; two comparison tools with different texts and languages; ratings need the full-size test under Advanced; "Translated wrongly" and "Rating" are different measures; results do not change anything by themselves.

### "Is this model good enough for my languages?"

Today: Compare once per language, or run the full-size test, or translate and then Review and "Check Meaning with Model".

Confusion: one language per click; the German default; Greek and Bulgarian are missing from the sample test; automatic checks do not judge meaning, and judging sheets sit two levels down.

## 4. Plan

### 4.1 The design

One action answers questions 1 and 3; its result leads to question 2.

- Button: **Try {count} Texts**. Line under it: "{per} texts in each of {languages} languages. Nothing is saved to the project." It uses each language's chosen model.
- Where: Translate > "This run", beside "Preview Texts"; and the top of This PC > Models. Secondary button, so each screen keeps one blue button.
- Runs on one click through the helper's line, with "X of N" on Activity and 12-hour times, as other model runs do.
- Result: one row per language, kept with its time until the next try.

| Case | Verdict | Next step |
|---|---|---|
| All texts pass | "{language}: {count} of {count} passed the checks." Headline: "Translation works for all {n} languages." with "Meaning is not judged." | Translate {count} Texts |
| Some held back | "{language}: {held} of {count} did not pass." | Compare Models (opens with that language chosen) |
| Model did not answer | The cause in plain words | The fix button for that cause, then Try Again |
| No model chosen or not downloaded | "{language} has no model ready." | Download or Use This Model |

The translated texts stay readable in an expander per language. A try never saves anything, so there is no button to use them.

For question 2, Models shows first: "{model} translates now. It was chosen for this PC's graphics card." and then **Compare Models**.

### 4.2 Every existing action

Nothing is removed. Detail moves into expanders and tooltips.

| # | Today | Proposal |
|---|---|---|
| 1 | Compare, sample texts | **Keep**; button **renamed** "Compare Models" |
| 2 | Compare, project texts | **Keep**; it is "Compare Models" with "Texts of {name}", and shares the result layout of Try. Add "All languages" to its language picker, the default for project texts |
| 3 | Try on 20 Texts (Advanced) | **Rename** "Compare with {current}", placed under Compare Models. Add size (20, 50, 100) and language choices |
| 4 | Full-size test | **Keep** in Advanced, **rename** "Rate Models in Every Language" |
| 5 | Size ticks | **Keep** |
| 6 | Other settings | **Keep** in Advanced |
| 7 | Developer choices | **Keep** |
| 8 | Speed test | **Keep**, **rename** "Time Settings", section "Speed". Its buttons: "Time Settings", "Time One at a Time", "Count Requests" |
| 9 | Check This Model, Model checks | **Keep**, section "Fit and speed on this PC". Button unchanged. Tooltip gives tokens a second; the row also says texts a minute where known |
| 10 | Check Meaning with Model | **Keep**. Add it as a link in the Try result: "Check Meaning in Problems" |
| 11 | Translate | **Keep** |
| 12 | Preview Requests, Preview Speed Test | **Rename** "Count Requests" |
| 13 | Judging sheets, report | **Keep**, section "Rate meaning yourself" |
| 14 | Score Results Again | **Keep**, same section |
| 15 | Show Scores on Engine + Add Ratings to Models | **Merge** into "Add Results to Models": one preview, one Undo, both files |
| 16 | Try {version} in Models | **Rename** "Compare with {current}" |
| 17 | "Open Compare Models", "Run Compare Models to get a rating.", walkthrough | **Reword** to "Open Models", "Compare models to get a rating.", "Choose a model (optional)" |

Words after the change: **Try** (does it work), **Compare** (which model), **Time** (how fast), **Rate** (how good), **Check** (no translating: files, fit).

### 4.3 Steps, in order of benefit

Each ships alone, with strings in the three languages, a CHANGELOG line and its focused tests.

| Step | Change | Files |
|---|---|---|
| 1 | Try in every language: a per-language text limit for `run --preview` (`--per-language N`), and for a language with nothing waiting, sample already translated texts, shown only and never written | `scripts/.shared/hub/cli/run.py`, `hub/translate/runner.py`, `hub/translate/preview.py`, `hub/l10n/locales/*/engine.json`, `docs/CLI_REFERENCE.md`, hub tests |
| 2 | "Try {count} Texts" on Models, with the per-language verdict | `ext/tabs/benchmark.ts`, `ext/tabs/benchmarkTrial.ts`, `screens/tabs/benchmark.js`, `dashboard/strings/benchmark.*.json`, `extension/l10n/bundle.l10n*.json`, `extension/src/inventory.ts`, benchmark tests |
| 3 | The same button in Translate > "This run" | `ext/tabs/translate.ts`, `screens/tabs/translate.js`, `strings/translate.*.json` |
| 4 | Wording only: rows 12, 16, 17 and stale "Engine" names | `strings/benchmark.*.json`, `strings/engines.*.json`, `extension/package.nls*.json`, `extension/media/walkthrough/benchmark.md` |
| 5 | Move "Compare with {current}" under Compare Models; size and language choices | `screens/tabs/benchmark.js`, `ext/tabs/benchmarkTrial.ts` |
| 6 | Group the rest of Advanced: "Speed", "Rate meaning yourself", "Test settings"; add the missing command-line choices | `screens/tabs/benchmark.js`, `screens/tabs/engines.js`, `screens/benchParts.js`, `ext/tabs/benchmarkSpeed.ts`, strings |
| 7 | Merge the two import buttons | `ext/tabs/benchmark.ts`, `screens/tabs/benchmark.js`, strings |

Step 4 is the smallest and can ship first if a quick win is wanted.

### 4.4 Owner decisions

| Decision | Recommendation |
|---|---|
| How many texts per language by default? | 5, with 20 as a choice. 9 languages make 45 texts |
| Where does the button live? | Both Translate ("This run") and Models, same label |
| May Try use already translated texts when a language has none waiting? | Yes: translated for show only, never written |
| Greek and Bulgarian have no sample-test texts. Add them? | Not now. Say "No rating for {language}" and rely on Try. Add them only if ratings for these languages matter |
