# Finish Report: translation path hardening and UI cleanup

Date: 2026-12-14. Version section: `CHANGELOG.md` 0.9.2 (Unreleased).

## Summary

The path from a click to a translation had links that failed without saying so: a model Download did nothing visible, and the background helper refused jobs as an AI agent session because the editor inherited agent environment markers from the terminal that opened it. Failures that did surface were drawn in a top banner or only on Activity, and several screens showed state that was not real (a phantom unsaved-changes bar, a red header hiding code notes).

## Defects

- Dead Download click with no feedback: a download refused before it started left the row unchanged.
- Helper refusal from the AI-agent environment marker leak: the helper the extension started inherited the markers and refused every job until VS Code restarted.
- Invalid project scope: the steps before and after translation sent the project's folder as the project name, which the helper refused with a raw validator line.
- Errors in a top banner or only on Activity instead of the card where the action happened.
- Double-click confirms: reversible actions opened a second "are you sure" card and grayed sibling buttons.
- Phantom "N changes ... not saved yet" banner on Setup > Languages when nothing was changed.
- Red section header hiding code notes: notes about the project's own scripts turned the Languages section red with no reason or fix on the header.
- Per-window check storm: every background window ran start-up and PC-wide checks at once.
- No logging: failures were not written to an Output channel or a log file, and many sites swallowed errors.

## What changed, by area

| Area | Change | Commits |
|---|---|---|
| Agent markers and helper refusal | Every spawned child drops all AI-agent markers; refusal says it in plain words in the clicked card with Open Settings and Stop Background Helper; helper restarted once by itself and a Restart Background Helper button; refusal shown with the idle switch off; helper restarted after two polls with no helper (crashed-helper fix) | `7986554e`, `63d9827b`, `b0a1fb30`, `af750d7b`, `935e7184` |
| Project scope and failed jobs | Only a registry project name is sent; validator lines become plain sentences; a failed person-started job ends in the clicked card with one error notice | `ba13d2e0` |
| One-click reversible actions | First click acts with progress, Stop and Undo in the card; no second confirm card; a download refused before start says why in the model's own row | `200c3722`, `e3746d0b` |
| Errors in card plus toast, logging | One error facility (`errorReport.ts`, `safeSpawn.ts`), Output channel and rotating error log, trapped extension, tab, check, service and dashboard sites, Python crash handler and `safe_read` sites; notification with Show Output, Open Log and a fix button | `1052973c`, `aaae6d7f`, `6d64cfda`, `70db1a71`, `639ab38a`, `a3699bb0`, `4ef991bf`, `f9dfa874`, `9e631bbb`, `47103078` |
| Translation readiness | `translate.py readiness` and a readiness line above Translate that proves each link without translating | `376ce10c`, `e7cd59b6`, `f604c563` |
| llama.cpp and models | llama.cpp status card on Engine; `bench_run --quant`; per-size Qwen 4 sub-rows, Compare with a plain verdict; smaller builds that fit listed with Download | `9ac601bb`, `bbd3c0ec`, `2e97a61e`, `b05e4fb3` |
| Folders and disk | Every folder a row with path, size, drive space, Change, Use Default; `engines model-folder` sets OLLAMA_MODELS with Undo | `648ed152`, `148b6f46`, `5362717a` |
| Count pills and headers | Count pill on every collapsible, quiet style, named counts, header fixes on closed sections, collapsible test | `79e5a550`, `6f4ca257`, `26e8b726`, `3d2c9b1a`, `28f83b86`, `eb9b9071`, `4cbf559f` |
| Multi-window checks | Background windows defer start-up checks to first focus; PC-wide checks run in one window through an in-flight lock; first-check card says "Will check when this window is in front" | `16905725`, `63d9827b` |
| Languages and Activity | No phantom unsaved bar, no red section for script notes, closed header carries its fix; Activity shows a missing log in place | `01e3917e`, `6b36be39` |
| Regional English | Detected from files on disk; Set Up This Folder, Preview change, Add Found Regional English confirms in the card | `2fe04352`, `294a039e`, `03ab1226`, `bcccc932`, `6bed5635`, `9917f742` |
| For Translators tab | Manual tools moved out of Problems; ticks only drawn rows; every error has its fix | `aa55c021`, `f517f5b3`, `5984339c` |
| Checkers and repair | Eight rule repairs, false positives cleared, readable diagnostic codes | `a5984adf`, `7daa08e4`, `125cbfa6` |
| Brands and handover (hub side) | One brand list; `brands suggest`; `handover` backend with Undo record | `8b6b6b76`, `67f23ece`, `89d51161`, `e504065a`, `d8635ffb` |
| Docs | Style guide rules 7.18 to 7.22; plans split, audit notes, README entry points | this change |

## Tests run

- `tsc` clean in the agents' reports.
- Focused test files for each touched file passed in the agents' reports (extension unit tests for engines, benchmark, screens kit and collapsible, refusal words, run service queue; hub tests for llamacpp bench, locale register, safe_read sites, brands and handover). Two red unit tests found after the merges were fixed (`a972ba65`).
- Known gaps: no whole-suite run (focused tests only by rule); `brands` and `handover` have no screen (listed in `docs/SIDEBAR_UNWIRED_FUNCTIONS.md`).
- This docs change ran no tests.

## Unverified

- A live translation run end to end after these fixes.
- A real helper restart after an agent-session refusal.
- Rendering of the new cards, pills and rows in a real VS Code webview.
- French and Arabic strings for the new texts, pending the hub's own translation of the extension.

## Bugs

- `infra_vsix_unbundled_994_files`: closed, in `plans/history/2026.12/2026.12.14/` (`ed9c56ff`, `94be745e`).
- `bugs/infra_hub_locales_not_registered_in_consumer_locale_lists.md`: left open; its own "Remaining" list (other Python tables in the detected set, Overview card sentence, native names) is unverified.
- No bug files exist in `bugs/` for the translation refusal or the silent download; both are fixed above and covered by the changelog. `bugs/qa_queue/` untouched.

## Follow-ups

- Screens for `handover` (Brief for AI Tool) and `brands` (Brand words).
- W4 (model rows to Models tab), W6 (How models run, Backup models, runtime status line), W8 (style guide 2.1, 2.3, 2.4, 2.9), W11 (This PC area, Background Helper, PC Settings, Project Settings): `plans/engine_model_screen_split_remaining.md`.
- Event-listener trapping tail (helper, `safeSpawn.ts` and scheduler handlers): `plans/error_handling_audit.md`.
- Code comments in `extension/src/screens/tabs/enginesLlamacpp.ts` still cite `plans/engine_model_screen_split.md` (now in history); update with the next code change there.

## Final round (after the sections above)

- Review-fix round: fixes from the code review of the work above, folded into the commits listed here.
- Hardening: `0386ff03`.
- W4 (model rows to the Models tab): `1e3df6f0`. Follow-up `c02566b6`: the project texts option shows only when a project is open (no picker); the compare tick moved onto the model's own row. Partial unification: the larger model's size list is still in the compare card.
- W6 (How models run, Backup models, runtime status line): `5959debe`. Nothing to build; W4 delivered it.
- W11 (This PC area, Background Helper, PC Settings, Project Settings): `91f15264`, `a2b2b541`, `75ce76d1`, `1d2e028d`. Sidebar sections: Translate, Check, Setup, This PC. Setup tabs: Languages, After Translating, Project Settings. This PC tabs: Engine, Models, Projects, Background Helper, PC Settings.
- W8 (style guide 2.1, 2.3, 2.4, 2.9): `923be11a`. Section 2.8 now names the This PC gear for Developer functions, matching 2.9.
- Leftovers: `854ee53b` (`kit.withWhy`; Allow Changes on the Translate row).
- Final code review fix: `f3125f56`. `settings.js` shared state across tabs fixed via `createView`; five wrong tab targets fixed; l10n bundle regenerated.

### Open items

- No real translation was ever run. Owner steps: reload VS Code, check Translate readiness is green, click Translate once on a short run. Unverified until then.
- fr and ar strings are missing for new and changed keys. Needs hub translation and the owner's "run it".
- The checked-projects group is still in PC Settings for everyone.
- Not built: Engine "This project: {name}" label; "This PC" label on Allow on this PC; current-model display on the Languages model row.
- `kit.withWhy` repeats its waiting line beside each disabled button in a card: a minor no-repeated-text breach; needs a design choice.
- `style.guards` fails on the `activity.ts` "scanning" string and the `screens.css` `0.92em` value (not this work). `markers.guards` fails on an existing CSS rule.
- `contract.test` was not run in the review: unverified.
- `handover` and `brands` commands have no screen (not requested).
- `D:\tmp\st_w11` is an empty folder locked by another process.
- `extension\node_modules` was emptied by an agent's `rm -rf` and restored with an owner-approved `npm ci`.
