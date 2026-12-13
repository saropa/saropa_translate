# WS18: PC setup profile (drives and full machine setup)

> **Archived 2026-12-13.** CLOUD tasks done; live readers verified on the owner's PC (`plans/history/2026.11/2026.11.30/ws18_live_readers_windows_check.md`). Remaining Windows check is in `bugs/human/WINDOWS_AND_REAL_CLIENT_CHECKS.md`.

Hub plan 11.2 (drives differ; simple profiling chooses where to run the engines and where to keep cache
and similar data); requirements R22 and R27 (owner: the project itself produces a full PC setup profile,
not only drive speeds, and reports setup gaps). Branch for follow-ups: `ws18-pc-profile`.

## Stream status: storage profiler

Done at the time of writing (commit `68769bb`): `scripts/profile_storage.py` (now the `profile_storage` command of
`scripts/translate.py`),
`scripts/.shared/hub/storage.py`, `scripts/.shared/hub/__init__.py`,
`scripts/.shared/hub/tests/test_storage.py`; suite `hub` in the `test` command; 23 tests pass. Run only
on temp folders so far.

The first full profile on the owner's PC was assembled by a throwaway script outside the repository
(not tracked; it may be deleted). Its method is captured below so this workstream rebuilds it as
tracked, commented, tested code. The owner's actual values are not reproduced in any tracked file.

### Latest status (2026-11-29)

- Suite `hub` re-run on the owner's PC (`python -B scripts/test.py hub`, Windows, Python 3.14): 23
  ran, all passed. The non-Windows code paths ran on Linux 2026-11-29 (task 2, status log).
- The tracked profiler has not run on the owner's real drives (tasks 3-5).
- `translate.py pc_profile` (`scripts/.shared/commands/cmd_pc_profile.py`, formerly `scripts/pc_profile.py`) and `scripts/.shared/hub/pc_profile/` built 2026-11-29 (tasks 6-9 done, task 10
  partly done, task 11 done in the cloud 2026-11-29; see the status log). Tasks 1-2 done 2026-11-29 in the cloud
  (Linux, Python 3.13.18; status log). Tasks 3-5 (LOCAL): not started.

## Owns (from now on)

- the `profile_storage` row of `scripts/translate.py`, `scripts/.shared/hub/storage.py`, `scripts/.shared/hub/tests/test_storage.py`
- `scripts/.shared/commands/cmd_pc_profile.py`, run as `translate.py pc_profile` (`--write`, `--show`, `--gaps`)
- `scripts/.shared/hub/pc_profile/` (new package: `schema.py`, `loader.py`, `probes_windows.py`,
  `model_store.py`, `gaps.py`)
- `scripts/.shared/hub/tests/test_pcprofile_*.py`, `scripts/.shared/hub/tests/fixtures/pcprofile/`
- `changelog.d/ws18.md`

`scripts/.shared/hub/__init__.py` is frozen (contributor rules 7).

## Rulings that bind it

- R22 (drive profiling chooses engine and cache locations) and R27 (full PC setup profile with setup
  gaps).
- Free VRAM, free RAM and free disk are point-in-time: stored only as a snapshot with its time, and
  every consumer reads them live before acting (also plan 5.2: "measure free VRAM before every load").
- The repository becomes public (R23): no owner values, user name, machine name or user-profile path in
  tracked files, fixtures included. Fixtures use invented values.
- Profiling never runs `ollama.exe`, never talks to Ollama, never loads a model (contributor rule 1).
- Environment variables: only `OLLAMA_*` and `SAROPA_*` are copied, and never a name that looks like a
  credential (`TOKEN`, `KEY`, `SECRET`, `PASSWORD`, `PASSWD`, `CREDENTIAL`, `AUTH`), per R26.

## Interface (contract C14: `profile.json`, `profile_version` 1)

Location: `%LOCALAPPDATA%\saropa-translate\profile.json` (outside the repository), written atomically
(temp file, then replace). Top level: `profile_version`, `created`, and these sections. **Every section
carries `measured` (local time with offset) and `source` (the query or file it came from).**

| Section | Fields | Method used for the first profile |
|---|---|---|
| `system` | `platform`, `cpu`, `logical_processors` | `platform.platform()`; registry `HKLM\HARDWARE\DESCRIPTION\System\CentralProcessor\0` `ProcessorNameString`; `os.cpu_count()` |
| `gpu` | `devices[]`: `name`, `driver_version`, `vram_total_mib`, `vram_free_mib` (point-in-time) | `nvidia-smi --query-gpu=name,driver_version,memory.total,memory.free --format=csv,noheader,nounits`, one line per GPU |
| `ram` | `visible_total_bytes`, `available_bytes` (point-in-time), `installed_total_bytes`, `modules[]` (`bytes`, `speed_mhz`) | `GlobalMemoryStatusEx` via ctypes; `Get-CimInstance Win32_PhysicalMemory` through PowerShell 7 (`pwsh`) |
| `python` | `executable`, `version` | `sys.executable`, `platform.python_version()` |
| `ollama` | `version`, `install_dir`, `executable`, `executable_exists` | the Ollama entry under `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall` (`DisplayName` starting with "Ollama": `DisplayVersion`, `InstallLocation`); the program is not run |
| `model_store` | `active_path`, `stores[]`: `path`, `active`, `blob_count`, `blob_bytes`, `models[]` (`name`, `registry`, `namespace`, `size_bytes`, `weight_bytes`, `weight_digests`, `weight_blobs_present`, `manifest`, `manifest_modified`) | the active store is the process `OLLAMA_MODELS` value (with the default when unset); each store's `manifests/<host>/<namespace>/<model>/<tag>` JSON files are read; `size_bytes` sums config and layer sizes; weight and projector layers need their blob in `blobs/` (digest with `:` replaced by `-`) to count as present; other stores found are listed as inactive |
| `environment` | `process`, `user`, `machine`: filtered variables per scope, so conflicting values stay visible | `os.environ`; registry `HKCU\Environment` and `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment` |
| `storage` | `settings`, `drives`, `results`, `notes`, `skipped_drives` | the `profile_storage` report (this workstream's existing profiler); `measured` is that report's own time |
| `recommendations` | engine-model folder and cache / translation-memory folder | `hub.storage.recommend` from the same report |

Method gaps in the throwaway to fix in the tracked version: other store locations were a hard-coded
list (search configured and default locations instead, and accept a list from settings); one failing
query stopped the whole profile (each section must fail alone, recording `error` and keeping the
rest); `pwsh` is assumed present; the Ollama app settings (network exposure, context length) were not
read; the tracked version reads them from the app settings and the server log.

Consumers: WS09 (backup root), WS11 (daemon paths, live free VRAM and RAM), WS12 (TM location, D20),
WS17 (installed models), WS08 (setup screen), WS16 task 6 (settings the owner applies).

## Storage report schema (`profile_storage` report, `version` 1)

Written by `hub.storage.main()` to `reports/storage_profile_<time>.json` (git-ignored) or `--out`, only
for a real run (never for `--list` or `--dry-run`). Checked by `hub.storage.validate_report(report)`,
which returns a list of problems (empty when valid). Extra fields are allowed under version 1 (additions
only); a removed field or a changed type bumps `REPORT_VERSION`. Fixture:
`scripts/.shared/hub/tests/fixtures/pcprofile/storage_report_v1.json` (invented values).

| Field | Type | Meaning |
|---|---|---|
| `version` | int | `1`; any other value stops validation with one message |
| `created` | str | local time, `YYYY-MM-DDTHH:MM:SS` (no offset) |
| `platform` | str | `platform.platform()` on Windows; `system-release-machine` elsewhere (no subprocess) |
| `settings` | object | `size_mib` int, `max_seconds` number, `random_reads` int, `fsync_writes` int, `model_gib` number, `cache_gib` number (after clamping) |
| `drives[]` | drive | every drive letter (Windows) or the root volume (elsewhere) |
| `candidates[]` | object | `folder` str, `drive` drive, and exactly one of `skipped` (str, the refusal or free-space reason) or `measure` |
| `recommendation` | object | `engines` and `cache`: `folder` (str or null) and `reason` (str); `excluded`: `engines[]` and `cache[]` of `{folder, reason}` |
| `notes[]` | str | caveats shown to the owner |

Drive (`DriveInfo`): `root` str; `drive_type` one of `fixed`, `removable`, `network`, `cdrom`, `ramdisk`,
`unknown`; `media` one of `ssd`, `hdd`, `unknown`; `bus` str (`nvme`, `sata`, `usb`, ... or `unknown`);
`product` str (may be empty); `filesystem` str; `total_bytes`, `free_bytes`, `sector_bytes` int or null.

`measure`: `probe_folder` str, `cleanup_ok` bool, optional `error` str, and the phases below. Without
`error` all four phases are present; with it, the phases after the failing one are absent. Booleans never
count as numbers. `read_mode` is `unbuffered` (OS cache bypassed), `fadvise` or `buffered` (both
`possibly_cached: true`).

| Phase | Fields |
|---|---|
| `seq_write` | `bytes` int, `seconds` number, `mb_per_s` number or null, `time_limited` bool |
| `seq_read` | as `seq_write`, plus `read_mode` str and `possibly_cached` bool |
| `random_read` | `count` int, `p50_ms`, `p95_ms` number or null, `block_bytes` int, `iops` number or null, `read_mode`, `possibly_cached`, `time_limited` |
| `fsync` | `count` int, `p50_ms`, `p95_ms` number or null, `time_limited` bool |

## Setup gaps (reported by `translate.py pc_profile --gaps`)

Each gap: `gap_id`, `severity`, `evidence` (section and field), `detail`, `fix` (a command or a
setting to hand to the owner, never applied by the hub). Gap rules found on the owner's PC so far:

| Gap id | Rule |
|---|---|
| `env.ollama_models_machine_project` | Machine-scope `OLLAMA_MODELS` points at a source project folder, or differs from the user or process value |
| `store.multiple` | More than one model store holds manifests; inactive stores waste disk and confuse tools |
| `store.blob_missing` | A manifest's weight blob is absent |
| `ollama.network_exposed` | The Ollama server listens on all interfaces (plan 5.6, D9) |
| `ollama.context_length` | The configured default context length is far above what the hub sends (plan 5.6: 262144 configured against 4096 recommended, D9) |
| `models.missing` | A model the registry or the selection expects is not installed (for example the embedding model or the round-1 candidate) |
| `gpu.sysmem_fallback` | NVIDIA Sysmem Fallback policy not set to "Prefer No Sysmem Fallback" (D10), when it can be read |

## Follow-up tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | Document the storage report JSON schema here and add a schema test | CLOUD | Test loads a fixture report |
| 2 | Run the suite on the cloud interpreter (non-Windows paths have never run) | CLOUD | Counts recorded; non-Windows failures fixed or marked Windows-only with a reason |
| 3 | Owner runs `--list`, then `--dry-run`, then real folders | LOCAL | Owner reviews the recommendation |
| 4 | Verify SSD, HDD and bus detection and network share behavior on real drives | LOCAL | Results per drive recorded here |
| 5 | `--size-mib 512` run on the HDD for a fair sequential figure | LOCAL | Figure recorded |
| 6 | C14 schema (`schema.py`) and loader: validates `profile_version`, requires `measured` and `source` per section, flags point-in-time fields as stale snapshots | CLOUD | Fixture profiles: valid, missing source, unknown version, section with `error` |
| 7 | Model-store reader working on a fixture store tree (manifests and blobs) | CLOUD | Fixture with one complete model and one missing blob |
| 8 | Environment filter (prefixes and credential-looking names) | CLOUD | A fixture `OLLAMA_API_KEY`-style name is never copied |
| 9 | Gap rules above, each with a triggering and a passing fixture profile | CLOUD | One test pair per gap id |
| 10 | Windows probes (registry, ctypes, `nvidia-smi`, CIM, Ollama app settings), each section failing alone | CLOUD (written, import-guarded), LOCAL-VERIFY | Owner runs `translate.py pc_profile --write` and `--gaps`; output reviewed; no owner value enters a tracked file |
| 11 | Live readers for free VRAM, RAM and disk for WS11 and WS10 | CLOUD (interface and fake), LOCAL-VERIFY | Consumers never read these from the stored profile |

## CLI output for the UI

Everything below is `translate.py pc_profile`. No UI surfaces it yet (sidebar and dashboard are another
stream's).

| Output | Fields | Notes |
|---|---|---|
| `--live` | one text line per GPU and one for RAM: `VRAM <name>: X GiB free of Y GiB`, or `unknown (<reason>)` | exit 0, or 1 when a reading failed; refuses `--write`, `--show`, `--gaps` (exit 2) |
| `--live --json` | `live.vram[]` and `live.ram`: `kind`, `target`, `free`, `total` (bytes or null), `measured`, `source`, `error` | measured on each call; never the stored profile |
| `--json`: `profile.ram` | `modules[]`: `bytes`, `speed_mhz` (rated), `configured_mhz` (running), each int or null; `modules_error` on failure | Windows only; absent on macOS |
| `--json`: `profile.gpu` | `sysmem_fallback`: `driver_default`, `prefer_no_sysmem_fallback`, `prefer_sysmem_fallback`, `unknown_<n>` or null; `sysmem_fallback_programs`: program to policy, only where `ollama.exe` or `llama-server.exe` differs; `sysmem_fallback_error` | Windows with an NVIDIA GPU only |
| text summary | new `Fallback:` and `Modules:` lines | |
| gaps | `gpu.sysmem_fallback` now fires from the real reading | judged on what the two Ollama programs get |

## Windows-specific notes

Drive type and bus detection, registry, ctypes and CIM probes are Windows-only: LOCAL-VERIFY.

## Open items found

- `scripts/.shared/commands/cmd_test.py` (WS01) `_patterns` docstring explains per-file runs by the
  `platform.platform()` subprocess in `test_storage.py`. Task 2 removed that subprocess and
  `test_storage.py` now imports `_hub_env` itself, so the docstring's example is out of date; the
  per-file runs stay useful for other files. For WS01 to reword.
- WS20 `shapes` entropy rule misses about 1 in 3,000 random 40-character urlsafe tokens (5 to 7 in
  20,000 draws score under the 4.3-bit threshold; example `9EEgDADBpfEnHZGNkk2nPmjgG9GWgHBd48GkDGHf`, 4.24
  bits). That made `test_random_token_caught` flaky; this workstream made the test seeded (coordinator
  request, 2026-11-29). Whether the rule itself should catch those tokens is for WS20 to decide.
- Live VRAM uses the `nvidia-smi` query (one short process per read). Plan 6.4 names NVML
  (`nvmlDeviceGetMemoryInfo`); an NVML reader through ctypes would avoid the process. For WS11 to decide
  when admission runs every batch.
- Whether `profile.json` and the storage report should merge into one file or stay two (the first
  profile copied the storage report into the `storage` section).

## Status log

(Contributor appends dated lines here.)

- 2026-11-29: read-only PC setup check built. `scripts/pc_profile.py` (human summary, `--json` for the
  configuration screens, `--write`, `--show`, `--gaps`, `--expect TAG`) and `scripts/.shared/hub/pc_profile/`
  (`schema.py`, `loader.py`, `probes_common.py`, `probes_windows.py`, `probes_macos.py`, `model_store.py`,
  `collect.py`, `gaps.py`). Profile saved only with `--write`, to `%LOCALAPPDATA%\saropa-translate\profile.json`
  (Windows) or `~/Library/Application Support/saropa-translate/profile.json` (macOS).
  - C14 additions: sections `ollama_settings` (app `db.sqlite` settings row read-only: `expose`, `models`,
    `context_length`, `airplane_mode`, `auto_update_enabled`; last `server config` line of `server.log`;
    legacy `settings.json` `modelLocation`), `disk` (free and total per role) and `tools` (PATH lookup only);
    top-level `platform_name`; `ram.unified_memory`; macOS GPU rows carry `metal_family`, `cores`,
    `unified_memory`.
  - Task 6: done (schema and loader; fixtures for valid, missing source, unknown version, section with error).
  - Task 7: done (fixture store: complete model and missing weight blob).
  - Task 8: done (credential-looking names dropped, tested with a fake `OLLAMA_API_KEY`).
  - Task 9: done for the seven listed gap ids plus `ollama.not_installed`, `store.active_missing`,
    `ollama.app_store_mismatch`, `gpu.none`, `gpu.mac_intel`, `ram.low`, `disk.store_low`, `python.old`,
    `tools.nvidia_smi_missing`, `probe.<section>_failed`; each gap carries Windows or macOS "what to do" text.
    `gpu.sysmem_fallback` fires only when the policy is read; no reader exists yet (stays `None`).
  - Task 10: Windows probes written; one real run on the owner's PC (2026-11-29) completed with every section
    filled and six gaps reported. Not built: RAM module list (CIM through `pwsh`), Sysmem Fallback reader.
  - macOS probes (`sysctl`, `vm_stat`, `system_profiler -json`, `launchctl getenv`, `Ollama.app` Info.plist,
    `~/.ollama`, `~/Library/Application Support/Ollama/db.sqlite`): tested with synthetic fixtures through the
    injectable runner only; **unverified on a real Mac**, including the app database path and the log path
    `~/.ollama/logs/server.log`.
  - Task 11 (live readers for WS11 and WS10): not started.
  - Tests: `test_pcprofile_probes.py` 12, `test_pcprofile_gaps.py` 15; suites tooling and hub: 274 ran,
    all passed (Windows, Python 3.14.5).
- 2026-11-29 (cloud, Linux, Python 3.13.18): tasks 1 and 2.
  - Task 1: done. Schema documented above ("Storage report schema"); `hub.storage.validate_report`
    added; fixture `fixtures/pcprofile/storage_report_v1.json` (measured, failed-measure and skipped
    candidates). `ReportSchemaTests` in `test_storage.py`: 12 tests (fixture valid, `recommend()` on the
    fixture reproduces its recommendation, unknown version, missing field, non-object, bool as int,
    unknown drive and media labels, candidate with both or neither outcome, missing phase, unknown read
    mode, extra fields allowed, null pick needs a reason). The real-run tests also validate the saved report.
  - Task 2: done. `test_storage.py` on Linux: 35 ran, 34 passed, 1 skipped
    (`test_windows_reads_bypass_os_cache`, Windows-only by design: `FILE_FLAG_NO_BUFFERING`).
    Found and fixed: `platform.platform()` runs `uname -p` as a subprocess off Windows; the report now
    uses `_platform_text()` (no process off Windows, unchanged on Windows). `test_storage.py` now imports
    `_hub_env` (it lacked it, contributor rules 2.2). Non-Windows paths otherwise give `unknown` drive
    labels and the root volume for `--list`, as designed.
  - Unverified: `_platform_text()` on Windows (the branch is `platform.platform()`, as before), LOCAL-VERIFY.
- 2026-11-29: `scripts/pc_profile.py` moved to `translate.py pc_profile` (`scripts/.shared/commands/cmd_pc_profile.py`), same flags, output and exit codes. Tests: `scripts/build.py test` tooling 52, i18n 278, bench 43, hub 620, models 24, all passed (8 skipped); Python 3.14, Windows.
- 2026-11-29 (cloud, Linux, Python 3.13.18): task 11.
  - Task 11: done for the CLOUD part. `hub/pc_profile/live.py`: `LiveResources` interface (`free_vram()`,
    `free_ram()`, `free_disk(folder)`), `LiveReading` (kind, target, free and total bytes, `measured`,
    `source`, `error`), `has_room()` that refuses unknown values, `SystemResources` (reads on every call:
    `nvidia-smi` query on Windows and Linux, unified memory on macOS; `GlobalMemoryStatusEx`, `vm_stat`
    or `/proc/meminfo`; `shutil.disk_usage`) and `FakeResources` for WS11 and WS10 tests (values, read
    log, failures on demand). Readers never open `profile.json`. `test_pcprofile_live.py`: 18 tests.
  - WS20 `test_random_token_caught` made deterministic (seeded draws, measured miss rate allowed).
  - LOCAL-VERIFY: `bugs/human/WS18_LIVE_READERS_WINDOWS_CHECK.md` (real GPU, RAM and the PR #23
    platform text).

- 2026-11-29: Windows remainder of tasks 10 and 11. RAM module list (`Get-CimInstance
  Win32_PhysicalMemory` through `pwsh`, else `powershell`), Sysmem Fallback reader
  (`pc_profile/nvidia_drs.py`, NVAPI driver settings, no admin, never writes) and `pc_profile --live` over
  the task 11 readers. One read-only run on the owner's PC: `--live` returned VRAM and RAM, the module list
  was filled and the policy read as `driver_default` (nothing stored).
  - Unverified: setting id `0x10ECECC9` and values 0, 1, 2 come from nvidiaProfileInspector issue 166, not
    from NVIDIA headers, and the driver does not list the id by name. LOCAL-VERIFY: the owner sets Prefer
    No Sysmem Fallback in NVIDIA Control Panel and the check must then read `prefer_no_sysmem_fallback`.
  - Unverified: everything macOS, as before.
- 2026-11-30: checked against the code on `build/plans` (suites not re-run). Tasks 1, 2 and 6-9 are
  present. Tasks 10 and 11 are built, including the RAM module list and Sysmem Fallback reader; this
  supersedes "task 10 partly done" under "Latest status". Their LOCAL-VERIFY stays open
  (`bugs/human/WS18_LIVE_READERS_WINDOWS_CHECK.md`). Tasks 3-5 (LOCAL) stay open: no drive results
  recorded (`bugs/human/WS18_STORAGE_PROFILE_REAL_DRIVES.md`). "No UI surfaces it yet" under "CLI
  output for the UI" is out of date: the extension Setup > Settings tab uses `pc_profile` and
  `profile_storage`. Still open: `hub/pc_profile/gaps.py` `_inside_git_repo` has no absolute-path guard
  (WS22 open item 7); the `cmd_test.py` `_patterns` docstring still cites the removed
  `platform.platform()` call.
