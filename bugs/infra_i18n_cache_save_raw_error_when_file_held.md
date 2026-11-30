# BUG: i18n cache save fails with a raw PermissionError when another program holds the file

**Status: Open**

Created: 2026-11-30
Area: Cache
File: `scripts/.shared/i18n/mt_fallback.py` (`_stream_dict_to_json`, `os.replace` near line 286)
Locales: all
Severity: Low

---

## Summary

On Windows, when another process holds the cache file open without share-delete (an editor, antivirus, a
second tool), `_stream_dict_to_json` raises `PermissionError: [WinError 5] Access is denied` from
`os.replace` at once. No retry, and no message that says which file is held and what to close. The data is
safe: the file is unchanged, the `.bak` holds the old content and no temp file is left. The hub write path
(`hub/write/atomic.py`) already retries 5 times and then names the file.

---

## Attribution Evidence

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

Reuse `hub.write.atomic._replace_with_retry` (or the same retry and message) for both `os.replace` calls in
`mt_fallback.py`, with a test that injects a replace raising PermissionError.

---

## Environment

- saropa_translate commit: build/integ d826dd6
- Python version: 3.14.5
