# WS21: hub messages follow the Windows display language

**Status: Closed 2026-11-30.** Verified by an agent on the owner's PC, 2026-11-30, with SAROPA_TRANSLATE_LOCALE unset: the real `GetUserDefaultUILanguage` call gives `en-US` (`resolve._windows_ui_locale()`, `os_locale()` and `requested_locale()` all `en-US`; Windows UI culture en-US). `settings show` and `status` print with no error. Note: `settings show` prints the setting (`"ui_locale": null`), not the effective locale.

Plan: `plans/history/2026.12/2026.12.13/ws21_hub_localization.md` LOCAL-VERIFY item.

**Why:** with no `ui_locale` setting and no `SAROPA_TRANSLATE_LOCALE`, the hub reads the Windows
display language (`GetUserDefaultUILanguage`). That call was only mocked.

## Steps

```bat
set SAROPA_TRANSLATE_LOCALE=
py -3 scripts\translate.py settings show
py -3 scripts\translate.py status
```

## Pass

`settings show` reports the UI locale your Windows display language gives (for example `en-US`).
Messages fall back to US English for any key without a catalog value; no error.

## Record

Paste the outputs in the project chat.
