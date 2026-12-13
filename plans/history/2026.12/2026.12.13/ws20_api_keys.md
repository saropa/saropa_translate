# WS20: API keys for engines that need them

> **Archived 2026-12-13.** CLOUD tasks done. Remaining Windows check is in `bugs/human/WINDOWS_AND_REAL_CLIENT_CHECKS.md`.

Status: CLOUD tasks 1, 3, 4 and 7 done (2026-11-29); task 5 done (secret scan in the pre-commit hook); task 6 done (registry field `needs_key`, dashboard key controls); task 2 LOCAL-VERIFY. Wave 3 (no dependency except WS01; needed before any cloud-API engine in WS10).
Mode: CLOUD with a fake protector; DPAPI behavior is LOCAL-VERIFY. Branch: `ws20-api-keys`. Owner
requirement R26. Hub plan sections: 5.11 (model choice), 6.1 (daemon host), 11 (per-machine state).

## Goal

The hub stores and uses API keys (secrets) for models and engines that need them, without a key ever
reaching the repository, a log, a report, an audit file, an error message or a command line.

## Rulings that bind it (owner, 2026-11-29)

- Storage: an encrypted file of the app's own, outside the repository.
- Keys never appear in the repository (it becomes public, R23), logs, reports, audit JSON (C5), error
  messages or command-line arguments.
- The web screen never shows a stored key: only present or absent, replace, delete.
- Tests use fake keys only.
- Cloud-API engines send project strings to an outside service: that needs an explicit per-project
  opt-in (user setting, default off; see open item 5).

## Design proposals (labeled proposals; the owner may change them)

- P1: encrypt with Windows DPAPI (`CryptProtectData` / `CryptUnprotectData`, current-user scope) via
  ctypes, standard library only; no hand-written cryptography.
- P2: entry through a hidden prompt (`getpass`), never an argument.
- P3: the model registry (WS17) marks which engines need a key.
- P4: a secret scan in the pre-commit hook.
- P5 (location): the per-machine folder of plan 11, for example
  `%LOCALAPPDATA%\saropa-translate\keys.dpapi`, or the folder the storage profile chooses (WS18).

## Open items (do not decide)

Checked against the code on 2026-11-29. Paths are under `scripts/.shared/` unless they start with
`dashboard/`.

1. **Open.** Other platforms: DPAPI is Windows only, and the standard library has no cipher. As built,
   other platforms get no key store (`hub/keystore/protector.py` `default_protector`,
   `hub/keystore/store.py` `default_path`).
2. Settled as a user choice (owner guidance R32), not built: a picker "also read a key from an
   environment variable", default **off** (as built: the store reads only its encrypted file,
   `hub/keystore/store.py`).
3. **Open.** Backup and moving keys to another PC (DPAPI current-user data does not decrypt
   elsewhere). No export or backup of keys is built (`hub/keystore/`).
4. **Open.** How the daemon running under Task Scheduler (WS11) reads the file. As built the daemon
   opens the current user's default store (`daemon/hub_backend.py` `_store`); no Task Scheduler code
   exists (WS11 open items).
5. Settled (owner guidance R32) and built: per-project toggle `allow_cloud_engines`, default **off**,
   with the disclosure shown by the toggle (`hub/keystore/optin.py`, `hub/settings/fields.py`,
   `hub/engines/__init__.py`, `dashboard/js/pages.js`).

## Owns

- `scripts/.shared/hub/keystore/` (new package; named `keystore`, not `secrets`, which would shadow the
  standard-library module under flat imports): `protector.py` (interface, DPAPI implementation, fake),
  `store.py`, `redaction.py` (named so the package's exported `redact` function does not shadow the
  module), `shapes.py` (key-shaped text detection, shared by the hook and the `keys` command), `optin.py` (task 7)
- `scripts/.shared/hub/l10n/locales/en/keys.json` (the `keys` catalog area, per the WS21 layout)
- `scripts/.shared/commands/cmd_keys.py` (the `keys` command of `scripts/translate.py`, formerly `scripts/keys.py`: `list` present/absent, `set` with hidden prompt, `delete`)
- `scripts/.shared/hooks/secret_guard.py` (new; the one-line call in `.githooks/pre-commit` is added by WS01 in
  the same PR, per contributor rules 7)
- `scripts/.shared/hub/tests/test_keystore_*.py`
- `changelog.d/ws20.md`

## Interface (contract C13)

```python
class Protector(Protocol):
    def protect(self, plain: bytes) -> bytes
    def unprotect(self, blob: bytes) -> bytes
class FakeProtector: ...          # tests only; reversible, clearly not encryption
class DpapiProtector: ...         # Windows, current user (proposal P1)

def key_status(engine_id: str) -> Literal["present", "absent"]
def get_key(engine_id: str) -> str          # for engine code only; never logged
def set_key(engine_id: str, value: str) -> None
def delete_key(engine_id: str) -> None
def redact(text: str) -> str                # replaces any stored key value with "[redacted]"
```

Consumers: WS10 (engines), WS17 (registry field `needs_key`), WS08 and WS13 (present or absent only),
WS11 (daemon; open item 4), WS07 (audit and reports must never include keys).

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | `Protector` interface and `FakeProtector`; store file format with a schema version | CLOUD | Tests with fake keys: round trip; the stored file never contains the plain key bytes |
| 2 | `DpapiProtector` via ctypes, import-guarded on non-Windows | CLOUD (written), LOCAL-VERIFY | On the owner's PC: protect, unprotect, and a blob from another user fails |
| 3 | `keys.py` with hidden prompt; refuses a key on the command line | CLOUD | Test: passing a key as an argument exits with an error that does not echo it |
| 4 | Redaction in every log and error path; a test that raises from engine code with a fake key and checks no output, log or exception text holds it | CLOUD | Passes for CLI, report, audit JSON and log outputs |
| 5 | Secret scan for the pre-commit hook (key-shaped strings, known provider prefixes, high-entropy tokens in staged files) | CLOUD | Fixture strings caught; normal files pass; hook line added with WS01 |
| 6 | Registry field `needs_key` and the screen's present / absent / replace / delete controls (with WS17 and WS08) | CLOUD | Screen fixture never renders a stored value |
| 7 | Per-project opt-in for cloud-API engines (`allow_cloud_engines`, default off, user setting) | CLOUD | Engine refuses to send strings for a project without the opt-in |

## Dependencies and parallelism

Needs WS01. Independent of WS02-WS09. Must land before any cloud-API engine in WS10.

## Windows-specific notes

DPAPI and `%LOCALAPPDATA%` are Windows-only: LOCAL-VERIFY. Tests always pass an explicit folder.

## Open items found

- Task 5 hook line: `.githooks/pre-commit` is WS01's file (WS01 task 6). Proposed line, after the spelling
  gate: `$PY scripts/.shared/hooks/secret_guard.py --staged $(echo "$all_files")` (or the same `xargs -0` form the
  spelling gate uses). `--staged` scans the index content, which is what the commit holds.
- Task 6: the registry field `needs_key` is WS17 task 10 (WS17 owns `model_registry.json`), and the screen is
  WS08 (not started). Both use `KeyStore.status_view(engine_ids)`, which carries status and allowed actions
  only and never unprotects a value.
- Task 7: WS07 (C15 settings) stores `allow_cloud_engines` per project (default off); WS10 cloud engines call
  `require_cloud_opt_in(project_id, project_settings)` before any request; the screen shows
  `optin.disclosure()` before the toggle can be switched on.
- Redaction limits: values are matched as exact text and as their percent-encoded form. `set_key` accepts
  printable ASCII without spaces or quotes (8 to 4096 characters) so `repr` and JSON forms equal the value.
  A key transformed another way (base64 in a Basic auth header) is not matched; WS10 engines should pass
  keys only in headers and route errors through `guard` / `guarded`.
- `guard()` (a `with` block) cannot stop Python linking the original exception as context; it scrubs the
  original in place (message redacted, traceback and frame locals dropped) and suppresses the link.
  `guarded(func, ...)` raises with no link at all and is the safer choice for engine calls.
- Open item 2 (environment-variable override) is not built: the store has no override.
- The per-machine default path (`%LOCALAPPDATA%\saropa-translate\keys.dpapi`) exists on Windows only; WS18
  may move it (proposal P5).

## Status log

- 2026-11-30: `build/w3-1` is on `main` (7f30b12): `keys set <engine> --stdin` is accepted after a confirm
  click. This supersedes the extension gap in the entry below. Not checked in a real VS Code window.
- 2026-11-30: checked against the code on `build/plans` (suites not re-run). Tasks 1, 3, 4, 5 (hook line
  is in `.githooks/pre-commit`), 6 and 7 are present. Task 2 DPAPI check stays open: no recorded result.
  Gap in the extension: the Engines tab calls `keys set <engine> --stdin`, which `cmd_keys.py` does not
  accept yet; it waits on the unmerged `build/w3-1` (owner ruling O1), so storing a key from the
  extension is not done. Open item 2 (environment-variable picker) is still not built.
- 2026-11-29: task 6 checked against merged code: `needs_key` is in `hub/models/model_registry.json`
  (false for every tracked engine), the dashboard shows present or absent with replace and delete
  (`dashboard/js/pages.js`), and `daemon/hub_backend.py` handles `keys.set` and `keys.delete`. This
  supersedes the task 6 note under "Open items found". DPAPI check still open
  (`bugs/human/WS20_DPAPI_KEY_STORE.md`).
- 2026-11-29: Tasks 1, 3, 4, 7 done (cloud); task 5 scan and tests done, the hook line is WS01 task 6
  (now unblocked); task 2 written with the call wiring tested against fake
  Windows libraries (real DPAPI LOCAL-VERIFY); task 6 keystore half done (`status_view`), registry field and
  screen open. Tests: `test_keystore_store.py` (26), `test_keystore_cli.py` (12),
  `test_keystore_redaction.py` (11), `test_keystore_optin.py` (5), `test_keystore_secret_guard.py` (9).
  Evidence, Python 3.13.18 on Linux: `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/test.py tooling bench hub
  models`: tooling 23, bench 37, hub 470, models 24, 0 failures (2 store tests skip on Windows only);
  `python3 -B scripts/check.py` passed; `secret_guard.py` over every tracked file: 0 findings.
  Unverified: DPAPI protect and unprotect on Windows, a blob from another Windows user failing,
  `%LOCALAPPDATA%` default path, `os.replace` over an open store file, `getpass` in the Windows console.
