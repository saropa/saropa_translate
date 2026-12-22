# BUG: Locale ARB files in lib/l10n are written with CRLF line endings; contacts commit takes over 3 minutes

**Status: Fixed (hub side). The pre-commit hook slowness is not verifiable from this repo.**

Created: 2026-12-22
Area: Tooling
File: `scripts/.shared/hub/adapters/arb.py` (render) and `scripts/.shared/i18n/json_io.py` (write_json)
Locales: 20 of 22 in `lib/l10n`: ar, bg, bn, de, el, es, fa, fi, fil, fr, he, id, it, ja, ko, nb, pl, pt, ru, sw
Severity: Medium

---

## Summary

After a translation run, the working copies of 20 `lib/l10n/app_<locale>.arb` files in the consumer project `d:\src\contacts` have CRLF line endings. The repo rule is LF (`attr/text eol=lf`). Git prints `CRLF will be replaced by LF the next time Git touches it` once per file on every diff, status and commit. The same locales under `assets/l10n/` are LF. `lib/l10n/app_hi.arb` and `app_sv.arb` are LF.

Expected: every ARB file the tool writes is LF, in `lib/l10n` and in `assets/l10n`.

A commit of the 39 changed ARB files (17 in `assets/l10n`, 22 in `lib/l10n`, six new keys each) took over 3 minutes through the project's pre-commit hook. The hook's own output ended with `l10n consistency: clean.` The time split between the hook phases was not measured.

---

## Attribution Evidence

Not proven. The writer of these files was not identified in this session. The files were already modified in the working tree when the session started.

```bash
git -C d:/src/contacts ls-files --eol lib/l10n/app_de.arb lib/l10n/app_hi.arb assets/l10n/app_de.arb
# Produced:
# i/lf  w/lf    attr/text eol=lf   assets/l10n/app_de.arb
# i/lf  w/crlf  attr/text eol=lf   lib/l10n/app_de.arb
# i/lf  w/lf    attr/text eol=lf   lib/l10n/app_hi.arb
```

To attribute: find the code in this repo that writes `lib/l10n/*.arb` (open mode, `newline=` argument, `write_text`) and check whether it passes `newline="\n"`. The consumer's `scripts/l10n/` wrappers also need checking.

---

## Reproducer

1. In `d:\src\contacts`, run `git diff --shortstat` on a tree after a translation run.
2. Output carries one `CRLF will be replaced by LF` warning per `lib/l10n` file listed above.
3. `git ls-files --eol lib/l10n/app_de.arb` shows `w/crlf`.

No model run is needed to reproduce; the files already exist on disk.

---

## Root Cause

Every hub ARB write goes through `hub.write.atomic.atomic_write_bytes`, so none uses text mode. The CRLF came from the renderer, which keeps the line ending of the bytes it is given: `JsonDoc.newline` returns CRLF when any line has one, and `commit._empty_catalog` and `create` copy CRLF from the English file. A CRLF ARB file, or a CRLF template, therefore stayed CRLF through every hub write. Nothing in the hub turned LF into CRLF by itself for ARB.

Separate defect: `json_io.write_json` used `Path.write_text` without `newline="\n"`, which writes CRLF on Windows (it writes the tool's own JSON, not ARB).

The consumer's `.gitattributes` comment says its own Python l10n writers (`scripts/l10n/`) open files in text mode. Those were not inspected (other project); they are where the first CRLF bytes most plausibly came from, and the hub then kept them.

Not verifiable from this repo: the 3-minute pre-commit hook. It is the consumer's hook and nothing was measured here.

---

## Suggested Fix

- Write every ARB file with `newline="\n"` (or write bytes).
- Add a validator check that fails when an ARB file under a consumer's l10n folders contains `\r\n`.
- Measure the consumer's pre-commit hook on a 39-file ARB commit and report which phase takes the time.

---

## Changes Made

- `hub/adapters/arb.py` `render`: input bytes are normalized CRLF to LF before rendering, so every ARB write through the adapter (commit, create) emits LF and a CRLF file is repaired by its next write.
- `i18n/json_io.py` `write_json`: `newline="\n"`.
- `hub/configcheck/rules_catalogs.py`: new rule `arb.crlf_line_endings` (one finding per folder, files named); title and fix text in `hub/l10n/locales/en/health.json`.
- The other ARB writers (repair, plural forms, duplicate keys, placeholder cleanup, conflict markers, json_format, backup restore) write bytes and keep the file's existing ending by design (byte-exact undo); they never add CRLF.

## Tests Added

- `scripts/.shared/i18n/tests/test_arb_lf_endings.py` (6 tests, pass).

## Commits

- fix: write ARB files with LF only and flag CRLF ARB files (hash in git log for this subject)

---

## Environment

- Consumer project and target path: `d:\src\contacts`, `lib/l10n` and `assets/l10n`
- OS: Windows 11
