# Languages tab: per-language model section and Top 10 / Top 20 Languages

The Setup > Languages card gained a collapsible "Model for each language" section (flag per row, one select with a Default option that applies at once with Undo) and two buttons, Add Top 10 Languages and Add Top 20 Languages, that add the missing languages of a ranked list in one undoable change. Range reviewed: 240a263f^..ef1c031c, scope extension/ and dashboard/.

## Review findings

Medium-effort review of the range, five nits, none blocking:

- Fixed: "Added 1: ..." had no singular form; the line and the Undo line now split on count 1 (`overview.ts`, `bundle.l10n.json`).
- Fixed: offered tags were compared case-sensitively while project tags were folded, so a differently spelled offered tag skipped a listed language silently (`topLanguages.ts`); test added.
- Fixed: `topChoiceOf` ran four times per state build, now twice, once per list (`languages.ts`).
- Dismissed: dashboard select revert re-enables from the draw-time busy flag; a busy change always redraws the card, so no stale state is reachable.
- Dismissed: `go_back` message when the stored selection is empty; the case needs a second code path that clears the selection while keeping a previous one, which does not exist (hub scope, outside B).

Warnings on the touched section, each with its fix: "Every language of this list is already in the project" is neutral info (button disabled, tooltip lists the included languages); "Default changed after Make Default" refusal sits in the card and says to pick again on Setup > Models; add and undo failures show in the card with reason and "Open the log". No warning without a fix.

## Tests run

`npx tsc -p .` clean, then `node --test` per file: languages.tab 46, topLanguages 7, screens.collapsible 17, style.guards 49, markers.guards 4, errorWords.guards 16, settings.tab 204, engines.controller 109, overview.controller 71, overview.screen 50; all pass. `scripts/build.py check` passes (syntax, US spelling, changelog). Test audit: removed labels (Use Model, Use the Default) are asserted absent in languages.tab; no other test referenced them.

## Files changed in this pass

- extension/src/screens/tabs/overview.ts, languages.ts, topLanguages.ts
- extension/l10n/bundle.l10n.json
- extension/test/unit/topLanguages.test.ts
- CHANGELOG.md

## Judgment calls

- Ranking in `topLanguages.ts`: total speakers (Ethnologue 2024 order), English excluded as the source language; the top 10 is a prefix of the top 20. Bare tags zh, es, pt are used so the project picks its regional base; ar is Modern Standard, fa Western Persian, id Indonesian. A code the tool does not offer is skipped, never forced.
- Flags reuse the dashboard's existing `kit.flag` helper rather than adding assets.
