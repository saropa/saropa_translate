# First real model runs: each waits for "run it"

Status: Open. Created 2026-12-13 from the plans that were archived that day; each plan's code is built
and tested with fake engines only.

Why: contributor rule 1.1 allows no translation, model run, pull or download without the owner saying
"run it" for that specific run, so no agent can start these on its own. Until one of them runs, no real
translation through the hub is recorded, and decisions D7 (default model) and D8 stay open.

How: the owner says "run it" for one item (or queues the job from the extension, which counts as the
go-ahead under ruling D1). The agent on the PC then runs it, checks the result and records it here.

Where to record: under the item, with the date, the command, the counts and any hard finding. Move this
file to `plans/history/` when every item is recorded.

## Items

1. **Pilot run** (WS10 task 7, `plans/history/2026.12/2026.12.13/ws10_engine_prompts.md`): translate
   saropa_workspace into 2 locales through `translate.py run`. Expected: zero hard findings written;
   the owner reviews a sample of the written values.
2. **The hub's own French catalogs** (WS21 task 5): run the French translation of this repository's own
   UI catalogs, then review. Expected: every value passes every hard check; quality levels recorded
   (contract C12). Never edit the US English source catalogs.
3. **Rule-made English variants, first run** (WS24 task 5): `translate.py variants <project> --dry-run`,
   review, then the real run on one project (en-GB first). No model is used by the rules themselves.
4. **Regional varieties, first run** (WS27 task 14): on one project, `variety_preview`, then the rules,
   then the adapt pass on a small sample. Open items 1, 4 and 6 of
   `plans/history/2026.12/2026.12.13/ws27_regional_varieties.md` (word lists and Qwen quality for the new
   tags are unverified) are judged on this run.
5. **Benchmark round 2 and decisions D7, D8** (WS15 task 9): round 1 is in `docs/MEASURED_QUALITY.md`.
   Run round 2 from the command the bench tools print, blind export, judge, report against the E1 pass
   criteria, then decide D7 and D8.
6. **Engine upgrade, first trial** (`plans/history/2026.12/2026.12.13/engine_upgrade.md`): the first
   real model trial and download from Setup > Engines (owner click). Also step B4: prove once that the
   registry hash equals the local digest of one installed model (network only, no model run); until
   then `digest_check.proven` stays false and the same-tag newer-build check stays off.
7. **Qwen4-35B-A3B on 8 GB**: steps in `QWEN4_LLAMACPP_8GB_PC_CHECKS.md` (this folder). Sections 4 to 6 (load,
   memory, speed, split and cache trials) now run by themselves when the download finishes (Model checks card); the
   first result arrives on the first install run. Section 7 (quality, decision D7) stays the owner's.
8. **Plural "one" wording and engine output checks**: section A below (merged from
   `MODEL_RUN_CHECKS_PLURAL_AND_SCRIPT.md`).
9. **Speed of a model partly on the CPU**: section B below (merged from `OLLAMA_OFFLOAD_SPEED_CHECK.md`). Now measured
   by the install checks after a model install (Model checks card, Check This Model); the first result arrives on the
   first install run of that model. The code change in section B (the gate) is done.

## A. Plural "one" wording and engine output checks

Two fixes are on main with tests, but each changes what the model is asked or what is written, so only a
real translation run shows the model's answers. Both need the owner's PC, Ollama with qwen3.5:9b, and the
owner's go-ahead ("run it") for each run. Closed reports:
`plans/history/2026.12/2026.12.13/infra_translate_one_form_written_from_english_other.md` and
`plans/history/2026.12/2026.12.13/engine_output_literal_backslash_n_wrong_script_and_word_loops.md`.

Nothing here can write a wrong value: the singular guard keeps the old text and the new checks hold bad
answers back. The checks only say whether the model now gives good answers or keeps getting held.

### 1. Plural "one" form keeps singular wording (contacts)

Why: a language whose `one` form serves more counts than `=1` is now asked for `one` from the English
singular ("{count} other record"), not from English `other`. Whether qwen3.5:9b writes singular words for it
is unknown.

- [ ] Open contacts in VS Code. On Run > Translate, pick French, Bengali, Persian, Filipino and Hindi.
- [ ] Redo only the plural texts listed in `bugs/qa_queue/contacts_mt_plural_singular_text_dropped_by_redo.md`
      (that file is on the PC only). Command-line form, per language:
      `python scripts/translate.py redo run contacts --engine qwen --locale fr --key <key>`.
- [ ] On Review, read each `one` form. Expected: singular words with the count, such as
      `one{{count} autre dossier}`, not `one{{count} autres dossiers}`.
- [ ] Count texts held back with "kept the singular wording" (hold `plural_singular_kept`) on Problems.
      A few is fine; most of them means the request still needs work.

### 2. Engine output checks on the next real run (contacts)

Why: the 583 reported values (typed `\n`, letters from another alphabet, invented tags, chat commentary)
came from a run that was never committed, so the new checks were tested on fixtures only.

- [ ] After the next translation run on contacts (any languages, Hindi and Urdu if possible), run the
      project's own pre-commit check once, the way a commit would.
- [ ] Expected: no typed backslash-n, wrong-script or invented-tag findings in the values the run wrote.
      Held-back answers show on Problems with the reason in plain words.
- [ ] The values already in contacts with letters from another alphabet (about 104, 73 of them Urdu) and
      invented tags (5) show on Problems. Use Revert to English or a redo there; do not edit the files by hand.

### Results

| Check | Date | Result |
|---|---|---|
| 1. `one` wording, languages run | | |
| 1. Held with kept singular wording | | |
| 2. Pre-commit findings after the run | | |
| 2. Old wrong-script values left after the fix | | |

Write any failure up as a new report in `bugs/` and tell the hub thread; tick item 8 above once both rows are
filled in and nothing failed.

## B. Speed of a model run partly on the CPU through Ollama

Done 2026-12-14: the steps below are automated. After a model install (and from Check This Model on Setup > Engine >
Model checks) the tool loads the model, answers three short prompts, and records the CPU/GPU split and the last
rate; a model in `offload_models` skips the pre-load check only when that rate is at least 5 tokens a second. No
person runs `ollama run` by hand. The report is archived at
`plans/history/2026.12/2026.12.14/engine_ollama_vram_check_ignores_resident_and_offload.md`.

Report: `bugs/engine_ollama_vram_check_ignores_resident_and_offload.md` (its one open item). The owner ruled
that a model listed in the engine setting `offload_models` may skip the graphics memory check before load
only once its speed is measured. The hub refuses such a model before load today, so the measurement is made
with Ollama directly. Needs the owner's PC and go-ahead for any model pull.

### Steps

- [ ] Pick the model you would allow partly on the CPU (the D16 reviewer model; for example a 14B model
      that does not fit in 8 GB). Pull it only if it is not already in Ollama.
- [ ] Close other apps that use the graphics card. In a console:
      `ollama run <model> --verbose "Translate into German: Your changes were saved."`
- [ ] Repeat three times. Write the `eval rate` (tokens/s) from the last run and the load time of the first.
- [ ] While it answers, `ollama ps` shows the CPU/GPU split. Write it.
- [ ] Do the same with the model in use now (qwen3.5:9b) for comparison.

### Expected

The partly offloaded model is slower. The number decides whether it is usable: as a guide, under about
5 tokens/s a 200-text review takes too long to be worth it.

### Results

| Model | CPU/GPU split | Load time | eval rate (tokens/s) |
|---|---|---|---|
| | | | |
| qwen3.5:9b | | | |

Once filled in, tell the hub thread. If the speed is usable, the code change is to let a model listed in
`offload_models` pass the pre-load check (`scripts/.shared/hub/engines/ollama.py`, `_check_vram`); if not, the
report closes as declined. Tick item 9 above after that.
