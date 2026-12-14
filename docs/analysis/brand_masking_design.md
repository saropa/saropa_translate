# Brand masking before translation: design

Research and plan only. Read-only: no model, translation, MT run, install or test was done. Everything below comes from reading code; "unverified" marks what was not confirmed in code or by a run.

Owner idea: before a source string reaches the translator, replace each brand or keyword with a marker (`Saropa is great!` becomes `{keyword:Saropa} is great!`). The prompt tells the model to keep every marker exactly and to treat it as a name. After translation the pipeline checks the markers survived and restores the real text. Constraints: the English source files are never modified; ad hoc reviews of already-stored translations must still catch brand errors.

## 1. The hub already masks brands: findings with evidence

Brand terms are not only checked afterward. In the hub translate path they are masked before the model call and restored after it.

| Step | Where |
|---|---|
| Terms = shipped `DEFAULT_DNT` plus the project's `dnt_terms`, found as `dnt` spans with mark-aware word boundaries | `scripts/.shared/hub/spans/parser.py:229` (terms), `:325-328` (emit), `:421-433` (`_dnt_at`); `scripts/.shared/hub/spans/profiles.py:21-29` (default list, 17 terms) |
| The translate run parses English with the project's `dnt_terms` | `scripts/.shared/hub/translate/runner.py:630,663,678` |
| Each span becomes a stand-in before the model sees it. `dnt` has no per-kind override, so it takes the base mode TAG: `<x1/>`, described to the model as "a product name" | `scripts/.shared/hub/prompts/modes.py:54-55` (base TAG; only brace, dollar, printf are raw), `hub/prompts/encode.py:39` (description), `:129-136` and `:141-153` (stand-in) |
| The prompt lists every element with its count and says "copy each one exactly, the stated number of times" | `hub/prompts/builder.py:294-295`, `:129` |
| Restore is exact string replacement, never appends a lost span, never deletes an unknown one; leftover stand-in shapes are reported | `hub/prompts/encode.py:8-12`, `:182-195` |
| Count check per stand-in form on the raw answer; a retry line names the changed count ("Your answer had <x1/> 0 times; the English has it 1 time") | `hub/translate/ladder.py:139-141`, `hub/prompts/builder.py:485-489`, `:607` |
| A stand-in left in the decoded text is a hard finding `residue.mask` (the `<x<n>/>` and `<g<n>>` shapes are in the list) | `hub/validate/residue.py:40-43`, `hub/validate/findings.py:76`, `hub/translate/ladder.py:554-556` |
| Ladder after a failure: retry with the defect line, alternate mode, relaxed masking (product names stay masked, other kinds go raw), split, then park | `ladder.py:397-428`; `modes.py:116-136` |
| After decode, `dnt.count` still runs on the restored text: English count versus value count per term, byte-exact | `hub/validate/brands.py:19-29` (same checks run in ad hoc audits through `hub/validate/__init__.py:81-88`) |

Legacy path (Google and the local Qwen through MT fallback, and NLLB):

- `mt_fallback.shield_placeholders` masks `{tokens}` and brand terms with `ZZ<n>ZZ`; `_sentinels_intact` requires each sentinel exactly once; unshield restores (`scripts/.shared/i18n/mt_fallback.py:612-628`, `:650-666`, `:834-875`). Used by Google (`:941`) and Qwen (`:958`).
- Its brand list is a separate hardcoded tuple `_DO_NOT_TRANSLATE` (`mt_fallback.py:63`), matched case-sensitive with Latin boundaries (`:601-604`). `generate_locales.py` uses a third list `DO_NOT_TRANSLATE` (`i18n/dictionaries.py:17`, import `generate_locales.py:32`) that keeps whole strings in English (`generate_locales.py:299-302`) and does not mask inside a sentence.
- Result: three brand lists (hub `DEFAULT_DNT` plus `dnt_terms`; `mt_fallback._DO_NOT_TRANSLATE`; `dictionaries.DO_NOT_TRANSLATE`). They can disagree.
- `nllb_engine.py:1038-1076` probes which mask NLLB preserves; its text says `mt_fallback` uses `__PH__` while `mt_fallback.py:47-48` uses `ZZ`. Which one NLLB runs use today is unverified. No new NLLB runs (CLAUDE.md), so nothing here is probed.

Consequence: the owner idea is built in the hub. What differs is the marker form: today `<x1/>` hides the name from the model; the idea shows the name inside the marker (`{keyword:Saropa}`) so the model reads it as a name in context. The prompt line "Keep every product name exactly as written in the English, in Latin letters" (`builder.py:532-533`) is used only after a `dnt.count` failure.

The 36 `dnt.count` rows (`bugs/lints.json`, message "Brand name changed"; Phase M0, read from disk 2026-12-14, nothing run): all 36 are values of this project's own dashboard, extension and hub catalogs (`dashboard/strings*.json`, `extension/package.nls.fr.json`, `scripts/.shared/hub/l10n/locales/{ar,fr}/*.json`; fr 23, ar 13). Pipeline: the hub translate ladder with Ollama. `.saropa/translate/provenance/{fr,ar}.jsonl` holds a record for every one of the 36 (36 of 36 found): actor `engine`, engine `ollama`, model `qwen3.5:9b`, tier `local_model`, none removed. Runs: `run-20261202T172919Z-24b783b5` 19 rows and `run-20261202T192306Z-08824129` 2 rows (prompt version 4, 2026-12-02), `run-20261205T185923Z-d5f2c9b8` 15 rows (prompt version 8, 2026-12-05). 35 of 36 current values hash-equal the last hub write (`hub.memory._common.value_hash` against the record's `value_hash`); 1 was changed after its run (commit `8c7fd94b`, 2026-12-06, or later). Config at run time: the project config listed `dnt_terms` Saropa, Saropa Translate, Ollama (present since commit `fc5a133f`, 2026-11-29; same in `448343d3`, 2026-12-05); "Saropa Translate" is not on the shipped list, so its rows exist only through the project terms. Not the legacy path: no `mt_fallback` shield or NLLB record exists for these rows. Code at the time: the stand-in encoder (`hub/prompts/encode.py`, base TAG mode) has been in the tree since commit `f6ede166` (2026-11-29), before both runs, so masking code was present. Unverified: whether masking was active for each text (the ladder's mode per attempt is not recorded in provenance, levels or run records read).

Translation memory (`tm.sqlite`), answered 2026-12-14 (read-only; copy of the file in `D:\tmp`, opened with SQLite `mode=ro`; nothing run). Only one memory file exists: `%LOCALAPPDATA%\saropa-translate\tm.sqlite` (53,248 bytes, schema version 2). No `tm.sqlite` exists in the repo or under `.saropa`. Its tables `source_strings`, `translations`, `usages`, `usage_values`, `events` all hold 0 rows, and `tm.manifest.json` agrees (`source_strings` 0, `translations` 0). So the memory holds no stored translation for any of the 36 texts: not the values, not an earlier version. Cause: the hub wiring of the memory landed in commit `e4e2045d` (2026-12-13, `write/commit.py:493` `tm_sync.record_write`, `translate/runner.py:861` `tm_reuse.wrap`), after the three runs (2026-12-02, 2026-12-05) that made the rows; the service manifest was first written 2026-12-14. No `tm_outbox.jsonl` is waiting to replay. Text stored when it does hold a row: the restored, decoded value (the code path decodes before the write, `ladder.py:501`), never a marker; the row also stores `engine`, `model`, `model_digest`, `prompt_version`, `placeholder_mode`, `validator_version`, `status`, `project`. Reuse key: sha256 of the English text, context key `default`, locale (`tm_reuse.py:61`); the prompt version is stored but is not part of the key, so a changed prompt or marker form does not invalidate an entry. A hit answers without the model (`tm_reuse.py:92-93`) when status is `validated`, `reviewed` or `manual`, and the hit then goes through the same holding, audit and write checks with today's validators (so a stored value that fails `dnt.count` is held, not written). Consequence for a retranslation of the 36: today it misses the memory and reaches the model. Once any run or write after 2026-12-13 stores a value for one of these English texts and locales, a retranslate of that text returns the stored value from the memory without the model; a marker-form change (M2 to M4) cannot reach it. A retranslate meant to produce a new value must then bypass the memory for those texts or mark the stored value bad (`mark_bad`, plan 7.5; an answer whose hash is marked bad is parked as `known_bad`, `tm_reuse.py:78-87`); no bypass switch for a run exists in the code read (unverified: no grep hit for one in `hub/translate`). Other caches: `mt_cache/validate_memo-*.sqlite3` (5 files; the largest read: tables `meta` 1 row and `hard` 816,459 rows, columns `key BLOB`, `found TEXT`) maps a hash key to finding ids and holds no translation text; the legacy `mt_strings.json` is read by the legacy MT path only, which these rows did not use. Tool-wide `do_not_translate`: verified by reading every reader (grep of `scripts/`) that it reached no parser, validator or shield; only the settings screens read it. Fixed in Phase M1 (below). Measured earlier (`docs/analysis/non_native_flow_measurements.md` section 1): 30 term absent, 3 value has a term the English lacks, 3 count differs; 33 of 36 are rewritten sentences, not a replaced word. A marker form change can only help future translations of those texts; it does not touch stored values.

## 2. Engines and failure modes

| Engine | Carries a marker today | Failure modes with a marker (what the code does) |
|---|---|---|
| Hub, Ollama (Qwen) and llama.cpp backends (`hub/engines/ollama.py`, `hub/engines/llamacpp/backend.py`, both through `hub/translate/ladder.py`) | Yes, `<x1/>` stand-in | Drop: count mismatch, retry names it (`builder.py:485-489`). Invent or mangle: `residue.mask`, retry line (`builder.py:503-504`). Reword the sentence around the marker: no marker check fails, the English no longer matches; shows only as a length or meaning problem (unverified). Translate or transliterate the marker: impossible for a nameless `<x1/>`; possible for a named marker `{keyword:Saropa}` because the Latin name is visible (unverified, needs a probe). |
| Legacy MT fallback with Google, Qwen (`mt_fallback.py:834-875`) | Yes, `ZZ<n>ZZ` | Non-Latin scripts strip or split wrappers; ASCII `ZZ` measured 48 of 48 versus 35 of 48 for private-use characters (`mt_fallback.py:38-46`, a comment, not re-measured). Strict exact-once check rejects the result, falls back to raw-brace path, then to echo. |
| NLLB (`i18n/nllb_engine.py`, `hub/engines/nllb.py` reads the model folder only) | Through `mt_fallback` | Survival per script is probed by `--probe` (`nllb_engine.py:1038-1076`); no result is on file: unverified. Not run (owner rule). Hebrew waits for the benchmark. |
| `generate_locales.py` | No inline masking; whole-string keep-in-English only | Brand inside a longer sentence depends on the engine it calls. |

Language inflection, by reading of the boundary rule (`parser.py:101-114`, `:421-433`):

- French elision `l'Ollama`, `d'Ollama`: an apostrophe does not block the term (not a Latin letter or digit), so `dnt.count` counts it. With a stand-in the model writes `d'<x1/>` and decode gives `d'Ollama`: passes. Whether the model keeps the apostrophe attached to a tag is unverified.
- Arabic attached prefix (`بـOllama`, `وOllama`, `لـ`): an Arabic letter does not block the term, so the count passes (the same rule keeps Japanese and Korean particles working). The marker must therefore be matched in the model output without requiring spaces around it. Grammar quality of an Arabic prefix glued to a Latin word is unverified (needs a reader).
- A Latin letter next to the term blocks it (`dOllama`), so a model that glues a Latin letter fails `dnt.count`; unchanged.
- Named marker risk: a model may translate the name part (`{keyword:ساروبا}`), translate the label (`{كلمة:Saropa}`), or drop the braces. Each is an unrecognized shape; a new residue pattern for the marker's own frame is required, or the leftover passes unseen.
- Right-to-left: a bidi mark inserted next to the marker breaks an exact-count restore if the marker contains spaces or punctuation the bidi algorithm reorders; a nameless `<x1/>` has the same risk. Unverified.

## 3. Where the marker lives

Confirmed by reading:

- The marker exists only in `Encoded.text` and `Encoded.mapping`, in memory (`hub/prompts/encode.py:66-83`), the prompt built from it (`builder.py`), and the model answer. `decode` restores before any check or write (`ladder.py:501-502`). The English source is parsed, never written by the translate path (the ladder never writes; callers commit through the write path, `ladder.py:43`).
- A stand-in that survives decode is a hard finding (`residue.mask`), so it cannot be committed as an accepted value (`findings.py:76`). A named marker needs its own residue pattern added to `hub/validate/residue.py` `_MASK_FORMS` to get the same protection.
- Stored files and review: the stored value holds the real brand text. Ad hoc reviews and audits run `dnt.count` on the stored text with the project's terms (`hub/validate/__init__.py:81-88`, `brands.py:19-29`), unchanged by any marker design. No change to a stored file format, to `brands.py`, or to the English library is needed for masking.
- Caches: whether the hub translation memory or `mt_strings.json` (`mt_fallback.py:36`) stores masked or restored text is unverified for the hub; `_cache_value_is_clean` rejects a cached value that lost a brand or holds shield residue (`mt_fallback.py:679-695`), so a poisoned entry heals on the next run. Phase 1 reads the hub memory path before any build.

## 4. Post-check on the masked output and restore

Existing behavior to keep, with the gaps found:

- Count per marker form, per unit, including ICU branches (`ladder.py:139-141`). Mismatch triggers the retry line, alternate mode, relaxed masking, sentence split, then a park with a reason (`ladder.py:397-445`). A parked text is held, never written, never silent.
- Order is not checked. Placeholders are compared as sets because languages reorder (`mt_fallback.py:669-676`); right-to-left languages reorder brands too. The owner asked for count and order; the plan keeps count and identity (each marker id exactly the English number of times) and rejects order as a hard check, because it would fail correct translations.
- Restore never repairs: a lost marker is not appended (`encode.py:8-12`), so no value ever carries a brand that the model did not place. A text that still has a lost marker after the ladder is parked. If a stored value fails `dnt.count`, the row stays in the Problems list with its fix path from `plans/non_native_fix_flow.md`: the Brand names brief, Always Keep in English, Queue for Next Run. It is never dropped.
- Gap: a reworded sentence that kept the marker passes every check; the value drifts from the English. The existing length and meaning checks are the only guard (unverified for these rows).

## 5. One brand list (Decision 8)

- Today: hub `DEFAULT_DNT` plus project `dnt_terms` (`profiles.py:21`, `schema.py:481`), legacy `_DO_NOT_TRANSLATE` (`mt_fallback.py:63`), `DO_NOT_TRANSLATE` (`dictionaries.py:17`), tool-wide `do_not_translate` setting (`settings/fields.py:294`, `settings/catalog.py:80,333`). Whether the tool-wide setting reaches the parser: it did not (M0); `settings/store.py:168` copies `cfg.dnt_terms` into settings, which is the opposite direction.
- Plan: one resolver in the hub returns the effective term list for a project (shipped defaults the project has not switched off, plus the tool-wide list, plus project terms). Three consumers read it and nothing else: the parser (masking and `dnt.count`), the legacy shield in `mt_fallback.py` and `generate_locales.py`, and `restore_brand_term`. Source-text lint already uses default plus project (`health/sourcelint.py:126-129`) and joins in.
- Because masking and `dnt.count` read the same list, a term added by the developer is masked in future runs and checked in every audit with no second step. A term removed from the list is neither masked nor counted; stored values are unaffected.
- Marker names come from the list entry, not from the English text, so a wrong capitalization in the English cannot create a new term.

## 6. Effect on the 303 issues and future runs

- The 36 brand rows (Saropa Translate 21, VS Code 8, Ollama 5, Saropa 2; ar 13, fr 23) stay as they are. Masking changes nothing already stored. Fixing them needs a retranslation (owner go-ahead per run, `SAROPA_TRANSLATE_OWNER_GO`) or the AI brief. How many a retranslation with a better marker would fix: unverified; measured only after a benchmark.
- Future runs: brand loss falls only if the marker form is better than today's `<x1/>`. The current form already masks, so the expected gain over today is unverified. A named marker adds context (the model reads a name, not a tag) and adds the risk of the model rewriting the name.
- No other kind in the 303 (placeholders 55, markup 2, english leftover 68, labels 50, length 27, script 7) changes.
- Lists with new terms: a developer who accepts a suggested brand word from Decision 8 gets masking on the next run and a `dnt.count` finding on any existing value that lost it, in the same change.

## 7. Risks

- Marker form is untested. The three candidates (`<x1/>` today, `ZZ1ZZ`, `{keyword:Term}` or similar) differ per language and script; no measured survival per language exists for the first two beyond comments, and none for the third. A benchmark needs a model run: owner go-ahead; no agent runs it.
- A named marker shows the Latin name to a model that may translate, transliterate or inflect it; a nameless marker loses the sentence context the owner wants. The middle form: keep `<x1/>` and name the term in the prompt element list ("the product name Saropa"): costs nothing to try, but also needs the run to measure.
- `{keyword:...}` collides with the brace placeholder shape (`{count}`) in the parser and in `mt_fallback._PLACEHOLDER_FULL`; the marker must have a shape no English source and no placeholder profile can contain.
- Multi-word terms ("Saropa Translate") and nested terms ("Saropa" inside "Saropa Translate"): longest-first matching exists (`parser.py:427-433`); the marker must carry the full term.
- A term that is also an ordinary word ("Drift", "Dart", "Google" are in the default list): masking forces English for the ordinary sense too. Case-sensitive matching limits it; the default list switch-off (Decision 8) is the escape.
- Reworded sentences keep markers and pass.
- Cache entries made before a list change are stale (a new term not masked in an old cached value): `_cache_value_is_clean` covers the legacy cache only.
- Scope: build only what the owner asked; no new file in the `scripts/` root; code in `scripts/.shared/`.

## 8. Phased build (all open; no code in this document)

- [x] Phase M0, read-only, no model (done 2026-12-14; the memory holds 0 rows, see section 1): find which pipeline and config produced the 36 rows (run records, config at the time); read the hub memory and cache path for what text is stored; settle whether the tool-wide `do_not_translate` reaches the parser. Output: addendum to this file.
- [ ] Phase M1, hub: the one brand-list resolver (Decision 8) `hub/spans/brand_list.py`. Built and tested 2026-12-14: parser, `mt_fallback`, `dictionaries` (so `generate_locales`), `bad_translations`, `sourcelint`, `rules_manifest`, validate parse cache and memo key. Open: `restore_brand_term` does not exist yet; per-project accepted terms and switched-off defaults are stored and returned by `effective(project=...)` but the project call sites still pass only `dnt_terms`. Focused tests importing `_isolation` first. Marker form unchanged.
- [ ] Phase M2, hub: marker form behind one setting (default today's `<x1/>`): a named element line in the prompt, a residue pattern for any new frame, tests for count, drop, mangle, leftover. Source files and `brands.py` untouched.
- [ ] Phase M3, benchmark, owner says "run it" for that run: fixed brand sentences in ar, fr and the other shipped languages, per marker form, survival and reword rate measured and written to a file. Hebrew and NLLB excluded (owner rule).
- [ ] Phase M4, hub: make the winning form the default; keep the others switchable; retranslate nothing without a go-ahead.
- [ ] Phase M5, UI: the brand list card from Phase 7 shows which terms are masked; a Problems row for a lost brand names its fix (brief, Always Keep in English, Queue for Next Run).

## 9. Owner decisions, recommended option first

1. Marker form. Recommended: keep the nameless `<x1/>` stand-in for now and add the term's name to the prompt's element line; benchmark `{keyword:Term}` against it in M3 and switch only on measured survival. Alternative: adopt `{keyword:Term}` at once.
2. Check scope. Recommended: count and identity per marker, no order check. Alternative: add order as a soft finding only.
3. Lost marker. Recommended: park the text, never restore by appending, flag the stored row with its fix path. Alternative: auto-append the brand at the end (rejected: puts the brand in the wrong place).
4. Single list. Recommended: one resolver feeds the parser, the legacy shield, `generate_locales` and the source lint, so masking and `dnt.count` can never disagree. Alternative: leave the legacy lists alone (three lists remain).
5. Benchmark run. Recommended: one run of M3 on a small fixed sentence set per language, after M2. Needs the owner's "run it".
6. The 36 rows. Recommended: leave stored values; hand them to the Brand names brief now and queue them for the next run after M4. Alternative: wait for M4 before any handover.
7. Hebrew and NLLB. Recommended: excluded from masking work (existing owner rule).

## 10. Prompt version 13 and the translation memory

- Does the memory key include the prompt version? No: the reuse key is sha256 of the English text, context key `default` and locale (`hub/translate/tm_reuse.py`, `hub/memory/tm_client.py` lookup); `prompt_version` is stored on the entry and never compared. A memory hit answers without the model, so a value stored under prompt 12 (or earlier) is returned as is and never sees the version 13 wording that names the brand term.
- Does it matter? Only for a text whose English holds a masked brand term and whose locale already has a `validated`, `reviewed` or `manual` entry: that text keeps the old value although the new prompt would name the term. Every other text has the same prompt in 12 and 13, so reuse changes nothing for it. A reused value still goes through today's validators, so a stored value that loses a brand (`dnt.count`) is held, not written.
- Bypass for a retranslate that must reach the model: (1) set the project's translation-memory reuse (`projects[].settings.tm.share`, per locale in `tm.locales`) to `off` for the run (`tm_settings.reuse_mode` decides per locale; `off` sends every text to the model); or (2) mark the stored value bad (`mark_bad`), so an answer with that hash is parked as `known_bad` instead of reused. No per-run bypass switch exists and none was built.
- Held texts: a park made under prompt 12 stays held while its English holds no brand term (`hub.prompts.PLAIN_TEXT_SAME_AS`, `runner.held_reason`); a park whose English holds a term is sent again once. Hold codes are plural-number, singular-kept and repeated-word only; a brand defect (`dnt.count`, a lost marker) has no hold code and is always asked again.
