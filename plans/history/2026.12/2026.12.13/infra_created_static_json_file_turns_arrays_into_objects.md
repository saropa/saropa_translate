# BUG: A created `static_json` language file turns arrays into objects

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-11-30
Area: Tooling
File: `scripts/.shared/hub/write/commit.py` (line ~320)
Locales: all
Severity: High

---

## Summary

A missing `static_json` language file starts as `{}`. When the English file contains arrays, each
array on the way to a text is written as an object keyed `"0"`, `"1"`, ... (a top-level array
becomes a top-level object). No check refuses it. The file must keep the shape of the English file,
or not be created.

---

## Attribution Evidence

```bash
grep -rnE "def _empty_catalog|def empty_catalog|def _nest|create_missing=True" scripts/.shared/hub --include=*.py
# hub/write/commit.py (_empty_catalog), hub/write/create.py (empty_catalog),
# hub/adapters/_jsontext.py (_nest), hub/cli/run.py:270 (create_missing=True), plus tests
```

---

## Reproducer

In memory, no model run, from `scripts/.shared/`:

```python
from hub.adapters import static_json as s
s.render(b"{}\n", {"/items/0/title": "x"})  # b'{\n  "items": {"0": {"title": "x"}}\n}\n'
s.render(b"{}\n", {"/0/title": "x"})        # b'{\n  "0": {"title": "x"}\n}\n'
```

Reading the second result back with `check_root` and `_leaves` gives `{'/0/title': 'x'}`: the same
pointer as in an array, so the read succeeds.

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| `[{"title": "..."}]` | any | any | `{"0": {"title": "x"}}` | `[{"title": "x"}]` or a refusal |

---

## Root Cause

- `hub/write/create.py:38-45` `empty_catalog` returns a JSON object for every adapter.
- `hub/write/commit.py:316-322` (`create_missing`, set by `hub/cli/run.py:270` through
  `hub/translate/runner.py:330-333`) renders the first value over that object. Unlike
  `create_locale_file`, it does not read the new file back before or after the write.
- `hub/adapters/static_json.py:94-112` `_path` keeps array steps as strings when the node is
  absent; `hub/adapters/_jsontext.py:448-453` `_nest` builds objects for every missing step.
- `static_json` pointers do not distinguish an array index from an object member name, so
  `end_run` (`hub/write/commit.py:555-579`) finds each value where it expects it.
- `create_locale_file` (`hub/write/create.py:74-79`, used by variant generation) has the same gap:
  `{}` reads back, so the file is kept, and later values are inserted the same way.

Checked and not reproduced: a created file that cannot be read, deleted only by the run-end check.
The other results of rendering over `{}` that were tried (`web_json`, `vscode_en_json`) are JSON
objects, as their readers require. The run-end deletion (`_restore_file`,
`hub/write/commit.py:582-590`) is therefore not the guard for this case: nothing fires. The module
text of `create.py` (lines 18-21) assumes an unsupported format fails the read-back.

---

## Suggested Fix

Build the new file from the shape of the English file for `static_json` (arrays stay arrays, with
a defined value for items not yet translated), or refuse creation (`RefusedWrite`) when the English
file contains an array. Apply the same rule in `commit_value` and `create_locale_file`.

---

## Changes Made

Chosen option: refuse creation. `refuse_array_shape` (`scripts/.shared/hub/write/create.py`) raises `RefusedWrite` before any write when the English source holds a list. It is called from `commit_value`'s new-file path (`hub/write/commit.py`) and from `create_locale_file`. The message describes the new file in words and names the existing English file (a clickable link in the card), not the file that was never made. The variants create-refused row (`l10n/locales/en/variants.json`, plus fr/ar placeholders) no longer prints the path of the file never made. Object-only catalogs create as before.

---

## Tests Added

`scripts/.shared/hub/tests/test_static_json_create_shape.py`: array, top-level array, `create_locale_file`, object-only still creates, English path present and unmade path absent in the message.

---

## Commits

`6b05bb59`, `8a17196b` (refusal), `9e1651a6` (plain-words message), `986cc614` (variants row), `6013decc` (fr/ar placeholders).

---

## Environment

- saropa_translate commit: `cdd15f7`
- Python version: 3.14.5
