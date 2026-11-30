# Checks agents run on the owner's PC (moved out of bugs/human)

These items were filed as owner work when only cloud sessions existed. Agents now run on the owner's
Windows PC, so none of them needs the owner. Each still follows the hub rules: no model run, pull or
download; no write into another project before that project's migration is approved; saropa_lints
read-only. Source items are archived under `plans/history/2026.11/2026.11.30/`.

Created: 2026-11-30.

## Ready now (build/integ is on main); no recorded result

1. **Register every project** (was HUB_PROJECT_SETUP_PREREQUISITE). `py -3 scripts\translate.py health <folder>`
   for each project in `docs/CONFIG_AUDIT_2026-11-29.md` registers it in the tool's data folder
   (`project_configs/`) and writes nothing into the project. Today only jupiter-tablet and saropa_lints are
   registered. For saropa.com (hash-keyed TM), saropa_drift_advisor and saropa_log_capture (TypeScript
   registries) and contacts (JSON data packs), write the settings copy from the config audit.

## After step 1

2. **Span round trip** (WS02 task 6): `hub.spans` parse then join on every US English source string; list
   every string where `join(parse(s)) != s`, per project (strings, mismatches).
3. **Entry counts and byte-exact render** (WS05 tasks 5 and 6): `audit <project> --stdout`, compare entry
   counts per resource and locale with plan section 2 and the config audit; render each catalog with no
   change and compare bytes (CRLF, BOM, escapes, key order). Writes nothing.
4. **Config rules** (WS06 tasks 4 and 6): `doctor --config <project> --json` against the config audit;
   include a git worktree (`.git` is a file) and a repository with a global `core.hooksPath`.
5. **Plan 3.1 counts** (WS07 task 7): `audit` and `findings` per project; compare totals with plan 3.1
   (`docs/DAMAGED_CATALOG_COUNTS.md`).
6. **Key scan** (WS23 task 5): `keyscan scan <project>`; must find saropa_lints 9 missing keys in 13 locales,
   the saropa_log_capture orphans and jupiter 51 missing keys. Never `keyscan remove`.
7. **Precision sample, preparation** (WS03 task 8): pick at least 50 flagged values per check id across
   projects into one CSV with an empty `correct` column. The owner marks it
   (`bugs/human/WS03_PRECISION_SAMPLE.md`).
8. **Report page screenshots** (WS08 task 5): `report --audit <file> --format html --out <temp>`; screenshot
   each page at 1280 and 380 px, light and dark, populated, empty and error; rerun to the same `--out`
   with one page open in a browser. Hand the set to the owner with the release build (W4-Z).

## Any time (no registration needed)

9. **Settings and key store writes with the file held** (WS07 and WS20 LOCAL-VERIFY): in a temporary data
   folder, `settings set` while another process holds `settings\shared.json` open, and a key save while
   another process holds `keys.dpapi` open; expect a clear error or success, no traceback, no half-written
   file, and `settings history` listing the change.
9a. **OLLAMA_NUM_PARALLEL source** (WS15 item 1): only if the owner sets it to 4, check that
    `bench_run --dry-run --candidates B --locales de --phases timing` prints the value and where it came from
    (process, then Windows user or machine environment).
10. **Daemon on Windows, parts an agent can drive** (WS11 parts A and C, steps 1 to 4): `daemon serve
    --no-browser`; every page loads; a request without the session cookie gets "Session expired";
    `daemon open` works; `daemon status` prints `"schema": "jobs.v1"`; Ctrl+C removes
    `daemon\session.json`; a second `daemon serve` prints "already running" with the first PID;
    killing the first with `taskkill /F` lets a new one start and leaves no child. The server must not
    answer on the PC's LAN address. No job may run a model.
11. **Vendor prompt wording** (WS15 item 3): compare `bench/adapters/hy_mt2.py` with the template on
    https://huggingface.co/tencent/Hy-MT2-7B and `bench/adapters/translategemma.py` with
    https://ollama.com/library/translategemma:4b; fix any sentence that differs.
12. **Plural examples** (WS10): compare `CARDINAL_EXAMPLES` and `ORDINAL_EXAMPLES` in
    `hub/validate/cldr_plurals.py` for ar, pl, ru and uk with the `@integer` samples of CLDR 49
    `plurals.xml` and `ordinals.xml`.

## After owner decisions

13. **Dart translation memory service** (WS12 tasks 2, 3, 7): the Dart SDK is installed (3.14.0). Waits for
    D19 and D22 and the owner's approval of the Drift and sqlite3 dependencies. Steps stay in
    `plans/workstreams/ws12_tm_service.md`.
14. **Catalog gate in an approved project** (WS09 task 8): after the owner approves a project, run
    `catalog_check <project> --init-baseline`, add the `--staged` line to its `.githooks/pre-commit` and
    the union-merge lines to `.gitattributes`, and time one commit (a staged dropped `{0}` is blocked).
