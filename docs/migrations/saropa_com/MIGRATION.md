# saropa.com migration: hub side (prepared, nothing applied)

Status: the hub builds extraction, page build, SEO output, generators, scope and the German test run. Nothing in `D:\src\saropa.com` was edited. This folder holds the one file the owner approves for the site.

## The file

`config.yaml` here is the project config for saropa.com (JSON, valid YAML). It is the registry project's settings plus the new `site` block (pages, locale metadata, switcher labels, scope, coverage bar, `generators` sections). Every value was read statically from the site's `i18n_config.py` and the hub's `sample_*` functions; no site code ran.

- Target path in the site after approval: `.saropa/translate/config.yaml` (the hub's current folder; the older `.saropa-translate/` name is moved by the hub on first use).
- Until the owner approves a copy into the site, the same content can be set in the hub-side settings copy (`%LOCALAPPDATA%\saropa-translate\project_configs\saropa.com.json`); the project file wins when both exist.
- The resource `site` carries `exclude_catalogs: ["articles-generated"]`: a normal hub run skips the 12,823 article segments, as the site's `--pages` default did. The Website tab's Scope card changes it.
- `test_site_migration_config.py` loads this file through the tool's own parsers, so it cannot drift.

## What the hub now does (all through `translate.py site <project> <action>`, each with a Website tab control)

| Duty | Action | Notes |
|---|---|---|
| Extract page texts into the hash-keyed catalogs | `extract [--apply]` | Keys byte-identical to the site (`test_site_keys.py`; equal catalogs on all 22 root pages) |
| Localized pages, lang/dir, canonical, hreflang, switcher, links | `build [--apply] [--update-source]` | 232 real pages (8 languages) matched the site's output |
| 0.90 publish gate | `gate` | A language ships only at the bar; below it the sentence says how far and what to do |
| `sitemap-pages.xml` | `sitemap [--apply]` | hreflang for shipping languages only |
| Emergency, articles, carousel, feed | `generate NAME [--apply]` | See open items |
| Per-catalog scope | `scope [--set STEM]` | Saved to the project's settings through `projconf` |
| German test run | `test_run [--verify --key K]` | Hands over the command; never starts it |

## Order for the owner

1. Approve copying `config.yaml` into the site (or set it hub-side). Allow changes for saropa.com in Projects.
2. Approve `beautifulsoup4` (`bs4`) as a hub dependency. It is already installed for the translation Python; the hub did not install anything. Without it the page walk stops with a message naming the package.
3. Website > Page Texts: preview, then Update Page Texts. The stored catalogs are behind the pages today (`about`, `features`, `news`, `articles-preview`, `articles-generated` differ); this brings them current.
4. Say "run it" for the German test (Website > German Test Run). It plans on the first missing texts of a page; German is at 99 percent on the stored catalogs, so plan it after step 3, on `about`.
5. Check Result judges the memory: each text must exist, differ from English (brand-only excepted), keep its fields and tokens, and not be recorded as kept English.
6. Only then does the site's own retire condition (CHANGELOG line 119) apply; deleting `setup_arb_translate.py` stays the owner's call.

## Open items (not done, with why)

- **Emergency pages are not byte-equal.** The hub localizes the English pages the site already wrote; it does not port the site's 9,651-line renderer. Against `de/emergency-fr`, 222 of 1,181 normalized lines differ (heading ids, header navigation text, country-language labels, title built per language). Owner decision: port the renderer, or keep the site's own emergency generator behind an `after_run` step.
- **Header nav and critical CSS passes.** The site runs `inject_header_nav` and `inject_critical_css` after generation, inside its publish pipeline. Pages built by the hub differ from published ones in exactly those two passes until publish runs; no hub step replaces them (they are the site's publish steps).
- **Publish and deploy** stay in the site's scripts. No `after_run` step is prepared: the old preset's two steps call `setup_arb_translate.py`, which the hub no longer needs for extraction or page build. Which publish script to hook, and its arguments, is the owner's choice (survey D4).
- **Ten stale catalogs** (767 segments) have no page: `celebration-days`, `contact-backup-privacy`, `digital-business-card`, `duplicate-contacts`, `emergency-numbers`, `first-aid`, `import-contacts`, `map-explorer`, `qr-contact-sharing`, `whats-new`. The hub resource glob still reads them, so a run translates them. Add them to `exclude_catalogs`, or delete the files from the site, on the owner's word.
- **en-GB** goes through the gate like every language; the site shipped it unconditionally. If `en-GB.json` holds only the words that differ, it stays under the bar.
- **Curated strings in code** (`locale-prompt.ts` `LOCALIZED_READ_IN`, `section-labels.ts`) stay in the site (survey D8); `SWITCHER_LABELS` moved into this config and is still "pending operator sign-off".
- **Site consumers** still call the old script: `.husky/pre-commit` (reads `audit_snapshot.json`), `.husky/post-checkout`, `scripts/publish.py`, `package.json generate:pages`, two workflows. Replacing them is a site edit after the owner approves.
- Generators carry private copies of a few build helpers (block re-injection, token check, URL anchoring); they can be merged with `build.py`'s helpers later.
