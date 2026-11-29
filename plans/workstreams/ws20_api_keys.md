# WS20: API keys for engines that need them

Status: not started. Wave 3 (no dependency except WS01; needed before any cloud-API engine in WS10).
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

1. Other platforms: DPAPI is Windows only, and the standard library has no cipher.
2. An environment-variable override for a key.
3. Backup and moving keys to another PC (DPAPI current-user data does not decrypt elsewhere).
4. How the daemon running under Task Scheduler (WS11) reads the file.
5. (Converted to a user setting, owner guidance R32.) Per-project opt-in for cloud-API engines: a per-project toggle `allow_cloud_engines`, default **off**; the screen states that project strings are sent to an outside service before the toggle can be switched on.

## Owns

- `scripts/.shared/hub/keystore/` (new package; named `keystore`, not `secrets`, which would shadow the
  standard-library module under flat imports): `protector.py` (interface, DPAPI implementation, fake),
  `store.py`, `redact.py`
- `scripts/keys.py` (new entry point: `list` present/absent, `set` with hidden prompt, `delete`)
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

(Contributor appends here.)

## Status log

(Contributor appends dated lines here.)
