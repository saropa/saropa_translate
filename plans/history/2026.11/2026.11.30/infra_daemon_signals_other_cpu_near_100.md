# BUG: daemon signals reports other_cpu_pct near 100 on an idle PC

**Status: Fixed**

Created: 2026-11-30
Area: Tooling (daemon signals, Windows)
File: `scripts/.shared/daemon/signals_windows.py` (`CpuMeter.other` line ~139, `Win32Native.cpu_total_pct` line ~321)
Locales: all
Severity: Medium

---

## Summary

`translate.py daemon signals` printed `"other_cpu_pct": 99.5` and then `97.2` while Windows reported total CPU
at 6 to 8% (`\Processor(_Total)\% Processor Time` sampled three times: 8.0, 6.3, 6.4; `Win32_Processor
LoadPercentage` 8). The admission rules read this value, so the daemon would treat an idle PC as busy.

---

## Attribution Evidence

```bash
grep -n "other_cpu_pct\|def cpu_total_pct" scripts/.shared/daemon/signals_windows.py
# signals_windows.py:201: other_cpu_pct=self.cpu.other(self._try(self.native.cpu_total_pct)),
# signals_windows.py:321: def cpu_total_pct(self) -> float:
```

---

## Reproducer

On the owner's PC, 2026-11-30, build/integ d826dd6, read-only:

```
D:\Tools\Python\Python314\python.exe scripts\translate.py daemon signals
```

Other fields were plausible: `free_vram_bytes` matched nvidia-smi, `on_ac` true, `notification_state`
`accepts_notifications`.

---

## Root Cause

Confirmed 2026-11-30. `Win32Native._pdh_query` primed the query and `cpu_total_pct` collected again at once.
`% Processor Time` is a rate between two collections, and Windows updates idle time on its clock tick.

Probe on the owner's PC, 8 readings per span between the two collections, idle PC:

| Span | Results |
|---|---|
| 0 ms | 0.0 seven times, 100.0 once |
| 1 ms | 100.0 seven times, 78.4 once |
| 5 ms | 4 failures (0x800007D6), then 0.0, 100.0, 78.6, 100.0 |
| 20 ms | 3 failures, 3.3 to 26.6 |
| 100 ms | 0.0 to 84.3 |
| 1 s | 2.9 to 12.8, no failures |

`CpuMeter.other` is not at fault: own percent is `100 * process_time delta / (wall * logical CPUs)`, the same
all-CPUs scale as `_Total`, and is subtracted over the interval between readings.

`GPU Process Memory(*)\Dedicated Usage` does not have the priming defect: one collection returned 35 instances.
The reader still returned an empty list for them (see the Finish Report).

Second path: `worker.run_job` reads the signals before every string, so a running `daemon serve` can read
milliseconds apart (not only every 2 s). The first fix (f5a0dd0) made each such read sleep out the rest of 1 s.

---

## Fix

- f5a0dd0: `Win32Native._collect_rate` waits until 1 s has passed since the last collection.
- Follow-up: `WindowsSignals._other_cpu` reuses the last value for reads within 1 s, without collecting and
  without resetting `CpuMeter`. Only the first reading after priming waits.
- Unknown reading: stays None (also when reused). Admission blocks with reason `cpu` when the 5-minute average
  is None, which is the case while any sample in the window is unknown or the window is not yet covered.

Files: `scripts/.shared/daemon/signals_windows.py`, `scripts/.shared/daemon/signals.py`,
`scripts/.shared/daemon/admission.py`, `scripts/.shared/daemon/tests/test_daemon_windows.py`,
`scripts/.shared/daemon/tests/test_daemon_admission.py`, `CHANGELOG.md`.

Tests: see the Finish Report.

Live check (`translate.py daemon signals` against `\Processor(_Total)\% Processor Time` sampled each second at
the same time): 3.5 vs 3.1 to 5.3; 1.8 vs 1.2 to 3.1; 13.1 vs 13.1 to 13.4. A long-lived reader waited 1.24 s on
its first CPU reading and 0.000 s afterwards. `daemon serve` itself was not started.

---

## Environment

- saropa_translate commit: build/integ d826dd6
- Python version: 3.14.5
- PC: AMD Ryzen 9 3900 (24 logical processors), Windows 11 10.0.22631

---

## Finish Report (2026-11-30)

### Defects

1. The CPU counter was collected twice with almost no gap, so `other_cpu_pct` read near 100 or failed.
2. `PdhGetFormattedCounterArrayW` returns a signed 32-bit status through ctypes. `PDH_MORE_DATA`
   (0x800007D2) arrived as -2147481646 and never compared equal, so the GPU process list was always `{}`
   and admission saw no other GPU users.
3. The counter that was read, `GPU Process Memory\Dedicated Usage`, does not give the memory a process
   holds on the card (evidence below). With defect 2 fixed alone, `dwm.exe` would have blocked every job.
4. A failed GPU counter or process listing was reported as an empty value, which admission accepted. The
   module header, `signals.py` and WS11 open item 5 state that an unreadable signal blocks; no ruling in
   favor of accepting it was found.
5. GPU figures were read before the collection that refreshes them, so they were one collection old.
6. The own-CPU interval started when `CpuMeter` was created, not when the PDH counter was primed.
7. The return value of `PdhCollectQueryData` was not checked.

### GPU memory evidence

RTX 3070 (8192 MiB), read-only, three samples with all counters in one `Get-Counter` call, MiB:

| Figure | Value |
|---|---|
| nvidia-smi `memory.used` | 4603 to 4613 |
| Adapter dedicated usage | 4613 to 4622 |
| Sum over processes, dedicated usage | 7479 to 7488 |
| Adapter local usage | 3015 to 3025 |
| Sum over processes, local usage | 3096 to 3106 |
| `dwm.exe` dedicated usage / total committed / local usage | 3150 / 1012 / 371 |
| `firefox.exe` (one GPU process) same three | 854 / 896 / 103 |
| `handy.exe` same three | 1831 / 1863 / 1831 |

The per-process dedicated figures add up to more than the whole card had in use, and `dwm.exe` shows more
dedicated memory than it has committed in total, so they cannot all be true. The hub's ctypes reading matched
`Get-Counter` for the same instances, so decoding, units and structure layout were not the cause. All counter
process ids belonged to live processes. A second adapter instance held no dedicated memory.
`nvidia-smi` shows per-process memory as N/A under WDDM.

The source is now `GPU Process Memory\Local Usage` (memory resident on the card). Its per-process sum is
within 81 MiB of the adapter's local usage (memory shared between processes is counted in each). Values are
still summed per image name across adapters and processes.

### Changes

- Collections are at least 1 s apart; reads inside that span reuse the last CPU value, including unknown.
- The GPU size status is masked to 32 bits. Success with zero instances is an empty list; any other status
  raises.
- GPU memory per process is read from `Local Usage`.
- `Snapshot.other_gpu_process_bytes` and `busy_processes` are `None` when unreadable. An empty process
  listing counts as unreadable. The GPU list is also unknown without the process list, because Ollama's
  memory cannot be told apart. Admission blocks on `None` with `gpu_busy` or `busy_process`.
- The CPU is collected before the process list and the GPU figures are read.
- `Win32Native.prime` and `CpuMeter.restart` start both CPU intervals together.
- A failed collection raises for the CPU and marks the GPU figures unreadable.
- `Snapshot.ollama_cpu_pct`: `GetProcessTimes` of the Ollama processes over the same interval and
  all-processor scale as `other_cpu_pct`. Unknown when a process cannot be read or the set of Ollama
  process ended in the interval; one that started in it counts in full. `other_cpu_pct` still includes it; no
  rule reads it.
- A `cpu` block carries `pct` and `ollama_pct` (5-minute averages) in `reason_params`, in the status
  `reason_text` and, for a run that stops, in the `job_end` log record. The yield parameters of other
  reasons are now passed on the same way.
- `daemon signals` adds `would_run`, `blocked_by`, `judged_on_one_sample` and `not_judged`.
  `admission.decide_single_sample` calls `decide` with the one reading held for the timed windows. The
  Settings developer panel lists every key of this output, so the verdict appears there.
- `bugs/human/WS11_DAEMON_ON_WINDOWS.md` no longer says to ignore `other_cpu_pct`.

Files also include `scripts/.shared/daemon/service.py`, `scripts/.shared/commands/cmd_daemon.py`,
`scripts/.shared/hub/l10n/locales/en/daemon.json`, `scripts/.shared/daemon/tests/test_daemon_settings.py`
and `bugs/human/WS11_DAEMON_ON_WINDOWS.md`.

### Review fixes

- A `fullscreen` block raised TypeError in `Service._set` (its reading is named `state`), before a start and, with
  the yield parameters now passed on, mid-run. `_set` takes the parameters as one mapping.
- The CPU and Ollama averages are weighted by the time each reading covers.
- A `cpu` block with no average yet says the load is not measured.
- `daemon signals` lists `engine` and `gpu_lock` under `not_judged`; its prose comes from the catalog.
- No extra GPU guard for memory moved off the card. Committed memory would block on `dwm.exe` (1012 MiB);
  other counters were not measured.

### Tests

| File | Run | Passed | Skipped |
|---|---|---|---|
| `test_daemon_windows.py` | 31 | 30 | 1 |
| `test_daemon_admission.py` | 24 | 24 | 0 |
| `test_daemon_settings.py` | 27 | 26 | 1 |
| `test_daemon_queue.py` | 22 | 22 | 0 |
| `test_daemon_rotation.py` | 5 | 5 | 0 |
| `test_daemon_scheduler.py` | 14 | 14 | 0 |
| `test_daemon_schema.py` | 22 | 22 | 0 |
| `test_daemon_server.py` | 29 | 29 | 0 |
| `test_daemon_live_actions.py` | 13 | 13 | 0 |
| `test_daemon_agents.py` | 14 | 14 | 0 |
| `test_l10n_config.py` | 8 | 8 | 0 |
| `test_l10n_hardcoded.py` | 11 | 11 | 0 |
| `test_configcheck_catalogs.py` | 15 | 15 | 0 |
| `test_engine_followups.py` | 37 | 37 | 0 |

### State of this PC at the last reading

A job would not start: `user_input` (PC in use), `gpu_busy` (`handy.exe`, 1.92 billion bytes resident, which
its dedicated and committed figures also show), `ram` (5.0 GB free, 8 GB needed) and `busy_process`.
Without user input, the other three remain while those programs stay as they are. The `busy_process` rule
matched `dart.exe` processes that VS Code started through `cmd.exe`, and `python.exe` processes running under
a shell for several days. No system process exceeded 1 GiB.

### Unverified

- `daemon serve` was not started.
- Task Manager's per-process column was not read.
- No external figure confirms a single process's local usage; the check is against the adapter totals.
- A process whose memory was moved off the card does not count. Whether a game starting while the model is
  loaded can stay under 1 GiB resident for that reason was not tested.
- Ollama CPU was measured only while idle (0.0), with no model loaded.
- Real PDH failures, an empty GPU instance set, and sleep and resume were not exercised on hardware.
- The Settings panel was not viewed in the extension host.
- Step 3 of the human check (a game appears in the GPU list) has not been run.

### Observed, not changed

- Plan 6.4 names the `Dedicated Usage` counter; the code no longer reads it.
- Plan 6.4 subtracts only the daemon's own CPU. The same section states that load is judged from other
  processes only, and names only the model's GPU use as expected.
- The wait before a first start is intended: `SignalHistory` does not report a window it has not covered,
  and `test_fresh_history_is_not_quiet` asserts it.
- After a sleep shorter than the 10-minute history but longer than a rule's window, one new sample
  satisfies that window.
- The extension status bar shows the catalog text of the reason code, so it does not show Ollama's share.

---

## Addendum (2026-11-30): editor background processes under `busy_process`

The owner approved letting through the processes an editor starts on its own. On this PC the `dart.exe`
processes that matched the rule were VS Code's `flutter daemon` and the saropa_lints analysis server, both
started through `cmd.exe`. `is_editor_background` now reads the command line of a `dart.exe` that would
block and lets it through for these signatures only:

- `language-server` with `--protocol=lsp` and `--client-id=`
- `tooling-daemon --machine`
- `devtools --machine --allow-embedding`, and `devtools --no-launch-browser`
- `flutter_tools.snapshot daemon`
- `saropa_lints[-version]/bin/lsp_server.dart` with no further arguments

An unreadable command line still blocks. Other images are matched as before. The command line is read with
`NtQueryInformationProcess` (`ProcessCommandLineInformation`).

Tests: `test_daemon_windows.py` and `test_daemon_admission.py` 57 passed, 1 skipped;
`test_l10n_hardcoded.py` 11 passed.

Live: the real reader returned the command line of all 12 running `dart.exe` processes and all 12 matched.
`daemon signals` still reported `busy_process`, with `python.exe` as the only entry. The matched processes
were a `publish.py` run in a VS Code terminal (real work) and `python.exe -` processes under `bash.exe`
started 2026-11-26 to 2026-11-28 that had used 4984 to 23391 CPU seconds. Python matching was not changed.

Unverified: `daemon serve` was not started; no real build was started to watch it block; editors other than
VS Code and an AOT `dartaotruntime.exe` server were not observed.
