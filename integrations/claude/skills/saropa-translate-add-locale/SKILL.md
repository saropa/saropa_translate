---
name: saropa-translate-add-locale
description: Add a language to a project managed by Saropa Translate and get it translated. Use when the user asks to support a new language or English variant (en-GB, en-AU, en-NZ, en-IE, en-CA) in a project.
---

# Add a language with Saropa Translate

US English is the source. Every other language, other English variants included, is a target.

## Steps

1. `hub_status`: the project must be registered; writes need it `editable` (approved by the owner).
2. `get_view` with `name: "config"`: the project's current locales and the shared language list.
   Adding a locale is a settings change the user makes on the Configuration page or with
   `translate.py settings set`; say exactly which setting to change. (No tool changes settings.)
3. English variants (en-GB, en-AU, en-NZ, en-IE, en-CA) need no model: `preview_variants`, then
   `make_variants` when the user agrees. They are made from US English by spelling rules.
4. Any other language: `estimate_run` for the project and the new locale, tell the user the
   estimate, then `start_translation_job` when they want it. Follow it with `jobs_status`.
5. After the job, `audit_project` and `list_findings` for the new locale, and report what is left.

Never create or edit a translation file by hand.
