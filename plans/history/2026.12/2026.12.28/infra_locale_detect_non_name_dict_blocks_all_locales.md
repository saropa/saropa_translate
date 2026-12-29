# BUG: Non-name Python metadata dict (`_LOCALE_SCRIPTS`) blocks all locales during language-list detection

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-12-28
Area: Tooling (`locale_detect`)
File: `scripts/.shared/hub/write/locale_detect.py` (line ~305)
Locales: all (23 locales in `saropa.com`)
Severity: High (all 23 locales skipped with `locale_not_registered` and pointed at a valid check script)

---

## Summary

On `saropa.com`, `locale_detect._py_entries` treated `scripts/checks/validate_tm_integrity.py`'s `_LOCALE_SCRIPTS` dict (`{'ar': {'arabic'}, 'de': set(), ...}`) as a competing language-name list and unconditionally appended its `"_LOCALE_SCRIPTS holds more than names"` issue to `problems`. As a result, `translate.py run saropa.com` exited immediately with code 2, skipped all 23 locales, and told the user to edit `scripts/checks/validate_tm_integrity.py`.

Metadata dicts whose values are not quoted strings should be ignored when at least one valid language-name table exists.

---

## Attribution Evidence

```bash
git -C D:/src/saropa_translate grep -n "holds more than names\|cannot tell which file is the project"
# scripts/.shared/hub/l10n/locales/en/write.json:39:  "write.locale_register.why.ambiguous_lists": "the tool cannot tell which file is the project's language list ({detail})",
# scripts/.shared/hub/write/locale_detect.py:244:                issue = f"{name} holds more than names"
```

---

## Reproducer

Log: `d:\src\saropa.com\reports\20261228\20261228_181535_helper_translate.log`.

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| n/a (gate before translation) | all 23 (`ar`..`zh-Hans`) | n/a | `exit code 2`, `languages_skipped`: `_LOCALE_SCRIPTS holds more than names` (`scripts/checks/validate_tm_integrity.py`) | `_LOCALE_SCRIPTS` ignored when valid language-name tables exist |

Note: `d:\src\saropa.com\reports\20261228\20261228_182410_check_project.log` (10-minute timeout at `Saving the result (0 of 1)`) is already tracked by `bugs/check_problems_tab_timeout.md`.

---

## Root Cause

In `scripts/.shared/hub/write/locale_detect.py`:

1. `_scan_py` (lines 242–244) flags any locale-keyed dict whose values are not quoted strings with `issue = f"{name} holds more than names"`.
2. `_py_entries` (lines 304–307) kept every table whose file matched at least 80% of the best coverage, then unconditionally appended every kept table's `issue` to `problems`. Because `validate_tm_integrity.py`'s `_LOCALE_SCRIPTS` covers all 23 locales, it stayed in `kept`, became `problems[0]`, and appeared in `choices`.

---

## Suggested Fix

In `_py_entries`, when `kept` contains at least one clean table (`not tb.issue`), drop tables whose issue ends with `" holds more than names"`. If no clean table exists, keep them so lone invalid tables still refuse with their file.

---

## Changes Made

- `scripts/.shared/hub/write/locale_detect.py`: Filtered out `" holds more than names"` tables in `_py_entries` before computing `cover` when at least one valid table exists, with a comment explaining why.
- `scripts/.shared/hub/tests/test_locale_detect.py`: Added 3 unit tests covering metadata dict beside one valid table, beside two competing valid tables, and alone.

---

## Tests Added

- `Ambiguous.test_a_non_name_metadata_dict_is_ignored_beside_a_real_table`
- `Ambiguous.test_a_non_name_metadata_dict_is_excluded_from_competing_choices`
- `Ambiguous.test_a_lone_non_name_metadata_dict_still_refuses`

All use `tests/_isolation.py` via the module's existing import header.

---

## Commits

- `3c945697` (`fix: ignore non-name Python metadata dicts in locale_detect`)

---

## Environment

- `saropa_translate` extension installed: `saropa.saropa-translate-0.16.1`
- Python version: 3.14 (`python3.14t.exe` in helper log)
- Consumer project: `D:\src\saropa.com`
