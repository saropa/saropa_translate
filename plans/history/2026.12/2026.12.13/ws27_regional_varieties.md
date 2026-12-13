# WS27: Regional varieties for every language (one base, differences over it)

> **Archived 2026-12-13.** Tasks 1-13 built. Remaining model run is in `bugs/human/FIRST_REAL_MODEL_RUNS.md`.

Status: PLANNED (2026-12-03; revised the same day after review: script varieties, removal of
machine-made values, base switch, registry tags; hardened the same day: adoption of existing variety
values, written-in variety of existing base values, rule-row ids instead of a removal counter, level
and provenance rows in detail, fallback per format checked in code, side-by-side preview; third
review the same day: adapted values kept from rules-only runs, same-value revalidation, formerly
approved values, carried stamps, failed prunes, waiting causes with their own fixes). Built:
tasks 1-13 (see the Implementation order table and "Activation gate" below); task 14 (owner's first real run) pending. Mode: CLOUD for tasks 1-13, LOCAL for task 14 (first real run, owner "run it" needed for the
model pass). Requested by the owner in
`plans/history/2026.12/2026.12.03/regional_variations.md`: "we should do for Portuguese, Spanish, French etc. what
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
`es-419`, `es-MX`, `fr-CA`, `zh-TW`, `zh-HK`). The engines translate the bare tag, written in
the base variety the user picked (default below). Every region tag written in the base's script is
then derived from that base: rules and glossary always, the model adaptation pass only when the user
turns it on and the owner says "run it". A region tag written in another script than the base
(`zh-TW`, `zh-HK` against a Simplified `zh`) is translated by the engines and only vocabulary rules
apply on top (D1; Design 3a). A region catalog holds only the keys whose text differs from the base
when the translation file is set to "only differences" (the app falls back to the base for a missing
key); otherwise, the default, it is filled in full (Design 7).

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
    written_in: pt-BR      # variety of bare values written before WS27 (Design 6b); absent = detected
  fr:
    base: fr-FR
```

- Constraints checked against the code (2026-12-03), each a config error naming its fix:
  - One base per language per project. `varieties` is project-level, so every resource that lists
    the bare tag shares it. A project that ships two bases of one language (an app in pt-BR, a site
    in pt-PT) lists the second one's region tag without the bare tag in that resource, which the
    engines translate as today.
  - A bare tag whose `file_tags` entry names a region (`file_tags: {pt: pt_BR}`, so the "pt" file is
    `app_pt_BR.arb`) fixes the bare catalog's variety by its file name: `base` must equal that region
    (folded, `_` and `-` alike), and the same region tag may not also be listed (`adapters/base.py`
    `locale_list` refuses two tags on one file only when their file tags fold equal by case, so
    `pt_BR` and `pt-BR` would name two files; the new check closes that gap).
  - Two resources whose `file_tags` give the bare tag different regions are refused, naming both.
- Variety-made, same-as-base and script-variety are decided **per resource**: a region tag is
  variety-made in a resource only when that resource's `locales` also lists the bare tag
  (`res.locales` narrows the project list, as `generate.plan_variants` already reads it). A
  resource that lists `pt-PT` without `pt` keeps engine translation for it.

- A language with no block uses the defaults in `hub/variants/varieties.json` (data, one place):
  `pt` -> `pt-BR`, `es` -> `es-ES`, `fr` -> `fr-FR`, `zh` -> `zh-CN` (Simplified), `en` -> `en-US`.
  The UI shows the default ticked; the owner is never asked (R3).
- The base choices offered for a language are only varieties written in the same script as the bare
  tag as the script check reads it (`locale_tags.is_traditional_chinese`): bare `zh` is checked as
  Simplified, so `zh`'s only base choice is `zh-CN`. A Traditional base would fail the script check on
  every bare value. Picking a base in another script is a config error naming the allowed tags.
- A locale is **variety-made** when: its language has a bare tag in `locales`, the tag has a region
  or script, it folds to a known variety in `varieties.json`, it is not the base, and it is written in
  the same script as the base. A tag in another script (`zh-TW`, `zh-HK`, `zh-Hant` against base
  `zh-CN`) is **script-variety**: never variety-made, translated by the engines (D1), vocabulary
  rules only (Design 3a). A region tag
  equal to the base (`pt-BR` when the base is `pt-BR`) is **same-as-base**: the engines never
  translate it (it would duplicate the bare catalog), the catalog stays empty in an "only
  differences" file and holds base copies in a full file (Design 7), and `doctor` and the UI say so
  as neutral info.
- A region tag listed without its bare tag (a project with only `pt-PT`) is translated by the
  engines as today. No silent change.
- English: `english_variants` stays accepted unchanged and is read as the `en` row (base `en-US`,
  `keep_us_keys` -> `keep_base_keys`). Writing both `english_variants` and `varieties.en` is a
  config error naming both. The rename of the key on disk is not done by this workstream.
- `language_names` keeps its meaning (a per-tag prompt name). It no longer carries variety picks.

### 2. Registry tags

- `hub/locale_tags.py`: add every region tag in `varieties.json` that is not already listed. Checked
  in code 2026-12-03: `TARGET_LOCALES` holds `pt`, `pt-BR`, `es`, `fr`, `zh`, `zh-TW` and none of
  `pt-PT`, `es-ES`, `es-419`, `es-MX`, `fr-FR`, `fr-CA`, `zh-CN`, `zh-HK`, so all eight are added
  (the default bases `es-ES`, `fr-FR`, `zh-CN` included: a project may list a base tag, and the
  picker, flags and prompt names need it). `en-US` is not added: English is the source, not a target,
  and English varieties stay on the WS24 path, which needs no registry entry. A test asserts every
  tag in `varieties.json` other than `en-*` is in `TARGET_LOCALES`.
  Rewrite the module comment (region varieties are entries; script spellings like `zh-Hant` still
  fold). Add `language_of(tag)` and `region_of(tag)` here, the one place every check calls (replaces
  the copies listed above).
- Update every copy that `test_locale_list_sync.py` holds equal: `extension/src/screens/tabs/
  settings.ts` `COMMON_LANGUAGES`, `schema.py` `LANGUAGE_NAMES`, `dashboard/js/screens/flags.js`,
  and Qwen: `i18n/qwen_engine.py` `_SUPPORTED_LOCALES` is `frozenset(TARGET_LOCALES)` (derived, so
  every new tag is supported by construction) and the sync test requires a label for each tag in
  `_LOCALE_LANGUAGE_NAMES`, so each new tag gets a label there.
- `hub/prompts/languages.py`: add English and Chinese names for es-ES, es-419, es-MX, fr-FR, fr-CA,
  zh-HK, zh-CN. `_candidates` tries `lang-REGION` first for every language except `zh`, where it
  returns only `zh-Hant` or `zh` (checked 2026-12-03, ~50), so zh-TW, zh-HK and zh-CN names would
  never be read. Fix: for `zh` with a region, try `zh-REGION` first, then the script fallback
  (`zh-Hant` or `zh`). Existing zh-TW prompts then read the `zh-TW` row ("Traditional Chinese",
  unchanged today; it gains "(Taiwan)" with the new names, so the prompt text and its version change).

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
  no-break space before `; : ! ?`, fr-CA only before `:`), `chinese_rules.json` (vocabulary only,
  written in Traditional characters on both sides, applied to engine output for zh-TW and zh-HK per
  Design 3a: 軟件/軟體, 信息/資訊, 視頻/影片 for zh-TW; its own rows for zh-HK; no Simplified-to-
  Traditional character pairs, D1). Each pt/es/fr table is directional by base, so a pt-PT base
  derives pt-BR with the reverse pairs. "Safe" means: whole-word, no context needed, ambiguous words listed in a stop list
  and never changed (same bar as WS24).
- Glossary layer: a glossary entry with a translation for both the base tag and the variety tag
  replaces the base term with the variety term in the derived value (shared and project glossaries,
  merged as `runner.merged_glossary` does).
- `hub/variants/generate.py` generalized: the "source" of a variety value is the **base catalog's
  value** for the key (read with the adapter from the bare tag's ref), not `entry.english`. English
  keeps reading `entry.english` (its base is the source). A base value counts as a source only when
  it is current: present, its level is `translated` or approved (not `outdated`, `failed` or
  `missing`), and it was written in the current base variety (its newest provenance record's
  `variety` equals `base`; a record without `variety` uses `written_in`, Design 6b). A key without a current base value gets
  no variety value, its existing variety value is left untouched, and it is counted as
  `waiting_for_base`. After a base switch (Design 6) every bare value is `outdated` until Translate
  rewrites it, so a variants run in that window derives nothing from the old-base text.
- Model adapt pass (only when `varieties.<lang>.adapt` is true and the owner said "run it"): runs
  after the rule layer, over keys whose rule result is still equal to the base and over keys the
  rules touched (to finish grammar the rules cannot). New module `hub/variants/adapt.py`; uses the
  existing engine path (`hub/translate/runner.py` request building, engine settings, admission and
  the owner-go gate), never a new engine.
- The engines' skip list takes every **base-covered** tag (variety-made plus same-as-base) from one
  function, `hub.variants.varieties.derived_locales(config)`, which returns `(resource name, tag)`
  pairs (Design 1: decided per resource). Callers, checked in code 2026-12-03: `hub/cli/run.py`
  `_rule_locales` (~98, passed to `runner.plan_run` and `count_missing`), `hub/cli/redo.py` ~331,
  `hub/translate/jobs.py` ~137-144 (the daemon path; it calls `generate.variant_locales` and was
  missing from the earlier list), `hub/cli/doctor.py` ~31. `runner._skip_reason` (~272) compares
  `row.locale` only today; it changes to `(row.resource_name, row.locale)`.
  `english_variants.enabled: false` and a new per-language `varieties.<lang>.enabled: false` hand
  that language's tags back to the engines. Script-variety tags (`zh-TW`, `zh-HK`) are never in it,
  so the engines always translate them. A test asserts `derived_locales` of a config with `zh`,
  `zh-TW`, `zh-HK` is empty.
- The legacy path (`i18n/generate_locales.py` ~1303 through `i18n/rule_locales.drop_rule_locales`)
  sees a bare locale list and no project config. It drops, besides the English rule tags, every
  region tag whose bare tag is in the same list and whose script equals the bare tag's (base
  included, since a base tag is same-as-base): that rule holds for any base, so it needs no config.
  Constraint: `varieties.<lang>.enabled: false` is not visible there, so a language handed back to
  the engines is translated through `run`; the legacy path prints the dropped tags and that fix.
- Prompt name of the bare tag of a language in `varieties.json` (not `en`): always the base
  variety's name ("Brazilian Portuguese"), so the bare catalog is asked for exactly the variety
  `commit_value` stamps (Design 5). A `language_names` entry on such a bare tag is ignored by the
  runner (`hub/translate/runner.py` ~302) and the daemon; `projconf show` reports it with Convert
  when it names known varieties (Design 10) or Remove Name when it is hand-written. A name for a
  region tag keeps its meaning. `set-variety-base` and Convert remove the bare tag's entry in the
  same write, first setting an absent `written_in` to the variety it names (Design 6b step 1 loses
  that evidence once the entry is gone).

### 3a. Script varieties (Traditional Chinese, D1)

- `zh-TW` and `zh-HK` are engine targets like any other tag: full catalogs, the normal Translate
  path, prompt names "Traditional Chinese (Taiwan)" / "Traditional Chinese (Hong Kong)", and the
  script check judges them as Traditional (`locale_tags.is_traditional_chinese`). No OpenCC, no
  character conversion table, no derivation from `zh`.
- Vocabulary rules apply on top of engine output, inside the run's write path: after the engine
  returns a value and before validation and `commit_value`, `rules.apply_rules` runs with the tag's
  rows from `chinese_rules.json`. The validator judges the post-edited text. No model, so no extra
  go-ahead beyond the run's own.
- Provenance: the value keeps the engine's tier (`llm_api` or `local_model`), engine and model; two
  new optional record fields (Design 5) record the post-edit: `rule_rows` (ids of the rows that
  changed this value; empty when none fired) and `rule_set_hash` (hash of the tag's whole row set at
  write time). Nothing is written with tier `rule` for these tags.
- Human and approved values are never post-edited: the run post-edits fresh engine output only,
  and the reapply below selects values whose newest record has an engine tier and actor `engine`
  and that are not formerly approved (Design 6; `commit_value`'s approved and protected guards stay
  as a second stop).
- Row ids are computed, never typed: `row_id = sha256(canonical JSON of [tag, from, to, flags])[:12]`,
  built by the rule loader. Editors only edit rows; a changed or removed row simply has an id that
  is no longer in the set, so no counter can be forgotten (replaces the earlier `removal_version`).
- Loader guards, so reapplying rows equals applying them fresh: a row whose `to` contains its own
  `from` as a whole word is refused (it would grow on every pass), and a table where any row's `to`
  contains another row's `from` is refused (chains would make the result depend on order). A test
  asserts `apply_rules(apply_rules(x)) == apply_rules(x)` for every row of every table.
- Staleness, per engine value of these tags, on a `variants` run (no model). Only values at level
  `translated` are reapplied: a reapply goes through `WRITE` with the current English hash, which
  would turn an `outdated` or `failed` value into `translated` without a new translation. Those
  wait for Translate, whose fresh output is post-edited in the run's write path.
  - every id in its `rule_rows` is still in the current set, and `rule_set_hash` differs (rows were
    only added) -> the current rows are applied to the stored value and written (engine tier kept,
    new `rule_rows` = old ids plus newly fired ids, new `rule_set_hash`);
  - any id in its `rule_rows` is gone (a row it used was changed or removed) -> the edit cannot be
    undone on the stored text, so the value is listed as `rules_changed` and left as is, with a
    Translate Again fix: an engine rerun of exactly those texts through the existing `redo` path
    (`hub/cli/redo.py`, which re-translates chosen texts in place with a backup and needs the
    owner's go-ahead), since `run` plans only missing, failed and outdated texts. Checked in task
    9: `redo run <project> --engine hub --select FILE`, the file a JSON list of `{resource, key,
    locale}` with `resource` the file path (hub engine values classify as `hub`); the engine write
    then revalidates an unchanged answer, which clears `rules_changed`;
  - records without `rule_set_hash` (written before WS27) are post-edited forward like the first
    case, with old ids taken as empty.

### 4. Prompt and validation for the adapt pass

- Prompt (new versioned template in `hub/prompts/`): gives the English source, the base text, the
  rule-made draft, the base variety name and the target variety name; asks to change only what
  differs in the target variety (vocabulary, grammar such as vosotros/ustedes, gerund forms in
  pt-PT) and to return the draft unchanged when nothing differs. Glossary variety terms are listed as
  required. `prompt_version` recorded.
- Validation: the full validator for the variety locale (placeholders, ICU, script, plurals), plus
  two adapt-only checks in `hub/validate/`: (a) the output must stay an adaptation: token overlap
  with the base above a fixed floor (one named constant), else refused as a retranslation; (b) every
  required variety glossary term present. An output equal to the base writes no value in an "only
  differences" file (a stored machine value is pruned, Design 6) and a base copy in a full file.
  A refused output keeps the rule-made value; the refusal is reported per key.

### 5. Provenance

- Rule layer: tier `rule`, engine `variety_rules`, `prompt_version` = hash of the language's rule
  file plus the glossary entries used.
- Adapt pass: new tier `adapted` in `TIERS` between `rule` and `llm_api` (a constrained edit of a
  base, machine actor; never protected), engine and model recorded as for model values.
- Full-file copies (Design 7): tier `rule`, engine `variety_base_copy`.
- Script-variety reapply (Design 3a): the previous record's tier, engine, model and prompt version
  are kept; only the rule fields change, so the value still says which engine made it.

#### Provenance record fields in detail

Checked in code 2026-12-03: `hub/memory/provenance.py` `Provenance` is one frozen object per run
(`generate.apply_plan` builds one for every value), and `record()` writes `asdict(provenance)` plus
per-value `source_hash`, `value_hash`, `previous_hash`, `removed`. Per-value data therefore does not
go on `Provenance`; it goes beside `source_hash` as keyword arguments of `record()` and
`commit_value()`. Each new key is written **only when set**, so every other record keeps today's
shape and old records load unchanged (readers use `.get`).

| Field | Type | Written when | Set by | Read by |
|---|---|---|---|---|
| `variety` | tag, or `unknown` | any write of a bare tag whose language is in `varieties.json` (not `en`) | `commit_value` itself, from `project.config`, so no caller can forget (engine runs, the daemon, `set`, `import_overrides`). Exception: writers that put back or repair an existing text pass `carry=` (below) | Design 3 "current base value", Design 6b |
| `base_hash` | `value_hash` of the base text | every write of a variety-made value (rule, adapted, base copy, and an owner's `set`) | `commit_value` itself: for a variety-made `(resource, tag)` it reads the bare file's value for the key through the same adapter (`generate` and `adapt.py` pass the base text they used, which `commit_value` checks equals the file's, refusing a write made from a base that changed meanwhile). Exception: `carry=` writers (below) | Design 6 staleness of adapted, human and approved values |
| `rule_rows` | list of row ids | rule-layer writes and script-variety post-edits, when at least one row fired | `generate.apply_plan`, runner / jobs post-edit | Design 3a |
| `rule_set_hash` | hash of the tag's sorted row ids | the same writes, always (also when no row fired) | the same | Design 3a |

- Removal records (`value=None`) carry `base_hash` of the base the decision was made against.
- Carried stamps: three writers put back or repair a text that was judged earlier, so stamping the
  current base would call old text current. Checked in code 2026-12-03: `hub/write/restore.py`
  `apply` (~280), `hub/cli/redo.py` restore (~553) and `hub/repair/engine.py` (~347) call
  `commit_value` with no record of the text's origin. `commit_value` gains keyword `carry`, the
  source provenance record; with it, `variety` and `base_hash` are copied from that record instead
  of computed. Restore and redo restore pass the newest record whose `value_hash` equals the text
  put back (none -> `variety: unknown`, no `base_hash`; a pre-WS27 record without `variety` gives
  `written_in`); repair passes the newest record of the text it repairs (a repair fixes form, not
  variety). `unknown` is never current, so the key waits (Design 9 names its fix).
- Same-value revalidation: `commit_value` returns before any guard or record when the value equals
  the stored text (~311), so a rerun that yields the stored text (adapt rerun, Translate Again,
  adoption of an engine value equal to the derived one, an owner keeping an outdated value as is)
  would leave `variety`, `base_hash`, `rule_rows` and the level stale forever. `commit_value` gains
  keyword `revalidate=True`: with an equal value it runs the blocked, approved and protected guards
  and validation as for a write, writes no bytes and no backup, appends a provenance record with the
  new stamps and tier (`previous_hash == value_hash`, key `revalidated: true`), and, only when the
  level is `outdated` or `failed` (the text now passes every check), a `WRITE` level record to
  `translated` with the current English hash. It
  writes nothing when every stamp and the tier already match. Callers: `generate.apply_plan`,
  `adapt.py`, the zh-TW/zh-HK post-edit and `redo` re-translation, and an owner `set` of the same
  text on an outdated bare or variety value of a language in `varieties.json` (Review's Keep As Is,
  Design 9; the owner thereby confirms the text for the current base).
- A new helper `provenance.latest_by_key(project_root, locale)` reads a locale file once and returns
  the newest record per `(path, key)`; `history()` reads the whole file per string, which a plan over
  every key of a catalog cannot afford.

### 6. Staleness

- Plans (`variants --dry-run`, preview, checks) only compute; level records are written by real
  runs only.
- Rule-made values and base copies are judged by their text: the newly derived value (or copy) is
  compared with the stored value and rewritten when they differ (no model, no go-ahead). Their
  `base_hash` is never used to call them outdated: a base change that does not alter the derived
  text writes no bytes, only a revalidation record with the new `base_hash` (Design 5).
- `adapted`, human (`reviewed`, `manual`) and approved values are judged by `base_hash`: when the
  stored `base_hash` differs from the hash of the current base value, a real `variants` run records
  `outdate_base` (Design 6c). Adapted values are then queued for an adapt run the owner says "run it"
  for; until then the outdated adapted value stays and is shown as outdated (replacing it with the
  rule-made value would drop a grammar change silently). Human and approved values are never
  overwritten (`commit_value` refuses, as in WS24) and are shown for review.
- Formerly approved: `outdate_base` (and the English `outdate`) move an approved value to
  `outdated`, after which `commit_value`'s approved guard no longer holds. A value whose newest
  outdate record has `level_from` approved, with no `WRITE` after it, counts as approved everywhere
  in this design (one helper, `levels.was_approved(history)`): never rewritten, pruned, recopied,
  adapted or adopted, and listed for review. `commit_value` enforces it for the variety writers
  (engines `variety_rules`, `variety_base_copy`, tier `adapted`, `removal="variety_prune"`), refusing
  with reason `APPROVED`. Only an owner action (re-approve, set or clear in Review) ends it.
- A record without `base_hash` (written before WS27, or a write with no base value then) gives no
  evidence, so it is never called outdated by this rule. Constraint, documented: human values in a
  variety catalog that predate WS27 are not re-checked against base changes until rewritten.
- Machine-made variety values (tiers `rule`, `adapted`, engine `variety_base_copy`, not approved
  and not formerly approved),
  and engine values adopted under Design 6a, are the hub's own output, so the hub replaces or
  removes them; WS24 rule 7 ("only the owner clears") keeps covering human and approved values only.
  `adapted` values are touched only by an adapt run or an explicit `--remake-adapted` run (Design
  8): a rules-only run skips them, current or outdated, because the rules cannot reproduce a model
  edit and would overwrite or prune it. On an adapt run (adapted values) or any `variants` run (the
  other machine values), for each key with a current base value (Design 3) and such a value, at
  level `translated`, `outdated` or `failed`:
  - new derived value differs from the base and from the stored value -> rewritten;
  - new derived value equals the stored value -> revalidated (Design 5), so stamps and an
    `outdated` level follow the current base;
  - new derived value equals the base (or the key now matches `keep_base_keys`) in an "only
    differences" file (`variety_fallback: base`) -> the key is removed through
    `commit_value(value=None, removal="variety_prune")` (row in Design 6c), so the app falls back to
    the current base instead of shipping the old override;
  - same case in a full file (`variety_fallback: full`) -> rewritten as a `variety_base_copy` of
    the current base value. A full-file value equal to the base is the expected state and is never
    reported stale. A base value equal to the English text (a brand name the bare tag's
    `identical_allowed` or an accepted English-copy finding lets through) is copied too: for a
    `variety_base_copy` write `commit._judge` skips the English-copy rule when the value equals the
    bare file's current value, which `commit_value` already reads for `base_hash`. Without it the key
    would stay missing in a full file forever.
- Human and approved values that equal the base (or match a new `keep_base_keys` pattern) are
  reported as stale and kept (WS24 rule 7), "only differences" files only.
- Switching a language's base (UI, below) marks every bare-catalog value of that language outdated
  through `outdate_variety` (Design 6c). The action that puts the new base in force writes those
  records in the same step; on a project that does not allow changes it is refused with the Allow
  Changes fix. Nothing is deleted or rewritten at switch time. Two guards hold the window: the level
  rows make Translate pick the keys (`runner` plans `missing`, `failed` and `outdated` rows), and
  the `variety` check of Design 3 keeps old-base text out of derivation even where a row is missing.
  Until Translate rewrites a bare value, its key is `waiting_for_base`: a variants run neither
  derives from the old-base text nor removes or rewrites that key's variety values. After Translate,
  the next variants run applies the rules above (the tag that became same-as-base loses its
  machine-made values in "only differences" files; the old base tag becomes variety-made and is
  derived). A protected human bare value is refused by Translate and stays `waiting_for_base`; it is
  listed as "written in the old base" with a Review fix (Design 9).

### 6a. Values already in a variety catalog (adoption)

Before WS27 a region tag such as `pt-PT` is an ordinary engine target, so its catalog can hold
engine values. Once the tag is variety-made the engines skip it (Design 3), so without a rule those
values would keep shipping unchanged. This covers every base-covered tag of pt, es and fr,
same-as-base tags included (their engine values are pruned or recopied, since the derived value is
the base itself); English keeps WS24's rules. Each existing value is sorted by its newest
provenance record (`latest_by_key`) and its level:

| Class | Test | What happens | Shown as |
|---|---|---|---|
| engine-made | newest record tier `llm_api` or `local_model`, actor `engine`, level not approved and not formerly approved (Design 6) | treated as a machine variety value: the next real `variants` run rewrites, removes or recopies it by the rules of Design 6, each write recorded with the run's provenance | warning `engine_values` with its count, before the run, in the preview and the Translate card |
| human or approved | tier in `HUMAN_TIERS`, or protected, or level approved or formerly approved | never touched (`commit_value` refuses); reported stale when equal to the base | review list |
| unknown origin | no provenance record at all, or tier `legacy`, or actor `import` with a machine tier, level not approved | never overwritten or removed automatically: the file may hold text a person wrote by hand | warning `unknown_origin` with its count |

- `engine_values` fix (same card): the primary Create Regional Varieties button (the preview shows
  each text's current value, base and result first), or Keep Engine Translations, which sets
  `varieties.<lang>.enabled: false` and hands the language's region tags back to the engines.
- `unknown_origin` fix: Replace With Rules (runs `variants <project> --locale TAG --adopt-unknown`,
  which treats them as engine-made for that run only; owner click), or the plain sentence "Approve
  or clear them in Review" (an approved value moves to the human-or-approved class).
- Script-variety tags (`zh-TW`, `zh-HK`) stay engine targets; their existing engine values at level
  `translated` get the forward post-edit of Design 3a on the first `variants` run (records without
  `rule_set_hash`).
- Nothing in this section runs a model.

### 6b. Written-in variety of existing bare values

The `variety` field cannot exist on records written before WS27, and today's projects did not
always write the bare catalog in the new default base: `projconf` let a project name a bare tag
"European Portuguese" or "Traditional Chinese" through `language_names` (`hub/cli/projconf.py`
`VARIETIES` ~75), and with no name the engines were asked for plain "Portuguese" (see the
contacts report). So the hub detects, and the user confirms; nothing is assumed.

- New per-language config value `varieties.<lang>.written_in` (pt, es, fr, zh; not `en`, whose
  bare catalog is the English source): the variety of bare values whose records have no `variety`.
  It is a user choice in the Overview row with a default.
- Detection, `hub.variants.varieties.detect_written_in(project, lang)`, read only, no model:
  1. the bare tag's `language_names` entry, when it names exactly one variety (an " and " join is
     `mixed`);
  2. marker words from the language's own rule table (one place): each row's side is a marker of
     its variety; counted over the bare catalog's unstamped values, whole words, stop list applied;
  3. `zh`: share of Traditional-only characters through the script check
     (`hub/validate/script.py`); a Traditional bare catalog is `other:zh-TW`, since `zh`'s base is
     always `zh-CN` (Design 1).
  Result: `match` (evidence points at the base, none against it), `other:<tag>`, `mixed`, or
  `none` (no evidence). The evidence counts go into `projconf show` and the UI.
- Default when `written_in` is absent: the base for `match` and `none` (neutral info, the
  evidence line shown); for `other` and `mixed` there is no default: the unstamped values count as
  not current (`waiting_for_base`), and the row shows a warning with its fix, two buttons naming the
  varieties ("Written in European Portuguese", "Written in Brazilian Portuguese").
- Setting `written_in` to a tag other than the base writes `outdate_variety` for the unstamped bare
  values (same step and refusal as a base switch), so Translate rewrites them in the base.
- `none` is the one place an assumption remains: a catalog without marker words is taken as the
  base. The evidence line says "No regional words found" so the user can change it.

### 6c. Level and provenance rows in detail

Checked in code 2026-12-03: `hub/memory/levels.py` `RULES` and `find_rule`; `hub/write/commit.py`
`_plan_level` (~448) maps every non-failed removal to `CLEAR` (actors owner, agent; reason
required), and `hub/audit/levels.py` `_known_source` (~127) and `commit._known_source` (~485) take
the newest `source_hash_after` as the English hash. Base hashes therefore never go into the
`source_hash_*` fields: `levels detect` would report "the English changed" on every variety value.

| Action constant | From | To | Actors | Required | New record keys | Written by |
|---|---|---|---|---|---|---|
| `WRITE` (existing rows) | missing, translated, outdated, failed | translated | engine, agent, owner, import | as today | none | rule, adapted, base-copy and reapply writes, and same-value revalidation from `outdated` or `failed` (Design 5), unchanged |
| `OUTDATE_BASE = "outdate_base"` | translated, blind_approved, native_approved | outdated | scan | `base_hash_before`, `base_hash_after` | the same two | real `variants` run (the one writer; `levels detect` keeps judging the English only) |
| `PRUNE = "variety_prune"` | translated, outdated, failed | missing | engine | reason (catalog text "the variety no longer differs from its base"), `base_hash_after` | `base_hash_after` | real `variants` run through `commit_value(value=None, removal="variety_prune")` |
| `OUTDATE_VARIETY = "outdate_variety"` | translated, blind_approved, native_approved | outdated | owner | reason (catalog text naming both tags), `variety_before`, `variety_after` | the same two | `projconf set-variety-base`, `set-variety-written-in` |

- `Rule` gains two flags, `base_hashes` and `varieties`; `transition` gains the four keyword
  arguments and adds each key to the record only when given, so old records keep their shape and
  `LevelStore._check` needs only the longer `ACTIONS` tuple.
- `commit_value` gains keyword `removal` (`"clear"` default, or `"variety_prune"`); `_plan_level`
  picks `PRUNE` for it and refuses it unless the provenance actor is `engine` and its tier is
  `rule` or `adapted` (the variety writers; an engine translation run never prunes). The `PRUNE`
  branch comes before the `level == "failed"` branch (~462), which would otherwise route the
  removal to `REMOVE_FAILED` (actors owner and validator, finding id required) and refuse it, so a
  failed machine value in a variety file could never be pruned. The approved and protected guards before
  `_plan_level` stay, so a prune can never remove a human or approved value.
- `blocked` strings: `find_rule` already refuses every action but unblock; the new rows inherit it.
- Undo: the existing owner undo returns the level; a pruned value's text comes back through
  `restore` from the run backup, as for `CLEAR`.
- Screens that explain an outdated value read the newest action; `outdate_base` and
  `outdate_variety` get their own sentences ("The base text changed", "The base variety changed")
  in the catalogs instead of "The English changed".
- Provenance record keys: Design 5 table.

### 7. Fallback per app format (checked in code 2026-12-03)

Checked in code: no adapter models the app's runtime lookup. Adapters map a hub tag to a file
(`hub/adapters/base.py` `locale_list`, `file_tags`, `locale_path`) and read and render it.
`html_tm`'s `ENGLISH_FALLBACK` (`base.py` ~67, `html_tm.py` ~57-140) marks TM entries an engine
filled with English (provenance), not a lookup rule. `arb` checks `@@locale` against the file tag
folded by `_norm` (`pt_BR` = `pt-BR`), nothing more. So no format's fallback is proven by the hub's
code, and every adapter defaults to full files.

- `variety_fallback` is a per-resource setting, `resources[].variety_fallback: full | base`,
  default `full`, shown per translation file as a choice with the default marked: "Full copies
  (Default)" or "Only differences", with the sentence "Pick Only differences when the app shows the
  base language for a text the regional file lacks." `full` is correct in every format, because the
  app finds every text in the region file.
- Each adapter carries `variety_fallback_default = "full"`. Task 4 may change one to `base` only
  with a recorded proof (fixture output in `docs/`).
- The earlier `none` value is dropped: nothing in the code shows a format that ignores region files,
  and a region file the app never loads costs only space. Nothing refuses region tags per format.
- Switching a file between the two: the next real `variants` run writes base copies (to full) or
  prunes copies equal to the base (to only differences); the preview (Design 8a) shows it first.

| Adapter | Confirmed in code | Default | Proof needed to default to `base` |
|---|---|---|---|
| `arb` | one file per tag through `pattern` and `file_tags`; `@@locale` checked | full | gen-l10n output of a fixture app with a sparse `app_fr_CA.arb` (LOCAL Flutter) |
| `vscode_l10n_bundle`, `vscode_nls` (`FlatMessages`), `vscode_en_json` (`Nested`) | one file per tag; no lookup logic | full | VS Code's bundle lookup order for a region tag, and whether it ever asks for pt-PT, fr-CA or es-419 |
| `web_json`, `static_json` (`Nested`), `ts_registry` | one file or registry per tag; no lookup logic | full | the project's own loader; the user's choice is the only source |
| `html_tm` | one TM per tag; `ENGLISH_FALLBACK` is provenance | full | the page's loader |

### 8. CLI

- `variants` gains every language: `variants <project> [--locale TAG ...] [--language pt ...]
  [--dry-run] [--json] [--adapt]`. Without `--adapt`, rules and glossary only (no model, no
  go-ahead). `--adapt` requires `SAROPA_TRANSLATE_OWNER_GO=run-it` and refuses without it (exit 2,
  same message as `run`). `--adopt-unknown` (needs `--locale`) treats that tag's unknown-origin
  values as engine-made for that run only (Design 6a). `--remake-adapted` (needs `--locale` or
  `--language`; no model, no go-ahead) treats that scope's `adapted` values as rule values for that
  run only, so the rules rewrite, prune or recopy them (Design 6); formerly approved values stay
  excluded. `variants-dry.v1` gains per-locale `base`, `waiting_for_base` split by cause
  (`base_not_translated`: base missing, failed or outdated; `written_in_unset`; `base_protected_old`:
  a human bare value in an old variety; `variety_unknown`: a restored text of unknown variety),
  `outdated`, `adapt_candidates`, `engine_values`, `unknown_origin`,
  `rules_changed`, per-resource `fallback` (it is a resource setting, Design 7) and per-language
  `written_in` with its detection result and evidence counts (additive; the extension reads it).
- `projconf` actions: `set-variety-base <lang> <tag>`, `set-variety-adapt <lang> on|off`,
  `set-variety-enabled <lang> on|off`, `add-keep-base` / `remove-keep-base`, `add-variety-phrase` /
  `remove-variety-phrase` (with `-many` forms as `VARIANT_ACTIONS` has), `set-variety-written-in
  <lang> <tag>` (Design 6b) and `set-variety-fallback <resource> full|base` (Design 7).
  `set-variety-base` and `set-variety-written-in` write the `outdate_variety` rows in the same step
  and are refused, with the Allow Changes fix, on a project that does not allow changes. `projconf
  show` sends the per-language base, default, choices, region tags, `written_in` with its detection
  result, and the per-resource fallback.
- `doctor`: names each variety-made locale with its base, and same-as-base tags (WS24 open item 6).
- No new file in `scripts/` root: `variants` stays a subcommand of `scripts/translate.py`.

### 8a. Side-by-side preview (base text against variety text, before applying)

- New subcommand of the existing entry script: `scripts/translate.py variety_preview <project>
  [--locale TAG ...] [--limit N] [--offset N] [--json]` (a `Command` row beside `variants` in
  `scripts/translate.py`, code in a new `scripts/.shared/hub/cli/variety_preview.py`;
  `hub/tests/test_cli_dispatch.py` fails when a `hub/cli/` module has no row, so both land together).
  Command names in that table have no hyphen, hence the underscore. Nothing new in `scripts/` root.
- Read only: it builds the same plan `variants` applies (`plan_varieties`, extended so each planned
  item carries the base text, the current value, the result and the action), and never calls
  `commit_value`, `apply_plan`, `create_missing`, the adapt pass or any engine. It writes no project
  file and nothing under `.saropa-translate/`; it needs no go-ahead and no Allow Changes.
- One plan object feeds both preview and apply, so the preview is exactly what the run writes.
- Document `variety-preview.v1`, per locale: `locale`, `base`, the counts of `variants-dry.v1`,
  and up to `--limit` rows (default 20, the cached check keeps only these): `path`, `resource`,
  `fallback` (of that resource), `key`, `english`, `base_text`, `current` (value now, or null),
  `result` (null for a removal), `action` (`write`, `remove`, `copy`, `post_edit`, `refused`),
  `made_by_now` (the newest record's tier word), `refusal` (the check that would refuse it, from
  `hub/write/commit.py` `blocking_findings`, which judges a value as `commit_value` would and
  writes nothing), and `diff`: base text against
  result as word segments `{text, change: same|removed|added}`, computed in Python once (the screen
  only draws them). Order: writes and removals first, then copies; unchanged keys are never rows
  (revalidations change no text and are counted only).
- Adapt is never previewed: for a language with adapt on, rows show the rule layer and the document
  carries `adapt_not_previewed: true`.
- Script-variety tags (`zh-TW`, `zh-HK`): rows are the engine values the current rule rows would
  post-edit (Design 3a, rows only added) with `action: post_edit`, and `rules_changed` keys as
  counts only (their fix is Translate Again).
- Text output (no `--json`): per locale a header with the counts, then per row the English, the
  base and the result on three lines, the changed words marked `[-old-]` and `{+new+}`.

### 9. UI (read `docs/UI_STYLE_GUIDE.md` before any change; rule 7.11)

- Overview > "This project's languages": "Language varieties" is replaced by a "Base variety" pick
  per language with several varieties (radio, default pre-selected and labeled "Default"), plus a
  tick list of the region varieties the project ships (adds or removes the tag in `locales`), plus an
  "Adapt with the model" switch per language. Native VS Code controls, no new mockup, no modal.
- Same row: "Existing texts were written in" with the detected variety pre-selected and its
  evidence line ("14 Brazilian words, 0 European"); neutral info for `match` and `none`, a warning
  with two named buttons for `other` and `mixed` (Design 6b).
- Per translation file with region tags: "Regional files" choice, "Full copies (Default)" or "Only
  differences", with the one sentence of Design 7. A choice, never a warning.
- Switching the base shows, inline in the same card, what happens ("Portuguese texts were written
  in Brazilian Portuguese. They will be marked outdated and Translate rewrites them.") with
  Switch Base and Keep buttons. No dialog.
- Translate tab: the "Create Regional English" card becomes "Create Regional Varieties" (all
  languages, ticks per tag as today), and a second action "Adapt with the Model" shown only when a
  language has adapt on; it runs with `ownerGo: true` like Translate.
- Translate tab, new card "Regional differences" directly under "Create Regional Varieties"
  (Design 8a). It is the preview of rule 7.3, so it fills itself: the tab's existing check kind
  (`extension/src/checks/kinds/flutter.ts`, the read-only facts of Run > Translate, which already
  runs `variants --dry-run --json` ~181) also runs `variety_preview <project> --json --limit 20`;
  a part that fails keeps its own line and never hides another, as that file does today. No Show
  or Preview button.
  - One `.pick` segment per region tag (language name, code small and gray); the list below shows
    that tag's rows: the English small and gray with the text's ID beside it, then two columns,
    "<base variety name> (base)" and "<variety name>", stacking at 380 px. Changed words are
    struck through on the base side and underlined on the variety side, with `<del>`/`<ins>` and an
    accessible name, so color is never the only signal. A row that holds a value today shows it as
    a third line "Now: ..." with who made it ("made by the engines").
  - Removals read "Uses the base text"; copies (full files) are counted, not listed.
  - "Show more" link (link kind, allowed for show-more toggles) fetches the next rows; counts in
    the header are the full totals with thousands separators.
  - The card writes nothing. The write stays on Create Regional Varieties, whose inline
    confirmation bar names the count and the backup (7.3).
  - States (section 4): skeleton rows on first check; last rows at full strength while rechecking;
    "No differences: every text matches the base" as success; failed part shows its cleaned line,
    the log path and Open Log.
  - Neutral info, gray, no warning icon: rows the checks would refuse ("Left unchanged: the rules
    would break a placeholder"), since the text now in the file keeps shipping and only a rule-table
    edit can change it; "The model step is not part of the preview" for adapt-on languages; same-as-base.
  - Controls: the pick group, Show more, and at most the warning fixes listed below that apply to
    the picked tag; this stays within seven per card.
- Every warning with its fix in the same card (7.11); each fix is the act that clears that count,
  so `waiting_for_base` is shown per cause (Design 8), never as one count under one button:
  - variety tag without its bare language -> Add <language> button;
  - `base_not_translated` -> Translate <language> button (`run` plans missing, failed and outdated
    base texts, which is exactly this cause);
  - `written_in_unset` -> the two "Written in <variety>" buttons (Design 6b), not Translate, which
    plans nothing for these texts;
  - `variety_unknown` -> Translate Again button (`redo` of those base texts; its click is the
    go-ahead); a protected human base text of unknown variety is counted under `base_protected_old`;
  - outdated adapted values -> Adapt with the Model button (adapt on) or Remake with Rules (adapt
    off; runs `variants --locale TAG --remake-adapted`);
  - outdated human and formerly approved values -> Review button opening those texts in Review,
    whose Keep As Is (owner `set` of the same text, revalidated, Design 5), edit or clear each
    clears one;
  - hand-written `language_names` on a bare tag (ignored by prompts, Design 3) -> Remove Name;
  - stale values -> plain sentence naming the Review screen's clear action;
  - `engine_values` (Design 6a) -> Create Regional Varieties (the card's primary) or Keep Engine
    Translations;
  - `unknown_origin` -> Replace With Rules button, and the sentence "Approve or clear them in
    Review";
  - `rules_changed` (zh-TW, zh-HK) -> Translate Again button (engine run, its own click is the
    go-ahead);
  - `base_protected_old` (human bare values written in the old base) -> Review button;
  - old " and " joined `language_names` from the old ticks -> Convert button (migration, below).
  Same-as-base is neutral info, not a warning.
- Every new CLI function above maps to one control (memory: every CLI function has UI); the
  inventory in `extension/src/inventory.ts` gains each control row.
- All new strings through the catalogs (`hub/l10n/locales/en/variants.json`, `projconf.json`,
  dashboard `strings/overview.en.json` and `strings/translate.en.json`, extension `l10n`); no
  first-person copy; none of the banned words of section 3.3 ("key", "locale", "catalog", "dry
  run" stay off screens: "text", "language", "translation file", "preview").

### 10. Migration

- `projconf show` detects a `language_names` value on a bare tag that matches one variety name or
  an " and " join of names from `VARIETIES`. One name -> offered as that language's base (Convert
  sets `varieties.<lang>.base`, removes the name). A join -> Convert sets the first name's variety as
  base, adds the other names' tags to `locales`, removes the name. A hand-written name is left alone
  (today's "custom" path). Convert is a write and needs Allow Changes like every config write.
- Convert also sets `written_in` to the name's variety (Design 6b): the old name says what the bare
  values were asked for. A name whose variety is not an allowed base keeps the base default:
  "Traditional Chinese" on `zh` cannot become `zh`'s base (Design 1), so Convert adds `zh-TW` to
  `locales` (engine-translated, D1), sets `written_in: zh-TW`, and the bare `zh` values are then
  outdated and rewritten in Simplified by Translate. The inline text says so before the click.
- `VARIETIES` in `projconf.py` and the defaults move into `hub/variants/varieties.json` (one place).

### 11. QA checks that reduce tags to language

- Route every listed reduction through `locale_tags.language_of`. Language-level is correct for
  script, invented-word and infinitive checks; it is wrong where a variety differs:
  `cldr_plurals._lookup` must fold case before the exact match (`pt-pt`, `pt_PT` miss the pt-PT row
  today) and keep exact-first; `i18n/nllb_engine.py` base must not send fr-CA as fr.
- Coverage and Issues must count a missing variety key as covered when the base holds a value and
  the resource is set to `variety_fallback: base`; a missing base value counts once, on the bare
  tag. In a full file a missing key is missing.
- A variety value equal to the base is never a finding (not written in an "only differences" file;
  the expected copy in a full file).
- Script check: zh-HK must resolve to Traditional (`hub/locale_tags.py` `_TRADITIONAL_REGIONS`
  already has HK, read by `is_traditional_chinese`; add a test). Bare `zh` resolves to Simplified,
  which is why `zh`'s base is limited to `zh-CN` (Design 1).

## Owner decisions

- D1. Chinese Traditional (zh-TW, zh-HK) is translated by the translation engines. No OpenCC, no
  Simplified-to-Traditional conversion table. Only vocabulary rules apply on top. Built as Design 3a;
  these tags are excluded from `derived_locales`.

## Tests (isolated)

Every hub test file, new or extended, imports `_isolation` (from `scripts/.shared/i18n/tests/`)
then `_hub_env` before any hub module, as `hub/tests/test_variants_generate.py` does; every test
under `scripts/.shared/i18n/tests/` imports `_isolation` first. Each existing file named below was
checked on 2026-12-03 and already does; each file marked **new** must. No test touches `.cache/`, a
model or the network; the adapt pass is tested with the scripted fake backend
(`hub/engines/fake.py` `FakeBackend`, as `hub/tests/test_engine_run.py` uses it). Expected regional
text lives in JSON fixtures under `hub/tests/fixtures/variants/` (existing folder; `cases.json` is
WS24's), so no regional spelling sits in a `.py` file (US spelling gate).

- **new** `hub/tests/test_variants_rules.py`: per language, placeholders and ICU kept, stop list,
  case, protected phrases, reverse direction for a non-default base; row ids computed by the loader
  and stable; loader refuses a self-growing row and a chain; `apply_rules` is idempotent for every
  row of every table. English parity: `hub/tests/test_variants_english.py` (existing) passes
  unchanged.
- `hub/tests/test_variants_generate.py` (existing, extended): base read from the bare catalog; full
  vs only-differences by `variety_fallback`; `waiting_for_base`; same-as-base; human value kept;
  idempotent rerun; machine value equal to a new base pruned (only differences) or recopied (full);
  full-file copy never stale; a base equal to the English (brand name) is copied in a full file;
  a rules-only run leaves current and outdated `adapted` values untouched, `--remake-adapted`
  replaces them; a failed machine value pruned; a formerly approved value (approved, then
  `outdate_base`) never rewritten or pruned; an unchanged derived value revalidated (stamps and
  `outdated` level updated, no bytes written); after a base switch with no
  Translate, nothing derived from old-base text and no variety value touched; a rule value whose
  derived text is unchanged after a base change is not called outdated; adoption classes of
  Design 6a (engine-made replaced, human kept, unknown origin untouched without `--adopt-unknown`,
  replaced with it); per-resource derivation (a resource with `pt-PT` and no `pt` is not derived).
- **new** `hub/tests/test_variants_script.py`: `derived_locales` excludes zh-TW/zh-HK; post-edit
  of engine output keeps the engine tier and records `rule_rows` and `rule_set_hash`; human and
  approved values untouched; rows only added -> reapplied forward at `translated`, `outdated` and
  `failed` values not reapplied; Translate Again returning the stored text clears `rules_changed`
  through revalidation; a used row removed ->
  `rules_changed`, value unchanged; no Simplified-to-Traditional pair accepted in
  `chinese_rules.json`; `zh` base other than `zh-CN` refused.
- **new** `hub/tests/test_variants_adapt.py`: refused without owner go, retranslation floor,
  glossary term required, equal-to-base prunes a stored value (only differences), output equal to
  the stored value revalidated, tier `adapted`.
- **new** `hub/tests/test_variants_written_in.py`: detection `match`, `other`, `mixed`, `none` from
  marker words and from a `language_names` entry; `zh` Traditional bare catalog -> `other:zh-TW`;
  `other`/`mixed` without `written_in` -> unstamped keys `waiting_for_base`; records with `variety`
  ignore `written_in`; `restore`, `redo` restore and `repair` carry the source record's `variety`
  and `base_hash` (`unknown` when no record holds the text); a bare-tag `language_names` entry is
  not the prompt name, and `set-variety-base` moves it into an absent `written_in`.
- **new** `hub/tests/test_variety_preview.py`: preview rows equal the writes and removals that
  `apply_plan` makes on the same fixture; no project file and nothing under `.saropa-translate/`
  changes (bytes and modification times compared); `FakeBackend` patched to fail if called and the
  owner go-ahead absent, and the preview still succeeds; `adapt_not_previewed` set for an adapt-on
  language; word diff segments; `--limit`/`--offset` paging; `variety-preview.v1` shape.
- **new** `hub/tests/test_project_config_varieties.py`: defaults, typos, `english_variants` +
  `varieties.en` conflict, region tag without bare tag, `written_in` and `variety_fallback` values,
  bare `file_tags` region forcing the base, two resources with different bare regions refused.
- **new** `hub/tests/test_projconf_varieties.py`: every new action; `set-variety-base` and
  `set-variety-written-in` write `outdate_variety` rows and are refused without Allow Changes;
  migration of single and joined names, and "Traditional Chinese" on `zh`. (`hub/tests/
  test_projconf.py`, existing, keeps covering today's actions.)
- `hub/tests/test_locale_list_sync.py` (existing, extended for the new tags, Qwen labels included;
  every non-English tag in `varieties.json` is in `TARGET_LOCALES`); `hub/tests/test_locale_tags.py`
  (existing, extended: zh-HK Traditional, `language_of`, `region_of`).
- `i18n/tests/test_rule_locales.py` (existing, extended): region tags with their bare tag in the
  list are dropped before any engine; a region tag without its bare tag is kept; zh-TW and zh-HK
  never dropped.
- `hub/tests/test_validate_icu.py` (existing, extended; it already imports `cldr_plurals`; there is
  no `test_cldr_plurals.py`): `pt_PT` and `pt-pt` find the pt-PT row.
- `hub/tests/test_write_levels.py` (existing, extended): `outdate_base`, `variety_prune` and
  `outdate_variety`, their sources, actor limits and required fields; old records without the new
  keys still load.
- `hub/tests/test_write_commit.py` (existing, extended): `variety` stamped on bare writes only;
  `base_hash` stamped on variety-made writes and a stale base text refused; `removal=
  "variety_prune"` refused for owner, agent and non-variety engines and for approved or protected
  values, and accepted for a `failed` value; `revalidate=True` with an equal value appends one
  provenance record, writes no bytes, moves `outdated` and `failed` to `translated` and leaves `translated`
  without a level record; variety writers refused on a formerly approved value; its golden-record
  test passes unchanged (new keys only when set).
- `hub/tests/test_locale_tags.py` also covers prompt names (it already imports
  `hub.prompts.languages`): zh-TW, zh-HK and zh-CN get their own names; bare `zh` and `zh-Hant`
  keep the script fallback.
- `hub/tests/test_engine_run.py` (existing, extended): skip by `(resource, tag)`; same-as-base tag
  skipped; zh-TW engine output post-edited before validation.
- `hub/tests/test_cli_dispatch.py` (existing): passes with the new `variety_preview` row.
- Extension (existing files, extended): `extension/test/unit/translate.controller.test.ts` and
  `translate.screen.test.ts` (preview card rows, picks, states, neutral refused rows, each warning
  with its fix), `overview.controller.test.ts` (written-in choice, fallback choice),
  `inventory.test.ts` (a control for every new CLI function), `style.guards.test.ts` (no new look,
  no raw color).

## Implementation order

| # | Task | Files | Tag |
|---|---|---|---|
| 1 | **Built.** Tags and names (8 new tags incl. es-ES, fr-FR, zh-CN); `zh` region names in `_candidates` | `hub/locale_tags.py`, `hub/prompts/languages.py`, `schema.py` `LANGUAGE_NAMES`, `i18n/qwen_engine.py` `_LOCALE_LANGUAGE_NAMES`, `extension/src/screens/tabs/settings.ts`, `dashboard/js/screens/flags.js`, sync test | CLOUD |
| 2 | **Built.** `language_of` / `region_of`; reroute the reductions; plural case fold | `hub/locale_tags.py`, files in Design 11 | CLOUD |
| 3 | **Built.** `varieties` config key (incl. `written_in`), per-resource `variety_fallback`, defaults file, `derived_locales` by `(resource, tag)`, Design 1 constraints | `schema.py`, `hub/project_config/__init__.py`, new `hub/variants/varieties.json`, new `hub/variants/varieties.py` | CLOUD |
| 4 | **Built.** `variety_fallback_default = "full"` on every adapter; proof fixtures for any adapter moved to `base` | `hub/adapters/*.py`, `docs/` note per format | CLOUD (ARB proof needs LOCAL Flutter) |
| 5 | **Built.** Language-neutral rule engine with row ids and loader guards; English on top of it | new `hub/variants/rules.py`, `english.py` | CLOUD |
| 6 | **Built.** Rule files pt, es, fr (zh vocabulary only) | new `hub/variants/*_rules.json` | CLOUD |
| 7 | **Built.** Provenance keys and `latest_by_key`; level rows of Design 6c and `was_approved`; `commit_value` stamps, `removal`, `carry`, `revalidate`, base-copy English-copy exemption; carried stamps in restore, redo restore and repair | `hub/memory/provenance.py`, `hub/memory/levels.py`, `hub/write/commit.py`, `hub/write/restore.py`, `hub/cli/redo.py`, `hub/repair/engine.py` | CLOUD |
| 8 | **Built.** Generate from current base values; glossary layer; full-file copies; staleness; adoption (6a); written-in detection (6b) | `hub/variants/generate.py`, `hub/variants/varieties.py` | CLOUD |
| 9 | **Built.** Engines skip base-covered tags by `(resource, tag)` (never script-variety tags); base variety named in prompts (bare-tag `language_names` ignored); zh-TW/zh-HK post-edit with `rule_rows` (Design 3a) | `hub/cli/run.py`, `redo.py`, `doctor.py`, `hub/translate/runner.py`, `hub/translate/jobs.py`, `i18n/rule_locales.py`, `i18n/generate_locales.py` | CLOUD |
| 10 | **Built.** Adapt pass, prompt, two checks, tier `adapted` | new `hub/variants/adapt.py`, `hub/prompts/`, `hub/validate/`, `provenance.py` | CLOUD |
| 11 | **Built.** CLI: `variants` flags (incl. `--remake-adapted`) and document fields (`waiting_for_base` by cause); `projconf` actions; catalog strings; coverage and Issues count missing keys in "only differences" files | `hub/cli/variants.py`, `hub/cli/projconf.py`, `hub/l10n/locales/en/*.json`, coverage / issues modules | CLOUD |
| 12 | **Built.** UI: Overview base pick, written-in choice, region ticks, adapt switch, fallback choice, migration Convert; Translate tab card; inventory rows; every warning with its fix | `dashboard/js/screens/tabs/overview.js`, `dashboard/js/screens/tabs/translate.js`, `extension/src/screens/tabs/projectSettings.ts`, `translate.ts`, `checks/kinds/flutter.ts`, `inventory.ts`, string catalogs | CLOUD |
| 13 | **Built.** Preview: `variety_preview` subcommand and `variety-preview.v1`; "Regional differences" card | new `hub/cli/variety_preview.py`, `scripts/translate.py` (one `Command` row), `hub/variants/generate.py` (plan rows), `checks/kinds/flutter.ts`, `dashboard/js/screens/tabs/translate.js`, `extension/src/screens/tabs/translate.ts`, `inventory.ts`, catalogs | CLOUD |
| 14 | First real run on one project: preview, then rules, then (owner "run it") adapt on a small sample | `bugs/human/WS27_REGIONAL_VARIETIES_FIRST_RUN.md` | LOCAL |

Activation gate (tasks 7-9): stamping (`commit_value`), derivation (`variants`), the engines' skip
(`varieties.engine_skip_pairs`, through `generate.engine_skip` in `run`, `redo`, the daemon's jobs
and the Issues count), the base name in prompts (`varieties.prompt_name`) and the zh-TW/zh-HK
post-edit (`hub/variants/script_edit.py`) all run only for a language whose config has
`varieties.<lang>` with an explicit `base` (`varieties.active`); projects without such a block behave
exactly as before. Task 9 kept the gate instead of relaxing it to the defaults (owner safety rule:
behavior changes only for configs with an explicit base); because every side reads the same switch,
`variants` and the engines never take turns on one text, and `generate.ADOPT_ENGINE_VALUES` is
now True (engine values in a region file are counted as `engine_values`, shown by the dry run, then
replaced; `enabled: false` keeps them). Task 11 keeps the same gate for the adapt pass (`adapt.adapt_on`: explicit base, enabled, `adapt: true`), the projconf outdate rows and the coverage count of "only differences" files. The legacy path (`i18n/rule_locales.py`,
`i18n/generate_locales.py`) is unchanged: it has no project config, so it cannot see an explicit
base, and its entry point is disabled (`target_paths.unadapted`). The daemon's job list leaves out
base-covered rows (they would otherwise stall as "not planned"). Task 11 added the `variants-dry.v1` `varieties` block. Left to task 12: the projconf Convert action of
Design 10 (migration of joined `language_names`) and moving `projconf.VARIETIES` into `varieties.json`;
`set-variety-base` already moves a bare-tag name that names known varieties into `written_in`.

Each task: CHANGELOG bullet in the open section (user-facing groups for 9, 11, 12, 13; Internal for
the rest), comments on every function and conditional, isolated tests scoped to touched files.
Task 13 reads `docs/UI_STYLE_GUIDE.md` first and lists every warning on the card with its fix in
its report (7.11).

## Open items

1. Rule tables start small and safe; their word lists are unverified against a native reviewer.
2. Every adapter defaults to full files (Design 7). Which formats fall back to the base language at
   run time is unproven in code; an adapter moves to `base` only with a proof fixture.
3. Renaming `english_variants` to `varieties.en` on disk is left for a later change.
4. Qwen output quality for the new tags (es-419, es-MX, fr-CA, pt-PT, zh-HK) is unverified; support
   in `_SUPPORTED_LOCALES` is by construction only.
5. Adoption is decided (Design 6a): engine values are replaced by the first real `variants` run,
   shown first; unknown-origin values are never replaced without a click.
6. Written-in detection `none` takes the base without evidence (Design 6b); the marker-word counts
   are only as good as the rule tables.
7. Human values in variety catalogs written before WS27 carry no `base_hash`, so base changes do not
   mark them outdated until they are rewritten.
8. Resolved in task 12: Review had no Keep As Is (its Keep only dismissed a redo). Task 12 added
   `set --keep-as-is` (the owner's `set` of the same text through `commit_value(revalidate=True)`,
   refused when the file holds another text) and the Review row menu item on English changed, pinned
   as a `set.value` flag in the inventory.
9. Task 12 notes: Convert (`projconf change --op convert-language-name`) and the offered names
   (`varieties.json` `offered_names`, read by `projconf.VARIETIES`) are built; `set-variety-enabled`
   now needs Allow Changes and, when a base was switched while the language was off, writes the
   outdate rows on re-enable. Translate Again from the regional notes redoes only the texts the preview
   names (`fix_lists`, at most 500 per list); a larger set needs a second click after the next check.
10. Follow-up fixes after task 13 (built): (a) a person's bare text outdated by a base switch (or a moved
   `written_in`) counted as `base_not_translated`, whose Translate fix refuses a protected value; `_base_wait`
   now counts an outdated protected bare text in a variety other than the base as `base_protected_old`
   (named in `fix_keys`), whose Review fix lists it under English changed (Keep As Is, Edit or clear); the
   text is never written. (b) `fix_lists` were capped at 500 per list over every language, so a later
   language could get no texts for Translate Again; the cap is now 500 per language in each list (tool and
   extension), `fix_list_totals` gives the count per list and language, and the Translate Again confirm bar
   says "{count} of {total}" and how many stay; the note keeps the remaining count and its button.
   The Overview and Translate drawing is unverified visually (fake-DOM tests only).
