# Setup check: "No translation model is chosen" with an automatic pick

## Cause

`hub/setup/c15.py` `settings_from_hub` took the model tag only from `shared.model_selection`
(`<hub root>/models/selection.json`). With no stored selection the tag stayed empty and
`checks.py` `_model_items` reported `setup.models.none_selected`, although the tool runs its
automatic pick (`model_pick.pick`, shown on the Engines screen). The hub root
(`F:\Ollama\saropa-translate-data`) was the same for the check and the Models screen; no path
or key mismatch. At verification time `models/selection.json` held `qwen3:8b` (written
12:05 AM on 2026-12-17), so the check then reported the download of that tag, not "none chosen".

## Change

- `c15.automatic_pick_tag` (read only: registry, graphics card, `SAROPA_QWEN_MODEL` pin) returns the
  automatic pick's tag, or None when nothing can be picked.
- `settings_from_hub` uses it when the stored selection has no version, so the check reaches the
  installed or missing branches. `selection.json` is never written.
- `none_selected` remains for the case where no model can be picked.

## Tests

`hub/tests/test_setup_prereqs.py`: empty root with no pickable model (root only), automatic pick
without `selection.json` (tag set, file not created), stored selection wins (pick not consulted).
`test_setup_checks.py` keeps its none_selected case (the check with an empty tag is unchanged).

## Choose a Model button

`settings.ts` marks the row `choose`; the screen's Choose a Model button posts
`saropaTranslate.openScreen engines`, which shows the model list. Covered by the existing
`settings.tab.test.ts` case; no extension change.

## Setup check screen warnings and fixes

- No model chosen: Choose a Model (opens Engines).
- Model missing: Download button on the item.
