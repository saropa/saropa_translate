# PLAN: notice and upgrade an old engine model (DRAFT)

> **Archived 2026-12-13.** B1-B3 and B5-B10 built. B4's hash proof and the first real trial are in `bugs/human/FIRST_REAL_MODEL_RUNS.md`; D7 stays in `docs/OPEN_ITEMS.md`.

**Status (2026-11-30): B1-B3 and B5-B10 built** and on `main` (2f73eb6, Python:
`scripts/.shared/hub/engines/`, `hub/cli/engines.py`, `hub/models/model_pick.py`; JSON in
`docs/CLI_REFERENCE.md`) and the Engines page on `build/w2-8`, with the Engines visual pass (5c05d8e). Tested with fakes only. Open: B4's manual proof that the registry hash equals the local digest
(network; `digest_check.proven` is false, so the same-tag newer-build check stays off); decision D7
(switch the default to qwen3.5:9b); the first real trial and download (owner click). Originally a draft of 2026-11-29.

Owner request: "engines needs to address the version issue. i need this tool to notice and upgrade my old
qwen version." Owner ruling: Setup > Engines checks by itself when it opens, with a spinner and a plain
status report. It has no check buttons. Only downloads and model runs need a click.

The extension page layout is in `plans/history/2026.12/2026.12.13/extension_ux.md` (another plan). This plan covers only the
Engines content.

## 1. Why the tool never notices a newer model today

| Cause | Where |
|---|---|
| The automatic choice is a fixed list of qwen3 sizes (14b, 8b, 4b). An 8 GB card fails 14b (needs 11.0 GB) and gets qwen3:8b (needs 6.7 GB). | `scripts/.shared/i18n/qwen_engine.py:103-107`, `:209-217` |
| qwen3.5 is left out of the automatic choice on purpose. The default waits on decision D7 and test E1. It is reachable only through `SAROPA_QWEN_MODEL`. | `qwen_engine.py:109-124`, `:199-208` |
| The "is it installed" check compares the tag name only. It never compares a version, a digest or a family. | `qwen_engine.py:385-396` |
| The hub's own runs read the model from engine settings or the model table. If nobody chose one, the run refuses to guess. Nothing compares the choice with newer models. | `scripts/.shared/hub/engines/settings.py:243-255` |
| The hub reads the digest only to record where a translation came from, never to compare versions. | `scripts/.shared/hub/engines/ollama.py:323-328` |
| The model registry is a hand-written JSON file. Its `status` text is free prose ("installed; current production"). It has no family order, no "replaces", no list date. Its text is already out of date: it says Index-Translate is "not pulled", but benchmark B1 loaded it. | `scripts/.shared/hub/models/model_registry.json:29`, `:167` |
| The installed list reads manifests from disk and never compares them with anything. | `scripts/.shared/hub/models/model_local.py:57-96` |
| The Engines page has only "Check Qwen" and "Check NLLB" buttons, which run a read-only status. | `extension/src/pageSpecs.ts:352-360` |
| Old caches cannot tell qwen2.5 from qwen3 values. | `scripts/.shared/hub/redo/oldcache.py:40` |

There are two paths that choose a model: the old pipeline (`qwen_engine.py`, used by `generate_locales`)
and the hub runner (`hub/engines/settings.py`). They do not share one source of truth.

## 2. Evidence: qwen3:8b against qwen3.5:9b and Index-Translate

Source: `docs/MEASURED_QUALITY.md`, `D:\tmp\bench_round1_rescored\combined\report.md`.

| | qwen3:8b (production) | qwen3.5:9b | Index-Translate-9B |
|---|---|---|---|
| Q1 meaning, 160 rows (de ar ja zh), AI judge, not blind | 45.0% good, 16.2% wrong | 65.0% good, 5.6% wrong | not tested |
| B1 broken strings after retry, of 668 | **not in B1** | 6.3% (A); **3.7% with presence penalty 0 (A0)** | 5.7%, plus 8 prompt echoes |
| B1 blind meaning, 160 rows, AI judge | not in B1 | A0: 56.9% good, 6.9% wrong | 83.1% good, 2.5% wrong |
| Fits 8 GB card (measured) | yes | yes, 995 MiB spare (A0) | yes, 1,276 MiB spare |
| Median s per string (B1) | not in B1 | 0.41 | 0.41 |
| Ollama library tag | `qwen3:8b` | `qwen3.5:9b` | none; Hugging Face GGUF only |

Not measured: native-speaker review, any of the other 20 locales, qwen3:8b on the B1 set, A's meaning
on B1, round 2. **No candidate passes the 0.5% broken-string gate.** Every meaning figure comes from an
AI judge.

## 3. What exists online (web research 2026-11-29; fit is an estimate unless marked measured)

| Family | Sizes that fit 8 GB | Bigger sizes | Source |
|---|---|---|---|
| qwen3 (2025-04) | 4b; 8b measured | 14b and up | https://ollama.com/library/qwen3/tags |
| qwen3.5 (2026-02) | 4b; 9b measured | 27b and up | https://ollama.com/library/qwen3.5/tags |
| qwen3.6 (2026-04) | none | 27b, 35b | https://ollama.com/library/qwen3.6/tags |
| qwen3.8 (2026-08) | none | 27b, 125b | https://ollama.com/library/qwen3.8/tags |
| qwen4 (2026-12, row updated 2026-12-04) | none | 35b-a3b (37 GB download; needs Ollama 0.40.21; quality unverified) | https://ollama.com/library/qwen4/tags |
| Index-Translate | 9B Q4_K_M 5.78 GB; 2B 1.31 GB | 35B preview (unverified) | https://huggingface.co/IndexTeam/Index-Translate-9B-GGUF |

**qwen3.5:9b is the newest Qwen that fits this card.** Newer Qwen families start at 27b.

Detection facts:

- Ollama's local API reports the installed models: `GET /api/tags` gives the name, digest, size, family,
  parameter size and quantization. It also has `/api/version` and `/api/ps` (loaded models and memory
  use). https://docs.ollama.com/api/tags
- `POST /api/pull` streams `status`, `total` and `completed`, and a stopped pull resumes.
  `DELETE /api/delete` exists. https://docs.ollama.com/api/pull, https://docs.ollama.com/api/delete
- Newer build of the same tag: the registry manifest
  (`https://registry.ollama.ai/v2/library/<model>/manifests/<tag>`) is public, and its SHA-256 is what
  Ollama stores. The endpoint is **undocumented**. That the `/api/tags` digest equals this hash is
  **unverified**; it must be checked against one up-to-date model before the tool relies on it.
- ollama.com has no JSON list of library models (unverified). So scraping HTML for new families is out.

## 4. What the user sees: Setup > Engines

The page checks by itself when it opens. Every line below reads from Ollama on this PC, except the one
labeled online. Buttons appear only for a download, a model run, a default change or a removal. No modal
dialogs: confirmations sit inline beside the button.

**Checking (on open):**

```
Saropa Translate - Engines
(spinner) Checking Ollama on this PC...
(spinner) Reading installed models...
(spinner) Checking ollama.com for newer builds of 3 models (sends only public model names)...
```

**Current:**

```
Saropa Translate - Engines                       Checked 2:14 PM
Ollama 0.40.16 running.  Graphics card: 8 GB.
Default model: qwen3.5:9b  - up to date (newest Qwen that fits this card)
Model list dated 2026-11-29.
Installed: qwen3.5:9b 6.6 GB, qwen3:8b 5.2 GB, Index-Translate-9B 5.8 GB
```

**Out of date (the owner's PC today):**

```
Saropa Translate - Engines                       Checked 2:14 PM
Ollama 0.40.16 running.  Graphics card: 8 GB.
Default model: qwen3:8b  - OLD. Replaced by qwen3.5:9b (already installed, fits: 995 MB spare).
  Measured here: 65% good / 6% wrong vs 45% good / 16% wrong (160 strings, AI judge, 4 languages)
  [Try qwen3.5:9b on 20 strings]   (runs the model; nothing is saved)
```

When the newer model is not installed, the line reads `qwen3.5:9b not installed (6.6 GB download, 41 GB
free)` and the button is `[Download qwen3.5:9b - 6.6 GB]`.

**Newer build of the same tag** (if the digest check is proven):
`qwen3.5:9b - a newer build is on ollama.com  [Update qwen3.5:9b - about 6.6 GB]`

**Too big for the card:**
`qwen3.6:27b - newer, but needs about 17 GB; this card has 8 GB. Not offered.` (one line, greyed out)

**Ollama not running:**

```
Saropa Translate - Engines
Ollama is not running. Models cannot be listed or checked.
[Start Ollama]   (starts the Ollama service only; loads no model)
```

**Ollama not installed:** `Ollama is not installed. Get it from https://ollama.com/download` (no button).

**Offline or ollama.com unreachable:**
`Online check failed (no connection). Local status above is current.` Nothing else changes.

## 5. How the tool notices an old version

1. **Older family.** The registry gains, for each model, a `family`, a `replaces` (qwen3.5 replaces
   qwen3, qwen3 replaces qwen2.5) and a `vram_need_gb` with `measured` or `estimate`. A default model is
   "old" when a model that replaces it fits the card. This uses no network.
2. **Newer build of the same tag.** The tool fetches the public manifest for each installed tag and
   compares its hash with the local digest. This runs only after step B4 proves the hashes match.
3. **New families appear.** The registry carries a `watch` list of tag names that may come out (for
   example `qwen4:8b`). The online check asks the registry for those manifests: a 404 means the model is
   not out yet. Watch names are a guess (unverified); the shipped list is what is proven.

**Keeping the list current without a silent network call.** The registry ships with the hub and is
updated with it. The page shows its date ("Model list dated 2026-11-29"), and after 60 days it says
"Model list is 75 days old; newer models may exist." The online check is visible every time: the
spinner line names the site, a status line gives the result, and each request goes to the log. It sends
only public model tag names. It can be turned off with a setting.

Every check, download, trial and default change is written to `reports\<datetime>_saropa_translate.log`.

## 6. Upgrade flow

1. **Download** (skipped when the model is already installed, as qwen3.5:9b is on the owner's PC). The
   one `[Download]` or `[Update]` click is the only go-ahead for that one download. The extension passes
   the owner go-ahead to that one process only. No agent clicks it.
   - Before the download starts, the tool checks free disk space against the size.
   - Progress shows downloaded of total, as GB and percent ("2.1 of 6.6 GB, 32%"), with the start time.
     **No time estimates.**
   - `[Stop]` pauses the download; a later `[Download]` resumes it.
2. **Verify on a sample** (one click, because it runs the model). Twenty strings: five each in de, ar,
   ja and zh, taken from the benchmark set. They run with the same hard checks (placeholders, ICU,
   markup, brand names, prompt echo). The page shows old against new side by side, for example
   "19 of 20 passed checks (qwen3:8b: 17 of 20)". It writes nothing to any project.
3. **Make default** (an explicit click, offered only after a sample has run). This writes one selection
   in the model table (`model_settings.save_selection`). The old pipeline and the hub runner both read
   it (build step B2). The previous default is remembered.
4. **Rollback.** `[Go back to qwen3:8b]` stays on the page while the old model is installed. One click
   restores the previous selection. Nothing is downloaded.
5. **Old model.** It is kept by default. `[Remove qwen3:8b - frees 5.2 GB]` calls `/api/delete`. It is
   offered only when the old model is not the default, and the confirmation sits inline. Rollback is
   gone once the old model is removed, and the page says so beside the button.

## 7. Then redo old translations

After the default changes, the page shows a count and a link to Translate > Redo, for example:
"1,234 shipped strings were made by qwen3:8b or older Qwen." The existing commands do the work
(`scripts/.shared/hub/cli/redo.py:5-13`):

- `redo preview --engine qwen --engine hub --old-model "qwen3*"` runs no model and writes nothing.
- `redo run` is a click, because it runs the model. It works per project, and only for projects whose
  migration the owner approved.
- `redo review`, then `keep` or `restore`.

Old-cache values cannot tell qwen2.5 from qwen3. The list says so, and they are grouped as "Qwen,
version unknown".

## 8. Build steps (each small and checked by its own test, with cache isolation)

| # | Step | Verified by |
|---|---|---|
| B1 | Registry fields: `family`, `replaces`, `vram_need_gb` with a source, `list_date`, `watch`. Fix the stale `status` text by reading installed state from Ollama, never from prose. | Unit test on registry load; `models table` output |
| B2 | One source of truth for the model: the stored selection wins, then a choice by card size from registry sizes. Replaces the fixed list at `qwen_engine.py:103-124`. Picking a model still never downloads anything. | Test with fake `nvidia-smi` and fake settings: 8 GB card with no selection gives today's result until D7; with a selection it gives the selection |
| B3 | `translate.py engines status --format json`: read-only and offline. Reports Ollama up or down and its version, installed models, the default, and each model's state (current, old, not installed, too big). | Test with a fake Ollama transport covering all five states |
| B4 | Online check: manifest hash against local digest, plus the watch list. Visible and logged, with a result cache. First, prove the hash match on one installed model; if it does not match, drop the same-tag check. | Fake-HTTP test; one manual proof, recorded |
| B5 | Download: owner go-ahead required, streamed progress (done of total, percent), disk check, stop and resume. | Fake stream test; the gate refuses without the go-ahead |
| B6 | Sample trial: 20 strings with hard checks, old against new; writes nothing. | Fake-model test; real run only on the owner's click |
| B7 | Make default, go back, remove old model (`/api/delete`), with the previous default remembered. | Unit tests on the settings files; fake delete |
| B8 | Engines page: runs B3 and B4 on open, with spinners and status lines. Remove the "Check Qwen" and "Check NLLB" buttons. Add buttons for B5 to B7 only. Layout follows `PLAN_extension_ux.md`. | Extension unit tests on page state per case |
| B9 | Redo link: count of old-Qwen strings after a default change, linking to the redo preview. | Test on a fixture project |
| B10 | Log lines for every check, download, trial and default change in `reports\<datetime>_saropa_translate.log`. | Log assertion in the B3 to B7 tests |

All code goes in `scripts/.shared/` as subcommands of `scripts/translate.py`. Nothing new goes in the
`scripts/` root.

## 9. Recommendation now

**Upgrade the default from qwen3:8b to qwen3.5:9b, with presence penalty 0 (B1 setting A0).**

- It is the newest Qwen that fits 8 GB, and it is already installed, so no download is needed.
- It is the only model measured directly against qwen3:8b: 65% good / 5.6% wrong against 45% / 16.2%.
- It had the fewest broken strings in B1: 3.7%.

Limits:

- AI judge, not native speakers; 4 of 24 languages; Q1 was not blind.
- Q1 counted 5 wrong rows that come from one prompt defect.
- It still fails the 0.5% broken-string gate.
- qwen3:8b was never in B1.

Index-Translate-9B judged better on meaning (83% good, blind) but had 8 prompt echoes and more broken
strings. It stays the challenger for round 2. It is also not a Qwen upgrade in Ollama's sense: it is a
Hugging Face model with no newer-build check.

## 10. Owner decisions

1. **D7:** switch the production default to qwen3.5:9b now, or wait for the E1 blind judgments and
   round 2? Recommendation: switch now through the trial and Make default flow, since rollback is one
   click.

## 11. Choices on the page (pickers with defaults, not owner questions)

| Choice | Options | Default |
|---|---|---|
| Online check for newer models | On opening / Never | On opening |
| Sample size for the trial | 20 / 50 / 100 strings | 20 |
| Sample languages | any of the 24 | de, ar, ja, zh |
| Old model after Make default | Keep / Remove | Keep |
| Warn when the model list is older than | 30 / 60 / 90 days | 60 |
