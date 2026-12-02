# CUDA memory fallback warning: NVIDIA App instructions and detection

The CUDA memory fallback warning stayed after "Prefer no fallback" was set in NVIDIA App, because the driver read used an NVAPI entry point that does not return this setting on driver 621.47 and reported "driver default". The setup steps also changed only Global Settings when an Ollama program had its own value, and the installed 0.3.0 extension still showed the earlier Control Panel only text.

## Evidence: driver value

- Setting id `0x10ECECC9`. Legacy `NvAPI_DRS_GetSetting` (`0x73BF8338`): status -160 (not found) for the base profile, no value in any of 8059 profiles. The base profile counted 2 settings and enumeration returned 1.
- The current driver database file `nvdrsdb0.bin` held the id once, in the base profile, with DWORD 1; the previous file `nvdrsdb1.bin` did not hold it.
- Newer entry point (`0xEA99498D`, one extra out-argument, as used by nvidiaProfileInspector): base profile status 0, value 1; `ollama.exe` profile value 1, inherited from global (location 1); `llama-server.exe` has no profile.
- After the change `read_sysmem_fallback()` returns `prefer_no_sysmem_fallback` with no program overrides on that PC.

## Evidence: old text on the card

- The installed extension `saropa.saropa-translate-0.3.0` was written at 12:05 AM on December 2; commit `0eaa583` is from 1:08 AM.
- Its bundled tool holds the earlier strings (`setup.instr.sysmem.open`, `.set`, `.apply`), `needs_admin=True` and the legacy entry point. A running health check was started from that bundled tool.
- `saropaTranslate.repoPath` points at the checkout, but `repoRoot` (`extension/src/paths.ts`) prefers the bundled tool.
- No cached report or background helper is involved: the "This PC" check rewrites the profile and reruns the setup check each time.
- Update action (not performed): build with `D:\Tools\Python\Python314\python.exe d:\src\saropa_translate\scripts\build.py package`, install with `code --install-extension d:\src\saropa_translate\saropa-translate-0.3.0.vsix --force`, then run "Developer: Reload Window" in each open VS Code window.
- No in-card control was added for picking up a newer build: the installed copy has no way to learn of an unpublished local build, the fix is in no published release, and the extension draws no "build is old" state.

## Changes

- `pc_profile/nvidia_drs.py`: the newer GetSetting entry point is asked first; the legacy one is limited as described below.
- Setup steps and gap advice: NVIDIA App path is Graphics > Global Settings > Driver Settings; the "Show Legacy Settings" hint is removed.
- A program with its own blocking value is named in an extra setup step and in `profile.gap.sysmem_fallback.fix_program`.
- The last setup step says what to do if the warning remains after Re-check.
- Tests: instructions-only list covers `gpu.sysmem_fallback` for refusal, writer, log, preview and fix kind; new tests for program overrides and entry point selection; fixtures and `settings.tab.test.ts` updated.
- `CHANGELOG.md` and `docs/OPEN_ITEMS.md` (D10) updated.

## Read hardening and the read value on the card

- Only the newer GetSetting entry point may report "not set". With the newer one missing, the older one's "not found" is unread; when the newer one fails, only a value the older one finds is used. Other statuses, a non-number setting type and unknown numbers are unread. A failed program lookup is listed in `sysmem_fallback_unread` and keeps the global value.
- Only a read `driver_default` or `prefer_sysmem_fallback` warns. Anything unread without a warning is an `ok` item with `neutral: true`: muted text, no status icon, not counted as open or fine, "Not checked" on the command line and report page.
- The card shows `facts` lines: the global value, each program's own value, each unread program (`docs/contracts/setup-check.md`).
- Constraints: the entry points and setting id are undocumented; behavior is verified on driver 621.47 only; a driver without the newer entry point never reports an unset policy.

## Review fixes

- `setup check` counts a neutral item as "not checked" in its summary line.
- A spilling global value warns when no program is read as "prefer no fallback", including when both program lookups fail.
- `sysmem_fallback_programs` lists every value stored in a program's own profile (setting location 0), also one equal to the global value, plus an inherited value that differs from it.
- `sysmem_fallback_unread` maps each program to the failure text, shown in the PC profile summary.
- `report-live.json` and `report-static.json` were regenerated with `extension/test/make_fixtures.py` under test cache isolation; every difference comes from this work (instruction text, `facts`, `neutral`).
- Not observed on a real PC: a program profile with its own stored value (the only live program read is inherited, location 1).

## Warnings on the touched card

- Setup, graphics driver memory fallback (Needs attention): fixed by the listed steps in the same card, followed by the Re-check button; the last step covers a warning that remains. The unread note is neutral information, not a warning. No other setup row was changed.

## Tests

- Python, cache isolated, `D:\Tools\Python\Python314\python.exe -B <file>` in `scripts/.shared/hub/tests` for `test_setup_*.py`, `test_pcprofile_*.py`, `test_report_*.py`, `test_l10n_*.py`: 393 run, 392 pass, 1 skipped, 0 fail.
- `npx tsc -p .` in `extension`, then `node --test` on the unit files that read the touched screens, strings and fixtures: 1323 pass, 0 fail.
- `scripts/build.py check --no-prompt`: passed.

## Unverified

- Whether NVIDIA App needs administrator rights for this setting.
- The NVIDIA App and Control Panel menu names for Program Settings.
- Stored values 0 and 2, and drivers other than 621.47.
- The updated card in a running VS Code window.
