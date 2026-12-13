# WS22: Setup check and fix on click

> **Archived 2026-12-13.** Tasks 1-5 built. Remaining Windows check is in `bugs/human/WINDOWS_AND_REAL_CLIENT_CHECKS.md`.

Status: tasks 1-4 built (CLOUD half of 3; LOCAL-VERIFY open); 5 partly built (screens exist; the extension Fix click is wired, 7f30b12, not checked in VS Code); 6 LOCAL. Wave 3 (after WS18 tasks 6-9). Mode: CLOUD for checks, previews and fixers against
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

## Open items found

1. C16 additions (this workstream owns C16): `SetupItem` also carries `params` (placeholder values for
   the `detail` catalog key), `instructions` (rendered lines), `fix_kind` and `fix_args`. `check_all`
   takes an optional third argument `context` (`SetupContext`: localizer, writers, client, log path,
   registry), and `apply(item_id, confirmed_by, *, profile, settings, context)` takes the profile,
   settings and context as keywords, because it re-runs the checks before acting. `preview(item_id,
   ...)` returns the lines without acting.
2. C15 is not merged (WS07). The settings fields read are a proposal: `paths.root` and
   `paths.<settings|logs|backups|cache>`, `model.tag`, `engines_needing_keys`, `storage_recommendation`
   (WS18 `recommend()` output). WS07 to confirm or rename; the setting fix calls an injected
   `settings_writer(key, value)` until the C15 change request exists.
3. C13 (WS20) merged: `setup` binds `hub.keystore.key_status` (presence only, never `get_key`); a
   store that raises (damaged file, no protector off Windows) leaves the key item `unknown`.
4. No Ollama download client exists in the hub (WS10). Downloads use an injected `PullClient.pull(tag)`;
   until one is bound, `setup` from the CLI shows `ollama pull <tag>` as instructions. The client must
   use the hub's own HTTP client, not a shell command.
5. Open item "daemon restart" (above): resolved for the user-scope variable as a preview line ("Quit
   Ollama from its tray icon, then start it again"); the hub daemon (WS11) is not built yet, so
   no daemon restart is shown. Revisit when WS11 lands.
6. WS18 gap `fix` and `detail` texts are English, not catalog keys; gaps without a dedicated setup item
   show them through `setup.instr.from_profile`. Moving them to the `profile` catalog area is WS18's.
7. WS18 `gaps._inside_git_repo` walks relative paths from the current folder: a Windows path such as
   `S:\store` read on Linux tests `./.git`. `hub.setup.checks` guards against this (absolute paths
   only); WS18 may want the same guard.
8. `setup fix` confirms with a typed English "yes" on an interactive terminal; a localized answer word
   needs a design decision once a second CLI locale exists.
9. The CLI module waits for the WS07 dispatcher (`hub/cli/__init__.py`); it exposes `main(argv)` and
   runs directly meanwhile (`python scripts/.shared/hub/cli/setup.py check`).

10. C16 types are in `hub/setup/items.py` (task 1); the WS18 Sysmem Fallback reader (2026-11-29) needs no
    C16 change: `gpu.sysmem_fallback` stays an instructions item. New PC check output for the screens is
    listed in the WS18 plan, "CLI output for the UI".

## Prerequisites compared with the old translation scripts

Owner request (2026-11-29): the hub manages prerequisites at least as fully as the original scripts
(`scripts/.shared/i18n/`), always with the user's permission. Source: `qwen_engine._ensure_ready`,
`_select_qwen_model`, `nllb_engine._ensure_installed`, `mt_fallback.py`, `requirements.txt`.

| Old scripts | How | Hub setup (after the click) |
|---|---|---|
| Ollama installed | `shutil.which("ollama")`; if missing, print the download page | `ollama.installed`: winget install `Ollama.Ollama`; download page without winget or on macOS |
| Ollama server running | `/api/version`; start `ollama serve` and wait | `ollama.running`: start the tray app (or `ollama serve`) detached; probe is WS10 `is_up` at a console |
| Model present | `/api/tags`; `ollama pull <tag>` automatically | `models.missing:<tag>` and `store.blob_missing:<tag>`: WS10 `pull`, size first, go-ahead logged |
| Versions | none for Ollama; NLLB pip packages installed into its own folder | `ollama.update` with `--updates`: winget upgrade; `python.version`: winget install Python 3.14 |
| Model choice by VRAM | qwen3 ladder from `nvidia-smi` | not auto-chosen: the default model is the owner's decision after E1 (D7); `models.selected` asks the user to choose |
| NLLB runtime and 7 GB model | `pip install --target`, Hugging Face download | not ported: no new NLLB runs (D4) |
| `deep-translator` (Google fallback) | optional, installed by hand from `requirements.txt` | not ported: the old scripts never installed it either; cloud engines go through WS20 keys and the per-project opt-in |
| Orphaned model hosts | refuse a run while `llama-server` orphans hold memory | runtime preflight of the engine and daemon (WS10, WS11), not a setup item |
| GPU and VRAM | `nvidia-smi` | `tools.nvidia_smi`, `gpu.*` from the C14 profile; NVIDIA driver is instructions (administrator) |

Fix kinds added: `run_installer` (winget install or upgrade, exact command in the preview, agreements
named) and `start_ollama` (detached start). Both log the go-ahead record before they act, like a
download. The real runner, winget lookup and start are `hub.setup.live` (LOCAL-VERIFY). Setting fixes
now write C15 change requests (`hub.setup.c15`), and `setup` reads the hub settings library unless
`--settings` names a file.

## Status log

(Contributor appends dated lines here.)

- 2026-11-29: input side available. WS18 `scripts/pc_profile.py --json` gives the profile and gaps (each
  with `gap_id`, `severity`, `evidence`, `detail`, plain-language `fix` per platform, Windows and macOS).
  WS22 tasks 1-6 not started: no C16 types, no previews, no fixers, no setup screen. Fix on click is not
  built.
- 2026-11-29: tasks 1, 2, 4 done; task 3 CLOUD half done. `scripts/.shared/hub/setup/` (`items.py`,
  `checks.py`, `fixes.py`, `instructions.py`), `hub/cli/setup.py`, English catalog
  `l10n/locales/en/setup.json`, fixtures `fixtures/setup/` (one profile per state: ok, fixable, admin
  instructions, unknown, plus a fake registry), tests `test_setup_checks.py` (24), `test_setup_fixes.py`
  (15), `test_setup_instructions.py` (7), `test_setup_cli.py` (10). Evidence: `PYTHONDONTWRITEBYTECODE=1
  python3 -B scripts/test.py tooling bench hub models`: tooling 23 (1 skipped), bench 37, hub 463,
  models 24, 547 ran, all passed; `python3 -B scripts/check.py` passed; Python 3.13.18 (Linux).
  Unverified (LOCAL-VERIFY): `WindowsEnvWriter` (HKCU registry write and WM_SETTINGCHANGE broadcast),
  every command text run on Windows, and task 6 (owner clicks each fix on the real PC). Task 5 waits on
  WS08 task 11 and WS13.
- 2026-11-29: follow-up: the `setup` CLI binds the WS20 key store (`hub.keystore.key_status`); a store
  error gives `setup.keys.unreadable` (unknown). Tests: test_setup_checks 26 (+2, one with the real
  `KeyStore` and `FakeProtector` on a temp file), test_setup_cli 10. Suites: tooling 23, bench 37, hub 528, models 24, 612 ran, all passed; check.py passed; Python 3.13.18.
- 2026-11-29: `hub/cli/setup.py` is a hub CLI subcommand (`NAME`, `HELP` = `setup.cli.help`, `configure`, `run`), reachable as `translate.py setup check|fix`; `main(argv)` and the typed confirmation unchanged. The no-profile hint names `translate.py pc_profile --write`. test_setup_cli 11 (+1 dispatcher test). Suites: tooling 52, i18n 278, bench 43, hub 620, models 24, all passed (8 skipped); Python 3.14, Windows.
- 2026-11-29: prerequisites follow-up (owner request): comparison table above; `hub/setup/tools.py`,
  `live.py`, `c15.py`; `setup check --updates`, `--root`, `--storage-report`. Tests: test_setup_prereqs 22
  (new). After WS10 merged (PR #41): model pulls and the server probe use `hub.engines.ollama.OllamaClient`
  through `hub.setup.live.OllamaPull` and `ollama_probe`. The client is built at the moment of the
  confirmed pull, with `GoAhead.owner_action` on a `cli` owner record. An agent session is refused by the
  gate, and the probe then says "could not be checked". test_setup_prereqs 27.
