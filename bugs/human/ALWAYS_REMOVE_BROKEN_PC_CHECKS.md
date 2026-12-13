# PC check: Always remove broken translations, Removed translations card, Reject Meaning

Work: contract C12 points 1-2 and 3 (owner rulings 2026-12-13). Unit tests cover the tool and the screens' logic on
Linux; these steps check the real extension on the owner's PC. Use a project that allows changes and has a broken
translation (a damaged `{placeholder}` is enough: edit one value by hand in a language file and save).

## Steps

- [ ] Setup > Settings: the group "Broken translations" shows "Always remove broken translations", off.
- [ ] With it off, open Check > Problems: the broken text is listed and stays after a few minutes (only a click removes it).
- [ ] Turn the setting on. The inline confirm appears; confirm it.
- [ ] Save the language file again (or use Refresh on Problems). Within a minute a notice says "Removed 1 broken
      translation in ...". The language file no longer holds the key; a backup is listed under Logs.
- [ ] Problems: the "Removed translations" card counts 1 text, says the setting is on, and "Change in Settings" opens Settings.
      The text is now a missing row with "Removed before: Removed 1 time before."
- [ ] Break the same text again and let it be removed again. The card now says 1 text keeps breaking, with Show Text
      (jumps to its row) and Choose Another Model (opens Setup > Engine). The row says it keeps breaking.
- [ ] Turn the setting off. Break a text: nothing is removed by itself.
- [ ] A project that does not allow changes, with the setting on: nothing is removed and no failed run bar appears.
- [ ] Translate > Review: on a translated row, the menu has "Reject the Meaning of This Text". It asks first; after
      confirming, the translation leaves the file (backup kept), and Problems' card counts it with "a rejected meaning".

## Expected

Every step behaves as written. Note anything else (wording, a second blue button, a slow check) below.

## Results

| Step | OK / what happened |
|---|---|
| | |

When all pass, delete this file.
