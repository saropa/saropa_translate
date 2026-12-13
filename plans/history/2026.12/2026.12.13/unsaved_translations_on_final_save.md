# Follow-up: work lost when a final cache save fails

> **Archived 2026-12-13.** Obsolete: it concerns the old `generate_locales.py` cache saves, whose entry point is disabled; the hub's runs store every engine answer in the holding database before writing (`plans/history/2026.12/2026.12.13/staged_translation_cpu_audit.md`), so a failed save no longer loses work.

Status: open known issue, needs looking into. No fix is approved. Created 2026-11-30.

## Problem

If `mt_strings.json`, `mt_provenance.json` or a `.bak` of either is still held by another program, or
blocked by its permissions, at a final save, the save fails after its retries (5 tries, 0.2 s apart), the
run exits, and the work since the last successful save is lost. The files on disk keep their previous
content.

## Where (verified in code, 2026-11-30)

| Caller | Saves | What a failed save does | What is lost |
|---|---|---|---|
| `scripts/.shared/i18n/generate_locales.py`, `_save_run_state` | after each locale (before the English guard and after writing), on a hard interrupt, on a cooperative stop | exits with the message | translations held only in memory since the last successful save |
| same function, `--set` / `--unset` | one save | exits with the message | the one manual change |
| `scripts/.shared/i18n/bad_translations.py`, `check_cache` and `main` (`--purge`) | one save | prints the message, returns a failure code | the purge (no translations; running it again redoes it) |

`prefetch_machine_translations` in `mt_fallback.py` saves only periodically; a failed periodic save is
reported and the run continues, so the loss happens at the caller's next save. No other code outside the
tests calls `save_mt_cache` or `save_provenance`.

If the value cache saves and the provenance save then fails, the new entries are on disk without their
engine record.

`generate_locales.py` is disabled today (`target_paths.unadapted`), so translation work cannot be lost
this way until it, or a replacement that uses these saves, is enabled.

## One option (not approved to build)

A rescue file: when a final save fails, write the in-memory translations and provenance to a new,
uniquely named file that no other program holds, name it in the message, and let a later run or a command
merge it. The owner declined building it on 2026-11-30.

## Open questions

- Does this need solving before `generate_locales.py` is adapted, or as part of that work?
- Would a longer wait, or waiting until the file is released, be enough for final saves?
- Would a replacement run path keep the same cache files, or the hub's write path and run journal?
- If there is a rescue file: who merges it, and which side wins for a key present in both?
- A full disk fails a new file too; is that case in scope?

## Related

Archived bug report:
[infra_i18n_cache_save_raw_error_when_file_held.md](../../2026.11/2026.11.30/infra_i18n_cache_save_raw_error_when_file_held.md)
