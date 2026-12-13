# WS14: i18n suite on Python 3.14, and save over an open file

**Status: Closed 2026-11-30.** Verified by an agent on the owner's PC, 2026-11-30. `build.py full` on build/integ with D:\Tools\Python\Python314\python.exe (3.14.5): i18n suite 316 ran, OK, 5 skipped (no shipped catalogs). Atomic save with the file held by another process: the `.bak` holds the old content, the catalog is unchanged and no temp file is left, but the error is a raw `PermissionError: [WinError 5]` with no retry and no plain message. Filed as `plans/history/2026.11/2026.11.30/infra_i18n_cache_save_raw_error_when_file_held.md`.

Plan: `plans/history/2026.12/2026.12.13/ws14_port_hardening.md` task 4.

**Why:** the ported i18n tools were tested on Python 3.13 on Linux only. The owner's PC has 3.14,
and Windows refuses to replace a file another program holds open.

## Steps

```bat
py -3.14 --version
py -3.14 scripts\build.py test i18n
```

Then ask Claude on the PC to run one atomic save of a test catalog while the file is open in
Notepad, and check the `.bak` file appears.

## Pass

The suite passes (the cloud run was 278 ran, 5 skipped; a skip may become a pass on Windows). The
save succeeds or reports the lock clearly, and the `.bak` holds the old content.

## Record

Paste the counts in the project chat.
