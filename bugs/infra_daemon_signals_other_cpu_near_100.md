# BUG: daemon signals reports other_cpu_pct near 100 on an idle PC

**Status: Open**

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

Not confirmed. To test first: `_pdh_query` primes the counter with `PdhCollectQueryData` and
`cpu_total_pct` collects again at once, so a one-shot reading spans microseconds. Also check whether the
value differs in a long-running `daemon serve`, where readings are seconds apart.

---

## Suggested Fix

Leave at least one second between the priming collection and the first reading (or return None for the first
reading), and add a test with a fake PDH layer that returns a near-zero interval.

---

## Environment

- saropa_translate commit: build/integ d826dd6
- Python version: 3.14.5
- PC: AMD Ryzen 9 3900 (24 logical processors), Windows 11 10.0.22631
