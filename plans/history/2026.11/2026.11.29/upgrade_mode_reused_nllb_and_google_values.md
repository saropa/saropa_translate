# Bug: i18n upgrade mode re-served NLLB and Google values instead of re-translating them

Status: fixed 2026-11-29 (hub `scripts/.shared/i18n/mt_fallback.py`).

## What happened

`generate_locales.py --mode upgrade` is meant to re-translate every cached value whose provenance ranks
below Qwen (`google`, `english`, `legacy`, `nllb`, none). It re-translated nothing for values that had
been promoted from an older engine.

## Cause

- `prune_low_quality` dropped only the `qwen:<locale>:<hash>` key of a string.
- The old value stayed under its `nllb:<locale>:<hash>` or bare `<locale>:<hash>` (Google) key.
- On the next gap-fill, `_translate_one` (promotion block) and `_iter_pending_texts` both call
  `cache_lookup_any`, which probes the qwen, nllb and google keyspaces; it found the old value and promoted
  it back to the qwen key as a cache hit, with its old provenance.
- `low_quality_entries` (live mode) also looked only at the qwen key, so it missed values not promoted yet.

## Fix

- `_low_quality_keys(cache, locale, text)` lists every keyspace entry with low-quality provenance, and
  skips the string when its qwen key holds a good value (real Qwen or manual).
- `prune_low_quality` drops all of them; `low_quality_entries` uses the same rule in both modes.
- A manual value in another keyspace (set while Google was primary) is never dropped.

## Test

`scripts/.shared/i18n/tests/test_mt_provenance_modes.py`:
`test_upgrade_retranslates_promoted_nllb_value` (promote, prune, then the string is pending and Qwen is
called), `test_upgrade_drops_unpromoted_google_value`, `test_upgrade_keeps_good_qwen_value_and_manual_legacy_value`.

## Not done

- No project's own copy of the generator was changed (other projects are edited only after the owner
  approves their migration). A project still running its own copy has the same defect there.
