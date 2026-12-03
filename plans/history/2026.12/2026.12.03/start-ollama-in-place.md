# Start Ollama where the block is shown

Owner report: "let me start ollama from anywhere we translate. don't force me to navigate when you can fix right at the spot". Screenshot: `start-ollama-in-place.png` (Audit > Overview, Urdu row: "Ollama is not running. Start it on Setup > Engines." twice, with Open Engines).

## Cause

- `extension/src/causes.ts` worded `ollama_not_running` as "Start it on Setup > Engines." with an Open Engines button, so every card and run bar sent the person to another tab.
- Overview language rows showed the failure twice: the run bar (anchored in the row) and the row's own result line.
- Translate's engine checklist offered only Open Engines for "The engine is not running".
- `engines pull`, `trial` and `remove` sent only a summary sentence for a stopped Ollama, with no cause code, so their run bar had no button at all.

## Fix

- `extension/src/screens/ollamaStart.ts`: the one start handler (`engines ollama start`, owner go-ahead only from a click) used by the Engines tab and every in-place button.
- `ollama_not_running` now carries an in-place fix: a one-click Start Ollama token on every cause card and run bar (redeemed by the screen host, same gate as Allow Changes); Open Engines only where this PC has no start command.
- Translate engine card: Start Ollama beside "The engine is not running", with the start's run bar in the card.
- The blocked state clears itself: Overview row lines and the Translate result card drop once a newer engine check says Ollama runs; a successful start rechecks the tab.
- Overview model runs show their result once (result line plus the cause's button), not twice.
- `hub/cli/engines.py` `_failure` reports the `ollama_not_running` cause; the CLI sentence names `translate.py engines ollama start`.

## Verification

- Extension unit tests for causes, host, kit, overview, translate, engines; Python `test_engines_commands.py`, `test_causes.py`.
- Visual check in a real VS Code window: not done.
