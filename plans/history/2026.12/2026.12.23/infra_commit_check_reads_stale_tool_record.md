# BUG: Commit check reads an old tool record and blocks every commit

**Status: Fixed**

Created: 2026-12-23
Area: Gate
File: `scripts/.shared/hub/guard/service.py` (`_install`, line ~204), `scripts/.shared/hub/guard/hookfiles.py` (`_HEAD`, line ~167)
Locales: all (not locale-specific)
Severity: Medium (blocks all commits in the project; no wrong text ships)

---

## Summary

In `jupiter-tablet`, every commit is refused with "The recorded tool or Python no longer exists; open the project with
the Saropa Translate extension once." The current tool record is correct, but the installed check script reads an older
one that names a removed extension version. The check should use the current record, or repair itself when the extension
starts.

---

## Attribution Evidence

```bash
grep -rn "guard.hook.tool_gone" scripts/
# scripts/.shared/hub/guard/hookfiles.py:156: .replace("@TOOL_GONE@", shlex.quote(t("guard.hook.tool_gone")))
# scripts/.shared/hub/l10n/locales/en/guard.json:30: "guard.hook.tool_gone": ...
```

---

## Reproducer

State on the PC, read on 2026-12-23:

| Record | Written | Points to | Tool exists |
|---|---|---|---|
| `F:\Ollama\saropa-translate-data\tool.json` | 2026-12-23 11:53 AM | extension 0.14.0 | yes |
| `C:\Users\craig\AppData\Local\saropa-translate\tool.json` | 2026-12-15 1:30 PM | extension 0.10.1 | no |

`OLLAMA_MODELS` is `F:\Ollama`; `SAROPA_TRANSLATE_SETTINGS_DIR` is not set.

1. `git commit` in the project: refused with the message above (repeated, same result).
2. Same commit with `SAROPA_TRANSLATE_SETTINGS_DIR=F:/Ollama/saropa-translate-data`: the check runs and the commit passes.
3. `translate.py guard <project> status` still reports "The check runs before every commit", with no warning.

No translation or model run is involved.

---

## Root Cause

- The data folder moved into the Ollama model folder in `c7717247` and `e2a9ec4e` (2026-12-16). The old record in
  `%LOCALAPPDATA%` was left behind.
- The current `_HEAD` lookup, run by hand in the same shell, produces the right folder (`F:\Ollama/saropa-translate-data`).
  So the script installed in the project is not the current text: it carries either the old data folder or the older
  lookup.
- Confirmed on 2026-12-23 by reading the installed file: it carries the older lookup, with no data folder written in.
- `_install` is the only place found that writes the script for a covered project. The extension's `recordTool` rewrites
  only `tool.json` in the current data folder, so opening the project, as the message advises, does not fix it: the
  extension had already written the correct record that day and commits were still refused.

---

## Suggested Fix

1. When the extension starts, compare the installed check script with what `check_script` would write now, and rewrite it
   when it differs.
2. In the lookup, skip a record whose `tool` or `python` file does not exist and try the next folder.
3. Make `guard status` report a script that is out of date or reads a dead record.
4. Change the message so it names the record file it read and a step that repairs it (`guard <project> install`).

---

## Changes Made

- The check script skips records whose tool or Python is gone, and a refusal names the record and the repair command.
- `guard <project> refresh`, run by the extension on start, rewrites an out-of-date script where the check is installed and
  changes are allowed. Only a newer version with a real difference replaces a script. It never writes a hook.
- `guard status` reports an out-of-date script or a dead record; the Finish card shows it with Repair Commit Check.
- `guard install` makes sure a committed script can find a record.

Not verified: the card and the start-up refresh in a running VS Code. Known gap: a data folder setting visible to VS Code
but not to a terminal can still read as healthy.

---

## Tests Added

Regression tests in `scripts/.shared/hub/tests/test_guard.py`, `extension/test/unit/finish.controller.test.ts` and
`extension/test/unit/finish.screen.test.ts`.

---

## Commits

The commit that adds this file.

---

## Environment

- saropa_translate commit: `370527e1` (release v0.14.0)
- Python version: 3.14 (`D:/Tools/Python/Python314/python3.14t.exe` in both records)
- Ollama version / model tag: not relevant
- Consumer project and target path: `D:\src\jupiter-tablet`; commits made from a linked work tree
