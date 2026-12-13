# BUG: i18n cache save fails with a raw PermissionError when another program holds the file

**Status: Fixed**

Created: 2026-11-30
Area: Cache
File: `scripts/.shared/i18n/mt_fallback.py` (`_stream_dict_to_json` and `_backup_before_write`)
Locales: all
Severity: Low

---

## Summary

On Windows, when another process holds the cache file open without share-delete (an editor, antivirus, a
second tool), `_stream_dict_to_json` raises `PermissionError: [WinError 5] Access is denied` from
`os.replace` at once. No retry, and no message that says which file is held and what to close. The data is
safe: the file is unchanged, the `.bak` holds the old content and no temp file is left. The hub write path
(`hub/write/atomic.py`) already makes 5 tries, 0.2 s apart, and then names the file.

There were two raw `os.replace` calls, not one: the cache itself (line 286 at d826dd6) and its `.bak` in
`_backup_before_write` (line 232 at d826dd6). A held `.bak` stopped the save the same way.

---

## Attribution Evidence

As filed, at d826dd6 (the command finds nothing after the fix):

```bash
grep -n "os.replace(tmp, str(target))" scripts/.shared/i18n/mt_fallback.py
# mt_fallback.py:286:        os.replace(tmp, str(target))
```

---

## Reproducer

On the owner's PC, 2026-11-30, build/integ d826dd6, in a temporary folder (script `d:\tmp\st_bugs_lockcheck.py`,
cache folder isolated with SAROPA_TRANSLATE_CACHE_DIR): a child process opens `cache.json` with Python's
`open(path, 'rb')` and sleeps 3 s; the parent calls `_stream_dict_to_json(cache, {"k": "new"})`.

Result: `PermissionError: [WinError 5] Access is denied: '...cacheeweayo2i.tmp' -> '...cache.json'`; cache
`{"k": "old"}`, `.bak` `{"k": "old"}`, no leftovers.

---

## Suggested Fix

Reuse `hub.write.atomic._replace_with_retry` for both `os.replace` calls in `mt_fallback.py`, with a test
that injects a replace raising PermissionError.

---

## Resolution

First fix, commit 303438f (on `main`): both `os.replace` calls retry and then raise `AtomicWriteError` (an
`OSError`) naming the held file. CHANGELOG entry in 1ad8a2a. Tests in
`scripts/.shared/i18n/tests/test_cache_save_held_file.py`.

Hardening after review:

- A cache that cannot be read for its backup copy failed with a raw `PermissionError`. The copy now uses the
  same retry and message ("cannot read ...").
- `hub/write/atomic.py` holds the one loop and message: `retry_while_held` and the public
  `replace_with_retry` (was `_replace_with_retry`). The message also names blocked permissions, because a
  read-only file raises the same error.
- A failed periodic save in `prefetch_machine_translations` (serial and parallel) aborted the run and lost
  the translations held only in memory. It is now reported and the run goes on.
- `bad_translations --purge` with `--ext` ended in a traceback; it now prints the message and exits 2.
  `--project --purge` already did (it catches `OSError`).
- `generate_locales.py` saves go through `_save_run_state`, which exits with the message. The entry point is
  disabled today (`target_paths.unadapted`), so only tests reach it.

Open limits:

- If the file is still held at the generator's per-locale or final save, the run exits and the work since the
  last successful save is lost.

Verification: 45 test modules referencing the changed code ran 701 tests: OK, 6 skipped. A real Windows
exclusive hold (share mode 0) from a child process, in a temporary folder: 0.4 s saved; 3 s raised
`AtomicWriteError` naming `cache.json`, content unchanged, no temp file.

---

## Environment

- saropa_translate commit: build/integ d826dd6
- Python version: 3.14.5

---

## Finish Report (2026-11-30)

### Defect

On Windows, a cache file held by another process made the save fail at once with a raw `PermissionError`
that named only the temporary file. Both `os.replace` calls in `mt_fallback.py` (cache and `.bak`) were
affected. The files on disk stayed intact.

### Original fix

Commit 303438f routed both calls through the hub write path's retry, ending in an `AtomicWriteError` that
names the held file.

### Hardening

- `hub/write/atomic.py`: `retry_while_held` is the single retry loop and message; `replace_with_retry` is
  the public replace form. The message names another program or blocked permissions.
- Backup copy: reading a held cache is retried and reported the same way.
- Load (`_read_json_object`): a held file is retried. A file that cannot be read still raises
  `CacheLoadError` and blocks the matching save, without advising a restore or moving the file aside. That
  advice remains for damaged content (bad JSON or bad UTF-8).
- Periodic checkpoints in `prefetch_machine_translations` report a failed save and continue.
- `bad_translations --purge` and `generate_locales.py` report a failed save as a message.

### Tests

`D:\Tools\Python\Python314\python.exe -m unittest <modules>`, run in each test folder with
`SAROPA_TRANSLATE_OWNER_GO` unset, over the modules that reference the changed code (48 modules):

| Folder | Result |
|---|---|
| `scripts/.shared/i18n/tests` | 235 tests, OK, 5 skipped |
| `scripts/.shared/hub/tests` | 438 tests, OK |
| `scripts/.shared/daemon/tests` | 29 tests, OK |
| `scripts/.shared/tests` | 40 tests, OK, 1 skipped |

A real Windows exclusive hold (share mode 0) from a child process, in a temporary folder: a 0.4 s hold
succeeded for save and load; a 3 s hold raised the "cannot read" message with the file unchanged.

### Open and unverified

- A file still held at the generator's per-locale or final save ends the run, and work since the last
  successful save is lost. Tracked in
  [followup_unsaved_translations_on_final_save.md](../../2026.12/2026.12.13/unsaved_translations_on_final_save.md).
- `generate_locales.py` is disabled (`target_paths.unadapted`); only its save helper is tested.
- The checkpoint behavior is tested with a faked engine, not in a real translation run.
- `build.py check` was not run. Behavior outside Windows is unverified.
