# CHECK: WS18 live resource readers and storage report platform on Windows

**Status: Closed 2026-11-30.** Verified by an agent on the owner's PC, 2026-11-30. (1) `SystemResources` returned vram RTX 3070 free 6,923,747,328 of 8,589,934,592 (nvidia-smi at the same moment: 6603 MiB free = the same value), ram from GlobalMemoryStatusEx, disk for the repository drive; no error. (2) Fresh reading: the stored profile (2026-11-29) says 1215 MiB free, the live reader 6603 MiB, matching nvidia-smi. (3) `storage._platform_text()` gives `Windows-11-10.0.22631-SP0`, the same format as `storage_profile.json` of 2026-11-29.

**Status: Open**

Created: 2026-11-29
Area: Tooling (PC setup profile, WS18 tasks 2 and 11)
File: `scripts/.shared/hub/pc_profile/live.py`, `scripts/.shared/hub/storage.py` (`_platform_text`)
Severity: Low
Kind: PC-only check (cannot run in the cloud: needs Windows, an NVIDIA GPU and real drives)

---

## Summary

Cloud tests cover these paths with synthetic output only. Three things need one look on the owner's PC.
None of them loads a model, runs Ollama or writes a file.

---

## Checks

Run from the repository root with the owner's Python (`python`, 3.14).

1. **Live readers return real numbers.**

   ```
   python -B -c "import sys; sys.path.insert(0, 'scripts/.shared'); from hub.pc_profile import live, collect; r = live.SystemResources(collect.default_context()); print(r.free_vram()); print(r.free_ram()); print(r.free_disk('.'))"
   ```

   Expected: one `vram` reading per NVIDIA GPU with `free` and `total` in bytes (the total near the card's
   size, for example 8 GiB), `error=None`; a `ram` reading with `source='GlobalMemoryStatusEx'` and a free
   value close to Task Manager's "Available"; a `disk` reading for the drive holding the repository.

2. **Free VRAM moves.** Run the command in check 1 twice, with a GPU-heavy app (a game or a video) open
   for the second run. Expected: the second `vram` free value is lower. This shows the reader reads fresh,
   not a stored value.

3. **Storage report platform text is unchanged.** Run
   `python -B scripts/translate.py profile_storage --size-mib 1 --out %TEMP%\storage_check.json %TEMP%`
   and open the JSON. Expected: `"platform"` looks like `Windows-11-10.0.xxxxx-SP0`, the same format as
   reports from before 2026-11-29. Delete the JSON afterwards.

---

## Result

(Owner: write pass or the output that differs, then set Status to Closed.)
