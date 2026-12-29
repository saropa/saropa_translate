# BUG: RealSiteParity and SiteParityTests fail when sibling saropa.com outputs lag behind inputs

**Status: Open**

Created: 2026-12-29
Area: Tooling
File: `scripts/.shared/hub/tests/test_site_generators.py` (line ~455), `scripts/.shared/hub/tests/test_site_build.py` (line ~712)
Locales: `de`, `ar`
Severity: Low

---

## Summary

Read-only parity tests against `D:\src\saropa.com` compare live `hub.site` output against on-disk `wwwroot/` files in `saropa.com` and fail `build.py full` when `saropa.com`'s TM files or English source pages have been updated more recently than its generated `wwwroot/` artifacts.

---

## Attribution Evidence

~~~powershell
Select-String -Path scripts\*.py -Recurse -Pattern "RealSiteParity|SiteParityTests|test_carousel_and_feed_match_the_site_byte_for_byte|test_pages_equal_the_sites_output"
# Expected:
# scripts\.shared\hub\tests\test_site_generators.py:...:class RealSiteParity
# scripts\.shared\hub\tests\test_site_build.py:...:class SiteParityTests
~~~

---

## Reproducer

1. Have unbuilt updates in `D:\src\saropa.com` (such as `scripts/modules/i18n/i18n_data/tm/de.json` or English source pages) while `D:\src\saropa.com\wwwroot\de\data\features.json` or `wwwroot/{de,ar}/{about.html,features/index.html}` has not yet been regenerated via `scripts/setup_arb_translate.py --generate --no-git`.
2. Run `py -3 scripts/build.py full` (or `python scripts/publish.py`).

| English | Locale | Engine | Produced | Expected |
|---|---|---|---|---|
| `RealSiteParity` / `SiteParityTests` comparison against `D:\src\saropa.com\wwwroot` | `de`, `ar` | n/a (read-only parity check) | `AssertionError` on `data/features.json` and `('about', 'de', ...)`, `('about', 'ar', ...)`, `('features', 'de', ...)`, `('features', 'ar', ...)` | Clean skip with staleness reason (or parity against current site build) when `saropa.com` outputs are older than inputs |

---

## Root Cause

`RealSiteParity` and `SiteParityTests` check only whether `D:\src\saropa.com` exists and has generated files, without checking whether those generated files are older than their source/TM inputs in `D:\src\saropa.com`. Meanwhile `build.py` / `test` steps remain read-only with respect to sibling repositories and do not run external project build scripts automatically.

---

## Suggested Fix

Guard `RealSiteParity` and `SiteParityTests` with an `mtime` freshness check against the corresponding `saropa.com` source/TM inputs so stale sibling-repo outputs skip cleanly with an actionable message (`setup_arb_translate.py --generate --no-git`) instead of failing unrelated `saropa_translate` builds/releases.

---

## Changes Made

- None yet (issue filed while investigating `publish.py` parity test failures).

---

## Tests Added

- None yet.

---

## Commits

- None yet.

---

## Environment

- saropa_translate commit: working tree ahead of `v0.16.3` (targeting `0.16.4`)
- Python version: Python 3.14 (`D:\Tools\Python\Python314`)
- Ollama version / model tag (if relevant): n/a (no model runs performed)
- Consumer project and target path (if relevant): `saropa.com` at `D:\src\saropa.com`
