# Qwen 4 card: one button, with choices under Advanced

Setup > Engine's Qwen 4 card asked the person to choose between two ways of running the model and five download sizes at once, the sizes named by file codes. Nothing on the card said which choice suited the PC or what to press next.

## What changed

- The card shows one line on where the model stands and one button for the next step. The way to run the model and the size are picked for the PC.
- A closed **Advanced** section holds the way to run it, the sizes (named by quality and download size), memory facts and the folder. The download question names the folder.
- The model's Ollama row is drawn in this card only. Its warning and fix show in the default view on either way of running the model.
- The card's Download and Use This Model buttons, its row menu and the row's fix under the closed Models header name the card, so the question and run bar open there, including when the model is the default or the suggested upgrade.
- A way picked under Advanced ends when the default model changes.
- Switching the way clears the line of a failed step. The retry button under the closed Models header is offered only on the llama.cpp way, where every step that can fail belongs.

## Warnings on the card and their fixes

| Warning | Fix in the same card |
|---|---|
| No room on the drive | Choose Folder…, Use Default Folder (the Download button is left out) |
| Drive is not NVMe | Choose Folder…, Use Default Folder |
| Model files used from another folder than the chosen one | Choose Folder…, Use Default Folder |
| Moving llama.cpp failed | Move llama.cpp |
| Old llama.cpp copy left behind | Remove Old Copy |
| Chosen model, llama.cpp not ready | Install llama.cpp or Update llama.cpp, Stop Using |
| Chosen model, files not found | Stop Using, Choose Folder… |
| llama.cpp installed but it cannot be checked | Install llama.cpp |
| Size does not fit the free memory | Use Smaller Model, or the sentence to close apps |
| Whole-model version is the default but not downloaded | Download |
| Whole-model version is the default but its fit is unknown | Check Again |
| Whole-model version is the default but too big for the card | Sentence: pick a smaller model from the model list above |
| A failed step | Under the closed Models header: the same step on the llama.cpp way, else Open Log |
| Ollama too old for the download | Update Ollama, the download page link, or Look Again |

The llama.cpp drive, folder, program and memory warnings show only on the llama.cpp way. On the Ollama way, an unreadable llama.cpp build is plain information under Advanced.

## Files

- `extension/src/screens/tabs/enginesLlamacpp.ts`, `extension/src/screens/tabs/engines.ts`
- `dashboard/js/screens/tabs/engines.js`, `dashboard/css/tabs/engines.css`, `dashboard/strings/engines.en.json`
- `extension/test/unit/engines.llamacpp.test.ts`, `engines.screen.test.ts`, `engines.controller.test.ts`

## Tests run

After `npx tsc -p .` in `extension/`, each file with `node --test out/test/unit/<name>.test.js`, all passing:

- `engines.llamacpp` (28), `engines.screen` (79), `engines.controller` (91), `engines.blobs` (63)
- `strings.keys` (1), `style.guards` (41), `markers.screen` (14), `openWarnings.screen` (3), `contract` (13)

`scripts/build.py check` passed. The extension's localization bundle is up to date.

Not checked: the card has not been viewed in VS Code or a browser; layout is covered only by the fake-DOM screen tests. No model was downloaded or run.
