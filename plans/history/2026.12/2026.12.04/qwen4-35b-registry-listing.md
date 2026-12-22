# Finish report: Qwen4-35B-A3B registry listing

The objective was to list the released `qwen4:35b-a3b` tag with the other Qwen models and watch it in the online check (commit fcdd742a). The listing must not make any automatic choice or download reach the model, and an 8 GB card must show it as too big.

## Changes

In fcdd742a:

- `scripts/.shared/hub/models/model_registry.json`: new `qwen4` entry (replaces `qwen3.8`, `plan_rank` 11; need estimate under Hardening); `nllb-200` moved to `plan_rank` 12; `qwen4:35b-a3b` added to `watch`.
- `scripts/.shared/hub/tests/test_engines_upgrade.py`, `plans/history/2026.12/2026.12.13/engine_upgrade.md`, `CHANGELOG.md`: test, research row and changelog line.

From the review of that commit:

- Fixed: the license `source_url` was the Hugging Face model page. The Engines page's Get License Text action sends that URL to `models fetch-license`, which refuses HTML, so the button on the Qwen4 row could not succeed. The URL is now the plain `raw/main/LICENSE` file, and the license notes say what was read.
- Tests added: the license link form; the download offer on a 48 GB card with the automatic ladder choice unchanged; an in-stream pull error reaching the caller with no `done` event.
- Changelog line extended: a card with room is offered the model as a download.

## Guardrails

- The tag is outside `default_ladder` and `no_gpu_default` and has no cache stamp, so nothing selects it automatically.
- On a card with at least 43 GB it becomes the suggested upgrade. Download is a click, and the default changes only through Make default.
- The Ollama 0.40.21 requirement is not checked before a download; the existing "Ollama is out of date" update prompt covers it, and Ollama's own refusal is worded with the update fix.
- No hardcoded rank or model count depends on the NLLB move; NLLB stays excluded from ranking by the owner ruling.
- The guessed watch names (`qwen4:9b`, `qwen4:8b`, `qwen4:4b`, `qwen4:14b`) stay: the page never shows watch results, and the console prints a true "not out yet" for each, so they make no false output; they cost four registry requests a day at most and are documented as guesses.
- The listing itself changed no UI; the follow-up below adds one block to the Engine screen.

## Tracking

- No bug file is closed by this work.
- `plans/history/2026.12/2026.12.13/engine_upgrade.md` stays in `plans/`: the B4 digest proof, decision D7 and the first real trial and download are open.

## Noted outside this change

- A stored selection of a model that is both too big and not installed reports `not_installed` before `too_big`, so the page offers its download.
- The `hy-mt2-7b` license `source_url` is a `/blob/` web page, which `models fetch-license` refuses when the answer is HTML.
- `engines online` reports an already released watch tag as out on every run.

## Hardening

### Facts checked

- Ollama v0.40.21 exists (GitHub release published 2026-12-04, notes: "Alibaba's new Qwen4-35B-A3B is now available"), and the registry config blob of `qwen4:35b-a3b` sets `"requires":"0.40.21"`. The ollama.com library pages state no minimum. The requirement is written once, as a factual note in the version's `status` text.
- An older server's refusal, from the v0.40.21 source (`server/images.go`): `model requires ollama version X or newer (current version is vY)`, sent after "pulling manifest", so with streaming it arrives as an in-stream `{"error": ...}` line (HTTP 500 without streaming). The registry can also answer 412 with "requires a newer version of Ollama". Which of the two a pre-0.40.21 server meets for qwen4 is unverified.
- License: the full `raw/main/LICENSE` was downloaded (11,544 bytes, sha256 `50cbab8a...b86b32`) and compared line by line with the Apache text on apache.org: identical except the filled-in `Copyright 2026 Alibaba Cloud` line. `model_license.classify` rates it a strong Apache-2.0 match. Verification is `verified`, with the hash in the notes. This puts Qwen4 in the license table's top tier.
- Memory: the 37.0 GB download is 36.1 GB of model weights plus a 0.9 GB vision projector. The other estimates in the list come from the old pipeline's card-size table, which adds 18 to 38 percent over the download. The one measured model, qwen3.5:9b, loaded at less than its download size. The need is 43.0 GB: the weights plus the table's smallest headroom. It is marked as an estimate, and the note says the real need may be lower or higher.
- Tag list: `registry.ollama.ai/v2/library/qwen4/tags/list` answers 404, so the online check can only ask about tags it names. The guesses `qwen4:9b` and `qwen4:14b` are in `watch`, and the constraint is in the registry `about` and the `online.py` docstring.
- GPU and system memory split: fit is judged against graphics card memory alone. A model larger than the card is shown as too big and never offered, even where system memory could hold the rest. A translation run refuses a partial load unless the model is in `offload_models`. Neither path has been run with Qwen4. This is recorded in the registry `about` text.

### Ollama's refusal of a newer model

- `actions.is_version_refusal` recognizes both wordings. `engines pull` then ends with exit 1 and a summary with code `ollama_too_old` that says to update Ollama; the Setup download raises a plain `FixRefused` sentence with the same fix.
- No per-model minimum version is stored or compared. The existing "Ollama is out of date" prompt on Setup > Engines offers the update.

### Tests

Run file by file, with cache isolation and no owner go-ahead set. All passed.

| File | Tests |
|---|---|
| `scripts/.shared/hub/tests/test_engines_upgrade.py` | 61 |
| `scripts/.shared/hub/tests/test_setup_prereqs.py` | 29 |
| `scripts/.shared/hub/models/tests/test_models.py` | 25 |
| `scripts/.shared/hub/models/tests/test_locale_choice.py` | 12 |
| `scripts/.shared/hub/models/tests/test_quality.py` | 31 |
| `scripts/.shared/bench/tests/test_followups.py` | 26 |
| `scripts/.shared/i18n/tests/test_qwen_model_ladder.py` | 13 |
| `scripts/.shared/hub/tests/test_engines_commands.py` | 28 |
| `scripts/.shared/hub/tests/test_engine_ollama.py` | 37 |
| `scripts/.shared/hub/tests/test_setup_cli.py` | 11 |
| `scripts/.shared/hub/tests/test_l10n_hardcoded.py` | 11 |
| `scripts/.shared/hub/tests/test_report_views.py` | 28 |
| `scripts/.shared/hub/tests/test_cli_settings.py` | 23 |
| `extension`: `tsc -p .`, then `engines.controller` | 80 |
| `extension`: `engines.screen` | 74 |
| `extension`: `strings.keys` | 1 |

### Still unverified

- Which refusal a pre-0.40.21 server gives for qwen4 (the local check or the registry's 412); both are matched.
- The 43 GB need, and any run split between card and system memory.
- Translation quality and language coverage.
- The `qwen4:9b`, `qwen4:8b`, `qwen4:4b` and `qwen4:14b` watch names.
- The Engine and Setup pages were not opened in VS Code; the Engine screen was checked in the fake-DOM harness only.

## Follow-up: refusal hardening and Update Ollama in the error's card

### Changes

- `hub/causes.py`: one refusal matcher, `is_version_refusal`, moved here from `engines/actions.py` (which now delegates). It matches Ollama's source wording (`server/images.go` `checkPullRequires`, read on 2026-12-04 from the main branch), the registry's 412 sentence, a bare `manifest ... 412`, and rewordings ("requires Ollama v0.41 or later", "requires a more recent version of Ollama", "Ollama 0.41 or higher"). New cause code `ollama_too_old`; `classify` names it before the generic server-error codes, so every command that words an Ollama error through `_common.err` sends it. Unknown errors keep `ollama_error` with Ollama's own text.
- `hub/cli/engines.py` `_pull`: with `--format text`, after the refusal the command looks up Ollama's newest release (one GitHub request) and prints the update command, the download page (no update command on the PC, or no newer release), or that the lookup got no answer. `--format jsonl` does not go online.
- `i18n/qwen_engine.py`: the old pipeline's automatic `ollama pull` passes its progress through while keeping the end of stderr; a refusal becomes "Ollama is too old for <tag> (...). Update Ollama ..." and the `ollama_too_old` cause, instead of "`ollama pull` exited 1".
- `extension/src/causes.ts`: words `ollama_too_old` with Ollama's own text; Open Engine off the Engine tab, no button on it.
- `extension/src/screens/tabs/engines.ts`, `dashboard/js/screens/tabs/engines.js`: after a download fails with `ollama_too_old`, the tab runs `engines online --refresh` by itself (run bar "Looking for a newer Ollama" in the same card), then the refused download's card (upgrade card, Model step or model table) shows the refusal and one result: Update Ollama (op `ollama` step `update` with the card name, so the existing inline confirmation and its run bar open in that card), the Ollama page link (newer release but no update command; or no newer release), or Look Again (no answer). A successful update or a new download clears the block.
- Strings: `dashboard/strings/engines.en.json` (`engines.too_old.*`, `engines.action.look_again`), `hub/l10n/locales/en/engines.json` (`engines.pull.looking_for_update`, `update_*`), `extension/l10n/bundle.l10n.json` (regenerated). "Setup > Engines" in the new sentences follows the tab's rename to Engine.
- Docs: `docs/CLI_REFERENCE.md`, `docs/analysis/run_failure_causes.md`.
- The 43 GB need stays an estimate, marked as such in the registry and shown with its source on the page. No per-model Ollama minimum or version gate was added.

### Fixes from the independent review

- The `manifest ... 412` match requires `manifest: 412`, so another error that merely holds the number is not read as a version refusal.
- A lookup that ends after its refusal was cleared writes nothing; a second Look Again during a running lookup starts nothing; a download refused as busy keeps the earlier block.
- The block hides once the status reports a different Ollama version, and moves to the model table when the upgrade card is gone.
- The block's title no longer repeats "Ollama is too old", it adds no warning icon inside a Model step already framed as a warning, and the lookup's run bar adds no second fix button.
- An interrupted automatic pull ends its `ollama pull` child.

### Warnings on the touched screen and their fix

- "{model} was not downloaded" (in the refused download's card): while the lookup runs, the sentence "Update Ollama, then download {model} again" and the run bar; then Update Ollama (button), the Ollama page (link with a sentence), or Look Again (button).
- The Ollama step's existing "out of date" state, which the same lookup now fills: its existing Update Ollama button.

### Tests

Run file by file with cache isolation; nothing goes online (fetchers are fakes) and no model or Ollama runs. All passed.

| File | Tests |
|---|---|
| `scripts/.shared/hub/tests/test_causes.py` | 20 |
| `scripts/.shared/hub/tests/test_engines_upgrade.py` | 65 |
| `scripts/.shared/hub/tests/test_engines_commands.py` | 28 |
| `scripts/.shared/hub/tests/test_setup_prereqs.py` | 29 |
| `scripts/.shared/hub/tests/test_l10n_hardcoded.py` | 11 |
| `scripts/.shared/hub/tests/test_l10n_t.py` | 23 |
| `scripts/.shared/hub/tests/test_strings_fragments.py` | 7 |
| `scripts/.shared/i18n/tests/test_qwen_process_hygiene.py` | 48 |
| `scripts/.shared/i18n/tests/test_qwen_model_ladder.py` | 13 |
| `extension`: `tsc -p .`, then `engines.controller` | 85 |
| `extension`: `engines.screen` (includes the Qwen4 row on an 8 GB card) | 71 |
| `extension`: `causes` | 16 |
| `extension`: `steps.guard` | 15 |
| `extension`: `strings.keys`, `contract` | 1, 13 |

### Still unverified

- The refusal text a real pre-0.40.21 Ollama prints for qwen4, and the 412 wording (closed-source registry).
- The automatic lookup in VS Code with a real network; the lookup runs even when the gear option for the daily online check is off, because the click was a download.
- Stopping the lookup reads as "could not be looked up" with Look Again.
- The automatic pull's progress passed through a pipe has not been seen on a real console.
