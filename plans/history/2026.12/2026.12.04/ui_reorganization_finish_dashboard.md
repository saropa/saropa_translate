# Finish review: dashboard/ changes of the UI reorganization (483d5dda..main)

Scope: `dashboard/` and `docs/UI_STYLE_GUIDE.md`, checked against the handover
`docs/handover/20261204_1029_ui_reorganization_run.md`, the plan `plans/history/2026.12/2026.12.04/ui_reorganization_plan.md`
and the owner's memory rulings. Python hub, extension TS beyond what these fixes needed, Undo leftovers and
after-run leftovers were covered by other agents. Branch `fix/finish-ui`, worktree `D:/tmp/st_wt/rev-ui`.

## Fixed or built

| Item | Change | Commit |
|---|---|---|
| Languages shows two primaries while the online-services question is open | While any inline question is open, the headline's Translate {n} Texts and the empty list's Add step down to secondary; the question's action is the one primary | 3a9ae6fa |
| Finish: duplicate warning | A commit check refused for approval drew the refusal line (warning) and the approval line (warning + Allow Changes). The refusal line is left out when the approval line is drawn | 3a9ae6fa |
| Review "steps by group" (plan critical-state table) | Headline lists one step per waiting group when two or more wait: "{group}: {fix}", the group on screen marked (aria-current), Show links for the others | d48c948e |
| Review headline focus | The headline is rebuilt when counts change; moving the kept primary into it dropped focus. Focus is given back unless a question took it | d48c948e |
| Overnight window not on the Background card | B7 (and B8/B9 in developer view) now go to the Background and idle runs card after the idle switch, with the window's explanation line; removed from the "When translation runs" group | dd11a5f7 |
| Compare Models "Try a Model" card has no CSS | Each trial is a sub-section parted by a hairline; preview table fills the card, texts wrap, language column stays one line | 36ce5310 |
| Browser dashboard (index.html, status.css) bordered badges | status.css rewritten: one colored mark before the word, no colored edges, tinted boxes, framed badges, striped rows or tone edges on cards, tiles, jobs, steps and log lines; sizes from the scale tokens. Test guards against colored edges returning | cf4e3fe4 |

## Tests (focused, by path; free RAM checked before each run)

`extension/out/test/unit/`: languages.tab, review.screen, settings.tab, dashboard, finish.screen,
finish.controller, benchmark.screen, benchmark.trial, markers.guards, style.guards, inline.anchors,
strings.keys, screens.kit, project.settings: 455 tests, 455 pass (225 + 11 + 84 + 25 + 110).

## Warnings and their fixes on the screens touched

- Languages: no language (Add a Language); changes not allowed (the switch); no translation file (Choose File...); unsaved list (Save to Project); step changed since allowed (Allow Step); script Python problem (the Python list beside it); after-run read failed (Check Again); last automatic run failed (Run Now, or Open Finish for Git). All have their fix in the card.
- Review: held back (headline primary Redo); restore refused (Allow Changes in the card); backup or redo read failed (Read Again).
- Settings background card: idle blocked (Start Background Helper or Check Again, with the reason sentence).
- Finish: commit check refused for approval (Allow Changes); other refusal (Check Again); push failed (Push Again).
- Compare Models Try a Model: note lines with Open Engine or Open Languages; preview blocked by approval (Open Languages).

## Duplicates found

- Fixed: Finish commit check approval refusal (two warnings for one fact).
- Kept by design: Translate shows Allow Changes in the headline and again in the regional English and text list cards while writes are blocked. Style guide 7.11 requires the fix in the card whose own action is blocked, so the second button is intentional; the headline one is the primary, the card ones are blue "action" without the primary marker.

## Not done / unverified

- Nothing was seen in a live VS Code window or a browser; no screenshots rendered (owner instruction). The browser dashboard's new look and the Try a Model card layout are unverified visually.
- The Review focus fix is exercised only in the fake DOM, which does not blur a moved node; real-browser behavior unverified.
- The new-user walk from setup to commit was done by reading Languages, Compare Models, Review, Settings and Finish; Engine, Translate, Overview, Problems, Issues, Reports and Projects were not walked line by line in this pass.
- New strings are English only (`review.steps.*`); French falls back to English (no translation runs).

## Branches and worktrees (not removed, per brief)

- Branch `fix/finish-ui`, worktree `D:/tmp/st_wt/rev-ui`.
- Throwaway script `D:/tmp/st_wt/revui_scripts/cl.py`, npm log `D:/tmp/st_wt/npmci_revui.log`.
