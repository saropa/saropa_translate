# Regional varieties plan (WS27): plan written and revised after review

Only English had a base-plus-variants mechanism (WS24: one US English base, regional spellings
derived over it). For every other language, ticking two varieties in Overview merged their names into
one prompt name ("European French and Canadian French"), so one catalog was asked to be two varieties
at once.

## What the plan specifies

Plan: `plans/history/2026.12/2026.12.13/ws27_regional_varieties.md`. Source report:
`plans/history/2026.12/2026.12.03/regional_variations.md` (stays open; nothing is built yet).

- A `varieties` config key per language: base variety (user pick with a default from
  `hub/variants/varieties.json`: pt-BR, es-ES, fr-FR, zh-CN, en-US), adapt switch, keep-base keys,
  protected phrases. `english_variants` stays accepted as the `en` row.
- The engines translate the bare tag in the base variety; region tags in the same script are derived
  from the base catalog by word rules plus glossary, with an optional model adapt pass gated by the
  owner's "run it". Sparse catalogs where the app format falls back to the base, dense elsewhere.
- Traditional Chinese (zh-TW, zh-HK) is translated by the engines; vocabulary rules post-edit the
  engine output (D1).
- Provenance (`base_hash`, `variety`, `rule_hash`, new tier `adapted`), staleness and removal rules,
  CLI (`variants` for all languages, `projconf` actions), UI (base pick, region ticks, adapt switch,
  every warning with its fix), migration of old " and " joined names, QA checks routed through one
  `language_of`, isolated tests, 13 ordered tasks.

## Review findings and fixes

- zh-TW/zh-HK counted as variety-made from zh-CN, so the engines would have skipped them, against
  D1 and the Traditional script check. Fixed: tags whose script differs from the base are
  "script-variety", excluded from `derived_locales`, engine-translated; new Design 3a defines the
  vocabulary post-edit (engine tier kept, `rule_hash` and `removal_version` recorded, reapply on rule
  change, Translate Again when a pair is removed). `zh`'s base is limited to `zh-CN`, since bare `zh`
  is checked as Simplified. The Chinese rule table was a Simplified/Traditional pair list (a
  conversion table); it is now Traditional-only vocabulary.
- A variety value equal to a new base was only reported stale, so an old override kept shipping.
  Fixed: machine-made values (`rule`, `adapted`, `variety_base_copy`) are replaced or removed by the
  hub (sparse: removal via `commit_value(value=None)` and a new engine-actor level row, since the
  existing `clear` row allows only owner and agent; dense: recopied from the base). Dense base copies
  are never reported stale. Human and approved values keep the stale report.
- After a base switch, a variants run could derive from old-base text. Fixed: a base value is a
  source only when current (level translated or approved, written in the current base, recorded in
  a new `variety` provenance field); a base switch outdates bare values through a new owner level
  row, so those keys are `waiting_for_base` and their variety values are left untouched.
- Registry: checked in `hub/locale_tags.py`; `TARGET_LOCALES` lacks es-ES, fr-FR and zh-CN as well
  as the five tags already listed. All eight are now in task 1; en-US stays out (English is the
  source). Qwen's supported set is derived from `TARGET_LOCALES`; each new tag needs a label in
  `i18n/qwen_engine.py` `_LOCALE_LANGUAGE_NAMES` (the sync test enforces it). The plan's
  `test_cldr_plurals.py` does not exist; replaced by an extension of `test_validate_icu.py`.

## Unverified

- Fallback behavior per app format (ARB, VS Code bundles, web JSON, HTML TM): Design 7 rows are
  expectations until task 4.
- Starter word lists for pt, es, fr and zh: not reviewed by a native speaker.
- Qwen output quality for the new tags (es-419, es-MX, fr-CA, pt-PT, zh-HK): support exists by
  construction only.

## State

No code changed; the plan and this report are documentation only. No test references the plan
file. The plan remains active in `plans/workstreams/`.

## Hardening and preview (second revision, same day)

Each point below was grounded in the hub code before it was written into the plan.

- Existing variety values (Design 6a): values in a catalog that becomes variety-made are sorted by
  their newest provenance record. Engine-made values are replaced, pruned or recopied by the first
  real `variants` run, shown first as `engine_values` with Keep Engine Translations as the
  alternative. Unknown-origin values (no record, `legacy`) are never replaced without the Replace
  With Rules click. Human and approved values stay untouched.
- Written-in variety (Design 6b): bare values without a `variety` stamp are no longer assumed to be
  in the base. A new `written_in` choice is detected from the old `language_names` entry, marker
  words of the rule tables and, for `zh`, the script check. Conflicting or mixed evidence leaves the
  keys waiting with a fix in the UI.
- Rule removal (Design 3a): the hand-bumped `removal_version` is replaced by row ids computed from
  each row's content, recorded per value as `rule_rows` plus a `rule_set_hash`. Loader guards
  (no self-growing rows, no chains) make reapplying equal to applying fresh.
- Level and provenance rows (Designs 5 and 6c): three new actions, `outdate_base`, `variety_prune`
  and `outdate_variety`. Base hashes get their own keys because `_known_source` in
  `hub/audit/levels.py` and `hub/write/commit.py` reads `source_hash_after` as the English hash. The
  earlier plan put base hashes there, which would have flagged every variety value as "English
  changed". New provenance keys go on `record()` and `commit_value()`, not on the per-run
  `Provenance` object, and are written only when set.
- Fallback (Design 7): no adapter encodes the app's runtime lookup. Every adapter therefore
  defaults to full files, with a per-resource "Only differences" choice. The `none` value is
  dropped.
- Other assumptions checked: the engine skip list missed the daemon path (`hub/translate/jobs.py`).
  Same-as-base tags were left to the engines. Skipping was per tag, not per resource. Constraints
  were added for one base per language per project and for bare tags whose `file_tags` name a
  region. The `zh` "Traditional Chinese" migration contradicted the Simplified-only `zh` base and
  is resolved.
- Preview (Design 8a, UI in Design 9, task 13): `translate.py variety_preview` (new
  `hub/cli/variety_preview.py`, one `Command` row) builds the same plan `variants` applies and
  writes nothing. A self-filling "Regional differences" card on the Translate tab shows base text
  and variety text side by side, with word changes marked. The model step is never previewed.
- Tests: every file is named as existing or new; each existing file was confirmed to import
  `_isolation` first; the replaced `test_cldr_plurals.py` note points at `test_validate_icu.py`,
  which already imports `cldr_plurals`.
- Adversarial pass fixes: prune restricted to tiers `rule` and `adapted`; `restore` passes the
  restored text's recorded variety; `fallback` moved from per-locale to per-resource in both
  documents; Translate Again routed through `redo`, since `run` plans only missing, failed and
  outdated texts.

Unverified: runtime fallback of every format; marker-word detection quality; the `redo` selection
format for Translate Again; the seven-controls limit on the Overview language row.

## Third review (same day)

Ten findings, each checked against the hub code before the plan changed; all ten confirmed.

- Rules-only runs would have pruned or overwritten current `adapted` values. `adapted` values are
  now touched only by an adapt run or a new `variants --remake-adapted` (no model), which also
  gives the Remake with Rules button a CLI.
- `commit_value` returns before any guard or record when the value equals the stored text
  (`hub/write/commit.py` ~311), so stamps and levels could never catch up. New keyword
  `revalidate=True`: guards and validation run, no bytes are written, one provenance record carries
  the new stamps, and `outdated` or `failed` moves to `translated`.
- Design 3a reapply on zh-TW/zh-HK would have marked `outdated`/`failed` values translated with the
  current English hash. Reapply is limited to `translated`.
- `outdate_base` (and the English `outdate`) lift an approved value out of the approved guard.
  "Formerly approved" (newest outdate record from an approved level, no later write; `level_from`
  is recorded by `levels.transition`) now counts as approved, enforced in `commit_value` for the
  variety writers.
- An unconverted bare-tag `language_names` entry could ask the engines for one variety while
  `commit_value` stamped the base. Bare tags of variety languages are always prompted with the base
  name; the entry is reported with Convert or Remove Name, and a base switch moves it into
  `written_in`.
- `hub/write/restore.py`, `hub/cli/redo.py` restore (~553) and `hub/repair/engine.py` (~347)
  write with no origin record. New `carry` keyword copies `variety` and `base_hash` from the source
  record.
- `hub/prompts/languages.py` `_candidates` returned only `zh-Hant` or `zh` for Chinese. Region
  first, script fallback second; tests go in `hub/tests/test_locale_tags.py`.
- `waiting_for_base` had one Translate fix that cannot clear unset `written_in`, unknown variety
  or protected human base text. Now split by cause, each with the act that clears it.
- Full-file base copies of brand-name texts equal to English were refused by the English-copy
  rule, leaving the key missing forever. A `variety_base_copy` equal to the bare file's value is
  exempt.
- `_plan_level` routes every removal at level `failed` to `remove_failed` (owner or validator,
  finding id required), so failed machine values could not be pruned. The prune branch now comes
  first and `variety_prune` accepts `failed`.

Adversarial pass fixes: "writes nothing" statements in Designs 4 and 6 corrected to revalidation
records and prunes; machine-value class and adoption table exclude formerly approved values;
revalidations counted, not listed, in the preview; `failed` added to revalidation so a rule value
that now passes is not stuck. Review's Keep As Is action is not verified in code (open item 8).
