# Retiring saropa.com `setup_arb_translate.py`: what the hub covers

Survey of `D:\src\saropa.com\scripts\setup_arb_translate.py` (2,493 lines) and every other translation duty in that repo. Read only: nothing in saropa.com was edited or run. Extends `docs/analysis/saropa_com_support.md` (2026-12-10, format and translation side) and follows the layout of `docs/analysis/contacts_setup_arb_translate_decommission.md`.

**Owner ruling (this task).** The hub owns the whole translation pipeline for every Saropa project, websites included. That is wider than `saropa_com_support.md` section 2, which left extraction, page build and publish in the site ("Stays in saropa.com"), and wider than saropa.com's own `CLAUDE.md` ("This repo keeps extraction, the English catalogs, page building and publishing"). Rows below that were "stays in the site" under the old split are marked MISSING here, because retiring the script means they need a home.

Paths: hub = `D:\src\saropa_translate\`; site = `D:\src\saropa.com\`; `S\` = `site\scripts\`; `I\` = `S\modules\i18n\`.

## 1. What the script is

`S\setup_arb_translate.py` is a router plus UI around the `I\` package. The header says "Website localization pipeline: extract -> translate -> generate -> audit". It must stay at `S\` root (header warning; `CLAUDE.md` line 118). Retiring the file alone removes only the router; the table covers its whole call tree.

| Layer | Files | Role |
|---|---|---|
| Entry | `S\setup_arb_translate.py` | 19 flags or menu options, lock, auto-branch, auto-commit, coverage tables, reports |
| Extraction | `I\i18n_extract.py`, `i18n_extract_emergency.py`, `i18n_extract_articles.py`, `i18n_extract_previews.py`, `i18n_features.py`, `i18n_feed.py` | English HTML and JSON to hash-keyed catalogs |
| Translation | `I\i18n_translate.py` (2,000+ lines), `i18n_qwen.py` (Ollama lifecycle), `i18n_nllb.py` (vendored), Google path, `i18n_gpu_throttle.py`, `i18n_cognate.py`, `i18n_backtranslate_audit.py` | MT, term masking, TM and made-by files |
| Page build | `I\i18n_generate.py`, `i18n_generate_articles.py`, `i18n_engb.py`, `S\modules\emergency_pages\generator.py`, `S\modules\sitemap_pages.py`, `S\tools\generate_pages.py`, `S\tools\rebuild_locale_pages.py` | TM to localized HTML, hreflang, switcher, sitemap |
| Config | `I\i18n_config.py`, `S\modules\locale_config.py`, `I\i18n_data\glossary.json` | Locales, URL segments, RTL, og locale, do-not-translate |
| State | `I\i18n_data\catalogs\*.en.json` (42), `tm\<tag>.json`, `<tag>.prov.json`, `.errors.json`, `.qwen_skip.json`, `integrity_baseline.json`, `audit_snapshot.json`, `S\..\reports\YYYY.MM\...\*_i18n.log` | |
| Checks and hooks | `S\checks\validate_tm_integrity.py`, `check_i18n_coverage.py`, `audit_manual_translations.py`, `audit_manual_tm_staleness.py`; `.husky\pre-commit`, `.husky\post-checkout`; `S\publish.py` | |
| Tests | 23 files under `D:\src\saropa.com\tests\` (`test_i18n_*`, `test_locale_*`, `test_setup_arb_translate_safety.py`, `test_i18n_hub_handoff.py`, `test_check_i18n_coverage.py`, `test_sitemap_pages.py`, others) | |

Hand-off already in the site: `--no-git` (script line 230, flag line 2367), the object made-by record (`PROV_HUB`, `I\i18n_translate.py:95`), the carousel catalog (`FEATURES_CAROUSEL_STEM`, script line 152), `tests\test_i18n_hub_handoff.py`. `CLAUDE.md` line 79 states the site MT stays until the owner's German test run in the hub passes.

## 2. How the site loads translations (no runtime loading)

- Translations are baked into static HTML at build time. There is no JSON, ARB or other bundle fetched by the browser.
- `generate_locale_pages` (`I\i18n_generate.py:900`) re-parses each English page and applies TM values (`_apply_translations` :186). A missing key or a value whose `[[x]]` multiset differs keeps English (`_same_tokens` :140).
- Output: `wwwroot\<seg>\<stem>.html`; 23 locale folders plus `en-gb` (checked: `wwwroot\de`, `wwwroot\ar` hold `about.html`, `articles.html`, `contact.html`, `data\`, `emergency*\`).
- English stays at the root, no `/en/` (`i18n_config.py:15`). Segment is lowercase; `pt-BR` gives `pt-br`, `zh-Hans` gives `zh-hans` (`i18n_config.py:148`).
- Routing: `wwwroot\web.config` rule `Pretty-URL-Locale-Pages` (:461) maps `/{locale}/{page}` to `.html`, locale segment two or three letters (for `fil`); `Redirect-Locale-Articles-To-News` (:295). The page list there mirrors `PAGE_URL_PATH`.
- Client side: `wwwroot\scripts\app\scripts\modules\locale-prompt.ts` (curated `LOCALIZED_READ_IN` table, own sign-off date) and `section-labels.ts`. These hold translated text that is in no TM.
- Other formats: Markdown articles in `content\articles-native\` and `articles-scraped.json` are extracted to the `articles-generated` catalog (12,823 segments, about 247K words per script line 156). `data\features.json` feeds the carousel. `data\*.md` files are English notes, not translated.
- SEO per locale: `<html lang dir>`, self canonical, reciprocal hreflang cluster (published locales plus English plus `x-default`), `og:locale`, JSON-LD `inLanguage`, `wwwroot\sitemap-pages.xml` with `xhtml:link` alternates (`S\modules\sitemap_pages.py:1-28`, `_build_hreflang_alternates` :153). Legal content page translates with a binding-English disclaimer (`_inject_legal_mt_disclaimer` :632).

## 3. Verdict table

COVERED = the hub does it, file cited. PARTIAL = part, gap named. MISSING = no hub equivalent. NOT TRANSLATION = outside the hub's translation scope as written; it still has to land somewhere when the script goes (see decision D4).

### A. Modes and flags of the entry script

| ID | Capability | Verdict | Hub equivalent or gap |
|---|---|---|---|
| A1 | Interactive menu, 13 options (script `_menu` :2248) | PARTIAL | Hub screens and CLI cover translate, audit, retry; no single menu, and nothing for page build or manual audits (A4, A15, A16) |
| A2 | `--full-auto`: translate, upgrade, generate, all locales, no prompts (:1978) | PARTIAL | `translate.py run` plus `levels`/`redo`; generate is A4; no one-step action |
| A3 | `--translate`: fill gaps per locale, UI pass then article pass, per-locale commit (:1887) | COVERED | `hub/translate/runner.py` (`_refs` :213, `_english_entries` :224), `hub/cli/run.py`; commit through Finish (B2) |
| A4 | `--generate`: rebuild localized pages from TM, no MT (:1852) | MISSING | Hub has no HTML code (no BeautifulSoup or hreflang in `scripts\`; searched). The hub preset only calls the site script: `hub/after_run/presets.py:98-100` |
| A5 | `--pages` stem scope; default excludes `articles-generated` (:156, :2411) | MISSING | One resource `site` covers all 42 catalogs by glob (`%LOCALAPPDATA%\saropa-translate\project_configs\saropa.com.json`), so a run includes the 12,823 article segments. No per-catalog scope or default exclusion |
| A6 | `--locales` | COVERED | `run --locale`, project `locales` |
| A7 | `--engine qwen/nllb/google` (`SUPPORTED_ENGINES`, `i18n_translate.py:61`) | PARTIAL | Qwen via `hub/engines/ollama.py`; NLLB present (`hub/engines/nllb.py`) but barred by rule; Google missing (C3) |
| A8 | `--audit`: coverage table (words), page x locale matrix, preview-surface line, detail report (:1742) | PARTIAL | `audit`, `report`, `problems_export`, `health`; no page-by-locale matrix or "English content note present" check (`ENGLISH_CONTENT_NOTE`, `I\i18n_extract_previews.py`) |
| A9 | `--diff`: compare to saved matrix snapshot (:1767) | MISSING | No matrix snapshot; `levels` history is per value. Low value |
| A10 | `--dry-run`: extract only, refresh catalogs (:1700) | MISSING | Hub reads catalogs; it cannot write them (D1-D7). Preset step "Refresh Page Texts" calls the site script |
| A11 | `--qwen-check`, `--update-model` | COVERED | `engines status/pull/online`, `doctor` (`hub/cli/engines.py`) |
| A12 | `--upgrade` / `--upgrade-nllb`: re-translate nllb/google/english labels via Qwen (:1654) | PARTIAL | `levels detect/queue`, `redo`; an `english` label already counts as missing (`hub/audit/levels.py:295`). `nllb`/`google` labels as "upgrade me" are not mapped (unverified) |
| A13 | `--retry-failed` from `.errors.json` (:2084) | COVERED | `hub/translate/parking.py` (`parked.jsonl`), `holding` |
| A14 | `--audit-cognates` (`I\i18n_cognate.py`) | PARTIAL | `identical_allowed` in project config (`hub/project_config/schema.py`), `english.leftover`; the site's per-locale auto-cognate rules are not migrated; hub config has no `identical_allowed` entries |
| A15 | `--audit-manual`: every `manual` TM entry appears in rebuilt HTML (`S\checks\audit_manual_translations.py`) | MISSING | Needs the built pages. Hub keeps human values in `protected.jsonl` but has no check against output |
| A16 | `--audit-staleness`: manual entries MT may now handle (`audit_manual_tm_staleness.py`) | MISSING | |
| A17 | `--regen-all-pages` (`tools\generate_pages.py`, `npm run generate:pages`) | MISSING | Page build (E1-E9) |
| A18 | `--check-encoding`, `--audit-encoding` (subprocess decode hygiene) | NOT TRANSLATION | Site Python code hygiene; goes with the script |
| A19 | `--no-source-update`: skip hreflang and switcher marker blocks in English pages | MISSING | English pages are edited by `update_english_page` (E5) |

### B. Run control, safety, reporting

| ID | Capability | Verdict | Hub equivalent or gap |
|---|---|---|---|
| B1 | Auto-branch `i18n/<action>-<stamp>`, merge-back, clean-branches menu (:333-477) | PARTIAL | By design the hub does not branch; owner ruling is Commit tab only. No equivalent of merge-back |
| B2 | Commit only files this run wrote (`i18n_git_scope`) | COVERED | `extension/src/git/autoCommit.ts`, `finishModel.ts` (Commit lists `tm/{file_tag}.prov.json`), `hub/write/commit.py` |
| B3 | Single-instance `i18n_lock`; waits for `publish.py` lock (`_wait_for_publish` :1796) | PARTIAL | Daemon serializes hub jobs; no check of the site's publish lock |
| B4 | Run log to `reports\YYYY.MM\YYYY.MM.DD\*_i18n.log` | COVERED | Hub run logs, `status progress` |
| B5 | Ctrl-C safe resume; TM flushed every 64 keys (`_SAVE_EVERY`) | COVERED | `holding`, `hub/translate/holding.py`; flush cadence unverified |
| B6 | Two-bar progress, rate, ETA | COVERED | `hub/progress/`, run summary |
| B7 | Failure report plus generated fix script (`generate_fix_script`) | PARTIAL | `problems_export`, Review; no fix-script concept (not needed) |
| B8 | `audit_snapshot.json` feeding the pre-commit gate | PARTIAL | See F1; hub gate is `catalog_check --staged` and `guard install` |
| B9 | Exit codes 0, 1, 2, 3, 130 for CI | PARTIAL | Hub exit codes unverified against this set |
| B10 | Leaked-sentinel audit and purge (`XBQ..VKZ`, `/no_think`) | COVERED | Hub masks spans instead of sentinels (`hub/spans/`); leaks flagged by `hub/validate/leaks.py` |
| B11 | Mechanical-defect prune, report-only default, curated entries protected | COVERED | Detection `hub/validate/script.py`, `garble.py`, `leaks.py`, `loops.py`, `residue.py`, `parity.py`; removal is Remove Translation on Problems |
| B12 | Orphan TM keys | COVERED | `hub/health/catalogs.py` (`extra_keys`); carousel keys now have a catalog (script line 566) |
| B13 | Publish-readiness gate: a locale ships only at 0.90 coverage (`MIN_PUBLISH_COVERAGE`, `i18n_config.py:309`; `ready_locales`) | MISSING | Hub computes coverage but nothing decides which locales ship |
| B14 | Do-not-translate list single source `glossary.json` `never_translate.terms` | COVERED | Hub config holds 36 `dnt_terms` (same count as `saropa_com_support.md` decision 3); `hub/project_config/detect.py` reads `glossary.json`. Content equality of the two lists not compared |
| B15 | Protected made-by labels (`manual`, `dictionary`, `cognate`, hub object) never re-translated | PARTIAL | Hub writes the object record (`hub/adapters/html_tm.py:88`), reads old labels into `Entry.meta`; whether an old `manual` label protects a value from a hub run is unverified |
| B16 | en-GB: site builds from a US-to-UK dictionary (`I\i18n_engb.py`); `generate` no longer rebuilds it (script :1858) | PARTIAL | Hub config lists `en-GB` as a language. Hub has English-variant rules (`hub/variants/english_rules.json`, `hub/variants/generate.py` works through any adapter). Whether `variants` produces `tm/en-GB.json` for `html_tm` is unverified; `variety_fallback_default` is `full` (`html_tm.py:250`) |

### C. Translation engine inside the site

| ID | Capability | Verdict | Hub equivalent or gap |
|---|---|---|---|
| C1 | Qwen via Ollama: VRAM model pick, daemon start and pull, parallel slots, restarts, orphan sweep, job object (`I\i18n_qwen.py`) | COVERED | `hub/engines/ollama.py`, `hub/models/`, `hub/pc_profile/`. The site version is the subject of `bugs/qa_queue/saropa_com_engine_qwen_restarts_kills_and_pulls_unasked.md` |
| C2 | NLLB vendored (`I\i18n_nllb.py`, `VENDORED_FROM.md`) | PARTIAL | `hub/engines/nllb.py`; rule: no new NLLB runs. Existing Hebrew strings stay |
| C3 | Google deep-translator: fallback when Qwen fails, route for sentinel-dense text (`_route_to_google`, :579) | MISSING | No web MT in `run`; `i18n/mt_fallback.py` is legacy (see contacts doc A4-A9). Owner decision D2 |
| C4 | Brand and term masking, longest first, whole word | COVERED | `dnt_terms`, `hub/spans/`, `hub/validate/brands.py` |
| C5 | `[[a]]...[[/a]]` pair protection, empty-edge split, `{field}` placeholders | COVERED | `hub/spans/profiles.py:79`, `parser.py:386`, `hub/validate/parity.py:68-90` |
| C6 | Sentence-level split with per-sentence provenance lists | MISSING | Hub translates whole entries and records one value per key. Difference in design; reading the old list shape is covered (`html_tm.py:72`) |
| C7 | Auto-cognate skip per locale (`is_cognate_skip`, `COGNATE_LOCALES`) | PARTIAL | Same gap as A14 |
| C8 | TM write: atomic, sorted, refuses `__TRANSLATE_ME__` | COVERED | `html_tm` `render` byte-preserving (`hub/adapters/_catalog.py`, `_jsontext.py`); test `hub/tests/test_saropa_com_support.py` |
| C9 | `.errors.json`, `.qwen_skip.json` per locale | COVERED | Replaced by `parked.jsonl`; the site files become dead data after retirement |
| C10 | Provenance shapes: string, per-sentence list, hub object | COVERED | `html_tm.py:72-172`, `made_by_edit`; site side `prov_labels` (`i18n_translate.py:115`) |
| C11 | Integrity validator, 8 checks (`validate_tm_integrity.py`): cross-script, control tokens, brand mangling, tag parity, garbage, empty, blow-up, placeholder parity | COVERED | `hub/validate/script.py`, `leaks.py`, `brands.py`, `garble.py`, `residue.py`, `loops.py`, `parity.py`; `length.blowup` rule per CHANGELOG. The hub uses catalogs as English, not `en-GB.json` (`html_tm.py:13-16`) |
| C12 | `integrity_baseline.json` (stats, rewritten each run) | PARTIAL | `hub/write/baseline.py`; QA stub `saropa_com_validator_integrity_baseline_rewritten_every_run.md` |

### D. Extraction (English to catalogs)

| ID | Capability | Verdict | Hub equivalent or gap |
|---|---|---|---|
| D1 | HTML DOM walk: skip tags, `notranslate`/opt-out attributes, leaf blocks with inline children as `[[a]]` (up to 26), attributes `title aria-label placeholder alt data-text`, five meta tags (`I\i18n_extract.py:31-258`) | MISSING | `hub/keyscan/html_hash.py` hashes single text nodes and states it does not match the site's block keys (`saropa_com_support.md` 3.1). Needs a port or the site extractor kept as a callable step |
| D2 | Key = `md5(" ".join(text.split()))[:12]` (`make_key` :66) | MISSING | Any hub extractor must reproduce this byte for byte or every TM key changes |
| D3 | Catalog files: 42 `*.en.json`, sorted, `indent=2` (script `_save_catalog` :517) | MISSING | Read side COVERED (`html_tm`), write side none |
| D4 | `emergency-generated` from emergency data (`i18n_extract_emergency.py`) | MISSING | |
| D5 | `articles-generated` from `articles-scraped.json` and `content\articles-native\` (`i18n_extract_articles.py`) | MISSING | |
| D6 | `articles-preview`, including the must-never-fall-back "English content" note (`i18n_extract_previews.py`) | MISSING | |
| D7 | `features-carousel` from `data\features.json` (`i18n_features.py`) | MISSING | |
| D8 | English-change detection (a catalog hash set changes, old TM keys go stale) | PARTIAL | `levels detect` flags `source_changed` once catalogs are refreshed (`hub/audit/levels.py`); the refresh itself is D1-D7 |

### E. Page build, SEO, routing, curated text

| ID | Capability | Verdict | Hub equivalent or gap |
|---|---|---|---|
| E1 | Localized page generation: BeautifulSoup round trip, apply text, attribute and meta units, JSON-LD translation, token-parity accept or keep English (`i18n_generate.py:186-713`) | MISSING | |
| E2 | `<html lang>` and `dir="rtl"` for `ar fa he ur` (`_set_lang_dir` :423; `RTL_CODES` `i18n_config.py:142`) | MISSING | Hub has no RTL notion for output; its own UI has `ar` strings only |
| E3 | Self canonical, hreflang cluster of published locales plus `x-default`, `og:locale`, `inLanguage` (`_rebuild_head_links` :444, `_set_og_and_inlanguage` :473) | MISSING | |
| E4 | Internal link rewrite to the same locale, relative URL and srcset re-anchoring (:322-420) | MISSING | |
| E5 | Switcher injection, `SWITCHER_LABELS` for 22 non-English locales, marker blocks in English source pages, switcher-only pages (25 listed plus `developers/*/changelog/` prefix) (:556-900; `i18n_config.py:238-291`) | MISSING | |
| E6 | Legal-page binding-English MT disclaimer, features "English content" note (:632, :677) | MISSING | |
| E7 | Emergency pages per country and locale (`S\modules\emergency_pages\generator.py`; about 200 `emergency-xx` folders per locale) | MISSING | |
| E8 | Localized article pages and English article hreflang update (`i18n_generate_articles.py`) | MISSING | |
| E9 | Carousel localization output (`generate_localized_features`, `i18n_features.py:160`) and feed previews (`i18n_feed.py`) | MISSING | |
| E10 | `sitemap-pages.xml` hreflang alternates for ready locales only; `sitemap-articles.xml` (`S\modules\sitemap_pages.py`) | MISSING | Open QA stub `saropa_com_infra_publish_coverage_counts_english_and_sitemap_unfiltered.md` |
| E11 | Locale metadata: URL segment map, og map, endonyms, Google codes, PRIMARY/SECONDARY tiers (`i18n_config.py:29-182`), hand-copied in TS and Python, compared by `tests\test_locale_lists.py` | PARTIAL | Hub project config holds the locale list only. QA stub `saropa_com_infra_locale_lists_hand_copied.md` |
| E12 | `web.config` locale rewrite and redirect rules (:283-461) | NOT TRANSLATION | IIS config; depends on the page list in `PAGE_URL_PATH` |
| E13 | Curated non-MT strings in code: `SWITCHER_LABELS` (marked "PENDING operator sign-off", `i18n_config.py:93`), `locale-prompt.ts` `LOCALIZED_READ_IN`, `section-labels.ts` | MISSING | Translated text that lives in code, outside any TM; the hub cannot see or review it |
| E14 | Publish and deploy (`S\publish.py`, `S\tools\deploy-*.ps1`, `server-git-sync.ps1`, IndexNow and Google notify) | NOT TRANSLATION | `saropa_com_support.md` decision 5: the tool never publishes or deploys |
| E15 | `npm run generate:pages` (`package.json:61`) | MISSING | Same as A17 |

### F. Hooks, CI, guards

| ID | Capability | Verdict | Hub equivalent or gap |
|---|---|---|---|
| F1 | `.husky\pre-commit` lines 182-195: `scripts/checks/check_i18n_coverage.py --allow-almost --allow-partial` reads `audit_snapshot.json` | PARTIAL | Hub gate is `catalog_check --staged` and `guard install` (approved projects); different data, and the snapshot file stops being written once the script is gone |
| F2 | `.husky\post-checkout` line 19: warns when generated locale and emergency pages are missing | NOT TRANSLATION | Tells the person to run the page build; the command it names must change (A17) |
| F3 | `S\publish.py`: `check_i18n_translation_lock` (:82), `_check_i18n_coverage` warning (:355), `_generate_i18n_pages` (:432), FAB switcher lint (:439); step order lines 1217-1230 | PARTIAL | Coverage warning has hub equivalents (`audit`); the page build and lock check need a new home. `S\setup_dev_environment.py` has no i18n reference (searched), although the script header says it is wired there |
| F4 | `.github\workflows\refresh-content.yml` (:43-44) and `check-articles.yml` (:26) depend on `i18n_audit` and `i18n_extract` imports (sitemap locale decision, article HTML step) | NOT TRANSLATION | Retiring the entry script does not touch these, but moving or deleting `I\` modules breaks both workflows |
| F5 | 23 site tests that import `setup_arb_translate` or `modules.i18n` | NOT TRANSLATION | Move or delete with the code they cover (list in section 1) |

### Tally

| Verdict | Count |
|---|---|
| COVERED | 19 |
| PARTIAL | 20 |
| MISSING | 30 |
| NOT TRANSLATION | 6 |
| Total rows | 75 |

Rows: A 19, B 16, C 12, D 8, E 15, F 5.

## 4. Differences from contacts

| Topic | contacts | saropa.com |
|---|---|---|
| Format | ARB (`app_xx.arb`), ICU placeholders, `@key` metadata | Hash-keyed flat JSON catalogs and TM (`html_tm`), `[[x]]...[[/x]]` pairs, `{field}` in emergency strings |
| English source | `app_en.arb`, hand-written | Generated: extracted from HTML, articles, emergency data, `features.json` into 42 catalogs; English changes through the site, not the hub |
| TM layout | Per-language ARB beside the English file; two folders (`lib/l10n`, `assets/l10n`) | One TM per language for all pages (`tm\<tag>.json`), a made-by file beside it (`<tag>.prov.json`), no second folder |
| Framework | Flutter and `gen-l10n`, app loads translations at runtime from a CDN (R2) | Static HTML built at build time; no runtime loader; IIS deploy |
| Output step | Dart codegen, CDN publish (NOT TRANSLATION, decision D4 there) | Page build is the output and is itself translation-shaped: `lang`, `dir`, hreflang, switcher, sitemap. This is why it cannot be waved off as "not translation" for a website |
| Locale tags | `pt`, `zh`, plus `bg`, `el`, `fi`, `nb`, `sv`; registry lists 24 locales (`registry.yaml`) | `pt-BR`, `zh-Hans`, `fil`, `en-GB`, no `bg`; 23 MT targets plus `en-GB`, 24 in the hub config; tags double as TM file names, URL segment is lowercase (`pt-br`) |
| RTL | `ar fa he ur` | Same four, plus a build-time `dir="rtl"` and an RTL CSS layer (`_rtl.scss`, `saropa_critical.scss`) the hub does not touch |
| Config | `D:\src\contacts\.saropa\translate\config.yaml` in the project | `%LOCALAPPDATA%\saropa-translate\project_configs\saropa.com.json` (hub side only) |
| Paid and web MT | Gemini, free web chain | Qwen (primary), NLLB, Google fallback; no paid API |
| Variants | Five English regional packs | `en-GB` only, rule-made by the site today |
| Registry | `active: true`, `migration_approved: true` | `active: false`, `migration_approved: true` |
| Commits | Hook and guard scripts in `scripts/audit/ci/` | Husky coverage gate on `audit_snapshot.json`; auto-branch and auto-commit in the script; `--no-git` bypass already added |

## 5. Hub configuration state for saropa.com

Found:

- Registry entry: `%LOCALAPPDATA%\saropa-translate\registry.yaml`: `saropa.com`, path `D:\src\saropa.com`, `active: false`, `migration_approved: true`.
- Project settings: `%LOCALAPPDATA%\saropa-translate\project_configs\saropa.com.json` (1,183 bytes, 12/10/2026 9:29 PM). Holds `schema`, `name`, 24 `locales` (23 targets plus `en-GB`), one resource `site` (`adapter: html_tm`, `catalogs` glob, `pattern`), 36 `dnt_terms`.
- Hub support code and tests: `hub/adapters/html_tm.py`, `hub/project_config/detect.py`, `hub/after_run/presets.py` (preset id `saropa_com_pages`), `hub/tests/test_saropa_com_support.py`, `hub/tests/test_adapters_html_tm.py`.

Not found:

- No `.saropa-translate\` and no `.saropa\translate\` folder inside `D:\src\saropa.com` (both checked absent). `D:\src\saropa.com\.saropa\` holds only editor diagnostics and index files; `diagnostics\translate.json` (389 KB) was not read.
- Settings keys absent: `after_run`, `context`, `language_names`, `register`, `english_variants`, `identical_allowed`, `parity_exceptions`. The preset steps are not added to the settings.
- No hub run on saropa.com was made for this survey; every verdict rests on reading code and config.

## 6. Owner decisions needed

- **D1. Where the page build and extraction live.** The ruling says the hub owns the whole pipeline. Three shapes: (a) port extraction, page build, sitemap and emergency, article and carousel generators into `scripts/.shared/` as hub subcommands (largest; `i18n_generate.py` plus `i18n_extract*.py` plus generators, `bs4` becomes a hub dependency, needs permission as a new dependency); (b) the hub owns them as steps that call a smaller site script kept under another name, so `setup_arb_translate.py` still retires but the page-build code stays in the site and is invoked by `after_run`; (c) keep the current split. Everything in D and E depends on this answer.
- **D2. Google and other web MT** (C3): drop, or build. Without Google, text the site routes to Google for sentinel density has no engine.
- **D3. NLLB** (C2): the existing Hebrew and other NLLB-labeled values stay; confirm the site's `upgrade` path is not rebuilt in the hub.
- **D4. Non-translation duties** (A18, E12, E14, F2, F4, F5): publish, deploy, IIS config, encoding self-tests, workflows, tests. Name their owner, or say they go with the script.
- **D5. en-GB** (B16): hub-made by LLM, by the rule-based `variants` pack, or the site's dictionary kept. `saropa_com_support.md` decision 1 says the hub owns it; no run or test of that path exists.
- **D6. Default scope** (A5): does a hub run include the 12,823 article segments, or does a per-catalog default exclude `articles-generated`? The current hub config includes them.
- **D7. Publish gate** (B13): who decides that a locale ships at 0.90 coverage, and where the sitemap list comes from.
- **D8. Curated strings in code** (E13): `SWITCHER_LABELS`, `LOCALIZED_READ_IN`, the legal disclaimer. Move into a catalog the hub translates and reviews, or leave as hand-curated code.
- **D9. Keys** (D2): confirm the hash scheme stays `md5[:12]`, so no TM key changes during the move.
- **D10. Manual-entry audits** (A15, A16): rebuild, or drop. They need the built pages.
- **D11. Registry** (section 5): set `active` for saropa.com, and approve adding `after_run`, `context` and the preset to its settings.
- **D12. Timing of retirement.** `CLAUDE.md` line 79 ties site-MT retirement to the owner's German test run in the hub. That run has not been made. Confirm whether retirement of the script waits for it.

## 7. Migration list, in order

All steps wait for the owner's answers above. None has been done.

1. Answer D1 to D12; D1 gates steps 3 to 6.
2. Hub only, no site edits: add the preset steps and `context` to `saropa.com.json`; verify with `audit saropa.com --stdout`, `catalog_check`, `health`, `levels detect`, `variants --dry-run` (focused tests by path: `hub/tests/test_saropa_com_support.py`, `test_adapters_html_tm.py`).
3. Per D1: write the extraction subcommand against `I\i18n_extract*.py` behavior with golden tests on the 42 existing catalogs (byte-equal output).
4. Page build: port or wrap `i18n_generate.py` (E1 to E6), then emergency, article, carousel generators (E7 to E9), then sitemap (E10) with the publish gate (B13).
5. Curated strings (E13) and the locale metadata single source (E11).
6. Replace consumers: `.husky\pre-commit` (F1), `.husky\post-checkout` (F2), `S\publish.py` (F3), `package.json` `generate:pages`, workflows (F4). Site edits only after the owner confirms the saropa.com migration for the step in question.
7. Retire: delete `S\setup_arb_translate.py`, `i18n_qwen.py`, `i18n_nllb.py`, the Google path and dependent tests; archive dead state files (`*.errors.json`, `*.qwen_skip.json`, `audit_snapshot.json`); close the 13 open `bugs/qa_queue/saropa_com_*` reports through the tool.
8. First real run: owner says "run it" for one language and a few texts.

## 8. Unverified

- Hub exit codes against the site's CI set (B9), TM flush cadence (B5), whether an old `manual` label protects a value in a hub run (B15), whether `variants` produces `tm/en-GB.json` for `html_tm` (B16), `nllb`/`google` labels as upgrade candidates (A12).
- `glossary.json` was not opened; the 36-term equality with the hub list is by count only.
- Workflow files were grepped for i18n references only; their job steps were not read.
- Test files under `D:\src\saropa.com\tests\` were counted by name; only `test_i18n_hub_handoff.py` was opened.
- `i18n_translate.py` was read as a function index; `_translate_one_key_sentence_level` and the Google routing were not read in full.
