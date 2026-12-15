# BUG: "Check site" fails with a raw error on an app project that has no `site` block

**Status: Closed**

Created: 2026-12-15
Area: Tooling
File: `scripts/.shared/hub/site/config.py` (line 245), `scripts/.shared/hub/cli/site.py` (lines 99-101)
Locales: all
Severity: Medium

---

## Summary

In the contacts project (a mobile app, no website), the Translate > Website check runs `site <folder> status --json` and fails with: "The project's settings have no usable site block: site: the project config has no site block. Open the project's config.yaml, fix the entries named here, then try again." The error names no field to add, and a `site` block cannot be written for a project that has no website pages. The extension should either skip the check for a project with no `site` block or offer a scaffold.

Log: `d:\src\contacts\reports\20261215\20261215_094817_contacts.log`

---

## Attribution Evidence

```bash
grep -rn "has no site block" scripts/.shared/hub/site/config.py
# scripts/.shared/hub/site/config.py:245:        raise SiteConfigError(["site: the project config has no site block"])
grep -rn "site_cli.error.site_config" scripts/.shared/hub
# scripts/.shared/hub/cli/site.py:101  and  scripts/.shared/hub/l10n/locales/en/site_cli.json:18 (the sentence)
grep -rn '"site", folder' extension/src
# extension/src/checks/kinds/site.ts:106  ctx.cli(["site", folder, "status", "--json"])
```

---

## Reproducer

Project: `D:\src\contacts`, config `.saropa-translate/config.yaml` (schema `project-config.v1`), keys `schema, name, locales, resources, varieties, locale_lists, after_run`, no `site`.

1. Open Translate > Website (or run the check). `extension/src/checks/kinds/site.ts:106` runs `site <folder> status --json`.
2. `cli/site.py:_load` (line 99) calls `site_config.from_project(config.extra)`.
3. `config.py:244-245` raises `SiteConfigError(["site: the project config has no site block"])` because `"site"` is not in `extra`.
4. `cli/site.py:101` wraps it in the sentence from `site_cli.json:18`.

---

## Root Cause

- Error is emitted by `scripts/.shared/hub/site/config.py:245`, worded at `scripts/.shared/hub/l10n/locales/en/site_cli.json:18`.
- The `site` block is optional in the project schema: `scripts/.shared/hub/project_config/schema.py:173-175` lists `site` as a reserved key carried in `extra` only when present. Nothing in the loader requires it, so the config is valid.
- The `site` command is built for a website project (`cli/site.py:1`, "a website's page texts and pages ... saropa.com migration"). `parse` requires `site_base`, `catalog_dir`, `tm_dir` and a non-empty `pages` (`config.py:171-187`). An app project has none of these, so no valid block exists for it.
- The extension requests the check without first knowing whether the project has a `site` block (`extension/src/checks/kinds/site.ts:106`).
- Which code wrote the config without a `site` block: not determined. Only the loader (`schema.py:649`) was read. Nothing found so far shows a writer that adds `site`; the sample website config is `docs/migrations/saropa_com/config.yaml`.

---

## Suggested Fix

Preferred: the "no site block" case is a normal state, not a failure. `from_project` (or `_load` in `cli/site.py`) reports "this project has no website" as a distinct result, and `site.ts` shows the Website tab as not applicable. If a scaffold is offered, it must ask for `site_base`, `catalog_dir`, `tm_dir` and `pages`, because none can be inferred. Whichever is chosen, the error must name the exact fields (`site.site_base`, `site.catalog_dir`, `site.tm_dir`, `site.pages`) instead of only "no site block".

---

## Changes Made

- `scripts/.shared/hub/site/config.py`: `has_site()` and `REQUIRED_FIELDS`; the missing-block error now names `site.site_base`, `site.catalog_dir`, `site.tm_dir`, `site.pages`.
- `scripts/.shared/hub/cli/site.py`: no `site` block with action `status` answers `status: not_applicable` plus a message, exit 0; any other action is refused (exit 2) with the fields and where to add them.
- `scripts/.shared/hub/l10n/locales/en/site_cli.json`: `site_cli.not_applicable`, `site_cli.error.no_site`.
- `extension/src/checks/kinds/site.ts`: reads `not_applicable`, skips the scope read, returns `notApplicable`.
- `extension/src/screens/tabs/website.ts` and `dashboard/js/screens/tabs/website.js`: read state `not_applicable`; the tab shows the sentence as neutral information (no marker, no Check Again, no website cards, no Allow Changes).

---

## Tests Added

- `scripts/.shared/hub/tests/test_site_cli.py` (`NoSiteBlockTests`): status is `not_applicable` with exit 0 and no error; another action is refused naming the four fields.
- `extension/test/unit/website.test.ts`: the check skips the scope read and keeps the sentence; the tab state and the screen show neutral information.

---

## Commits

See `git log` for the commit titled `fix: a project with no site block reports the Website check as not applicable`.

---

## Environment

- Consumer project and target path: contacts, `D:\src\contacts`
