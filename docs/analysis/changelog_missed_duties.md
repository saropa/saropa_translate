# Duties the hub may have missed, from the changelogs

Survey for the ruling "the hub owns the whole translation pipeline for every Saropa project, so `contacts/scripts/l10n/setup_arb_translate.py` and `saropa.com/scripts/setup_arb_translate.py` can be retired". Read only; nothing was run, edited or checked in code beyond three greps (`extension/src/inventory.ts`, `after-run` UI files, `CHANGELOG_HISTORY.md`). Does not repeat `contacts_setup_arb_translate_decommission.md` (its IDs A1-B31, D1-D10 are cited, not restated).

Evidence: `D:\src\saropa_translate\CHANGELOG.md` (0.3.0 to 0.8.1) and `CHANGELOG_HISTORY.md`, `D:\src\contacts\CHANGELOG.md` (tooling entries 2026-10-23 to 2026-12-12), `D:\src\saropa.com\CHANGELOG.md` (2026-12-01 to 2026-12-13 and the older entries). Also `plans/sidebar_unwired_functions.md`, `docs/analysis/saropa_com_support.md`, `docs/OPEN_ITEMS.md`.

Status words: MISSING = changelog shows the old script did it and the hub changelog shows no equivalent. UNVERIFIED = the hub may do it; no changelog line says so, so a test or code read must confirm. RULED = a hub ruling excludes it. COVERED = hub changelog states an equivalent. A status is not a code verdict.

## A. Duties the old scripts gained that the hub changelog does not show

### A-1. Contacts script (contacts CHANGELOG, tooling entries)

| ID | Old duty (contacts date) | Hub status | Evidence and gap |
|---|---|---|---|
| A1 | Latin-script languages keep an echoed capital-city or landmark name as the value (Wat Arun, Anibare Bay, Port Vila Market); never for country names, capital-city screen labels or Title Case labels ("Save"); an upgrade never overwrites an existing translation with an echoed name; non-Latin languages still reject an echo (11-25, 11-27) | UNVERIFIED | Hub has `english.leftover` plus an allowed-identical list (decommission B13). Hub changelog has no per-key-class echo rule. Without it, every landmark name is a failure on every run |
| A2 | Bare grammar fragments ("an", "a ", the "at" date joiner) never sent to the engine; empty value counts as done for ja/zh/ko; other languages list them for hand-written values (11-25) | MISSING | No hub entry |
| A3 | A name initial ("A." in "A. E. Waite") stays attached to the name, not translated alone (11-25) | UNVERIFIED | No hub entry |
| A4 | Acronyms, codes and measurements (UAE, HVAC, A2, 111 m) are never sent to the translator and stay as written in every language (11-23) | UNVERIFIED | Hub 0.8.0 writes placeholder-and-punctuation-only texts as is; nothing on acronyms or units |
| A5 | Placeholder cleanup at the start AND end of every run, including a stopped or failed run, so no ARB keeps a placeholder the English dropped (`flutter pub get` fails with a placeholder type error otherwise) (11-25) | RULED (D5) | Hub detects (0.5.0 note for names the text no longer uses) and `repair` restores; "validators never repair". The dependency on `flutter pub get` is the consequence and no hub changelog line addresses it |
| A6 | Repeated words removed from stored values: 105 Arabic, Bengali, German and Spanish values fixed (12-07) | PARTIAL | Hub 0.8.0 `loop.echo` and `loop.run` refuse new answers; the same entry says "Texts already written are not changed; `levels preview` lists them". Existing damage in contacts stays until someone runs a cleanup |
| A7 | The repeat check stopped flagging correct Bengali, Hindi and Thai words as repeated (10-23) | UNVERIFIED | Hub 0.5.0 exempts Indic words that differ by a vowel sign, but only for garble warnings. `loop.echo` is a hard check (0.8.0) with an Accept as Is escape; no entry says Indic scripts were tested |
| A8 | Pipeline cleans translation files before upload, audit mode never rewrites them, upload stops if the placeholder cleanup step fails (12-04) | PARTIAL | Hub 0.8.0 "Before a commit" step ordering and failed cleanup stops the commit. Upload itself is out of scope (decommission A13) |
| A9 | Resume restores the previous mode; after a trial run the resume stays a trial; saved language filters never narrow an upload (12-04) | UNVERIFIED | Hub 0.6.0 `redo run --pause-file`/`--started-at` resume; no changelog line says `--preview` or `--dry-run` state survives a resume |
| A10 | Failure log lines name the cause: echoed source, empty reply, model error, pause (11-23); rejected text printed beside its source (11-27) | PARTIAL | Hub 0.7.0 cause codes and 0.6.0 `answer` kept on held rows; an "echoed source" cause is not named in the changelog |
| A11 | Contacts glossary for the local model (note, group, merge, label) and a meaning-drift report (11-20) | COVERED | Hub glossary and `semantic_check`; see D1 below for reach |
| A12 | Regeneration never erases hand-corrected translations (11-25) | COVERED | Hub locked/protected values (`levels lock`, import never over protected text, 0.5.0) |
| A13 | Brand names kept as brand (Google Meet became "Google Dating") (10-31) | COVERED, data migration | Hub brands check; contacts brand list needs the one-time import (decommission step 3) |
| A14 | Retry count asked up front, default 0, one log line per failed chunk (11-25) | RULED | Hub retries Ollama errors up to three in a row (0.6.0); not user-set |
| A15 | Prompt must not end with "Text:" because the model invented a `{text}` placeholder in short strings (11-23) | UNVERIFIED | Hub prompt version 9 (0.6.2); no regression entry for short strings |
| A16 | Hebrew: engine loaded once before the run, one key at a time, stall timer (11-25); NLLB model-folder question asked before timing (11-27) | RULED (D4) | NLLB barred, "new Hebrew waits for the benchmark". Retiring the old script leaves contacts and saropa.com with no path for new Hebrew strings |
| A17 | Plural and choice messages translated per branch, no false errors, no invented name placeholder (11-23) | COVERED | Hub plural handling across 0.4.3 to 0.8.0 |

### A-2. saropa.com script (saropa.com CHANGELOG)

| ID | Old duty (saropa.com date) | Hub status | Evidence and gap |
|---|---|---|---|
| A18 | Provenance tiers in `tm/<loc>.prov.json`: PROV_MANUAL, dictionary and cognate entries are never pruned or re-translated; cognate re-stamp; per-sentence list provenance (saropa.com CHANGELOG lines 114, 359, 886) | UNVERIFIED | Hub 0.7.0 writes a made-by record and the site's 12-10 entry says its own prune skips entries the hub wrote. No hub entry says the hub treats the site's manual, dictionary and cognate tiers as protected on read. `OPEN_ITEMS`: whether 200 manual entries purged in `973adeaa0` were restored is open |
| A19 | Crash fix: prune tested a list against a set when provenance is a per-sentence list (line 359) | UNVERIFIED | Hub `html_tm` adapter reading list-valued provenance has no regression entry |
| A20 | Prune provably wrong entries before filling gaps: cross-script mixing, leaked model tokens, mangled brand, broken tag structure, empty output, runaway output (line 450) | RULED (D5) | Hub refuses these before writing (`length.blowup` 0.8.1, script checks, tag counts) and lists existing ones on Problems; no automatic prune. Existing bad TM entries stay until a person removes them |
| A21 | Strip control tokens (`/no_think`, `<|im_end|>`, `<|endoftext|>`) from model output before any write; 84 and 5 leaked entries deleted (lines 222-227, 642) | MISSING | No hub changelog line mentions control tokens |
| A22 | Leaked-sentinel purge, full and partial/corrupted patterns; `TRANSLATE_ME` write guard (lines 1058-1059) | UNVERIFIED | Hub masks spans, so new sentinels do not leak; existing sentinel damage in the TM and a placeholder-token write guard have no entry |
| A23 | Empty markup pair at a segment edge (`[[a]][[/a]][[b]]...`) stripped before translation and re-attached after; otherwise 23 locales failed (line 358) | UNVERIFIED | Hub 0.8.1 fixes a stray `[[ b ]]` only |
| A24 | `_restore_ph_spacing`: MT drops spaces around `[[x]]` tokens; restore only the spaces the English had; also on the RTL plain-text fallback (line 764) | MISSING | No hub entry for token-flanking whitespace in `html_tm`, RTL included |
| A25 | Relaxed-masking auto-retry: brand-only masking when full masking fails twice (line 1056) | UNVERIFIED | Hub retry (0.8.0) tells the model to write each word once; no masking fallback entry |
| A26 | Cross-script check ignores native language names (endonyms), so a language list inside a Hebrew string is not flagged (line 221); `saropa_*` names and `#saropaapp` not flagged as mangled brand (line 226) | UNVERIFIED | Hub 0.5.0 script fixes cover named scripts and Greek symbols; endonym lists in a foreign script have no entry. Expect false hard-failures on the site's language lists |
| A27 | Publish blocks on new TM integrity problems against a saved baseline; Ignore/Retry/Abort; check that cannot run also blocks (lines 185, 607) | PARTIAL | Hub `catalog_check` baseline and `guard install` (approved projects only). The site's `publish.py` still calls its own validator; the hub preset (0.7.0) holds only Refresh Page Texts and Build Language Pages |
| A28 | Back-translation audit, cognate audit against the full English catalog (lines 884-885) | PARTIAL | Hub `semantic_check` (meaning drift by embeddings) is developer-only; see D1 |
| A29 | `--strict` coverage check, snapshot staleness warning, `rebuild_locale_pages --skip-unchanged` (lines 1052, 1054) | PARTIAL | Hub coverage report and Build Language Pages step; whether the step rebuilds every locale (the 686 fix: gap-only rebuild shrank the locale switcher) is not stated |
| A30 | Scope control for volume: What's New translates only the latest 6 releases, older entries `translate="no"`; article bodies English-only and out of the default page set; `data-i18n-skip` (lines 870, 1131) | UNVERIFIED | Hub 0.7.0 finds "every page, every language"; no changelog line on scope exclusions (skip markers) |
| A31 | Git index-lock check shared before git actions (line 60); `--no-git` for hub steps (line 114) | UNVERIFIED | Hub 0.8.0 auto-commit "waits"; no entry for `index.lock` handling |
| A32 | Subprocess `encoding="utf-8"` and `errors="replace"` on every call; a cp1252 default crashed on byte `0xd7` (lines 688-689) | PARTIAL | Hub 0.5.0 "every JSON command prints UTF-8"; after-run step output decoding has no entry |
| A33 | Parking: keys the model rejected on content grounds go to `.qwen_skip.json`; Ollama-unreachable failures still retried (line 374); `.errors` records | COVERED, migration | Hub `parked.jsonl` (0.6.0 held texts). Existing `.qwen_skip` and `.errors` files are not imported anywhere in the changelog |
| A34 | en-GB: hub owns it; the site's own MT "stays until the owner's German test run in the hub passes" (line 119); `data/page-updated.json` and "Updated" ledger; article preview and per-locale feed catalogs (lines 296, 1131-1132) | UNVERIFIED | No hub changelog entry records a verified saropa.com run. The retire condition in the site's changelog is not met by any hub entry |

## B. Hub changelog items that limit replacing the scripts

| ID | Version | Statement | Effect on retirement |
|---|---|---|---|
| B1 | 0.8.0 | Looping answers refused now; "Texts already written are not changed" | Old damage (A6) persists |
| B2 | 0.5.0, OPEN_ITEMS D4 | "No new NLLB runs. Existing Hebrew strings stay; new Hebrew waits for the benchmark" | Hebrew gaps for contacts and saropa.com cannot be filled by either tool |
| B3 | 0.7.0 | saropa.com preset: Refresh Page Texts and Build Language Pages "neither publishes nor deploys the site" | Deploy duties stay in site scripts; `deploy-iis.ps1` refusal rule (saropa.com line 194) is not hub |
| B4 | 0.7.0 / `saropa_com_support.md` | Not done: "Page texts are older than the pages" warning; a "kept in English" warning on Translate | A site edit can ship untranslated until the next run |
| B5 | 0.8.1 | `static_json` refuses an English file that holds a list; card says "copy the English file and translate from there" | Contacts' 19 JSON datasets (decommission A11) may hold lists; no list support for new files |
| B6 | 0.7.0 | `app-files` compares app copy with translation files and offers Run Update; it does not merge | Contacts' two-folder merge (decommission B4) stays unowned |
| B7 | 0.4.3 | Regional-variety word lists "marked unverified against a native reviewer" (pt, es, fr, zh); `varieties.en` is `english_variants` | saropa.com en-GB handoff and contacts English packs rest on unreviewed rules |
| B8 | 0.5.0 | Projects start excluded from background runs; idle jobs only for included projects | Retiring the scripts does not start unattended runs for any project; each needs enabling |
| B9 | 0.5.0 | Garble checks are warnings (0.5.0); only loop, encoding, chat-reply and code-in-place are hard | Contacts' blocking garble gate has no hub equivalent beyond 0.8.1 "garble gate that only blocks when a flag is set" being reported on Issues |
| B10 | 0.6.2 | Prompt changes do not mark existing translations out of date | Values the old scripts wrote under other prompts are never re-judged by prompt version |
| B11 | all | No Gemini, deep-translator, MyMemory or other web engine appears in any hub changelog entry | Paid and free web MT duties (decommission A4-A10) have no hub path; D1 and D2 unanswered |
| B12 | 0.5.0 | "A project is edited only after the owner approves its migration" | No hub changelog entry records any project migration completed |
| B13 | 0.8.0 | Auto-commit only with "commit after review" on; explicit paths | Old scripts' checkpoint-every-N-locales commit (decommission B16) has no entry |
| B14 | 0.7.0 | `semantic_check` and meaning drift need the owner's "run it" and are developer-only (see D1) | Contacts' glossary audit and the site's back-translation audit have no normal-user path |

## C. Old fixes whose regression tests or guards the hub needs

Each row is a test the hub should have before the old guard goes. "Hub entry" = the hub changelog line that shows a test exists; none means no evidence.

| ID | Old fix | Guard needed in the hub | Hub entry |
|---|---|---|---|
| C1 | Placeholder dropped by English breaks `flutter pub get` (contacts 11-25) | Fixture: English template loses a placeholder; assert the ARB left behind is flagged before the run ends, stopped or failed | 0.5.0 note only (detect) |
| C2 | Plural/choice false errors; invented `{name}` in plain text (contacts 11-23) | Fixture of ICU with `select`, nested plural, text with no placeholder | Plural tests 0.4.3-0.8.0; no "invented placeholder" test |
| C3 | `{text}` invented when prompt ends "Text:" (contacts 11-23) | Prompt-shape test for one-word and two-word sources | None |
| C4 | Echoed landmark names accepted; country names and Title Case labels not (contacts 11-25, 11-27) | Table test over key classes | None |
| C5 | Bare "an"/"a "/"at" fragments; CJK empty is done (contacts 11-25) | Fixture with article keys, CJK locale | None |
| C6 | Acronym/code/measurement passthrough (contacts 11-23) | Source-class test: UAE, HVAC, A2, 111 m | None |
| C7 | Repeated-word check false positives in Bengali, Hindi, Thai (contacts 10-23) | Positive and negative fixtures per script for `loop.echo`/`loop.run` | 0.8.0 tests exist; no Indic fixtures stated |
| C8 | Sentinel loss on edge-empty markup pair (saropa.com 358) | `html_tm` fixture `[[a]][[/a]][[b]]text[[/b]]` | 0.8.1 stray-token test only |
| C9 | Token-flanking whitespace dropped, also on RTL fallback (saropa.com 764) | `html_tm` fixtures for ltr and rtl, existing spacing never doubled | None |
| C10 | Control-token leak (`/no_think`, `<|im_end|>`) (saropa.com 223) | Output filter test, plus a check that fails a stored value holding one | None |
| C11 | Cross-script check with endonyms (saropa.com 221, 226) | Hebrew string holding "Hindi" in Devanagari; `#saropaapp`; `saropa_lints` | None |
| C12 | List-valued per-sentence provenance (saropa.com 359) | `html_tm` read of `{"by":...}` object, string and list forms | 0.7.0 `made_by_record` tests; no list form stated |
| C13 | cp1252 decode crash on `0xd7` in subprocess output (saropa.com 689) | After-run step emitting non-UTF-8 bytes on Windows | 0.5.0 JSON output only |
| C14 | Index lock before git actions (saropa.com 60) | Commit with a held `.git/index.lock` | None |
| C15 | CRLF to LF normalization in the l10n commit (decommission B16) | ARB write keeps the file's existing line ending; mixed file test | History line 96 covers a manifest nls file only; no ARB entry |
| C16 | Resume after trial stays trial; saved filters never narrow (contacts 12-04) | Resume test for `--preview` and `--dry-run` | None |
| C17 | Stale lock after crash (hub 0.5.0 after-run takeover) | Already tested for steps; GPU lock interop with the Workspace extension (decommission A23) has no entry | Partial |
| C18 | Rate limits and API quota (Gemini, MyMemory) | Not applicable until D1/D2 are decided | n/a |
| C19 | Duplicate keys in a language file (hub 0.6.5) | Covered, listed so the contacts script's own duplicate handling can be dropped | 0.6.5 tests |

## D. Features the changelog claims whose UI reach is partial or developer-only

Rule: every CLI function is reachable from a UI element. Authority: `extension/src/inventory.ts` (7 `without(...)` rows). `docs/analysis/cli_function_inventory.md` is the 2026-11-29 snapshot that still says "68 of 79 not available"; it contradicts the inventory and misleads a reader.

| ID | Function | State | Gap |
|---|---|---|---|
| D1 | `semantic_check` | `dev: true` (inventory line 108) | Meaning-drift check is reachable only in developer builds. Both old scripts had an audit users run |
| D2 | `scan.all`, `report.all`, `levels.all_projects`, `findings.qa`, `findings.qa_close`, `redo.check`, `projects.list` | `dev: true` | Whole-estate checks (apps and websites together) are developer-only; 0.6.0 states "Check Every Project is on Reports (developer builds)" |
| D3 | `nllb_status.setup`, `nllb_status.probe` | `without ... unoffered` (NLLB rule) | By ruling; recorded so it is not read as an oversight |
| D4 | `levels.reject` | `blocked`, waits on the quality-level ruling | Listed in 0.8.0-era docs as blocked |
| D5 | `report.jobs` | `blocked`, waits on ruling O3 | Jobs report has no control |
| D6 | Choices the removed pages had and no screen offers (`sidebar_unwired_functions.md`) | CLI only | Per-project settings (`settings set project:<name>`), model-table filters, drive-test options, own backup folder for a write, and a note that git does not ignore `reports` ("Nowhere") |
| D7 | Existing Hebrew and new-language creation | `static_json` list refusal (0.8.1) | Refusal text tells the user to copy the English file by hand; no button does it |
| D8 | `after_run app-files`, `app-files-link` (0.7.0) | Wired (named in `afterRunSteps.ts`, `appFiles.ts`) but the `after_run` inventory row has no flag list | The inventory guard cannot detect a later unwired subcommand |
| D9 | Variety, `holding`, `llamacpp quant`, `duplicate_keys`, `daemon stop`, `import --accept-english`, `manifest`, `guard` | Rows present in the inventory | No gap found by name; option-level coverage unverified |
| D10 | Manifest regeneration on exit (contacts `_regenerate_l10n_manifest_on_exit`) | `manifest.write` is a manual Translate-tab control | Hub changelog has no automatic step; the contacts ready-made step runs the regen only (0.8.0) |

## Tally

| Section | Rows |
|---|---|
| A-1 contacts duties | 17 (MISSING 1, UNVERIFIED 6, RULED 3, PARTIAL 3, COVERED 4) |
| A-2 saropa.com duties | 17 (MISSING 2, UNVERIFIED 9, RULED 1, PARTIAL 4, COVERED 1 with migration) |
| B hub limits | 14 |
| C regression guards | 19 (3 already tested or moot) |
| D wiring | 10 (D3 to D5 by ruling; D1, D2, D6, D8 open) |
| Total | 77 |

## Top gaps, in order

1. A24: token-flanking whitespace for `html_tm`, RTL included (saropa.com 764). No hub entry; breaks page copy.
2. A21: control-token strip and stored-value check (saropa.com 223). No hub entry.
3. A2 plus A1: grammar fragments and echoed landmark names (contacts 11-25, 11-27). Failures on every run.
4. A5: no placeholder cleanup at run end; `flutter pub get` fails after a stopped run (contacts 11-25; D5).
5. B2/A16: no Hebrew path after retirement (hub 0.5.0, D4).
6. A34: no verified saropa.com hub run recorded; the site's own condition for dropping its MT is unmet.
7. A18/A19: manual, dictionary, cognate and list-valued provenance tiers on read.
8. A6/B1: existing repeated-word damage is not cleaned (hub 0.8.0).
9. D1/D2: meaning-drift and whole-estate checks are developer-only.
10. B11: no web or Gemini engine in any hub changelog entry; D1/D2 owner answers still needed.
