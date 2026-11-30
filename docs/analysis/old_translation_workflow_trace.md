# Finding and redoing old-engine translations

Snapshot, 2026-11-29. Traced from code; no model or writing command was run.

## Since this trace (d3e0c79, 062d042, f9f0b29, 464f8e5)

- Added `translate.py redo` (`find`, `check`, `attention`, `preview`, `run`, `review`, `keep`, `restore`, `dismiss`). A cache match is reported only when the shipped value equals the cached one.
- `redo run` keeps each old value until the new one passes validation.
- Added `projects approve` and `projects revoke`, replacing the hand edit of the registry.
- Fixed the upgrade-mode fault below (`plans/history/2026.11/2026.11.29/upgrade_mode_reused_nllb_and_google_values.md`).
- Still open: no sidebar Review flow for redo, no model picker for redo, no approve control in the UI, and other projects' own copies of the generator keep the upgrade fault. The Review list code sits uncompiled on branch `review-list-unverified`.

## Finding before those commits

No command could find or re-translate by engine or model. Old translations could only be redone by level, key and locale: clear them, then run the missing strings.

## Where the engine was recorded

- Hub writes record engine, model, digest and prompt version in `<project>/.saropa-translate/provenance/<locale>.jsonl` (`hub/memory/provenance.py`, `hub/translate/runner.py`). No `levels` or `findings` filter read it; contract C12 only proposed one.
- Older translations had no hub record: `translated`, or `failed` on a hard finding, with `recorded=no`.
- The old pipeline's `.cache/mt_provenance.json` holds `qwen`, `nllb`, `google` and similar, never a model version, so qwen2.5 and qwen3 cannot be told apart.
- The saropa_lints cache held 62,315 `qwen:`, 31,203 `nllb:` and 24,544 Google keys but 112 provenance records. These are cache entries, not necessarily shipped strings.

## The only route then

1. `projects add <folder>`.
2. Set `"migration_approved": true` by hand in the registry.
3. `levels list <name> --level translated --locale <code>` (add `--has-finding`, `--level failed` for damaged ones).
4. `levels detect <name>` (`--apply` writes). Strings with no recorded source hash count as unknown.
5. Choose a model (`settings set shared engine.model <tag>` or `--model`). There was no default.
6. `levels clear ... --reason "old engine"`, preview first, then `--apply`. This removes values (the app shows English until retranslated), with backup and history. With no filters it hits everything.
7. `run <name> --level missing ... --dry-run`.
8. The real run needs the owner go-ahead, in the owner's own terminal.
9. Review with `git diff`, `audit`, `findings list`, `levels approve`, `set` or `levels block`.

## Gaps found

- `run --level` accepted only `missing`, `failed`, `outdated`.
- `levels queue --include-translated --apply` only wrote history; daemon jobs dropped `translated`.
- `levels reject` was refused by the write layer.
- Targeting only NLLB or Google needed a hand-built `--select` file; old cache keys are hashes of locale plus English.
- Upgrade mode (`i18n/generate_locales.py --mode upgrade`) dropped only the `qwen:` key, so NLLB and Google values were reused. It also treated `qwen:` entries with no provenance as low quality, which could redo most Qwen ones.

## Unverified

- Whether `projects add` detects each project's files correctly.
- Whether a project's old generator would later overwrite hub-written values from its cache (a later check reads script text only and can miss a generator written another way).
