# BUG: Cache and provenance loads return empty on a read error, and the next save overwrites the file

**Status: Closed**

<!-- Status values: Open → Investigating → Fix Ready → Closed -->

Created: 2026-11-29
Area: Cache
File: `scripts/.shared/i18n/mt_fallback.py` (lines ~156-163 and ~237-246)
Locales: all
Severity: Critical

---

## Summary

`load_mt_cache()` and `load_provenance()` swallow `OSError` and `json.JSONDecodeError`
and carry on with an empty dict, with no message. The next save replaces the file on disk
with that dict, destroying the cached translations or the provenance records (which
protect `manual` values from re-translation). A load of an existing but unreadable file
should fail loudly, and nothing should be saved over it.

Hazard H2 in `docs/HAZARDS_AND_SAFETY.md`. Found by code reading; not reproduced by
execution.

---

## Attribution Evidence

```bash
grep -rn "def load_mt_cache\|def load_provenance\|def save_mt_cache\|def save_provenance\|except (json.JSONDecodeError, OSError)" scripts/
```

```
scripts/.shared/i18n/mt_fallback.py:156:def load_mt_cache() -> dict[str, str]:
scripts/.shared/i18n/mt_fallback.py:162:    except (json.JSONDecodeError, OSError):
scripts/.shared/i18n/mt_fallback.py:211:def save_mt_cache(cache: dict[str, str]) -> None:
scripts/.shared/i18n/mt_fallback.py:237:def load_provenance() -> None:
scripts/.shared/i18n/mt_fallback.py:245:        except (json.JSONDecodeError, OSError):
scripts/.shared/i18n/mt_fallback.py:249:def save_provenance() -> None:
```

---

## Reproducer

Not executed. Traced from the code, with an `mt_strings.json` or `mt_provenance.json`
that exists but is truncated or temporarily unreadable:

| File state at load | Load result | After the next save | Expected |
|---|---|---|---|
| Missing | empty | new file | same (first run) |
| Invalid JSON | empty, no message | old content replaced | error, file untouched |
| `OSError` on read | empty, no message | old content replaced, if the write succeeds | error, file untouched |
| Valid JSON, not an object | empty, no message | old content replaced | error, file untouched |

Invalid UTF-8 is a different case: `UnicodeDecodeError` is not in either `except` tuple,
so it propagates and the load does not return empty.

---

## Root Cause

- `load_mt_cache()` (156-163) returns `{}` both for a missing file and for a failed or
  non-dict load, so callers cannot tell "no cache yet" from "cache not read".
- `load_provenance()` (237-246) clears `_provenance` first, then does `pass` on error,
  leaving it empty. A non-dict value is ignored the same way.
- `save_mt_cache()` (211-213) and `save_provenance()` (249-251) write whatever is in
  memory. `_stream_dict_to_json()` (166-208) replaces the target atomically, which
  guards against a partial write, not against writing an empty or near-empty dict.
- The two loads are independent: one file can fail while the other loads.

Callers that load and then save:

| Caller | Lines | Reachable now |
|---|---|---|
| `bad_translations.py` `--purge` | load 377-378, save 385-386 | Yes by code reading: the entry point needs a configured target. It copies `mt_strings.json` to `mt_strings.json.bak` first, but a second purge overwrites that backup, and provenance gets no backup |
| `generate_locales.py` `--set` / `--unset` (`_run_key_command`) | load 847-848, save 853-854 and 861-862 | No: `main()` is disabled by `target_paths.unadapted`. `--unset` saves even when no entry existed |
| `generate_locales.py` translation run | load 1289 and 1299, saves 1510-1560 | No: same gate |
| `mt_fallback.py` prefetch checkpoints | saves 1024-1025 and 1082-1083 | Writes the dicts its caller loaded |

---

## Suggested Fix

- Treat only a missing file as empty. For a read error, invalid JSON or a non-object,
  raise an error that names the file, so no later save runs.
- Back up both files before saving over them, without overwriting the only good backup.
- Consider refusing a save that shrinks a file sharply unless the caller asked for a
  prune.

---

## Changes Made

`577b76e`, `i18n/mt_fallback.py` (checked 2026-11-29):

- Done: only a missing file loads as empty. A read error, invalid UTF-8, invalid JSON or a
  non-object raises `CacheLoadError` naming the file, and a later save to that path is refused.
- Done: every save through `save_mt_cache` / `save_provenance` first copies the current file to
  `<name>.bak` (temp file, then `os.replace`).
- Not built: refusing a save that shrinks a file sharply (the optional third suggestion).

### `--purge` backup (`5f29e96`)

Root cause: `bad_translations.py --purge` ran `shutil.copyfile(mt_strings.json, mt_strings.json.bak)`
**before** `load_mt_cache()`. With a damaged cache and a good backup, the copy replaced the backup with
the damaged file; the load then raised and named that same `.bak` for the restore. A damaged
provenance file likewise replaced the cache backup in a run that saved nothing. Reproduced by test
before the fix (5 failures).

Fix: the extra copy is removed. `--purge` writes only through `save_mt_cache` and `save_provenance`,
both of which go through `_stream_dict_to_json`, which backs up the file first;
`prune_bad_cache_entries` changes memory only. A search of `scripts/` found no other copy made over a
backup before a load.

By design: `.bak` is one generation, so a later save replaces the earlier content in it.

---

## Tests Added

`i18n/tests/test_cache_load_safety.py`: 9 tests from `577b76e` (damaged files raise and are not
overwritten, the save block, the backup before each save), and 3 from `5f29e96` that run `--purge`
(damaged cache, damaged provenance, healthy purge backing up both files). The `i18n` suite: 284 run,
0 failures, 5 skipped (2026-11-29). `--purge` also checked through `translate.py` in a temporary cache.

---

## Commits

- `577b76e` fix: harden the ported i18n pipeline (WS14 tasks 1, 2, 3, 3b)
- `5f29e96` fix: keep the good cache backup when --purge hits a damaged cache

---

## Environment

- saropa_translate commit: `343648b`
- Python version: 3.14.5 (`D:\Tools\Python\Python314\python.exe`); no pipeline code run
- Ollama version / model tag (if relevant): not relevant
- Consumer project and target path (if relevant): none. `docs/HAZARDS_AND_SAFETY.md`
  records the same code in saropa_lints and saropa_workspace (not re-checked for this
  report)
