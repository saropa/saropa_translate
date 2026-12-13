# PC checks: the translation memory service on Windows (WS12 tasks 4, 5, 6 and Windows checks)

The Dart service `saropa_tm` in `tm/` was built and tested in the cloud on Linux on 2026-12-13 (schema,
migrations, loud failure, quality levels, `levels.jsonl` import, the loopback HTTP API, and the Python
client against the real service). What is left needs the owner's PC: Windows itself, real project data,
and the owner's approval of each import. Plan: `plans/history/2026.12/2026.12.13/ws12_tm_service.md`.

## 1. The service and its tests on Windows

Why: the `sqlite3` package fetches or builds SQLite through Dart build hooks, which were only run on
Linux. Windows file locking and paths are unverified.

- [ ] In a console at the repository root:

  ```bat
  cd tm
  dart pub get
  dart test
  cd ..
  py -3 scripts\build.py test tm hub
  ```

  Expected: `dart test` ends with `All tests passed!` (58 tests on Linux); `build.py` reports `tm PASS`
  (not SKIPPED) and `hub PASS`.
- [ ] Start the service against a scratch hub folder (not the real one):

  ```bat
  mkdir D:\tmp\tm_check
  dart run tm\bin\saropa_tm.dart serve --hub D:\tmp\tm_check
  ```

  In a second console:

  ```bat
  py -3 -c "import sys; sys.path.insert(0, r'scripts\.shared'); from hub.memory import tm_client; print(tm_client.connect(r'D:\tmp\tm_check').health())"
  ```

  Expected: `Health(api=1, service_version='0.1.0', schema_version=2, database_state='ready', writes_allowed=True)`.
  Press Ctrl+C in the first console: `D:\tmp\tm_check\tm.service.json` is gone afterwards.
- [ ] Token file permissions: while the service runs, sign in as another Windows user (or run
  `icacls D:\tmp\tm_check\tm.service.json`) and confirm only your account can read the file. Repeat
  under `%LOCALAPPDATA%\saropa-translate\` once the service runs there. Expected: no other account
  is listed with read access.
- [ ] Delete `D:\tmp\tm_check` afterwards.

## 2. Import the interim quality-level history (task 7, real data)

Why: each project's `.saropa\translate\levels.jsonl` holds the C12 level history written before the
memory existed. The import is all-or-nothing, skips records already imported, and has a dry run.

- [ ] For each registered project that has the file, dry run first:

  ```bat
  dart run tm\bin\saropa_tm.dart import-levels --hub "%LOCALAPPDATA%\saropa-translate" --project <project> --dry-run D:\src\<project>\.saropa\translate\levels.jsonl
  ```

  Expected: one JSON line with `lines` equal to the file's non-empty line count, `imported: 0`.
- [ ] If the counts look right, run the same command without `--dry-run`. Expected: `imported` equals
  `lines` the first time; a second run shows `imported: 0` and `skipped` equal to `lines`.

## 3. Task 4: importers from the real caches (agent work on the PC, needs approval)

Not built yet: reading the old per-project caches and stores into the memory needs those files, which
cloud sessions cannot see. A PC session builds it on the service's `put` call, with every value passing
the Python validators first (plan 7.6 import rules: a failing value is imported as `bad`, never as a
reuse hit), and a dry run that prints the count per status.

- [ ] Start a session on the PC for "WS12 task 4: TM importers". Approve each project's import after
  its dry-run counts.

## 4. Task 5: export to the data repository and rebuild

The `export` call is built and tested (sorted JSONL per locale, byte-stable). Left: the real export to
the separate data repository (D20, default `saropa_translate_data` next to the hub repository) and a
rebuild-from-export command.

- [ ] A PC session adds the rebuild command and checks that import, export, rebuild, export gives
  byte-identical files (plan 7.7). Then the owner commits the first export to the data repository.

## 5. Task 6: read-only inspection with saropa_drift_advisor

- [ ] Open `%LOCALAPPDATA%\saropa-translate\tm.sqlite` read-only with saropa_drift_advisor in VS Code
  (plan 7.2.1). Expected: tables `source_strings`, `translations` (with `level`), `usages`,
  `usage_values` and `events`; `PRAGMA user_version` is 2. The inspection must not change the file
  (its modified time stays the same).

## 6. The hub using the memory (wiring, 2026-12-13)

Why: the daemon starting the service, the outbox and reuse were tested against a fake service and once
against the real one on Linux; Windows process start and stop are unverified.

- [ ] Build the service once: `cd tm` then `dart build cli -o build` (writes
  `build\bundle\bin\saropa_tm.exe` and `build\bundle\lib\*.dll`; `dart compile exe` refuses because
  sqlite3 has a build hook).
- [ ] Start the helper (`py -3 scripts\translate.py daemon serve`). Open
  `%LOCALAPPDATA%\saropa-translate\daemon\status.json`: within a minute its `memory` block says
  `"state": "ready"`. No console window opened for the service.
- [ ] Stop the helper with Ctrl+C. Expected: no `saropa_tm.exe` left in Task Manager. If
  `tm.service.json` is still in the hub folder, note it (Windows ends the process without a clean stop;
  the next start replaces the file).
- [ ] With the helper stopped, translate one string with `translate.py run` on a test project. Expected:
  `%LOCALAPPDATA%\saropa-translate\tm_outbox.jsonl` gains lines; start the helper again and the file is
  gone within a minute (`memory.replayed` in `status.json` counts them).
- [ ] Translate the same English into the same language in a second project. Expected: the run reports it
  written without a model call (the value's provenance model is the first project's model).

## 7. The memory on the Activity screen and in the packaged extension (2026-12-13)

Why: the memory line and the packaged service were tested in the fake screen and on Linux (`dart build cli`
bundle started without the Dart SDK on PATH); the Windows build, the .vsix and the installed extension are
unverified.

- [ ] With the helper running and the memory ready, open Translate > Activity. Expected: the line
  "Translation memory: working..." under the lists' header. Stop the service from Task Manager
  (`saropa_tm.exe`): within a minute the line turns red and says the service stopped, with "Details: ...".
- [ ] Open the browser dashboard's Activity page with the helper running. Expected: under the job tiles a
  "Translation memory" badge with the same state words, details and waiting count.
- [ ] Run `py -3 scripts\build.py package` with the Dart SDK on PATH. Expected: "package: built the translation
  memory service into tool/tm/build", then the usual clean result. If it is refused, note the file and
  the reason (a `.pdb` or other file in `bundle\lib`, or a drive path or user name in `sqlite3.dll`).
- [ ] Open the .vsix as a zip. Expected: `extension/tool/tm/build/bundle/bin/saropa_tm.exe` and the
  `.dll` files in `extension/tool/tm/build/bundle/lib/`.
- [ ] Install that .vsix, rename `tm\build` in the checkout and take `dart` off PATH (so only the shipped
  program can be used), then start the helper from the extension. Expected: the Activity line says
  working; `status.json` `memory.state` is `ready`.
- [ ] Without the Dart SDK on PATH, `py -3 scripts\build.py package` stops with "the Dart SDK (dart) must be
  on PATH to build the translation memory service" and leaves no .vsix.

## Record

Tick the boxes here and note any failure output under the step. Delete this file once every step is done.
