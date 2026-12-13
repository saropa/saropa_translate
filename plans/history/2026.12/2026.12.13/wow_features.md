# Standout features to build next

> **Archived 2026-12-13.** Features 1-7, 9, 11 and 12 built. Feature 8 (overnight runs) waits on ruling O3 and feature 10 on the translation memory (WS12); both are listed as blocked in `plans/README.md`.

**Status (2026-11-30): accepted for build; features 1-7, 9, 11 (button only) and 12 built** in Wave 2
of the extension rebuild (on `main`, with the per-tab visual pass; tested with fakes, no owner
check in VS Code). Open: 8 (overnight runs,
waits on ruling O3), 10 (fix once, fixed everywhere, waits on the translation memory: WS12, D19, D22).
Originally written 2026-11-29 with
[PLAN_extension_ux.md](extension_ux.md) and [docs/UI_STYLE_GUIDE.md](../../../../docs/UI_STYLE_GUIDE.md).
The engine upgrade has its own plan, [PLAN_engine_upgrade.md](engine_upgrade.md); this list
refers to it and does not repeat it.

How to read it: each feature says what the user experiences, why it impresses a new user, what code
it builds on, what it needs (and whether a model runs), its size (small, medium or large; never a time
estimate) and its risks. "Common" means well-known tools already do it, with the source; "sets it
apart" means none of the tools checked does it, as far as the sources show. Claims about other tools
come from their public documentation, checked 2026-11-29; anything not seen on a fetched page is
marked UNVERIFIED.

---

## The five to build first, and why

| Rank | Feature | Why first |
|---|---|---|
| 1 | Instant health check on open | It is the first-run moment. Without it nothing else is seen. It needs no model and most of the code exists |
| 2 | One-click repair of broken placeholders and plurals | Broken placeholders are the owner's top problem (R1). Fixing them without a model, with a before-and-after, is what no other tool does locally |
| 3 | Better-engine notice and one-click upgrade | Owner requirement. Turns the benchmark work into a visible, trustworthy improvement. Designed in PLAN_engine_upgrade.md |
| 4 | Retire old-engine translations, side by side | The command-line half exists. It answers "my app is full of old machine translations" with a safe, reversible path |
| 5 | Live preview of plurals and placeholders | Makes invisible damage visible: each translation shown filled in with real sample values for every plural form the language needs. No model |

Ranks 1, 2 and 5 run no model, so they can ship in the audit-and-reports build the owner already
allowed; 3 and 4 need the owner's model rules (the click is the go-ahead for that run only).

---

## 1. Instant health check on open

**What the user experiences.** They open the Saropa screen and, within seconds and with no setup,
see one ring per language showing clean, warnings, broken and missing, a one-line verdict, and one
button for the most useful next step. When they come back tomorrow, the screen says what changed
since ("4 new broken texts in German").

**Why it impresses.** The answer comes before any question. Most tools need an account, a project
and an upload first; this one reads the files already on disk.

- Common: per-language progress views exist in i18n Ally
  ([source](https://raw.githubusercontent.com/lokalise/i18n-ally/main/src/views/items/ProgressRootItem.ts))
  and hosted dashboards ([Lokalise](https://docs.lokalise.com/en/articles/1458324-dashboard),
  [Transifex](https://help.transifex.com/en/articles/6303953-transifex-dashboard)).
- Sets it apart: offline, zero setup, and the health counts include broken placeholders and plural
  structure, not only "translated or not".

**Builds on.** The project check and its audit file (`hub/audit`), the per-language view
(`hub/report/c5_views.py`), progress history and the animated rings and line chart
(`hub/progress/`, `dashboard/js/progress.js`), project detection (`hub/project_config/detect.py`).

**Needs.** The automatic check rules of the UX plan (section 4A), incremental rechecks for large
projects, the change-since-last-time line. No model. **Size: medium.**

**Risks.** A slow first check on a large project feels broken (mitigated by skeleton rows and done of
total per language). False positives on day one cost trust (mitigated by "It's fine" and the keep-in-
English list, feature 7).

## 2. One-click repair of broken placeholders and plurals

**What the user experiences.** In Problems, a broken row shows the translation with the damaged part
highlighted and a proposed fix beside it: the lost `{count}` put back, a renamed `{name}` restored, a
plural form the language needs added from the existing forms. **Fix** writes it; **Fix All 62 With a
Safe Fix** does the whole group after one inline confirmation, with a backup.

**Why it impresses.** The tool does not only complain; it repairs the most common damage itself,
without a model and without touching the meaning.

- Common: suggested corrections for QA issues with one click exist in Tolgee
  ([source](https://docs.tolgee.io/platform/translation_process/qa_checks)); Weblate has automatic
  fixups for some checks ([source](https://docs.weblate.org/en/latest/user/checks.html)).
- Sets it apart: repairs of ICU plural and select structure and placeholder renames done locally,
  re-checked by the same validators before writing. No source shows another tool repairing plural
  structure.

**Builds on.** The placeholder model and its parser, pairing and renderer (`hub/spans/parser.py`,
`pairing.py`, `render.py`, `icu.py`), the plural rules (`hub/validate/cldr_plurals.py`), the
validators (`hub/validate/`), the single safe write path with backups (`set`, `commit_value`).

**Needs.** New repair code: only repairs that are mechanical and provable (restore a placeholder name
that the pairing maps one to one; restore a lost placeholder where the English and translation align
unambiguously; add a missing plural form by copying the "other" form and marking it for review). Every
repair is re-validated before it is offered. No model. **Size: medium.**

**Risks.** A "fix" that is wrong in meaning (a placeholder put in the wrong place). Mitigated by
offering only unambiguous cases, showing before and after, marking copied plural forms for review, and
the measured false-positive history of the checker (`plans/history/2026.11/2026.11.29/`).

## 3. Better-engine notice and one-click upgrade

**What the user experiences.** Setup > Engines says, unprompted, "A better model is available", with
measured evidence from this PC, the download size and whether it fits the graphics card. One click
downloads it with a progress bar, switches the default and offers to redo texts made by the old model;
going back is one click.

**Why it impresses.** The tool keeps itself current and proves why, with numbers from the user's own
PC rather than vendor claims.

- Sets it apart: the hosted tools choose their machine translation engine on their side; none of the
  sources checked offers a local model upgrade with measured evidence.

**Builds on, needs, size and risks:** [PLAN_engine_upgrade.md](engine_upgrade.md). A model
download runs only on the click. **Size: medium** (UX side; the engine plan sizes its own parts).

## 4. Retire old-engine translations, side by side

**What the user experiences.** Review has a chip, **Made by an old engine (1,240)**. The user selects
a language and clicks **Redo 240 Texts**. Each old text stays in the app until its replacement passes
every check; afterward each row shows old and new side by side with **Keep New** and **Restore Old**.

**Why it impresses.** It answers a real fear ("my translations came from a bad old tool") with a path
that cannot make things worse.

- Common: Weblate marks strings whose source changed as needing a rewrite
  ([source](https://docs.weblate.org/en/latest/workflows.html)); Crowdin's pre-translation can skip
  approved strings ([source](https://support.crowdin.com/pre-translation/)).
- Sets it apart: selection by **which engine made the text**, including the old local caches, and a
  keep-the-old-until-the-new-passes rule. None of the sources shows engine-based selection.

**Builds on.** The redo commands (`translate.py redo find`, `preview`, `run`, `review`, `keep`,
`restore`, `attention`, `dismiss`; `hub/redo/`), the partly built Review list in the extension
(`docs/SIDEBAR_UNWIRED_FUNCTIONS.md`), the translation run and its checks.

**Needs.** The Review list connected; translation runs turned on by the owner. A model runs on the
Redo click only. **Size: medium.**

**Risks.** Old records that say only "qwen" cannot tell Qwen 2.5 from Qwen 3 (`hub/redo/oldcache.py`),
so they are shown as "Qwen, version unknown" and never selected silently. A redo writes into the
project, so it needs that project's write approval.

## 5. Live preview of plurals and placeholders

**What the user experiences.** Clicking any translation shows it filled in with sample values, once
per plural form the language uses: Arabic shows zero, one, two, few, many and other, each rendered
("3 Kontakte", "1 Kontakt"). A missing or wrong form is red. Editing the text updates the preview as
they type.

**Why it impresses.** Damage that is invisible in a file becomes obvious in one glance, in languages
the user cannot read.

- Common: plural form editors exist in hosted tools (Lokalise, Crowdin: UNVERIFIED, not seen on a
  fetched page).
- Sets it apart: inside VS Code, offline, driven by the language's real plural rules, and joined to the
  checker so a bad form is flagged while typing.

**Builds on.** `hub/spans/render.py`, `hub/spans/icu.py`, `hub/validate/cldr_plurals.py`, the
validators, the Problems and Review lists.

**Needs.** A preview panel in the row's expanded view and a small render call per edit. No model.
**Size: small to medium.**

**Risks.** Sample values that read oddly in some languages (for example decimals); mitigated by using
the plural rule's own example numbers.

---

## The rest of the backlog, ranked

### 6. Release readiness and commit guard

**Experience.** Reports always shows "Ready to release" or a short list of blockers. One button adds a
check that stops a commit when it would ship broken or missing text. **Impresses** because the tool
becomes part of the release habit. Common in part: CI-style checks exist for hosted tools (UNVERIFIED).
**Builds on** `catalog_check` (`--staged`, `--fail-on-missing`, known-problems list). No model.
**Size: small.** **Risks:** a commit guard is a project change; needs the project's approval and a
clear way to remove it.

### 7. "Always keep in English" learning

**Experience.** On a "left in English" warning such as "Fahrenheit", one click marks the word as
always English; every matching warning in every language disappears, and the word joins the project's
keep-in-English list. **Impresses** because false alarms vanish in bulk instead of one by one. Sets it
apart in part: Weblate lets checks be ignored by flag ([source](https://docs.weblate.org/en/latest/user/checks.html)).
**Builds on** the project's `dnt_terms` and `english_only` settings and the leftover check. No model.
**Size: small.** **Risks:** hiding a real untranslated word; the list stays visible on Setup > Project.

### 8. Overnight translation with a morning summary

**Experience.** The user ticks "translate overnight"; in the morning a summary says what was
translated, what was held back and what to review, and the run paused by itself whenever a game or
another program needed the graphics card. **Impresses** because a local GPU does real work while
nobody watches, without getting in the way. Sets it apart: hosted tools run in the cloud. **Builds
on** the background helper, its job queue and its Windows idle, fullscreen and graphics signals
(`daemon`), the job controls. Model: yes, from a job the owner scheduled. **Size: large.** **Risks:**
the PC sleeping, other GPU programs, owner rules on scheduled runs (D1).

### 9. Hover in code

**Experience.** Hovering over a text's ID in Dart or TypeScript shows its English and every language,
with any problem marked and a link to fix it. **Impresses** because translations meet the code where
the developer works. Common: i18n Ally does inline annotations and hovers
([source](https://github.com/lokalise/i18n-ally)). **Builds on** the key scan's source lexer
(`hub/keyscan/`). No model. **Size: medium.** **Risks:** performance in large files; must not slow
typing.

### 10. Fix once, fixed everywhere

**Experience.** Correcting a translation offers to apply the same correction to the same English text
in the user's other projects. **Impresses** owners of several apps. Common: translation memory is
standard in hosted tools (Lokalise, Crowdin, Transifex). **Builds on** the planned translation memory
(R7, WS12), the redo journal and the write path. No model. **Size: large.** **Risks:** the same
English can need different translations in different apps; offer, never apply silently; other
projects need their own approval.

### 11. Meaning check

**Experience.** On request, the tool checks whether each translation still means what the English
says, and flags drift with a short reason. **Impresses** because it catches wrong meaning, not only
broken format. Common in part: AI checks are appearing in hosted tools (UNVERIFIED). **Builds on**
`semantic_check`. Model: yes, on its own click. **Size: medium.** **Risks:** false alarms; measured
precision does not exist yet.

### 12. README progress table

**Experience.** One click keeps a per-language progress table in the project's README up to date.
**Impresses** open-source projects. Common: translation status badges are offered by hosted tools
(UNVERIFIED). **Builds on** `coverage_report --readme`, which needs a project form of the command.
No model. **Size: small.** **Risks:** a project write; preview first.

---

## Sources

- i18n Ally: https://github.com/lokalise/i18n-ally ,
  https://raw.githubusercontent.com/lokalise/i18n-ally/main/src/views/items/ProgressRootItem.ts
- Lokalise dashboard: https://docs.lokalise.com/en/articles/1458324-dashboard
- Transifex dashboard: https://help.transifex.com/en/articles/6303953-transifex-dashboard
- Tolgee QA checks: https://docs.tolgee.io/platform/translation_process/qa_checks
- Weblate workflows and checks: https://docs.weblate.org/en/latest/workflows.html ,
  https://docs.weblate.org/en/latest/user/checks.html
- Crowdin pre-translation: https://support.crowdin.com/pre-translation/
