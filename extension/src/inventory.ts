/*
 * The function inventory of the three screens (owner rule R34: every command-line function is
 * reachable from the UI). One row per function of scripts/translate.py, scripts/build.py and
 * scripts/publish.py, taken from Appendix A of plans/history/2026.12/2026.12.13/extension_ux.md.
 *
 * Pure data, no vscode import. A screen's ControlSpec.fn (screens/tab.ts) is an id from here.
 * test/unit/inventory.test.ts keeps it in step with the two Python entry scripts, so a new command
 * cannot be added without a row, and a row cannot claim a screen that does not offer it.
 *
 * Ids: the command name, then a dot and its action or option when it has several ("levels.approve",
 * "catalog_check.init_baseline"); "build." and the mode for scripts/build.py, "publish." and the mode for
 * scripts/publish.py. Dashes become "_".
 *
 * Flags that only narrow a command are not rows of their own; they are pinned by the controller tests of
 * the tab that passes them (variants --locale and manifest --arb-dir/--template: translate.controller.test.ts).
 */

/** The screen tabs (the same ids as TabId in screens/protocol.ts). */
// W9: no "overview": its functions moved to Translate, Problems, Languages and Reports (rows below).
// "logs" offers no command-line function: it reads the run logs the other tabs' runs write.
export const INVENTORY_TABS = ["engines", "languages", "after", "settings", "projects", "problems", "issues", "reports", "activity",
  "translate", "review", "finish", "benchmark", "logs", "website", "translators", "helper", "projectSettings", "status"] as const;
export type InventoryTab = (typeof INVENTORY_TABS)[number];

/**
 * How the user reaches a function:
 *   control    a button or another control on its tab runs it;
 *   auto       it runs by itself (a check on opening, a list that fills itself), or `by` names what
 *              runs it or shows its answer;
 *   missing    no screen offers it: a known gap, pinned by the test so the list only shrinks;
 *   none       no control by design (see the note);
 *   unoffered  deliberately not offered (owner rule);
 *   blocked    waits on an owner ruling.
 */
export type Reach = "control" | "auto" | "missing" | "none" | "unoffered" | "blocked";

/**
 * One command-line flag a screen passes (flag-level pinning, owner rule R34). The audit of command
 * flags found flags no control reached; each one closed is named here with the source file under src/
 * that builds it, and test/unit/inventory.test.ts checks that the command really has the flag and that
 * the file really passes it. A flag cannot be listed without a control that sends it.
 */
export interface InventoryFlag {
  /** The flag as the command line spells it, such as "--limit". */
  flag: string;
  /** The source file under src/ that puts it on the command line. */
  by: string;
}

/** One command-line function. */
export interface InventoryEntry {
  id: string;
  /** The tab it belongs to; null when no tab shows it. */
  tab: InventoryTab | null;
  /** Other tabs that offer it too (each of them declares a control for it). */
  also?: readonly InventoryTab[];
  reach: Reach;
  /** Shown only with the "Show tool developer functions" option. */
  dev?: true;
  /**
   * For an `auto` row no tab declares: the row whose control covers it, or the source file under src/
   * that runs it.
   */
  by?: string;
  /** Why there is no control, or what holds it back. */
  note?: string;
  /** The optional flags a screen passes for this function (see InventoryFlag). */
  flags?: readonly InventoryFlag[];
}

/** Short constructors, so each row below stays one line. */
type Extra = Omit<InventoryEntry, "id" | "tab" | "reach">;
const control = (id: string, tab: InventoryTab, extra: Extra = {}): InventoryEntry =>
  ({ id, tab, reach: "control", ...extra });
const auto = (id: string, tab: InventoryTab | null, extra: Extra = {}): InventoryEntry =>
  ({ id, tab, reach: "auto", ...extra });
const without = (id: string, tab: InventoryTab | null, reach: "missing" | "none" | "unoffered" | "blocked", note: string,
                 extra: Extra = {}): InventoryEntry => ({ id, tab, reach, note, ...extra });

const NLLB_RULE = "no new NLLB runs (owner rule)";

export const INVENTORY: readonly InventoryEntry[] = [
  // ---- The project check and progress (W9: Overview merged into the Translate home) ----
  // The home's language table and Progress over time.
  auto("health", "translate"),
  auto("audit", "translate", { by: "health" }),
  auto("status", "translate", { by: "projects.list" }),
  auto("status.progress", "status"),
  auto("projects.status", "status"),
  // The project settings notes are drawn on Setup > Languages, beside the list and the files they are about.
  auto("doctor", "languages"),
  // Check Every Project is a card on Reports, for everyone.
  auto("scan", "reports", { by: "scan.all" }),
  control("scan.all", "reports"),
  auto("coverage_report.show", "translate", { by: "health" }),
  auto("catalog_check.check", "translate", { by: "health" }),
  without("projects.add", "translate", "none", "runs by itself on the first check; writes the tool's data folder only"),
  // Opens the live report from the Check section's overflow menu (Reports' section).
  control("daemon.open", "reports"),

  // ---- Audit > Problems ----
  auto("findings.list", "problems", { by: "health" }),
  auto("keyscan.scan", "problems", { by: "health" }),
  control("keyscan.remove", "problems"),
  auto("verify_locales", "problems", { by: "health" }),
  auto("check_locale_garbage", "problems", { by: "health" }),
  auto("bad_translations.check", "problems"),
  control("bad_translations.purge", "problems"),
  // Check Meaning with Model moved to For Translators with the other hand tools.
  control("semantic_check", "translators"),
  control("catalog_check.init_baseline", "problems"),
  // Runs after a fix, so the known list drops what was fixed.
  auto("catalog_check.shrink_baseline", "problems", { by: "screens/tabs/problemsModel.ts" }),
  // Review's Keep As Is (WS27) sends set --keep-as-is of the same text.
  control("set.value", "problems", { also: ["review", "translators"], flags: [{ flag: "--keep-as-is", by: "screens/tabs/reviewModel.ts" }] }),
  control("set.remove", "problems"),
  control("set.accept_finding", "problems", { also: ["translators"] }),
  control("set.unaccept_finding", "problems", { also: ["translators"] }),
  // Accept as Is on a held row: writes the run's held answer (set --accept-held), one click with Undo.
  control("set.accept_held", "problems"),
  // The short-label warnings: one, or the whole group, and the undo.
  control("findings.accept", "problems"),
  control("findings.unaccept", "problems"),
  // W9: the Repairs needed card (from Overview) previews the safe fixes of every broken language on Problems.
  auto("repair.preview", "problems"),
  // Bug 29: Revert to English is `repair --revert-script --apply` (wrong-script translations back to English in one
  // run, one backup, Undo), so it is a flag of the same function. Repeated or runaway texts no rule can collapse use
  // `--revert-repeats` (the same run, from the same row action and from Fix N Problems).
  control("repair.apply", "problems", { flags: [{ flag: "--revert-script", by: "screens/tabs/problemsModel.ts" },
    { flag: "--revert-repeats", by: "screens/tabs/problemsModel.ts" }] }),
  // Doubled Flutter plural forms: the preview runs with the repairs check, the card's button applies it.
  auto("plural_forms.preview", "problems", { by: "checks/kinds/repairs.ts" }),
  control("plural_forms.apply", "problems"),
  // Remove Duplicate Texts: a skipped language's row on Translate, and the Repairs needed card on Problems.
  control("duplicate_keys", "translate", { also: ["problems"] }),
  // Format Files: the check and format pass of the JSON language files by hand, in the translation files part of Setup > Languages (also with the setting off; Undo in the part).
  control("format_json", "languages"),
  // Clean Up Old Backups, on the Backups card of Setup > Settings; the same pass runs by itself after each backup.
  control("backups", "settings", { flags: [{ flag: "--apply", by: "screens/tabs/settingsBackups.ts" },
    { flag: "--keep-run", by: "screens/tabs/settingsBackups.ts" }] }),
  // Resolve Conflict: a language file left with git conflict markers, in its own card on Problems (preview in the card) and on a skipped language's row on Translate.
  control("resolve_conflict", "problems", { also: ["translate"] }),
  // Texts a stopped run left unsaved: the status reads itself; each fix is a button on the Translate home's card.
  auto("holding", "translate"),
  // The readiness line above the Translate button: read only, proves each link of the Translate path without translating.
  auto("readiness", "translate"),
  control("holding.write", "translate"),
  control("holding.set_aside", "translate"),
  // The live preview under an edit field asks this long-running process.
  auto("render.serve", "problems", { also: ["review"], by: "services/render.ts" }),
  // The hover in source files asks this one; it has no tab.
  auto("lookup.serve", null, { by: "services/lookup.ts" }),

  // ---- Audit > Issues: the tool's own record of the project's issues ----
  // The list reads itself after every project check; selecting an issue reads its history.
  auto("issues.list", "issues"),
  // Update Issue List: the fix when the project check could not update the record.
  control("issues.sync", "issues"),
  control("issues.add", "issues"),
  control("issues.note", "issues"),
  // Mark Fixed, hand-made issues only (the tool closes the rest by itself).
  control("issues.close", "issues"),
  // Ignore and Stop Ignoring: a known, accepted issue leaves the open count but stays on the list.
  control("issues.ignore", "issues"),
  control("issues.unignore", "issues"),
  // Undo on the line of Mark Fixed or Ignore: takes back that status change while it is still the newest.
  control("issues.undo", "issues"),
  control("issues.fix", "issues"),
  // Fix All Mechanical Issues: the same fixes as one previewed change.
  control("issues.fix_all", "issues", { also: ["problems"] }),
  // The tool's own bug reports sit on the Issues tab's developer card (owner ruling), developer only.
  control("findings.qa", "issues", { dev: true }),
  control("findings.qa_close", "issues", { dev: true }),

  // ---- Audit > Reports ----
  // W9: a language row of the Translate home exports that one language (Overview's row action).
  control("report", "reports", { also: ["translate"] }),
  control("report.all", "reports"),
  // The optional pages and the page language of Export Report (flags pinned one row each).
  control("report.levels", "reports"),
  control("report.profile", "reports"),
  control("report.setup", "reports"),
  control("report.page_locale", "reports"),
  // The jobs file is written only by the background helper, which no screen can start yet.
  without("report.jobs", "reports", "blocked", "waits on the background-run ruling (O3: D1, D24, D27)"),
  // UI plan 9.6 (work item 18): the project's own steps after a translation run, on Setup > After Translating. run-auto is started by services/afterRunAuto.ts when a translation run ends, and
  // with --when before before every translation run a screen starts (Translate, a regional write, a Review redo; 18b).
  // interpreters is read by the after_run check;
  // python is each script card's Python list.
  control("after_run", "after", { note: "a step runs only after the owner's click or opt-in" }),
  // ---- Translate > Website: a website project's page texts, pages, sitemap, generators, scope and German test run ----
  // The status document (files, languages, publish gate) and the scope read fill the tab by themselves (checks/kinds/site.ts).
  auto("site.status", "website", { by: "checks/kinds/site.ts" }),
  // The gate is part of the status document: the Languages card draws it, and each language below the bar carries its fix.
  auto("site.gate", "website", { by: "site.status" }),
  // Update Page Texts: a preview first, then --apply behind the card's question; the files it wrote are listed.
  control("site.extract", "website", { note: "writes only with --apply, after the card's question; Git undoes it" }),
  control("site.build", "website", { note: "writes only with --apply (and --update-source from its checkbox), after the card's question" }),
  control("site.sitemap", "website"),
  // One control, four generators (emergency, articles, carousel, feed), each with a preview and a write.
  control("site.generate", "website"),
  // The switch per translation file: which files a translation run skips (saved to the project's settings).
  control("site.scope", "website", { note: "the one writer of the choice is projconf; empty value clears it" }),
  // The German test run: the plan and its command, and the check of its result. It never starts the run: the run is
  // run.real behind the Run German Test button's own question.
  control("site.test_run", "website", { note: "plans and judges; never starts a translation (the run is the confirm click)" }),
  control("coverage_report.readme", "reports"),
  // The README card and its confirmation bar show the preview (--readme --preview) before anything is written.
  auto("coverage_report.preview", "reports", { by: "checks/kinds/reports.ts" }),
  // Check Before Every Commit moved to Translate > Finish (UI plan 9.1, work item 14: it is about committing).
  control("catalog_check.staged", "finish"),
  // The release check's rules, ticked in "Release check rules".
  control("catalog_check.fail_on", "reports"),
  control("catalog_check.fail_on_missing", "reports"),
  control("catalog_check.fail_on_orphans", "reports"),
  auto("guard.status", "finish"),
  control("guard.install", "finish"),
  control("guard.remove", "finish"),
  // Runs on start (extension.ts refreshCommitCheck): rewrites an out-of-date check script where the check is installed.
  auto("guard.refresh", "finish"),
  // Check Before Every Merge is the same guard functions with --target merge (a target only narrows the command, so it
  // has no rows of its own): its Add and Remove buttons sit in the commit check's card, and the controller test pins
  // the arguments it sends (finish.controller.test.ts).
  // Project Checks (gates.v1): a closed fold on Finish. Run reads files only; Accept Current Counts is the fix action
  // of a failed gate and writes the tool's own folder of the project.
  control("gates.run", "finish"),
  control("gates.accept", "finish"),

  // ---- Run > Translate ----
  control("run.dry_run", "translate"),
  // Translate's run card narrows one run by the ticked texts of the preview (--key). The small batch and the
  // model for one run left Translate (UI plan 4.8): the run uses the one model setting of Setup > Engine.
  // Audit > Problems sends one held text once more (Translate Again: --resource and --key for exactly that text).
  // Compare Models with "This project's texts" (owner ruling: preview only) runs --preview on the first --limit
  // texts with each ticked --model, then --accept-preview writes one result with a backup for the shared Undo.
  control("run.real", "translate", { also: ["problems", "benchmark", "website", "activity"], note: "a real run: only the user's click gives the go-ahead",
    flags: [{ flag: "--key", by: "screens/tabs/translate.ts" },
      { flag: "--preview", by: "screens/tabs/benchmarkTrial.ts" },
      { flag: "--accept-preview", by: "screens/tabs/benchmarkTrial.ts" },
      { flag: "--limit", by: "screens/tabs/benchmarkTrial.ts" },
      { flag: "--model", by: "screens/tabs/benchmarkTrial.ts" },
      // Translate Again names the held text's language file, so the same ID in another file stays out of the run.
      { flag: "--resource", by: "screens/tabs/problemsModel.ts" },
      // The run bar's Pause and Pause After This Language buttons (every screen that starts a translation run,
      // and both commands): the run service names the file and writes what it asks for into it.
      { flag: "--pause-file", by: "screens/runService.ts" }] }),
  // Regional English and (WS27) the regional versions of other languages: one tick per language sends
  // variants --locale for the ticked ones; the regional fixes send --remake-adapted and --adopt-unknown for one
  // version, and Adapt with the Model --adapt with --language per language whose adapt switch is on.
  // --auto is sent by services/rulesAuto.ts, which writes the rule-made versions by itself.
  control("variants", "translate", { flags: [{ flag: "--auto", by: "services/rulesAuto.ts" },
    { flag: "--adapt", by: "screens/tabs/translateVarieties.ts" },
    { flag: "--language", by: "screens/tabs/translateVarieties.ts" }, { flag: "--remake-adapted", by: "screens/tabs/translateVarieties.ts" },
    { flag: "--adopt-unknown", by: "screens/tabs/translateVarieties.ts" }] }),
  // WS27 Design 8a: the Regional differences card fills itself from the tab's check; Show more reads the next page.
  auto("variety_preview", "translate"),
  auto("manifest.check", "translate"),
  auto("manifest.dry_run", "translate"),
  // The list's "Choose the files by hand" part sends manifest --arb-dir and --template.
  control("manifest.write", "translate"),
  // Start and Stop on Setup > Settings > Background and idle runs (UI plan 4.3, item 6b; item 8 removed the
  // Translate screen's copy of the card); the click builds `daemon serve --no-browser` only. The owner go-ahead
  // is never set by it. The same section's idle-runs card starts the helper again from its fix (plan 9.2, item 17).
  control("daemon.serve", "helper"),
  control("daemon.stop", "helper"),

  // ---- Run > Review ----
  // UI plan 9.9: Review reads it with --made-by (who made each text, from the language's history file);
  // the flag is pinned by review.model.test.ts, as flags of a list that fills itself are.
  auto("levels.list", "review"),
  auto("levels.detect", "review"),
  control("levels.detect_apply", "review"),
  control("levels.queue", "review", { also: ["problems"] }),
  control("levels.clear", "review"),
  control("levels.approve", "review"),
  // The Undo line Approve offers: its level changes and the newer-check findings it accepted, by action id.
  control("levels.undo", "review"),
  // C12 point 3 (owner ruling 2026-12-13): the row menu's Reject Meaning clears the value and records why.
  control("levels.reject", "review"),
  // C12 points 1-2: the setting "Always remove broken translations" carried out after each project check that found
  // broken text (services/alwaysRemoveBroken.ts, only while project-check.v1 removals.auto_ready).
  auto("levels.remove_broken", null, { by: "services/alwaysRemoveBroken.ts" }),
  // The same ledger reaches Problems through the project check (project-check.v1 removals), so no screen runs it.
  without("levels.removals", "problems", "none", "the project check carries the same list (removals), shown on Problems' Removed translations card"),
  control("levels.block", "review"),
  control("levels.unblock", "review"),
  // The "Fails a newer check" group fills itself; "Narrow the list" sets its --since and --check, and the
  // --has-finding and --source-changed filters of the approved and locked groups. --locale and --resource
  // are not offered.
  auto("levels.preview", "review"),
  control("levels.since", "review"),
  control("levels.check", "review"),
  control("levels.has_finding", "review"),
  control("levels.source_changed", "review"),
  // The Projects picker: the list, preview and level changes then run with --all-projects. Shown to
  // everyone; its writes still ask first and go through each project's own Allow Changes gate.
  control("levels.all_projects", "review"),
  auto("redo.find", "review", { by: "redo.attention" }),
  auto("redo.attention", "review"),
  // Read only, so it runs by itself and warns when the old generator would undo texts.
  auto("redo.check", "review"),
  // "Made by" (the old model) and "Old text found in" (the source) narrow the chosen texts. The redo's model is
  // the one setting of Setup > Engine (UI plan 4.8, item 16), so Review no longer passes --model.
  control("redo.preview", "review", { flags: [
    { flag: "--old-model", by: "screens/tabs/reviewModel.ts" }, { flag: "--source", by: "screens/tabs/reviewModel.ts" }] }),
  control("redo.run", "review", { note: "a real run: only the user's click gives the go-ahead",
    flags: [{ flag: "--old-model", by: "screens/tabs/reviewModel.ts" },
      { flag: "--source", by: "screens/tabs/reviewModel.ts" },
      // W5: a redo is a translation run on screen. The run bar's and the sidebar row's Pause write the pause file
      // the run service names; the click's start time lets Resume (the same args) skip the texts already redone.
      { flag: "--pause-file", by: "screens/runService.ts" },
      { flag: "--started-at", by: "screens/tabs/reviewModel.ts" }] }),
  // The Earlier Redos card reads by itself when opened or filtered: one redo or all, and one decision.
  control("redo.review", "review", { flags: [{ flag: "--run", by: "screens/tabs/reviewModel.ts" },
    { flag: "--all", by: "screens/tabs/reviewModel.ts" }, { flag: "--decision", by: "screens/tabs/reviewModel.ts" }] }),
  control("redo.keep", "review"),
  control("redo.restore", "review"),
  control("redo.dismiss", "review"),
  // Review's Import Corrections; Problems offers the same import on its export result line (plan 4.7a R-P10).
  // --accept-english: Problems' Accept as Translated on an import's rows that only match the English.
  // --run-id: Problems names the backup run before the write, so a Stop part-way can still be undone.
  control("import_overrides", "review", { also: ["problems", "status"], flags: [{ flag: "--accept-english", by: "screens/tabs/reviewModel.ts" },
    { flag: "--run-id", by: "screens/tabs/reviewModel.ts" }] }),
  // Problems' Export for AI: every problem, the shown ones or the ticked ones, in one file (read only, R-P1 to R-P3).
  control("problems_export", "problems"),
  // The Failed translations card: the report for an AI is made by itself after every check. `by` names the check kind
  // that runs it, so the inventory test can see that something does (it was missing: "nothing runs it").
  auto("failed_report", "problems", { by: "checks/kinds/failed.ts" }),
  // Status' Export for AI: every open text in one file, which the AI fills in and Import Filled File reads back.
  control("failed_report.export", "status", { flags: [{ flag: "--export", by: "screens/tabs/openTexts.ts" }] }),
  // Setup > Languages > Brand words: the layers of the list and the suggested words read themselves when the page opens
  // (checks/kinds/brands.ts). Add Word and Accept keep a word as written, Not a Brand refuses a suggestion, Switch Off
  // and Switch On change a built-in word for this project only, and Undo (forget) puts a word back to undecided.
  auto("brands.list", "languages", { by: "checks/kinds/brands.ts" }),
  auto("brands.suggest", "languages", { by: "checks/kinds/brands.ts" }),
  control("brands.accept", "languages"),
  control("brands.reject", "languages"),
  control("brands.switch_off", "languages"),
  control("brands.switch_on", "languages"),
  control("brands.forget", "languages"),
  // Problems' Brief for AI Tool card: the plan and the saved briefs are read by themselves after every check; a click
  // makes a brief (a backup of the listed files first, the tool's own folders only) and Check Result reads the project
  // again. Undo AI Edits is the restore below; Queue for Next Run is levels.queue.
  // Fix This Language (screens/tabs/problemsGuided.ts) composes these same functions per language: the rule repair
  // (repair.apply, the Fix Texts by Rule write), then `handover plan` read fresh and `handover make` per brief, then
  // `handover check` on the developer's Check Result; Undo AI Edits is the restore below. It adds no hub function.
  auto("handover.plan", "problems", { by: "checks/kinds/handover.ts" }),
  auto("handover.list", "problems", { by: "checks/kinds/handover.ts" }),
  control("handover.make", "problems", { flags: [{ flag: "--group", by: "screens/tabs/problemsHandover.ts" },
    { flag: "--locale", by: "screens/tabs/problemsHandover.ts" }, { flag: "--part", by: "screens/tabs/problemsHandover.ts" },
    { flag: "--from-brief", by: "screens/tabs/problemsHandover.ts" }] }),
  control("handover.check", "problems", { flags: [{ flag: "--brief", by: "screens/tabs/problemsHandover.ts" }] }),
  // Restore From Backup: the preview loads itself, tick single texts, then the inline confirmation. Ticked
  // texts go on as --key, --locale and --resource, so one text can be put back alone.
  // Problems' Undo on a Fix result line restores that Fix run (plan 4.7a R-P13). Compare Models' Undo restores an
  // accepted project preview (UI plan 4.8, work item 16).
  control("restore", "review", { also: ["problems", "benchmark"], flags: [{ flag: "--key", by: "screens/tabs/reviewModel.ts" },
    { flag: "--locale", by: "screens/tabs/reviewModel.ts" }, { flag: "--resource", by: "screens/tabs/reviewModel.ts" },
    // Restore Dropped Singular Wording: the preview loads itself and the button applies (singularApplyArgs).
    { flag: "--singular", by: "screens/tabs/reviewModel.ts" }] }),

  // ---- This PC > Models (tab id benchmark) ----
  control("bench_run.dry_run", "benchmark"),
  control("bench_run.real", "benchmark", { note: "a real run: only the user's click gives the go-ahead" }),
  control("bench_blind_export", "benchmark"),
  control("bench_report", "benchmark"),
  control("bench_rescore", "benchmark"),
  // The closed "Speed" section of This PC > Models (moved from Engine, W4): requests at once against texts per request.
  control("bench_speed.dry_run", "benchmark"),
  control("bench_speed.real", "benchmark", { note: "a real run: only the user's click gives the go-ahead" }),
  control("bench_speed.report", "benchmark"),
  control("models.quality_import", "benchmark"),
  // The Undo of Add Results to Models: takes back exactly the records that import added.
  control("models.quality_undo", "benchmark"),

  // ---- The open project's settings, where they are used (there is no Project tab) ----
  // W9: the language list and files are drawn on Setup > Languages.
  auto("projconf.show", "languages"),
  // Review adds glossary entries with it too (settings UI plan 4.5: Add to Glossary on a reviewed text);
  // Setup > Languages sets the tone per language with it (settings UI plan 4.5, D8; moved off Translate by item 8),
  // and adds and removes languages and saves the list with them (UI plan 4.3a).
  control("projconf.change", "languages", { also: ["problems", "review", "issues", "translators", "activity"] }),
  // Translate > Activity: Fix and Translate settles the language lists and saves them before it translates.
  control("projconf.save", "languages", { also: ["activity"] }),
  // The note card for literal package.json text (Setup > Languages since W9): preview the %key% fix, then write it.
  control("projconf.manifest_text", "languages"),
  // Bring In Old Project Data (a closed fold): choose the old project's folder and read its files, preview what each kind
  // would bring in (writes nothing), then bring it in after an inline question, with an Undo per backup run.
  control("legacy_import.list", "languages"),
  control("legacy_import.preview", "languages"),
  control("legacy_import.apply", "languages"),
  // The project's registry entry. E3 (its languages) is granular and stays inside the project: Setup > Languages. E1 is edited on Setup > Projects only (UI plan 4.3b, owner ruling); Languages shows it
  // read-only, and so does Translate (item 35: a read-only line with Change in Projects).
  control("projects.set_locales", "languages"),
  control("projects.set_active", "projects"),
  // The owner's priority order of projects, only on Setup > Projects (UI plan 4.3b).
  control("projects.move", "projects"),

  // ---- Setup > Settings, developer only ----
  control("projects.list", "projects"),
  // Setup > Languages holds the switch both ways (UI plan 4.3a), for the open project only; Settings allows
  // only the open project, as the fix of its blocked picks (UI plan 4.3b P9). Translate, Problems, Review and Reports show an Allow Changes button where a write is
  // blocked, so all are listed; the strict inventory check fails when a tab declares a control its row does not name.
  control("projects.approve", "languages", { also: ["projectSettings", "translate", "problems", "review", "reports", "finish", "website", "translators"] }),
  control("projects.revoke", "languages"),
  control("build.full", "settings", { dev: true }),
  control("build.check", "settings", { dev: true }),
  control("build.test", "settings", { dev: true }),
  control("build.package", "settings", { dev: true }),
  control("build.screens", "settings", { dev: true }),
  // The release script: its dry run is Preview Release beside the build steps. The real release pushes,
  // tags and uploads and asks about sign-ins at a console, so it is run from a terminal by the maintainer.
  control("publish.dry_run", "settings", { dev: true }),
  without("publish.full", "settings", "none", "pushes, tags and uploads, and asks at a console; the maintainer runs it in a terminal", { dev: true }),

  // ---- Setup > Engine ----
  // W4: the model rows' controls (Download, Use This Model, Remove, per-language choices, sizes, licenses, Model checks and
  // the Speed test) moved to Setup > Models (tab id benchmark); their rows below name that tab.
  auto("qwen_status", "engines", { by: "engines.status" }),
  auto("nllb_status.status", "engines", { dev: true, by: "engines.status" }),
  without("nllb_status.setup", "engines", "unoffered", NLLB_RULE),
  without("nllb_status.probe", "engines", "unoffered", NLLB_RULE),
  auto("models.table", "engines", { by: "engines.status" }),
  auto("models.selection", "engines", { by: "engines.status" }),
  auto("models.quality", "engines", { by: "engines.status" }),
  control("models.learn", "benchmark"),
  control("models.fetch_license", "benchmark"),
  control("models.choose", "languages"),
  control("models.clear_locale", "languages"),
  // Undo on the line of a per-language model choice: puts the language's earlier choice back.
  control("models.locale_undo", "languages"),
  auto("keys.list", "engines", { by: "checks/kinds/keys.ts" }),
  control("keys.set", "engines"),
  control("keys.delete", "engines"),
  // One row per action of docs/CLI_REFERENCE.md, in its order.
  auto("engines.status", "engines", { also: ["translate"] }),
  // Goes to the network for version numbers only: by itself at most once a day (setup.onlineModelCheck).
  auto("engines.online", "engines"),
  // W3: the Translate tab's blocked steps offer Download {model}, {size} in place; Compare Models offers Download
  // in the row of a model that is not on this PC.
  control("engines.pull", "benchmark", { also: ["translate"] }),
  // "Compare with the model in use" is on This PC > Models; the upgrade card opens it there.
  control("engines.trial", "benchmark"),
  // "Try {count} Texts": on Models and in Translate's "This run". Nothing is saved.
  control("try", "benchmark", { also: ["translate"] }),
  // Also the forward step of Compare Models' results, "Use This Model".
  // W3: the Translate tab's blocked steps offer Use {model} and Use {model} Instead in place.
  control("engines.make_default", "benchmark", { also: ["translate", "settings"] }),
  // Also Setup's Undo of Make Default on the "using the automatic pick" note.
  control("engines.go_back", "benchmark", { also: ["settings"] }),
  control("engines.remove", "benchmark"),
  // Scan for unused Ollama files and stores; delete, move, ignore and use-this-folder follow from its result.
  control("engines.blobs", "engines"),
  // Read only: counts the texts made by an older model.
  auto("engines.old_strings", "engines", { by: "checks/kinds/engines.ts" }),
  // Install, update or start Ollama with the command the status shows (owner ruling: a button runs it).
  control("engines.ollama", "engines"),
  // Start Ollama when this user signs in: state read with the status, on and off behind a confirmation (Windows).
  control("engines.ollama_signin", "engines"),
  // Runs the install checks on one downloaded model (Setup > Engine, "Model checks"); the click is the go-ahead.
  control("engines.check_model", "benchmark"),
  // Moves the Ollama program to another folder by reinstalling it there (Windows; download and confirmation in its card).
  control("engines.ollama_move", "engines"),
  // Sizes of Ollama's logs and update downloads (read with the status) and their Clean Up (confirmed; Windows).
  control("engines.ollama_data", "engines"),
  // Moves Ollama's logs, downloads and settings folder behind a junction, with Undo Move (Windows).
  control("engines.ollama_data_move", "engines"),
  // Folders and disk row: Change, Use Default and Undo run `engines model-folder` (screens/tabs/enginesFolders.ts).
  control("engines.model_folder", "engines"),
  // Tool data folder row on Setup > Engine > Folders: its button runs `engines data-root --migrate` (enginesFolders.ts).
  // Without this row the CLI subcommand would have no UI element, which the inventory test forbids.
  control("engines.data_root", "engines"),
  // Clean Logs on the same Folders rows: a dry run sizes the files, then `engines clean-logs` removes them. The
  // `engines ollama-data --move-logs` and `--through-saropa` flags share the engines.ollama_data row above.
  control("engines.clean_logs", "engines"),
  // Export Settings in the Engine tab: runs `engines export-settings` (hub/engines/settings_export.py; enginesExport.ts).
  control("engines.export_settings", "engines"),
  // Stores the old NLLB model folder (path only; reads and runs no model). Developer view, like the NLLB row.
  control("engines.nllb_folder", "engines", { dev: true }),
  // The Larger model card (screens/tabs/enginesLlamacpp.ts): the hub's own llama.cpp server for @llama.cpp models.
  // The engines check reads the status; install and download are the card's confirmed next-step buttons. Use This
  // Model and Stop Using on the same card save the engine setting (settings.set). Choose Folder… and Use Default
  // Folder run `llamacpp folder`; Move llama.cpp and Remove Old Copy run `llamacpp move`.
  auto("llamacpp.status", "engines", { by: "checks/kinds/engines.ts" }),
  // Install and Download are also offered in the model's row on This PC > Models.
  control("llamacpp.install", "engines", { also: ["benchmark"] }),
  control("llamacpp.move", "engines"),
  control("llamacpp.download", "benchmark", { flags: [{ flag: "--quant", by: "screens/tabs/enginesLlamacpp.ts" }] }),
  control("llamacpp.folder", "engines", { flags: [{ flag: "--set", by: "screens/tabs/enginesLlamacpp.ts" },
    { flag: "--default", by: "screens/tabs/enginesLlamacpp.ts" }] }),
  // The size picker on the same card: Use This Size runs `llamacpp quant --set`, Choose Automatically `--default`.
  // The size picker is also declared by the Compare Models tab (a size fixed per contestant), so the row names both.
  control("llamacpp.quant", "benchmark", { flags: [{ flag: "--set", by: "screens/tabs/enginesLlamacpp.ts" },
    { flag: "--default", by: "screens/tabs/enginesLlamacpp.ts" }] }),

  // ---- Setup > Settings ----
  auto("pc_profile.check", "settings"),
  auto("pc_profile.show", "settings", { by: "pc_profile.write" }),
  auto("pc_profile.write", "settings"),
  auto("pc_profile.live", "settings"),
  auto("setup.check", "settings"),
  control("setup.fix", "settings"),
  // The Re-check button on an unconfirmed Ollama restart: reads Ollama's log again, changes nothing. Needs its own
  // row because `setup` has a third subcommand (verify) beyond check and fix, and every subcommand is pinned.
  control("setup.verify", "settings"),
  auto("profile_storage.list", "settings", { by: "pc_profile.write" }),
  // Test Drive Speed runs it first and asks with its answer before anything is written.
  auto("profile_storage.dry_run", "settings", { by: "profile_storage.measure" }),
  control("profile_storage.measure", "settings"),
  auto("settings.show", "settings"),
  // Engines saves the settings beside the models with it too (settings UI plan 4.4); Setup > Languages saves the
  // project's online services and reuse choices with it (settings UI plan 4.3a and 4.5, C5-C7; off Translate since item 8).
  control("settings.set", "settings", { also: ["engines", "languages", "helper", "projectSettings"] }),
  auto("settings.history", "settings"),
  // UI plan 9.7: the one-word "Pause when the PC is busy" list on Settings.
  control("settings.pause_preset", "settings"),
  auto("daemon.status", "settings", { dev: true }),
  auto("daemon.signals", "settings", { dev: true }),
  // WS25: the MCP server is started by VS Code itself through the extension's server definition.
  // Hub backends whose screens are not built yet: pinned as known gaps so the list only shrinks (owner rule R34).
  without("mcp", null, "none", "VS Code starts it for its agents through the extension's MCP server definition"),
  // Backend commands with no screen yet. "none" (not "missing") is the narrowest value the inventory test
  // accepts: "missing" would also need the pinned MISSING list and a docs/SIDEBAR_UNWIRED_FUNCTIONS.md row,
  // and no screen is invented here.
];

/** The row for an id, or undefined (a ControlSpec naming no row is a defect). */
export function inventoryEntry(id: string): InventoryEntry | undefined {
  return INVENTORY.find((e) => e.id === id);
}

/** The command (or "build") an id belongs to: the part before the first dot. */
export function commandOf(id: string): string {
  return id.split(".")[0];
}

/** Ids that need a control and have none among `claimed` (the union of every tab's controls). */
export function unclaimed(claimed: Iterable<string>): string[] {
  const have = new Set(claimed);
  return INVENTORY.filter((e) => e.reach === "control" && !have.has(e.id)).map((e) => e.id);
}
