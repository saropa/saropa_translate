# WS22: Setup check and fix on click

Status: not started. Wave 3 (after WS18 tasks 6-9). Mode: CLOUD for checks, previews and fixers against
fixtures; LOCAL-VERIFY for every fixer that changes the owner's PC. Branch: `ws22-setup`. Owner ruling
R30.

## Goal

The configuration screens check the setup (models, settings, drives, keys, prerequisites) and either set
it up or tell the user what to do. **Fix on click:** each fix shows what will change, and acts only after
the click (for example create folders, download a model). Anything that needs administrator rights is
shown as instructions, never run.

## Rulings that bind it

- R30 (above). A model download started by that click is the owner's go-ahead for that download (same
  footing as an owner-queued job, D1). Agents still need "run it" (contributor rule 1); an agent never
  clicks a fix on the owner's behalf.
- Nothing runs before the click; every applied fix is logged with what changed and can be reviewed.
- Other projects: a fix never writes into another project (bug stubs only, D35, until its migration is
  approved).
- Keys only through C13 (WS20).

## Owns

- `scripts/.shared/hub/setup/` (new: `checks.py`, `fixes.py`, `instructions.py`)
- `scripts/.shared/hub/cli/setup.py` (`setup check`, `setup fix <id> --preview`, `setup fix <id>`)
- `scripts/.shared/hub/tests/test_setup_*.py`, `fixtures/setup/`
- `changelog.d/ws22.md`

## Interface (contract C16)

```python
@dataclass(frozen=True)
class SetupItem:
    item_id: str                     # from WS18 gap ids plus checks below
    state: Literal["ok", "fixable", "instructions", "unknown"]
    detail: str                      # catalog key (WS21), not raw text
    preview: list[str]               # what the fix will change, one line each
    needs_admin: bool
    download_bytes: int | None       # for model downloads, shown before the click

def check_all(profile: dict, settings: dict) -> list[SetupItem]
def apply(item_id: str, confirmed_by: Literal["click", "cli"]) -> FixResult   # never called without confirmation
```

Checks: WS18 gap rules (C14), plus: hub folders exist (settings, logs, backups, cache), selected model
installed, Python version, `nvidia-smi` reachable, Ollama installed, required keys present (C13), drive
recommendation applied (C10).

Fix kinds: create folder; write a hub setting (C15); download a model (`ollama pull <tag>` through the
hub's client, size shown first); set a user-scope environment variable; everything else, and anything
needing administrator rights (Machine-scope variables, NVIDIA Control Panel settings, Ollama app
network exposure if it needs admin), becomes instructions with the exact command or click path.

## Tasks

| # | Task | Tag | Acceptance and tests |
|---|---|---|---|
| 1 | C16 types; checks from fixture profiles and settings | CLOUD | One fixture per state |
| 2 | Previews: every fixable item lists its changes before acting | CLOUD | Snapshot tests; `apply` refuses without confirmation |
| 3 | Fixers: folders, settings, user-scope variable, model download through a fake client | CLOUD, LOCAL-VERIFY | Fake-client test: download starts only after confirmation and logs the go-ahead record |
| 4 | Instructions for admin-only items (Machine-scope `OLLAMA_MODELS`, D10 Sysmem Fallback, network exposure) | CLOUD | Each admin item gives instructions, never acts |
| 5 | Setup screen in WS08 and WS13 (task there) uses C16 | CLOUD | See WS08 task 11 |
| 6 | Owner clicks through every fix on the real PC | LOCAL | Each change matches its preview |

## Dependencies and parallelism

Needs WS18 (C14 gaps), WS07 (C15), WS20 (C13), WS21 (catalog keys).

## Open items

Design only: whether a user-scope variable change needs the daemon restarted, and how the screen says
so.

## Status log

(Contributor appends dated lines here.)

- 2026-11-29: input side available. WS18 `scripts/pc_profile.py --json` gives the profile and gaps (each
  with `gap_id`, `severity`, `evidence`, `detail`, plain-language `fix` per platform, Windows and macOS).
  WS22 tasks 1-6 not started: no C16 types, no previews, no fixers, no setup screen. Fix on click is not
  built.
