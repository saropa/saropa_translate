# Supporting saropa.com in the tool (2026-12-10)

Question: how does the tool translate saropa.com the way it translates ARB projects?

Short answer: the format adapter already exists. `html_tm` reads saropa.com's hash-keyed English catalogs and
writes its per-language TM files. No project config uses it yet, detection does not find it, no screen can add
it, and saropa.com still runs its own MT and git automation. The work is wiring, not a new format.

Paths: hub = `d:\src\saropa_translate\`; site = `D:\src\saropa.com\scripts\`; `I\` = `site\modules\i18n\`.

## 1. How the hub supports a file format today

| Layer | Where | What it does |
|---|---|---|
| Format registry | `scripts/.shared/hub/adapters/__init__.py:12` | `NAMES = (vscode_en_json, vscode_nls, vscode_l10n_bundle, arb, web_json, html_tm, static_json, ts_registry)`; `get()` imports `hub.adapters.<name>` |
| Adapter contract | `hub/adapters/base.py:149-186` | `ResourceRef`, `Entry`, `discover/read/render`; `render` returns bytes and never writes; `standard_refs` :287 makes refs from config, never from a folder listing; `glob_sources` :326 for formats whose English spans several files |
| Shared JSON code | `hub/adapters/_catalog.py:37` (`JsonCatalog`), `_jsontext.py` | Byte-preserving parse and render; untouched keys stay byte-identical |
| ARB | `hub/adapters/arb.py` | `@@locale` check, `@key` metadata into `Entry.meta`; ARB-only branches at `hub/write/create.py:57`, `hub/write/plural_forms.py:54`, `hub/keyscan/dart.py:67`, `extension/src/screens/tabs/manifestPlace.ts:93` |
| Other formats | `web_json.py` (saropa_lints), `vscode_nls` + `vscode_l10n_bundle` (drift_advisor, log-capture, hub extension), `vscode_en_json` + `web_json` (hub) | Same contract |
| **html_tm** | `hub/adapters/html_tm.py` | English from `catalogs` globs (`discover` :79), TM per locale via `pattern`; flat `hash -> string` only (:83-91); reads `<tag>.prov.json` read-only into `Entry.meta["provenance"]`, label `english` sets `ENGLISH_FALLBACK` (:101-140); tests `hub/tests/test_adapters_html_tm.py` |
| Span profile | `hub/spans/profiles.py:79` | `html_tm` = base kinds (brace, html, url, dnt, ...) plus `[[x]]...[[/x]]` pairs (`parser.py:386`) |
| Project config | `hub/project_config/schema.py` | `KNOWN_KEYS` :124 (`schema, name, locales, resources, parity_exceptions, identical_allowed, dnt_terms, register, language_names, english_variants, english_only, varieties, after_run, context`); `RESOURCE_KEYS` :158; other resource keys go to the adapter; `parse` :491, `_resources` :566; `load` :467 reads `<project>/.saropa-translate/config.*`, else `%LOCALAPPDATA%\saropa-translate\project_configs\<name>.json` (`hub/settings/paths.py:39,81`) |
| Detection | `hub/project_config/detect.py:23-29` | Finds arb, nls, l10n bundle, `en.json` sets; states that `html_tm`, `ts_registry`, `static_json` are added by hand |
| Adding a set from a screen | `hub/cli/projconf.py:812-826` (`set-source`), `:842` (`add-resource`) | Only arb, nls, l10n bundle and json shapes; no path creates an `html_tm` resource |
| Target and gates | `scripts/.shared/i18n/target_paths.py` | `target_root` :73, `is_protected` :79, `require_writable` :148, `require_owner_go` :161; hub writes check `hub/write/commit.py:652 is_read_only` -> `hub/write/approval.py` |
| Source discovery | `hub/translate/runner.py:213 _refs`, `:224 _english_entries` | `adapter.discover/read`; English entries keyed `(resource name, key)`, so a hash present in several catalogs is one entry |
| Writing | `hub/write/commit.py:297 commit_value` | Spans checked (`hub.spans`, `hub.validate`, context :129), then `adapter.render(original, {file_key: value})` :437; missing file starts from `_empty_catalog` :643; provenance appended to `<project>/.saropa-translate/provenance/<locale>.jsonl` (`hub/memory/provenance.py`); human values in `protected.jsonl` |
| Identity | `hub/memory/_common.py:19` | `StringId(resource path, key, locale)` |
| Legacy pipeline | `scripts/.shared/i18n/generate_locales.py:1285-1288` | Disabled via `target_paths.unadapted`; saropa_lints layout only; not part of this design |
| Review | `extension/src/screens/tabs/review.ts`, `reviewModel.ts`, `dashboard/js/screens/tabs/review.js`, `hub/translate/preview_store.py:29` | Rows keyed by `StringId`; no format branch found (unverified in full) |
| Repeated ids | `hub/health/fixes.py:31,71` | Already handles one `html_tm` TM serving several catalogs |
| Commit (Finish) | `extension/src/git/finishModel.ts:81 patternMatcher`, `:113 translationPatterns`, `:140 classify`; `autoCommit.ts:203,241,285`; settings `commitAfterReview`/`pushAfterCommit` :498/:523 | One file per language through `{file_tag}`; a capture that is not a language tag is left out, so `de.prov.json` and `integrity_baseline.json` are never offered; `_resources_view` (`projconf.py:536`) sends `source: ""` for `html_tm` |
| Glossary, do-not-translate | `dnt_terms` in the project config (consumers `audit/levels.py:242`, `audit/run.py:253`, `health/catalogs.py:142,233`); glossary in C15 settings, merged `runner.py:235`, injected `:262` | Per project |
| Project steps | `hub/after_run/` (`steps.py`, `runner.py`, `presets.py`); schema `after_run` with `when: after / before / check / manual` | `before` steps run before every translation run a screen starts (`extension/src/inventory.ts:169`); a step runs only after the owner enables it on this PC |

## 2. saropa.com's data model

**Catalogs** (`I\i18n_data\catalogs\<stem>.en.json`, 42 files, 23,328 entries, 19,535 unique keys per the config
audit): flat `{"<12 hex>": "English"}`, sorted, `indent=2`, `ensure_ascii=False` (`setup_arb_translate.py:489`).
Key = `md5(" ".join(text.split()))[:12]` (`I\i18n_extract.py:66-74`). Leaf blocks become one segment with inline
children as `[[a]]...[[/a]]` (up to 26, `serialize_block` :185); attributes `title, aria-label, placeholder, alt,
data-text` and five meta tags (:46-58). Generated stems: `emergency-generated`, `articles-generated`,
`articles-preview`. Emergency strings can hold `{field}` placeholders (`I\i18n_strings.py:39-54`).

**Gap:** carousel strings from `features.json` go into the run's pool but into no catalog file
(`setup_arb_translate.py:530-534`). The tool cannot see them, and its orphan check would list their TM keys.

**TM** (`I\i18n_data\tm\`): per language, not per stem. File names use the tool's own tags (`pt-BR.json`,
`zh-Hans.json`), so no `file_tags` map is needed for the TM (the `html_tm.py:28` docstring example is wrong
for this site; lower case is used only in page URLs).

| File | Shape |
|---|---|
| `<tag>.json` (23 + `en-GB`) | `{key: translation}`; no date, status or English |
| `<tag>.prov.json` | `{key: engine label}` or a list per sentence (`qwen3_8b_local`, `nllb`, `google`, `english`, `manual`, `dictionary`, `cognate`) |
| `<tag>.errors.json`, `<tag>.qwen_skip.json` | MT failure records, site MT only |
| `integrity_baseline.json`, `en-GB.tmp` | stats; stray file |

Read/write: `I\i18n_translate.py` `load_tm` :678, `save_tm` :686 (atomic, sorted, refuses `__TRANSLATE_ME__`),
`save_provenance` :703. `_PROTECTED_PROVS` :95 (qwen, manual, dictionary, cognate) are never re-translated by the
site's `upgrade_to_qwen` :1662; every other label is.

**Pages from TM:** `generate_locale_pages` (`I\i18n_generate.py:901`, no MT) re-parses each English page and applies
TM values (`_apply_translations` :187). A missing key keeps English (:167). A value whose `[[x]]` multiset differs
keeps English and logs a warning (`_same_tokens` :141, :131); this check exists in the code today, so config
audit finding 8 is no longer accurate (not re-tested). Output: `wwwroot/<seg>/...`. Locales published: en-GB plus
those at 0.90 coverage (`I\i18n_audit.py:202`). It rebuilds `en-GB.json` from a US-to-UK dictionary on every run
(:967-970, `I\i18n_engb.py:284`).

**Languages:** `I\i18n_config.py` 13 primary :29 + 10 secondary :45 = 23 MT targets; `en-GB` :68 rule-made.

**Site MT and git:** engines qwen (direct Ollama, `I\i18n_qwen.py`), nllb (vendored, `I\i18n_nllb.py`), google
(`I\i18n_translate.py:576`). Do-not-translate: 18 terms in `I\i18n_config.py:339-365`; `glossary.json` not read.
Every action branches `i18n/<action>-<stamp>` and commits (`_enter_branch` :343, `_git_commit` :234, commit calls
:1178, :1269, :1598, :1635, :1726, :1845, :1936, :2042, :2102), including `--generate`.
`--dry-run` = extract only, writes catalogs, no MT (`action_dry_run` :1665).

**Split of ownership:**

| Stays in saropa.com | Moves to the tool |
|---|---|
| HTML and JSON extraction, hashing, catalog files | Choosing what is missing or stale per language |
| `en-GB` dictionary build (see decision 3) | Translating (engines, ladder, glossary, do-not-translate, context) |
| Page, article, emergency, feed and sitemap generation | Span and placeholder checks before any write |
| Publish, deploy, integrity validator | Review, approved-by-a-person protection, made-by records |
| | Problems, repair, Commit (Finish) of the TM files |

## 3. Design

**3.1 Format.** Use `html_tm` as is; no new adapter. One resource, all catalogs, one TM per language. Do not
configure `key_scan` for this site: `hub/keyscan/html_hash.py` hashes single text nodes, while the site hashes whole
leaf blocks with `[[x]]` markers, so every block key would differ. The catalogs are the site's own extraction
output and are the English.

**3.2 Project settings** (written by Add to Settings, step 4 below, into `project_configs\saropa.com.json`; the name
passes `schema.py:184`):

```json
{
  "schema": "project-config.v1",
  "name": "saropa.com",
  "locales": ["de","es","pt-BR","fr","hi","id","ja","tr","it","ko","zh-Hans","ru","vi",
              "ar","fa","he","ur","pl","th","bn","uk","fil","sw"],
  "resources": [{
    "name": "site",
    "adapter": "html_tm",
    "catalogs": ["scripts/modules/i18n/i18n_data/catalogs/*.en.json"],
    "pattern": "scripts/modules/i18n/i18n_data/tm/{file_tag}.json"
  }],
  "dnt_terms": ["<the 18 from i18n_config.py:339-365>", "Flutter", "Medium", "Isar", "Dart", "Supabase",
                "Mac", "vCard", "Windows", "iPhone", "Bluesky", "pub.dev", "GitHub", "Microsoft",
                "VS Code", "Saropa Lints"],
  "context": {"description": "Saropa's public website: product pages, articles, emergency numbers",
              "audience": "General public"},
  "after_run": [
    {"name": "Refresh Page Texts", "script": "scripts/setup_arb_translate.py",
     "args": ["--dry-run", "--no-git"], "when": "before"},
    {"name": "Build Language Pages", "script": "scripts/setup_arb_translate.py",
     "args": ["--generate", "--no-git"], "when": "after"}
  ]
}
```

`--no-git` does not exist yet (saropa.com change S2). Superseded by section 4: `en-GB` is in the list (decision 1),
the resource has `"catalogs": [glob]`, the do-not-translate list is read from the site's `glossary.json`, and the
steps are an opt-in preset, not part of the first settings.

**3.3 Hub changes** (code in `scripts/.shared/`, nothing in the `scripts/` root; every function commented with why):

| # | File | Change |
|---|---|---|
| H1 | `hub/project_config/detect.py` | Detect the layout: a folder with `catalogs/*.en.json` and a sibling `tm/<tag>.json`, keys all 12-hex. Finds `html_tm` with `catalogs` + `pattern`, so Setup offers it like any other set |
| H2 | `hub/cli/projconf.py` | `_resource_entry` :362 and `add-resource` :842 carry `catalogs`; `_resources_view` :536 sends `catalogs` |
| H3 | `hub/adapters/html_tm.py` | Correct the docstring (TM files use tool tags; catalogs are `*.en.json`); if decision 2 is yes, a function that gives the `.prov.json` change for written keys |
| H4 | `hub/write/commit.py` | Decision 2 only: after the TM write, write the made-by label for the same keys to `<tag>.prov.json` (atomic, same backup and Undo) |
| H5 | `hub/after_run/presets.py` | saropa.com presets for the two steps in 3.2, offered on Setup, enabled by the owner |
| H6 | `extension/src/git/finishModel.ts` | Decision 2 only: offer `<tag>.prov.json` beside its TM file on Commit |
| H7 | `extension/src/checks/types.ts` | `DetectedResource.catalogs` |
| H8 | `extension/src/screens/tabs/languages.ts`, `dashboard/js/screens/tabs/languages.js` | Show this set as "Page texts" with its folder and the number of pages read; Add to Settings works for it |
| H9 | string bundles (extension and dashboard; exact files unverified) | New labels, translation-ready |
| H10 | `CHANGELOG.md` | Added: website page texts |

Tests (focused only): `hub/tests/test_adapters_html_tm.py` (real file shape: sorted, `indent=2`, a `[[a]]` value, a
per-sentence provenance list), a detect test, a projconf test, a `finishModel` test if H6.

**3.4 Screens** (rules from `docs/UI_STYLE_GUIDE.md`: no "catalog", "hub", "key", "locale", "provenance" on screen;
buttons verb-first; every warning with its fix in the same card):

| Screen | What shows | Warning and its fix |
|---|---|---|
| Setup > Languages | "Page texts: 42 pages, 19,535 texts" with the folder; languages by name | "Page texts are older than the pages" -> **Refresh Page Texts** (runs the before step) |
| Setup > Languages, project steps | The two steps, each with Enable | "Language pages not rebuilt since the last translation" -> **Build Language Pages** |
| Translate home | Language table and Translate button as for ARB | "Texts kept in English by the old site tool: 1,029 (Bengali)" -> **Translate 1,029 Texts** |
| Problems | Unused texts in a language file (orphans) | Neutral info, no warning, until S1 lands; the tool never removes them automatically (carousel texts sit there) |
| Review, Commit | Unchanged | none new |

The CLI functions this adds (detect, add-resource with catalogs, the presets, made-by writes) each have the
element above; nothing is CLI-only.

**3.5 saropa.com changes** (each needs the owner's approval of the saropa.com migration; none is made by the tool):

| # | Change |
|---|---|
| S1 | Save the carousel strings as their own catalog (`features-carousel.en.json`) in `_extract` (`setup_arb_translate.py:530-534` or `I\i18n_features.py`) |
| S2 | `--no-git` for `--dry-run` and `--generate`, skipping `_enter_branch`/`_git_commit` (`setup_arb_translate.py:228-391`); fixes the `git add -u` problem for tool-started runs |
| S3 | Retire the site MT: `--translate`, `--full-auto`, `--upgrade*`, `--retry-failed`, `--update-model`, `--qwen-check`, `I\i18n_qwen.py`, `I\i18n_nllb.py`, the Google path. Until then the site's `upgrade_to_qwen` overwrites tool values whose made-by label is `nllb`, `google` or `english` (decision 2 covers this) |
| S4 | `.gitignore` or commit rule for `.saropa-translate/` (the tool's made-by and protection history) |
| S5 | Do-not-translate list single source: the tool's settings; `I\i18n_config.py:339-365` reads or drops it |
| S6 | `CLAUDE.md` and `CHANGELOG.md` there |

## 4. Owner decisions (2026-12-10)

These override the recommendations above where they differ.

1. **The tool owns all translation for saropa.com, British English (en-GB) included.** The site stops rebuilding
   en-GB (a saropa.com change). Detection lists `tm/en-GB.json` as a language like any other.
2. **Texts the site "kept in English" count as untranslated** (Bengali 1,029, Urdu 508, Hindi 490 in the made-by
   files; 577, 4 and 8 of them are in the current catalogs, the rest are unused keys). A run picks them up.
3. **The 15 names (Flutter, Medium, Isar, ...) are do-not-translate**, editable on Setup > Languages ("Names kept
   in English"). The first settings take the site's own list from `i18n_data/glossary.json` (`never_translate.terms`,
   36 names, the 15 included).
4. **Commits go through the tool's Commit tab**; "commit after review" defaults off. Commit offers each
   `tm/<tag>.prov.json` beside its `tm/<tag>.json`.
5. **Two opt-in project steps**: the site's text refresh before a run (`--dry-run --no-git`), its page build after
   (`--generate --no-git`). The tool never publishes or deploys.
6. **Made-by record**: a bare `"saropa_translate"` label is not enough. Every value the tool writes into the TM gets
   an object in `<tag>.prov.json`: `{"by": "saropa_translate", "version": <tool version>, "engine": <engine id>,
   "model": <model name and tag>, "at": <ISO 8601 UTC>, "reviewed": <bool>}`, built from the tool's own per-value
   provenance (no second store). The site's string and per-sentence list records stay as they are and readable. The
   site's upgrade step skips any key whose record has `by == "saropa_translate"` (a saropa.com change).
7. **Not yet**: retiring the site's own MT waits for a German test run, which the owner starts.

## 4a. What the tool does now (implemented 2026-12-10)

| Item | Where |
|---|---|
| H1 detection: `catalogs/*.en.json` with a sibling `tm/`, first key 12-hex; settings get `catalogs` and the site's names | `hub/project_config/detect.py` |
| H2 `catalogs` in resource entries, the resources view, set-source from any page file; page and text counts | `hub/cli/projconf.py` |
| H3 docstring; `made_by_record`, `render_made_by` (site style, untouched records byte-identical), `made_by_edit` | `hub/adapters/html_tm.py` |
| H4 made-by write with every TM write (same run backup, run-end restore, failed-history restore); Approve and its Undo set `reviewed` | `hub/write/commit.py`, `hub/audit/levels.py` |
| Decision 2: an `english` label reads as missing | `hub/audit/levels.py` (`_row`) |
| H5 preset "saropa.com: page texts and language pages" | `hub/after_run/presets.py` |
| H6 Commit lists `tm/{file_tag}.prov.json` | `extension/src/git/finishModel.ts` |
| H7, H8: page texts line in Translation files; "Names kept in English" card | `extension/src/screens/tabs/languages.ts`, `dashboard/js/screens/tabs/languages.js` |

Not done: the "Page texts are older than the pages" warning (no signal short of running the site's extractor; the
before step refreshes them each run instead) and a separate "kept in English" warning on Translate (those texts are
in the Translate button's count). The steps need the site's `--no-git`; an older site stops them with an error.

## 5. Implementation order

1. H3 docstring, H7, H2, H1 with tests (hub only; reads saropa.com, writes nothing there).
2. Add to Settings on Setup > Languages for saropa.com (H8, H9); `audit saropa.com --stdout` to compare entry
   counts with section 2 and a byte-exact render of each TM with no change (plan `agent_checks_on_real_pc.md`
   steps 2-3).
3. Owner approves the saropa.com migration (decisions 1, 4, 7) and allows changes for that project.
4. S1, S2 in saropa.com; H5 presets.
5. Decision 2: H3 made-by function, H4, H6 with tests.
6. A small test run (one language, a few texts) started by the owner with "run it"; check the page build keeps
   every link (`_same_tokens` warnings stay at zero).
7. S3, S5, S4, S6; then the remaining languages, owner-started.
8. Close the matching `bugs/qa_queue/saropa_com_*` reports through the tool once the site's MT and auto-commit are
   gone (autocommit, qwen restarts, do-not-translate, requirements).
