# Windows-only code and real clients: checks on the owner's PC

Status: Open. Created 2026-12-13 from the workstream plans archived that day (WS11, WS18, WS20, WS22,
WS25, WS26 and the extension rebuild plan).

Why: this code was written in the cloud and tested with fakes; it calls Windows APIs, real drives or
real client programs, so only the owner's PC can show it works. An agent on the PC can do every item
except where it says "owner".

Where to record: under the item, with the date and what was printed. Move this file to
`plans/history/` when every item is recorded.

## Items

1. **Daemon signals** (WS11 task 4): `py -3 scripts\translate.py daemon signals`. Expected: each signal
   (last input, notification state, memory, GPU, PDH counters, keep-awake) prints a value or a clear
   "not available"; no traceback.
2. **Daemon locks** (WS11 task 5): start `daemon serve --no-browser` twice. Expected: the second is
   refused and names the first PID; after `taskkill /F` of the first, a new one starts and no child
   process is left behind (Job Object).
3. **Daemon soak** (WS11 task 9, owner queues the jobs under ruling D1): 24 hours with queued jobs.
   Expected: yield within 5 s in 20 of 20 trials; no run starts during a build or a fullscreen app.
4. **DPAPI key store** (WS20 task 2): save a fake key, read it back, then try to read the blob as
   another Windows user. Expected: the first two work; the other user fails with a clear error, and no
   key appears in any output.
5. **Drive profile** (WS18 tasks 3-5): `py -3 scripts\translate.py profile_storage --list`, then
   `--dry-run`, then the real folders; check SSD, HDD, bus and network-share detection per drive; one
   `--size-mib 512` run on the HDD. Expected: the recommendation names the fastest local drive; the
   figures per drive are recorded here. No owner value goes into a tracked file.
6. **Setup fixes** (WS22 task 6, owner): click through every Fix on Setup in a real VS Code window.
   Expected: each change matches its preview.
7. **Agent clients** (WS25 task 7): install the Claude Code plugin, check that the VS Code agent sees the
   tools, add the Claude desktop config, and approve one proposal end to end.
8. **Saropa Suite** (WS26 task 6): the Workspace daily report shows a Translate section, Capture shows
   the header line and signals, and Lints hard-coded strings appear in the key scan.
9. **Extension in a real window** (owner): the rebuilt screens have only been seen from fixture data;
   open each tab in a real VS Code window with a real project and note anything that looks wrong.
10. **Machine folder settings** (WS19 task 3, `docs/RELEASE.md` section 3): with no
    `SAROPA_TRANSLATE_SCRATCH_DIR` set, run `py -3 scripts\translate.py bad_translations --help`.
    Expected: the `--out` default is in the PC's own scratch folder, as before. Set
    `SAROPA_TRANSLATE_SCRATCH_DIR` to another empty folder in a new terminal and run it again: the
    default moves there. Then open Setup > After Translating, add a project script and open its Python
    list. Expected: the same Python installs as before (the tools folder included); a folder added to
    `SAROPA_TRANSLATE_PYTHON_ROOTS` is listed first. Setup's NVIDIA driver line still names the
    Windows `System32` folder.
