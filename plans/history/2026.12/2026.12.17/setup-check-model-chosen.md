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

## Finish Report: one shared pick, and Make Default on the automatic-pick note

- `model_pick.default_pick` is the one function that reads the pin from the environment and calls `pick`. `c15.automatic_pick_tag` and all six `cli/engines.py` call sites use it, so the Setup check and the Engines screen cannot disagree. Behavior kept: the "model a Make Default replaces" read and the old-strings scan pass `use_pin=False`, as they did before.
- The card is still read once per call (`settings_from_hub` receives no card reading to reuse), so no change there.
- Setup check: with no stored selection the item set gains the neutral note `models.automatic` ("Using automatic pick: {model}", `fix_kind` `make_default`). The Setup screen runs the existing `engines make-default` on one click (reversible, no modal, nothing downloaded or started) and shows the outcome in the note's own card with Undo (`engines go-back`). A failure shows what failed, why and the log in that card. A shell pin (`SAROPA_QWEN_MODEL`) outranks any stored default, so a pinned tag is checked but gets no note or button.
- Review fixes: a second Make Default click while Undo is offered is ignored (it would overwrite the Undo target); the pinned case above.
- Tests: card unreadable, card unreadable with the pin, card by size, `use_pin` switch, pinned pick without the note, the note's item shape, the screen's Make Default, Undo, failure and stale click.

### Warnings on the touched screen (Setup > Setup check) and their fixes

- No model chosen: Choose a Model. Model missing or weight file missing: Download button. Missing folder: Create button (Create All for two or more). Ollama missing or old: install or upgrade button, else steps. Ollama not running: Start Ollama. Model folder conflict: Set Model Folder and Show Model Folders. Items the person works on elsewhere (steps, keys, Python, graphics settings) and items that could not be checked: Re-check. The automatic-pick note is neutral info with its Make Default button, not a warning. None without a fix.
