# CLI function inventory

Snapshot, 2026-11-29, taken before the sidebar was built. Made by reading the code; nothing was run.

## Known to be incomplete

- Missed by this count: translation cache show, set and unset, and the dictionary checks.
- Added by later commits: `findings qa`, `status progress`, `pc_profile --live`, `redo` (`find`, `check`, `attention`, `preview`, `run`, `review`, `keep`, `restore`, `dismiss`), `projects approve`, `projects revoke`.
- The "UI today" column is out of date: the sidebar (1612577) and later commits wired many of these. See `docs/SIDEBAR_UNWIRED_FUNCTIONS.md` for the current list of unwired functions.

## How to read it

Type: **R** = read-only, **W** = writes, **M** = runs or downloads a model.

UI column: **Yes** = available then. **Partial** = related data visible from the newest audit or settings, function not runnable. **Hidden** = code existed but was switched off by `TRANSLATION_FEATURES = false`. **No** = not offered.

Commands are `scripts/translate.py <name>` unless marked `build.py`. One function is one distinct action; option flags are listed in its row.

| # | Command (meaningful flags) | What it does | Type | UI then |
|---|---|---|---|---|
| | **Projects, audits, reports** | | | |
| 1 | `status` | Shows registered projects and the last audit | R | Partial |
| 2 | `projects list` | Lists registered projects | R | Partial |
| 3 | `projects add PATH…` (`--name`) | Registers a project and writes its first config | W | No |
| 4 | `audit` (`--out --stdout --doctor --fail-on new`) | Audits one project and saves the result | W | No |
| 5 | `scan` (`--project --locale --scope --out --stdout`) | Audits several projects into one file | W | No |
| 6 | `findings list` (`--project --locale --severity --check --audit`) | Lists problems found | R | Yes |
| 7 | `findings list --format md/csv/json` | Exports the findings | R | No |
| 8 | `report --format json` | Shows the report of the newest audit | W | Yes |
| 9 | `report` (`--format --out --projects --locales --audit --levels --profile --setup --jobs --page-locale`) | Writes report files | W | No |
| | **Catalog and config checks** | | | |
| 10 | `doctor --config` (`--json`) | Checks a project's translation configuration | R | Partial |
| 11 | `catalog_check` (`--staged --fail-on --fail-on-missing`) | Fails on new damaged strings | R | No |
| 12 | `catalog_check --shrink-baseline` | Removes fixed items from the accepted list | W | No |
| 13 | `catalog_check --init-baseline` | Creates the accepted list | W | No |
| 14 | `verify_locales` (`--json --ext --allow --warn-identical`) | Audits a target's catalogs | R/W | No |
| 15 | `check_locale_garbage` (`--root --locales`) | Finds garbage values | R | No |
| 16 | `bad_translations` (`--check --out --ext`) | Finds mechanically wrong translations | W | No |
| 17 | `bad_translations --purge` | Deletes bad entries from the translation cache | W | No |
| 18 | `coverage_report` | Shows coverage per language | R | No |
| 19 | `coverage_report --readme` | Writes coverage into the target's README | W | No |
| 20 | `semantic_check` (`--locales --limit --model --out --ext`) | Finds meaning drift | M, W | No |
| 21 | `keyscan scan` (`--format`) | Finds missing and unused keys | R | Partial |
| 22 | `keyscan remove --preview` (`--resource`) | Previews removing unused keys | R | Hidden |
| 23 | `keyscan remove` (`--reason --backup-root`) | Removes unused keys | W | Hidden |
| | **Translate and write values** | | | |
| 24 | `run --dry-run` (alias `translate`; `--locale --level --key --limit --model --json`) | Previews a translation run | R | No |
| 25 | `run` (`--backup-root`) | Translates strings | M, W | No |
| 26 | `set … value` (`--resource --backup-root`) | Writes one value by hand | W | No |
| 27 | `set --accept-finding --reason` | Keeps a value despite a finding | W | No |
| 28 | `set --remove --reason` | Removes one value | W | No |
| 29 | `import_overrides` (alias `import`; `--dry-run --json --backup-root`) | Imports manual translations | W | No |
| 30 | `manifest --check` / `--dry-run` (`--arb-dir --template`) | Reports whether the ARB manifest is stale | R | No |
| 31 | `manifest` | Rebuilds the ARB manifest | W | No |
| 32 | `variants` (`--locale --dry-run --backup-root`) | Makes English variants by spelling rules | W | No |
| | **Quality levels** (changes need `--apply`) | | | |
| 33 | `levels list` (`--format`) | Lists the quality level of each string | R | No |
| 34 | `levels detect` | Finds level changes | W | No |
| 35 | `levels queue` (`--include-translated`) | Marks strings for translation | W | Hidden |
| 36 | `levels clear` | Removes values | W | Hidden |
| 37 | `levels approve` | Approves strings | W | Hidden |
| 38 | `levels reject` | Rejects a meaning: removes the value (the app shows US English), records why, the next run translates it again | W | Hidden |
| 39 | `levels block` | Blocks strings | W | Hidden |
| 40 | `levels unblock` | Unblocks strings | W | Hidden |
| 40a | `levels remove-broken` (`--apply --json --backup-root`) | With the setting "Always remove broken translations" on, removes stored values failing a hard check; off, does nothing | W | Hidden |
| 40b | `levels removals` (`--repeats --format`) | Lists every removed translation per text and language with its count | R | No |
| | **Engines, models, storage** | | | |
| 41 | `qwen_status` | Shows Qwen/Ollama status | R | No |
| 42 | `nllb_status` | Shows NLLB status | R | No |
| 43 | `nllb_status --setup` | Downloads and loads NLLB | M, W | No |
| 44 | `nllb_status --probe` | Tests placeholder handling | M | No |
| 45 | `models table` (`--use --territory --json --wide --keys-file`) | Shows the model license table | R | Yes |
| 46 | `models learn` (`--models-dir --license-file --model`) | Learns licenses from local files | W | No |
| 47 | `models fetch-license --model --url` | Downloads a license text | W | No |
| 48 | `models choose` (`--version --locale`) | Stores the model choice | W | No |
| 49 | `models selection` (`--locale`) | Shows the stored choice | R | Yes |
| 50 | `models clear-locale` | Removes a per-language choice | W | No |
| 51 | `models quality-import` (`--dry-run`) | Imports measured quality results | W | No |
| 52 | `models quality` (`--version --locale --json`) | Shows measured quality for one model | R | Partial |
| 53 | `profile_storage --list` / `--dry-run` | Lists drives or the planned test | R | No |
| 54 | `profile_storage FOLDER…` | Measures drive speed and recommends locations | W | No |
| | **Benchmarks** | | | |
| 55 | `bench_run --dry-run` (`--show-prompts`) | Prints every planned request | R | No |
| 56 | `bench_run --i-said-run-it` | Runs the benchmark | M, W | No |
| 57 | `bench_blind_export` (`--in --out --set --seed`) | Makes blind review sheets | W | No |
| 58 | `bench_report` (`--in --judgments --key --out --judge`) | Writes the benchmark report | W | No |
| 59 | `bench_rescore` (`--in --set --out`) | Re-scores a past run | W | No |
| | **Keys and PC setup** | | | |
| 60 | `keys list` (`--file`) | Shows which engines have a key | R | Yes |
| 61 | `keys set ENGINE` | Stores a key | W | Hidden |
| 62 | `keys delete ENGINE` | Deletes a key | W | Hidden |
| 63 | `pc_profile` (`--gaps --json --expect`) | Checks the PC and lists setup gaps | R | No |
| 64 | `pc_profile --write` (`--out`) | Saves the PC profile | W | No |
| 65 | `pc_profile --show` | Prints the saved profile | R | No |
| 66 | `setup check` | Checks prerequisites | R | Hidden |
| 67 | `setup fix ITEM --preview` | Previews a fix | R | Hidden |
| 68 | `setup fix ITEM` | Applies a fix | W | Hidden |
| | **Hub settings and daemon** | | | |
| 69 | `settings show` | Shows hub settings | R | Yes |
| 70 | `settings set` (`--reason`) | Changes a setting | W | Hidden |
| 71 | `settings history` | Shows setting changes | R | No |
| 72 | `daemon serve` (`--port --no-browser`) | Runs the background daemon and live dashboard | W; jobs run models | No |
| 73 | `daemon open` | Opens a live dashboard link | R | Hidden |
| 74 | `daemon status` | Shows daemon status | R | Hidden |
| 75 | `daemon signals` | Reads the Windows signals once | R | No |
| | **Build and release** (`build.py`) | | | |
| 76 | `full [suite…]` | Runs checks, then tests | W (temp) | No |
| 77 | `check` | Static repo checks | R | No |
| 78 | `test [suite…]` | Unit tests | W (temp) | No |
| 79 | `package` | Builds the extension install file | W | No |

Totals then: 79 counted, 6 available in the extension, 5 partial, 68 not available.

## Not counted

- `i18n/generate_locales.py`, `audit_coverage.py` and `migrate_manifest_nls.py` under `scripts/.shared/`: direct-run only and disabled in code.
- Git hook helpers (`secret_guard.py`, `changelog_guard.py`, `spelling_guard.py`, `commit_msg_trailers.py`): developer tooling.
- The numbered text menus in `translate.py` and `build.py`: they repeat these commands.

## Unverified

- Coverage of every option of every command.
- The behavior of any command; none was run.
