# First-run golden path: one translation from a clean install, run by an agent on the owner's PC

Status: Open. Created 2026-12-13 after the usability diagnosis: the extension had never been used end to end on the
owner's PC, and every screen had only been seen with sample data. Do this file before every other file in this
folder. It is written for an agent (Claude Code on the PC), not for the owner: the owner should only be asked the
two questions marked **Ask the owner**.

Goal: one person-like pass through the main path (install, open a small project, translate one language, Undo),
writing down every place it gets stuck. A stuck step is the finding: do not work around it silently.

## Rules for the agent

- Record each step in the Results table: OK, or exactly what happened (the words on screen, the log file named).
- Take a screenshot at every stuck step and keep it with the results (not in a project).
- Never edit a US English source file. Never change a project other than the scratch project made in step 3.
- If a step is stuck for more than 10 minutes, write it down, then try the next step if it still makes sense.

## 0. Before you start (one time)

- [ ] The local clone at `d:\src\saropa_translate` is on the old history (see `HISTORY_REWRITE_TAGS_AND_CLONE.md`,
      section 1). Do section 1 of that file first, then `git pull` on `main`.
- [ ] Delete eight leftover branches on GitHub that still hold the old history (the cloud is refused, HTTP 403).
      Their work is already in `main`. In the clone:

      ```
      git push origin --delete claude/project-thread-0kxxwd claude/project-thread-4lscqx claude/project-thread-8uvehk claude/project-thread-aljmua claude/project-thread-bojwbg claude/project-thread-hdh3m8 claude/project-thread-oh8xy1 claude/project-thread-qtn0x9
      ```

      Check: `git ls-remote --heads origin` no longer lists them.

## 1. Build the install file

- [ ] In the clone: `py -3 scripts\build.py package --no-prompt`. Expected: it ends with
      `package: ...\saropa-translate-<version>.vsix (<n> bytes)`. Without the Dart SDK it prints a WARNING that the
      translation memory is not included, and still makes the file: that is fine for this run.
- [ ] If it refuses, record the `package: refused` lines and stop here: nothing later can be checked.

## 2. Install it into a clean VS Code profile

A separate profile keeps the owner's own VS Code untouched and shows what a new user sees.

- [ ] `code --profile "Saropa Golden Path" --install-extension <path to the .vsix>`
- [ ] `code --profile "Saropa Golden Path"` opens a window. The Saropa Translate icon is in the side bar.

## 3. Make a small project to translate

- [ ] Copy `scripts\.shared\hub\tests\fixtures\adapters\arb\` from the clone to a new folder, for example
      `D:\tmp\golden_path_app\`. Add a file `l10n.yaml` there with two lines: `arb-dir: lib/l10n` and
      `template-arb-file: app_en.arb`.
- [ ] In that folder: `git init`, `git add -A`, `git commit -m "start"` (Undo and the change list need git).
- [ ] Open the folder in the "Saropa Golden Path" window (File > Open Folder).

## 4. First look

- [ ] Open Saropa Translate from the side bar. Record what the first screen says and what it asks for.
- [ ] Follow only what the screens offer (buttons, steps, notices), the way a new user would. For each request
      (Python, tool folder, Ollama, a model, allowing changes to the project, the background helper), record the
      words shown and whether its button fixed it.
- [ ] Do not install or download anything yet. Note each install or download the screens ask for, with its size.

## 5. Get the engine ready

- [ ] **Ask the owner** in one line: "The golden path needs Ollama and the qwen3.5:9b model. May I install or
      download what Saropa Translate asks for?" Go on only after a yes.
- [ ] Use the screens' own buttons for each install, start or download. Record each one: did it ask first, did it
      say the size, did it finish, how long it took.

## 6. Translate one language

- [ ] **Ask the owner** in one line: "Run it: translate the golden path test project into German?" Go on only
      after "run it" or a yes (contributor rule 1.1: every model run needs the owner's go-ahead).
- [ ] On Translate, translate German only (the language row's own Translate button). Record what the button said,
      where the progress showed, and the finish notice.
- [ ] If a notice says "The background helper is not available, so this run is running in this window instead",
      record it: the run should still finish in the window.
- [ ] Open `lib\l10n\app_de.arb`: the missing texts are now in German. `git status` shows only that file changed.

## 7. Undo

- [ ] Use Undo This Run (on the finish notice or the run's card). Expected: `app_de.arb` is back to the committed
      text (`git diff` shows nothing for it).

## 8. Hand back

- [ ] Fill in the Results table and the "Stuck points" list below, commit this file with `git add -f` (this folder is
      git-ignored) and tell the owner in plain words: how far the run got and the first thing that stopped it.
- [ ] Remove the "Saropa Golden Path" profile only if the owner says so; it helps the next run.

## Results

| Step | OK / what happened | Time |
|---|---|---|
| 0. Clone re-synced, branches deleted | | |
| 1. Install file built | | |
| 2. Installed in a clean profile | | |
| 3. Project made and opened | | |
| 4. First look: what was asked | | |
| 5. Engine ready | | |
| 6. German translated | | |
| 7. Undo | | |

## Stuck points

(One line each: step, words on screen, what you tried, the log file named.)
