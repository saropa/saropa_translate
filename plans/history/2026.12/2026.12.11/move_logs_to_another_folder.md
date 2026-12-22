# FEATURE REQUEST: Move Ollama logs and downloads to another folder

**Status: Closed**

Need option to move logs to another folder

E.g.

"C:\Users\<user>\AppData\Local\Ollama\server.log"
"C:\Users\<user>\AppData\Local\Ollama\server-4.log"
"C:\Users\<user>\AppData\Local\Ollama\server-1.log"
"C:\Users\<user>\AppData\Local\Ollama\server-3.log"
"C:\Users\<user>\AppData\Local\Ollama\server-2.log"

Same for download locations: "C:\Users\<user>\AppData\Local\Ollama\updates_v2\1718618d85ddd92dac8b4c285ed41f832b5934664c1b17507e18a9e468a7f568\OllamaSetup.exe"



## Root Cause

Ollama has no setting or variable for its log or update-download paths: both are built from `%LOCALAPPDATA%\Ollama`, so they fill the system drive. Moving only `updates_v2` breaks the updater, which renames the downloaded installer into the parent folder (a rename cannot cross drives), so the whole folder moves behind an NTFS junction.

## Changes Made

- a2b690d9: `scripts/.shared/hub/engines/data_move.py`, `data_clean.py`, `hub/cli/_engines_data.py`, the commands `engines ollama-data` and `ollama-data-move`, the Setup > Engine card (`extension/src/screens/tabs/enginesData.ts`, `dashboard/js/screens/tabs/engines.js`) and tests.
- 2b360071: Make Default and Go Back hold their own Stop guard (`extension/src/screens/tabs/engines.ts`).

## Resolution

Built: Setup > Engine > Folders and disk > "Ollama logs and downloads". Move Ollama Logs and Downloads moves the whole %LOCALAPPDATA%\Ollama folder behind a junction, with Undo Move; the card also shows the sizes and offers Clean Up. CLI: `engines ollama-data-move` and `engines ollama-data` (docs/CLI_REFERENCE.md).

Not yet verified on a real Ollama: a live move, undo and cleanup, and what the Ollama uninstaller does to the moved folder.
