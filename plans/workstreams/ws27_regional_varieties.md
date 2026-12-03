# WS27: Regional varieties for every language (one base, differences over it)

Status: PLANNED (2026-12-03). Nothing built. Mode: CLOUD for tasks 1-12, LOCAL for task 13 (first
real run, owner "run it" needed for the model pass). Requested by the owner in
`bugs/BUG_regional variations.md` (+ `.png`): "we should do for Portuguese, Spanish, French etc. what
we do for English: force a base language (e.g. US English) and then apply variations over the top".
Precedent: WS24 (`plans/workstreams/ws24_english_variants.md`), which does this for English only.

## Owner rulings (given with the request)

- R1. Each variety is made in two layers: safe word rules plus glossary first, then an optional
  model "adapt to variety" pass over the base translation. Only differences from the base are saved.
- R2. No model runs without the owner's "run it" for that run (`SAROPA_TRANSLATE_OWNER_GO=run-it`).
  The rule layer runs no model and needs no go-ahead (same as WS24 `variants`).
- R3. The base variety per language is a user choice in the UI with a default, not a question to
  the owner (memory: spec choices into the UI).

## Goal

A project lists a bare language (`pt`, `es`, `fr`, `zh`) plus one or more region tags (`pt-PT`,
`es-419`, `es-MX`, `fr-CA`, `zh-TW`, `zh-HK`). The engines translate only the bare tag, written in
the base variety the user picked (default below). Every region tag is then derived from that base:
rules and glossary always, the model adaptation pass only when the user turns it on and the owner
says "run it". A region catalog holds only the keys whose text differs from the base, wherever the
app format falls back to the base for a missing key; elsewhere it is filled in full (see Fallback).

## What exists today (read 2026-12-03)

- English: `scripts/.shared/hub/variants/english.py` (`respell`, `is_rule_locale`),
  `english_rules.json`, `generate.py` (`plan_variants`, `apply_plan`, `create_missing`,
  `rule_provenance`; derives from `entry.english`; sparse; tier `rule`, engine `english_variants`,
  `prompt_version` = rule-file hash). CLI `hub/cli/variants.py` (`variants <project> [--locale]
  [--dry-run] [--json]`, document `variants-dry.v1`).
- Engine skip of rule-made tags: `hub/cli/run.py` `_rule_locales` (~line 98) passed as
  `skip_locales` to `runner.plan_run` and `count_missing`; `hub/cli/redo.py` ~331;
  `i18n/generate_locales.py` ~1303 via `i18n/rule_locales.drop_rule_locales`; `hub/cli/doctor.py`.
- Config: `hub/project_config/schema.py` `KNOWN_KEYS` (~72) holds `english_variants`;
  `ENGLISH_VARIANT_KEYS` = keep_us_keys, protected_phrases, enabled; parser `_english_variants`
  (~560). `language_name(locale)` matches the exact tag only (~258).
- Tags: `hub/locale_tags.py` `TARGET_LOCALES` (45 tags) has `pt`, `pt-BR`, `zh`, `zh-TW`, `es`,
  `fr`; no `pt-PT`, `es-419`, `es-MX`, `fr-CA`, `zh-HK`. The comment there says variant spellings
  "are not entries"; this workstream changes that rule for region tags that are varieties.
  `hub/tests/test_locale_list_sync.py` holds the TypeScript, schema, flag and Qwen copies equal.
- Prompt names: `hub/prompts/languages.py` `ENGLISH_NAMES` / `CHINESE_NAMES` have pt-PT, pt-BR,
  zh-TW, zh-Hant; no es-419, es-MX, fr-CA, zh-HK. Override: `project.config.language_name`, used in
  `hub/translate/runner.py` ~302.
- UI today: Overview > "This project's languages" > "Language varieties"
  (`dashboard/js/screens/tabs/overview.js` `varietyPicks` ~1077; `extension/src/screens/tabs/
  projectSettings.ts` ~69, ~258-269; `hub/cli/projconf.py` `VARIETIES` ~75-80, `_varieties` ~303).
  Ticking writes a `language_names` entry for the bare tag; two ticks join the names with " and "
  into one prompt name ("European French and Canadian French"), so one catalog is asked to be two
  varieties at once. The Translate tab has a "Create Regional English" card
  (`extension/src/screens/tabs/translate.ts` ~842-915, check in `extension/src/checks/kinds/
  flutter.ts` ~181 running `variants --dry-run --json`).
- Provenance: `hub/memory/provenance.py` `TIERS` = reviewed, manual, rule, llm_api, local_model,
  legacy; `HUMAN_TIERS` = reviewed, manual. Levels: `hub/memory/levels.py` has the "outdated: the
  English changed" row with `source_hash_before/after` (~117, ~204).
- Checks that reduce a tag to its language: `hub/validate/script.py` ~63, `hub/validate/invented.py`
  ~42, `hub/validate/format.py` ~92, `hub/validate/cldr_plurals.py` `_lookup` ~222 (exact tag first,
  case-sensitive), `hub/health/oldchecks.py` ~78, `i18n/project_mode.base_language` ~142 (used by
  `i18n/bad_translations.py` ~418 and `i18n/check_locale_garbage.py` ~324), `i18n/nllb_engine.py` ~204.
- Related report: `bugs/qa_queue/contacts_mt_pt_variant_and_locale_resolution_gaps.md` (bare `pt` is
  "Portuguese" to the engines while the app treats it as Brazilian). This plan removes the cause in
  the hub (the base variety is named in every prompt); the report itself stays the tool's to resolve.

## Design

### 1. Data model and config

New top-level key `varieties` in `project-config.v1` (added to `KNOWN_KEYS`; unknown sub-keys and
wrong types are config errors, as for `english_variants`):

```yaml
varieties:
  pt:
    base: pt-BR            # which variety the bare "pt" catalog is written in
    adapt: false           # model "adapt to variety" pass for pt's region tags
    keep_base_keys: []     # key patterns that never differ from the base (proper nouns)
    protected_phrases: []  # text the rules never touch
  fr:
    base: fr-FR
```

- A language with no block uses the defaults in `hub/variants/varieties.json` (data, one place):
  `pt` -> `pt-BR`, `es` -> `es-ES`, `fr` -> `fr-FR`, `zh` -> `zh-CN` (Simplified), `en` -> `en-US`.
  The UI shows the default ticked; the owner is never asked (R3).
- A locale is **variety-made** when: its language has a bare tag in `locales`, the tag has a region
  or script, it folds to a known variety in `varieties.json`, and it is not the base. A region tag
  equal to the base (`pt-BR` when the base is `pt-BR`) is **same-as-base**: nothing is derived, the
  catalog stays empty where the format falls back, and `doctor` and the UI say so as neutral info.
- A region tag listed without its bare tag (a project with only `pt-PT`) is translated by the
  engines as today. No silent change.
- English: `english_variants` stays accepted unchanged and is read as the `en` row (base `en-US`,
  `keep_us_keys` -> `keep_base_keys`). Writing both `english_variants` and `varieties.en` is a
  config error naming both. The rename of the key on disk is not done by this workstream.
- `language_names` keeps its meaning (a per-tag prompt name). It no longer carries variety picks.

### 2. Registry tags

- `hub/locale_tags.py`: add `pt-PT`, `es-419`, `es-MX`, `fr-CA`, `zh-HK` to `TARGET_LOCALES`;
  rewrite its comment (region varieties are entries; script spellings like `zh-Hant` still fold).
  Add `language_of(tag)` and `region_of(tag)` here, the one place every check calls (replaces the
  copies listed above).
- Update every copy that `test_locale_list_sync.py` holds equal: `extension/src/screens/tabs/
  settings.ts` `COMMON_LANGUAGES`, `schema.py` `LANGUAGE_NAMES`, `dashboard/js/screens/flags.js`,
  Qwen's supported set (confirm each new tag is supported by the Qwen table; a tag Qwen does not list
  is still derivable by rules, so the adapt pass is simply not offered for it).
- `hub/prompts/languages.py`: add English and Chinese names for es-ES, es-419, es-MX, fr-FR, fr-CA,
  zh-HK, zh-CN. `_candidates` already tries `lang-REGION` first.

### 3. Derivation pipeline

- New `hub/variants/rules.py`: a language-neutral `apply_rules(text, locale, rule_set, *, profile,
  dnt_terms, protected_phrases)` built from `english.respell`'s span handling (`hub.spans.parse`,
  ICU branches through `render_icu`, case kept, URLs and e-mail skipped). `english.respell` becomes a
  thin caller of it; its tests must pass unchanged.
- Rule data, one JSON file per language in `hub/variants/` (beside `english_rules.json`, same
  reason: regional spellings would trip the US spelling gate in `.py`/`.md`):
  `portuguese_rules.json` (pt-BR <-> pt-PT word table: ônibus/autocarro, tela/ecrã, arquivo/ficheiro,
  usuário/utilizador, celular/telemóvel; spelling pairs contato/contacto, fato/facto with ambiguous
  words excluded), `spanish_rules.json` (es-ES <-> es-419/es-MX: ordenador/computadora,
  móvil/celular; vosotros forms are grammar and are left to the model pass), `french_rules.json`
  (fr-FR <-> fr-CA: courriel, clavarder, magasiner; punctuation spacing: fr-FR uses a narrow
  no-break space before `; : ! ?`, fr-CA only before `:`), `chinese_rules.json` (zh-CN <-> zh-TW /
  zh-HK vocabulary: 软件/軟體, 信息/資訊, 视频/影片) plus a Simplified-to-Traditional character table
  (see Decision D1). Each table is directional by base, so a pt-PT base derives pt-BR with the
  reverse pairs. "Safe" means: whole-word, no context needed, ambiguous words listed in a stop list
  and never changed (same bar as WS24).
- Glossary layer: a glossary entry with a translation for both the base tag and the variety tag
  replaces the base term with the variety term in the derived value (shared and project glossaries,
  merged as `runner.merged_glossary` does).
- `hub/variants/generate.py` generalized: the "source" of a variety value is the **base catalog's
  value** for the key (read with the adapter from the bare tag's ref), not `entry.english`. English
  keeps reading `entry.english` (its base is the source). A key with no base value yet gets no
  variety value and is counted as `waiting_for_base`.
- Model adapt pass (only when `varieties.<lang>.adapt` is true and the owner said "run it"): runs
  after the rule layer, over keys whose rule result is still equal to the base and over keys the
  rules touched (to finish grammar the rules cannot). New module `hub/variants/adapt.py`; uses the
  existing engine path (`hub/translate/runner.py` request building, engine settings, admission and
  the owner-go gate), never a new engine.
- The engines' skip list (`run.py` `_rule_locales`, `redo.py`, `i18n/rule_locales.py`,
  `generate_locales.py`, `doctor.py`) takes all variety-made tags from one function,
  `hub.variants.varieties.derived_locales(config)`; `english_variants.enabled: false` and a new
  per-language `varieties.<lang>.enabled: false` hand that language's tags back to the engines.
- Prompt name of the bare tag: when `language_names` has no entry, the base variety's name
  ("Brazilian Portuguese") is used, so the bare catalog is always asked for one variety.

### 4. Prompt and validation for the adapt pass

- Prompt (new versioned template in `hub/prompts/`): gives the English source, the base text, the
  rule-made draft, the base variety name and the target variety name; asks to change only what
  differs in the target variety (vocabulary, grammar such as vosotros/ustedes, gerund forms in
  pt-PT) and to return the draft unchanged when nothing differs. Glossary variety terms are listed as
  required. `prompt_version` recorded.
- Validation: the full validator for the variety locale (placeholders, ICU, script, plurals), plus
  two adapt-only checks in `hub/validate/`: (a) the output must stay an adaptation: token overlap
  with the base above a fixed floor (one named constant), else refused as a retranslation; (b) every
  required variety glossary term present. An output equal to the base writes nothing (sparse).
  A refused output keeps the rule-made value; the refusal is reported per key.

### 5. Provenance

- Rule layer: tier `rule`, engine `variety_rules`, `prompt_version` = hash of the language's rule
  file plus the glossary entries used.
- Adapt pass: new tier `adapted` in `TIERS` between `rule` and `llm_api` (a constrained edit of a
  base, machine actor; never protected), engine and model recorded as for model values.
- New optional field `base_hash` on `Provenance` (None for every non-variety value; old records
  load unchanged): the hash of the base value the variety value was made from.
- Dense copies (formats without base fallback, below): tier `rule`, engine `variety_base_copy`.

### 6. Staleness

- On every plan, a variety value whose `base_hash` differs from the current base value's hash is
  **outdated**, recorded through the existing levels rule (`levels.py` "outdated", with the base
  hashes in the source-hash fields).
- `rule` and `variety_base_copy` values are remade on the next `variants` run (no model, so no
  go-ahead needed). `adapted` values are marked outdated and queued; they are remade only on an
  adapt run the owner says "run it" for. Until then the outdated adapted value stays and is shown
  as outdated (replacing it with the rule-made value would drop a grammar change silently).
- Human values (`reviewed`, `manual`) and approved values are never overwritten (`commit_value`
  refuses, as in WS24); they are marked outdated when their base changes, and shown for review.
- A value that now equals the base (or is covered by a new `keep_base_keys` pattern) is reported as
  stale, never removed (WS24 rule 7; only the owner clears).
- Switching a language's base (UI, below) marks every bare-catalog value of that language outdated
  and every variety value stale; nothing is deleted or rewritten until the user runs Translate.

### 7. Fallback per app format (open point from the request; verify before task 4)

Each adapter declares `variety_fallback` in `hub/adapters/base.py`: `"base"` (a missing region key
falls back to the bare-language file), `"english"` (falls back to the source) or `"none"` (the
format has no region tags). Sparse output only for `"base"`; `"english"` gets a dense catalog (base
value copied where no difference); `"none"` refuses variety tags for that resource as a config
error with its fix. Until a format is verified it is declared `"english"` (safe: dense).

| Adapter | Expected | To verify |
|---|---|---|
| `arb` (Flutter gen-l10n) | base (`AppLocalizationsFrCa extends AppLocalizationsFr`) | unverified: generate a fixture app's classes with a sparse `app_fr_CA.arb` |
| `vscode_l10n_bundle`, `vscode_nls`, `vscode_en_json` | none or english (VS Code display languages have no fr-CA, pt-PT, es-419) | unverified: VS Code language id list and the loaders' lookup order |
| `web_json`, `static_json`, `ts_registry` | depends on the app's loader | unverified per project; default english |
| `html_tm` | english (`ENGLISH_FALLBACK` meta) | unverified |

### 8. CLI

- `variants` gains every language: `variants <project> [--locale TAG ...] [--language pt ...]
  [--dry-run] [--json] [--adapt]`. Without `--adapt`, rules and glossary only (no model, no
  go-ahead). `--adapt` requires `SAROPA_TRANSLATE_OWNER_GO=run-it` and refuses without it (exit 2,
  same message as `run`). `variants-dry.v1` gains per-locale `base`, `waiting_for_base`,
  `outdated`, `adapt_candidates` and `fallback` fields (additive; the extension reads it).
- `projconf` actions: `set-variety-base <lang> <tag>`, `set-variety-adapt <lang> on|off`,
  `set-variety-enabled <lang> on|off`, `add-keep-base` / `remove-keep-base`, `add-variety-phrase` /
  `remove-variety-phrase` (with `-many` forms as `VARIANT_ACTIONS` has). `projconf show` sends the
  per-language base, default, choices and region tags.
- `doctor`: names each variety-made locale with its base, and same-as-base tags (WS24 open item 6).
- No new file in `scripts/` root: `variants` stays a subcommand of `scripts/translate.py`.

### 9. UI (read `docs/UI_STYLE_GUIDE.md` before any change; rule 7.11)

- Overview > "This project's languages": "Language varieties" is replaced by a "Base variety" pick
  per language with several varieties (radio, default pre-selected and labeled "Default"), plus a
  tick list of the region varieties the project ships (adds or removes the tag in `locales`), plus an
  "Adapt with the model" switch per language. Native VS Code controls, no new mockup, no modal.
- Switching the base shows, inline in the same card, what happens ("Portuguese texts were written
  in Brazilian Portuguese. They will be marked outdated and Translate rewrites them.") with
  Switch Base and Keep buttons. No dialog.
- Translate tab: the "Create Regional English" card becomes "Create Regional Varieties" (all
  languages, ticks per tag as today), and a second action "Adapt with the Model" shown only when a
  language has adapt on; it runs with `ownerGo: true` like Translate.
- Every warning with its fix in the same card (7.11):
  - variety tag without its bare language -> Add <language> button;
  - `waiting_for_base` keys -> Translate <language> button;
  - outdated adapted values -> Adapt with the Model button (or, adapt off, Remake with Rules);
  - outdated human values -> Review button opening those keys in Review;
  - stale values -> plain sentence naming the Review screen's clear action;
  - format without variety support (`none`) -> Remove <tag> from this resource button;
  - old " and " joined `language_names` from the old ticks -> Convert button (migration, below).
  Same-as-base is neutral info, not a warning.
- Every new CLI function above maps to one control (memory: every CLI function has UI); the
  inventory in `extension/src/inventory.ts` gains each control row.
- All new strings through the catalogs (`hub/l10n/locales/en/variants.json`, `projconf.json`,
  dashboard `strings/overview.json`, extension `l10n`); no first-person copy.

### 10. Migration

- `projconf show` detects a `language_names` value on a bare tag that matches one variety name or
  an " and " join of names from `VARIETIES`. One name -> offered as that language's base (Convert
  sets `varieties.<lang>.base`, removes the name). A join -> Convert sets the first name's variety as
  base, adds the other names' tags to `locales`, removes the name. A hand-written name is left alone
  (today's "custom" path). Convert is a write and needs Allow Changes like every config write.
- `VARIETIES` in `projconf.py` and the defaults move into `hub/variants/varieties.json` (one place).

### 11. QA checks that reduce tags to language

- Route every listed reduction through `locale_tags.language_of`. Language-level is correct for
  script, invented-word and infinitive checks; it is wrong where a variety differs:
  `cldr_plurals._lookup` must fold case before the exact match (`pt-pt`, `pt_PT` miss the pt-PT row
  today) and keep exact-first; `i18n/nllb_engine.py` base must not send fr-CA as fr.
- Coverage and Issues must count a sparse variety key as covered when the base holds a value and
  the format falls back to the base; a missing base value counts once, on the bare tag.
- A variety value equal to the base is never a finding (it is simply not written).
- Script check: zh-HK must resolve to Traditional (`_TRADITIONAL_REGIONS` already has HK; add a test).

## Decisions that need the owner

- D1. Chinese Simplified-to-Traditional characters need a conversion table. Options: (a) add
  OpenCC (new dependency, blast-radius gate), (b) a hub-owned data table built from a licensed
  source (new asset), (c) no character rules: zh-TW/zh-HK come only from the base translated by the
  engines as today, and only vocabulary rules apply. Recommended: (c) for this workstream; Chinese
  regions keep engine translation until D1 is decided. Everything else in this plan needs no owner
  decision.

## Tests (isolated)

Every new hub test imports `_isolation` then `_hub_env` first (as `hub/tests/test_variants_generate.py`
does); every test under `scripts/.shared/i18n/tests/` imports `_isolation` first. No test touches
`.cache/`, a model or the network; the adapt pass is tested with the existing fake engine.

- `hub/tests/test_variants_rules.py`: per language, placeholders and ICU kept, stop list, case,
  protected phrases, reverse direction for a non-default base; English parity (WS24 tests unchanged).
- `hub/tests/test_variants_generate.py` (extended): base read from the bare catalog, sparse vs dense
  by `variety_fallback`, `waiting_for_base`, same-as-base, `base_hash` stale/outdated, human value
  kept, idempotent rerun.
- `hub/tests/test_variants_adapt.py`: refused without owner go, retranslation floor, glossary term
  required, equal-to-base writes nothing, tier `adapted`.
- `hub/tests/test_project_config_varieties.py`: defaults, typos, `english_variants` + `varieties.en`
  conflict, region tag without bare tag.
- `hub/tests/test_projconf_varieties.py`: every new action; migration of single and joined names.
- `hub/tests/test_locale_list_sync.py` (extended for the new tags), `test_locale_tags.py` (zh-HK).
- `i18n/tests/test_rule_locales.py` (extended): every variety-made tag dropped before any engine.
- `hub/tests/test_cldr_plurals.py`: `pt_PT` and `pt-pt` find the pt-PT row.

## Implementation order

| # | Task | Files | Tag |
|---|---|---|---|
| 1 | Tags and names | `hub/locale_tags.py`, `hub/prompts/languages.py`, `schema.py` `LANGUAGE_NAMES`, `extension/src/screens/tabs/settings.ts`, `dashboard/js/screens/flags.js`, sync test | CLOUD |
| 2 | `language_of` / `region_of`; reroute the reductions; plural case fold | `hub/locale_tags.py`, files in Design 11 | CLOUD |
| 3 | `varieties` config key, defaults file, `derived_locales` | `schema.py`, `hub/project_config/__init__.py`, new `hub/variants/varieties.json`, new `hub/variants/varieties.py` | CLOUD |
| 4 | Verify fallback per format; `variety_fallback` on every adapter | `hub/adapters/*.py`, `docs/` note per format | CLOUD (ARB check may need LOCAL Flutter) |
| 5 | Language-neutral rule engine; English on top of it | new `hub/variants/rules.py`, `english.py` | CLOUD |
| 6 | Rule files pt, es, fr (zh vocabulary only, per D1) | new `hub/variants/*_rules.json` | CLOUD |
| 7 | Generate from base catalog; glossary layer; dense copies; `base_hash`; staleness | `hub/variants/generate.py`, `hub/memory/provenance.py`, `hub/memory/levels.py` | CLOUD |
| 8 | Engines skip every derived tag; base variety named in prompts | `hub/cli/run.py`, `redo.py`, `doctor.py`, `i18n/rule_locales.py`, `i18n/generate_locales.py`, `hub/translate/runner.py` | CLOUD |
| 9 | Adapt pass, prompt, two checks, tier `adapted` | new `hub/variants/adapt.py`, `hub/prompts/`, `hub/validate/`, `provenance.py` | CLOUD |
| 10 | CLI: `variants` flags and document fields; `projconf` actions; catalog strings | `hub/cli/variants.py`, `hub/cli/projconf.py`, `hub/l10n/locales/en/*.json` | CLOUD |
| 11 | Coverage and Issues count sparse variety keys | coverage / issues modules | CLOUD |
| 12 | UI: Overview base pick, region ticks, adapt switch, migration Convert; Translate tab card; inventory rows; every warning with its fix | `dashboard/js/screens/tabs/overview.js`, `extension/src/screens/tabs/projectSettings.ts`, `translate.ts`, `checks/kinds/flutter.ts`, `inventory.ts`, string catalogs | CLOUD |
| 13 | First real run on one project: rules dry run, then rules, then (owner "run it") adapt on a small sample | `bugs/human/WS27_REGIONAL_VARIETIES_FIRST_RUN.md` | LOCAL |

Each task: CHANGELOG bullet in the open section (user-facing groups for 8, 10, 12; Internal for the
rest), comments on every function and conditional, isolated tests scoped to touched files.

## Open items

1. D1 (Chinese characters).
2. Rule tables start small and safe; their word lists are unverified against a native reviewer.
3. Fallback rows in Design 7 are unverified until task 4.
4. Renaming `english_variants` to `varieties.en` on disk is left for a later change.
