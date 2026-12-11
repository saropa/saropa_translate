Need option to move logs to another folder

E.g.

"C:\Users\<user>\AppData\Local\Ollama\server.log"
"C:\Users\<user>\AppData\Local\Ollama\server-4.log"
"C:\Users\<user>\AppData\Local\Ollama\server-1.log"
"C:\Users\<user>\AppData\Local\Ollama\server-3.log"
"C:\Users\<user>\AppData\Local\Ollama\server-2.log"

Same for download locations: "C:\Users\<user>\AppData\Local\Ollama\updates_v2\1718618d85ddd92dac8b4c285ed41f832b5934664c1b17507e18a9e468a7f568\OllamaSetup.exe"



## Resolution

Built: Setup > Engine > Folders and disk > "Ollama logs and downloads". Move Ollama Logs and Downloads moves the whole %LOCALAPPDATA%\Ollama folder behind a junction, with Undo Move; the card also shows the sizes and offers Clean Up. CLI: `engines ollama-data-move` and `engines ollama-data` (docs/ENGINES_CLI.md).

Not yet verified on a real Ollama: a live move, undo and cleanup, and what the Ollama uninstaller does to the moved folder.
