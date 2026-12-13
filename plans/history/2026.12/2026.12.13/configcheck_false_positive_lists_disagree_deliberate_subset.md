# BUG: `locales.lists_disagree` fires on a deliberate subset list

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-11-30
Area: Validator
File: `scripts/.shared/hub/configcheck/rules_locales.py` (line ~311)
Locales: all
Severity: Medium

---

## Summary

A locale list that leaves out some targets on purpose is reported as disagreeing with the
target list. The rule should stay silent for a deliberate subset and keep reporting a list
that lost a language by mistake. Two such notes remain, recorded in
`plans/history/2026.12/2026.12.13/session_open_items_2026_11_30.md` item 10.

---

## Attribution Evidence

```bash
grep -rn "_check_lists_disagree\|_SUBSET_NAME\|_shares_targets" scripts/.shared/hub/configcheck/
# rules_locales.py:86:  _SUBSET_NAME = re.compile(...)
# rules_locales.py:256: if _SUBSET_NAME.search(match.group(1)):
# rules_locales.py:305: def _shares_targets(...)
# rules_locales.py:311: def _check_lists_disagree(...)
# rules_locales.py:511: applies=_always, check=_check_lists_disagree,
```

---

## Reproducer

Temporary project: catalogs `app_{en,de,fr,ja,ko}.arb`, plus:

- `a.py`: `LOCALES = ["de","fr","ja","ko"]`
- `b.py`: `REVIEWED_LOCALES = ["de","fr","ja"]` (a subset on purpose)

`runner.run(root, "fixture", rules=[rules_locales.LISTS_DISAGREE])` gives:

`b.py:1 REVIEWED_LOCALES differs from the 4-locale list used in 1 place(s): missing ko; extra none`

No model run is involved. The two real notes are not reproduced here; the fixture has the same shape
as the existing true-positive test `test_real_disagreement_with_catalogs_still_reported`
(`scripts/.shared/hub/tests/test_configcheck_locales.py`), where a list missing `ko` must fire.

---

## Root Cause

The rule sees only each list's name and tags.

- A subset is recognized by name alone: `_SUBSET_NAME` (line 86, applied at line 256) matches
  `rtl|ltr|cjk|latin|script|skip|exclud|ignore|special|only|non_|fallback`. Any other name is
  treated as a target list.
- `_shares_targets` (line 305, applied at line 328) keeps every list sharing at least
  `_MIN_SHARE` (0.5, line 70) with the anchor both ways. A subset holding half or more of the
  targets stays in.
- Lines 339-347 report every kept list that differs from the reference. "Missing some, extra
  none" is the same input for a deliberate subset and for a list that dropped a language.

The runner has no way to mark one note as intended.

---

## Suggested Fix

The tags cannot decide this, so the intent has to be declared: let the project settings (or an
inline marker comment next to the list) name a list as a deliberate subset, and have the rule
skip it only while it stays a subset of the targets (an extra tag still fires). Widening
`_SUBSET_NAME` or raising `_MIN_SHARE` would also hide real dropped languages.

---

## Changes Made

Intent is declared with an `l10n: subset` comment (own line or the line above the list). `locales.lists_disagree` (`hub/configcheck/rules_locales.py`) stays silent for a marked list while it holds only reference locales; an unmarked list that lost a language and a marked list with an extra tag still fire. The fix text in `l10n/locales/en/health.json` names the marker.

---

## Tests Added

`scripts/.shared/hub/tests/test_configcheck_locales.py` (marked subset silent, marked list with extra tag fires).

---

## Commits

`cdb4c8b3`.

---

## Environment

- saropa_translate commit: `cdd15f7`
- Python version: 3.14.5
- Ollama version / model tag (if relevant): not used
- Consumer project and target path (if relevant): temporary fixture only

---

## Remaining for the projects

The hub rule is fixed and verified; this report's Closed status covers the hub only. The two list notes recorded in `plans/history/2026.12/2026.12.13/session_open_items_2026_11_30.md` item 10 stay on screen in their projects until each project adds the `l10n: subset` marker (own line or the line above) on the list that is a deliberate subset of the targets. The report does not name the two projects; the follow-up file names none either. A marked list that holds only target locales is silent; an unmarked list that lost a language still fires.
