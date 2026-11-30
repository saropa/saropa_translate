/*
 * The sidebar pages and every command-line function they reach (owner rule R34: 100% of the CLI
 * functions of scripts/translate.py and scripts/build.py are reachable from the UI).
 *
 * Pure data and pure functions, no vscode import, so the unit tests can check every page:
 *   - FUNCTIONS is the inventory: one row per CLI function, the page it belongs to and whether a
 *     control here runs it. A row that is not wired is shown on its page as plain text, never as a
 *     button, and is listed in plans/sidebar_unwired_functions.md (a test keeps the two in step).
 *   - pages(t, ctx) builds each page: cards of fields and actions. An action names its gate (what
 *     must happen before it runs) and builds the command line from the field values. The command
 *     line is data for the panel to run; nothing here starts a process.
 *
 * Wording: plain words, no command-line terms (owner rule R38); every label goes through t() so it
 * is in the l10n bundle (English only for now). No time estimates anywhere (owner rule R35).
 */
import { Translate } from "./types";

/** One field value as the page sends it: text from inputs and selects, true or false from checkboxes. */
export type Value = string | boolean;
/** The values of one card's fields, by field id. */
export type Values = Record<string, Value>;

/**
 * What must happen before an action runs:
 *   read     runs at once (reads, or writes only its own result files);
 *   preview  shows a change without making it; unlocks the action that names it in `needs`;
 *   write    changes files: after its preview when it has one, else after an inline confirm naming the change;
 *   delete   removes something: always an inline confirm, after its preview when it has one;
 *   download goes online for a file: an inline confirm naming what is downloaded;
 *   model    runs a model: an inline confirm naming what will run; only that click sets the owner go-ahead,
 *            for that one child process;
 *   terminal needs a person at a console (a hidden key prompt or a typed yes): the command is put in
 *            a terminal, and the person answers there;
 *   command  a VS Code action, not a CLI command (choose a folder, open a view).
 */
export type Gate = "read" | "preview" | "write" | "delete" | "download" | "model" | "terminal" | "command";

/** A field on a card. */
export interface Field {
  id: string;
  label: string;
  kind: "text" | "select" | "check";
  /** Select options: the value sent and the words shown. The first one is the default. */
  options?: { value: string; label: string }[];
  /** Default text or checkbox state. */
  def?: Value;
  /** A short hint shown inside an empty text field. */
  hint?: string;
}

/** Context every command line is built in. */
export interface Ctx {
  /** The registered name of the project open in this window; null before the first audit adds it. */
  project: string | null;
  /** The folder of the window's project; absent when no folder is open. */
  folder?: string;
  /** The hub data folder override, or "" for the CLI's own default. */
  settingsDir: string;
  /** Section options (sectionOptions.ts) that change command lines. */
  options: Record<string, boolean>;
}

/** The command line of an action: which entry script and its arguments, or why it cannot run yet. */
export type Built = { script: "translate" | "build"; args: string[] } | { problem: string };

/** One button. */
export interface Action {
  /** Unique within the page: "<card>.<name>". */
  id: string;
  label: string;
  gate: Gate;
  /** Inventory ids this button runs (FUNCTIONS). */
  fn: string[];
  /** Builds the command line from the card's values. Absent for a "command" gate. */
  build?: (v: Values, c: Ctx, t: Translate) => Built;
  /** For a write or delete: the preview action id that must have run on the same values first. */
  needs?: string;
  /** The inline confirm text for write, delete, download and model gates. */
  confirm?: (v: Values, c: Ctx, t: Translate) => string;
  /** For a "command" gate: the VS Code command id the button runs. */
  command?: string;
  /** Shown only when translation features are on (features.ts); hidden otherwise. */
  translationOnly?: boolean;
}

/** One card: a heading, fields and buttons. */
export interface Card {
  id: string;
  title: string;
  fields: Field[];
  actions: Action[];
}

/** One sidebar page. */
export interface Page {
  id: PageId;
  title: string;
  cards: Card[];
}

/** The nine sidebar entries, one page each. */
export type PageId = "projects" | "tool" | "project" | "engines" | "settings" | "overview" | "problems" | "reports"
  | "translate" | "review" | "benchmark";

/** One CLI function: its id (command or command.action), the page that holds it, and why it is not wired yet. */
export interface CliFunction {
  id: string;
  page: PageId;
  /** Empty when a control runs it; else the plain reason it is not offered yet. */
  unwired?: string;
}

/**
 * The inventory (R34). Ids: the translate.py command name, a dot and its action when the command has
 * several; "build." and the mode for scripts/build.py. The unit test checks this list against the
 * COMMANDS table of scripts/translate.py and the MODES of scripts/build.py, so a new CLI command
 * cannot be added without a row here.
 */
export const FUNCTIONS: readonly CliFunction[] = [
  // Checks of a single target's catalogs: they read the target from SAROPA_TRANSLATE_TARGET, which
  // the extension never sets (test and agent isolation), so they wait for a project-based form.
  { id: "verify_locales", page: "problems", unwired: "needs a project form of the command" },
  { id: "check_locale_garbage", page: "problems", unwired: "needs a project form of the command" },
  { id: "bad_translations.check", page: "problems", unwired: "needs a project form of the command" },
  { id: "bad_translations.purge", page: "problems", unwired: "needs a project form of the command" },
  { id: "coverage_report.show", page: "overview", unwired: "needs a project form of the command" },
  { id: "coverage_report.readme", page: "translate", unwired: "needs a project form of the command" },
  { id: "semantic_check", page: "problems", unwired: "runs a model; no button on the old pages" },
  { id: "catalog_check.check", page: "problems" },
  { id: "catalog_check.init_baseline", page: "problems" },
  { id: "catalog_check.shrink_baseline", page: "problems" },
  { id: "doctor", page: "overview" },
  { id: "qwen_status", page: "engines" },
  { id: "nllb_status.status", page: "engines" },
  { id: "nllb_status.setup", page: "engines", unwired: "downloads a model; no new NLLB runs (owner rule)" },
  { id: "nllb_status.probe", page: "engines", unwired: "runs a model; no new NLLB runs (owner rule)" },
  { id: "models.table", page: "engines" },
  { id: "models.learn", page: "engines" },
  { id: "models.fetch_license", page: "engines" },
  { id: "models.choose", page: "engines" },
  { id: "models.selection", page: "engines" },
  { id: "models.clear_locale", page: "engines" },
  { id: "models.quality_import", page: "engines" },
  { id: "models.quality", page: "engines" },
  { id: "profile_storage.list", page: "settings" },
  { id: "profile_storage.dry_run", page: "settings" },
  { id: "profile_storage.measure", page: "settings" },
  { id: "bench_run.dry_run", page: "benchmark" },
  { id: "bench_run.real", page: "benchmark", unwired: "runs models; its button shows only with translation features" },
  { id: "bench_blind_export", page: "benchmark" },
  { id: "bench_report", page: "benchmark" },
  { id: "bench_rescore", page: "benchmark" },
  { id: "keys.list", page: "engines" },
  { id: "keys.set", page: "engines" },
  { id: "keys.delete", page: "engines" },
  { id: "pc_profile.check", page: "settings" },
  { id: "pc_profile.show", page: "settings" },
  { id: "pc_profile.write", page: "settings" },
  { id: "setup.check", page: "settings" },
  { id: "setup.fix", page: "settings" },
  { id: "status", page: "overview" },
  { id: "projects.add", page: "overview" },
  { id: "projects.list", page: "projects" },
  { id: "audit", page: "overview" },
  { id: "scan", page: "overview" },
  { id: "findings.list", page: "problems" },
  // The QA queue intake (ws07): the reports in bugs/qa_queue as tracked items, read only.
  { id: "findings.qa", page: "problems" },
  // Old-engine translations (translate.py redo): the Review list that runs these is built
  // (reviewModel.ts, reviewRender.ts, reviewPanel.ts) but not connected to the sidebar yet.
  { id: "redo.attention", page: "review", unwired: "the new Review list is built but not connected yet" },
  { id: "redo.find", page: "review", unwired: "the new Review list is built but not connected yet" },
  { id: "redo.check", page: "review", unwired: "the new Review list is built but not connected yet" },
  { id: "redo.preview", page: "review", unwired: "the new Review list is built but not connected yet" },
  { id: "redo.run", page: "review", unwired: "runs a model; the Review list is not connected yet" },
  { id: "redo.review", page: "review", unwired: "the new Review list is built but not connected yet" },
  { id: "redo.keep", page: "review", unwired: "the new Review list is built but not connected yet" },
  { id: "redo.restore", page: "review", unwired: "the new Review list is built but not connected yet" },
  { id: "redo.dismiss", page: "review", unwired: "the new Review list is built but not connected yet" },
  // The owner's write approval (D30): the inline confirmation is built in reviewPanel.ts, not connected yet.
  { id: "projects.approve", page: "projects", unwired: "the inline approval is built but not connected yet" },
  { id: "projects.revoke", page: "projects", unwired: "the inline approval is built but not connected yet" },
  { id: "report", page: "reports" },
  { id: "keyscan.scan", page: "problems" },
  { id: "keyscan.remove", page: "problems" },
  { id: "levels.list", page: "review" },
  { id: "levels.detect", page: "review" },
  { id: "levels.queue", page: "review" },
  { id: "levels.clear", page: "review" },
  { id: "levels.approve", page: "review" },
  { id: "levels.reject", page: "review", unwired: "not decided yet in the quality-level rules" },
  { id: "levels.block", page: "review" },
  { id: "levels.unblock", page: "review" },
  { id: "run.dry_run", page: "translate", unwired: "no button on the old pages; the new Translate screen has it" },
  { id: "run.real", page: "translate", unwired: "no button on the old pages; the new Translate screen has it" },
  { id: "set.value", page: "review" },
  { id: "set.remove", page: "review" },
  { id: "import_overrides", page: "review" },
  { id: "manifest.check", page: "translate" },
  { id: "manifest.dry_run", page: "translate" },
  { id: "manifest.write", page: "translate" },
  { id: "variants", page: "translate" },
  { id: "settings.show", page: "settings" },
  { id: "settings.set", page: "settings" },
  { id: "settings.history", page: "settings" },
  { id: "daemon.serve", page: "settings", unwired: "starts the background helper that runs jobs; no button yet" },
  { id: "daemon.open", page: "settings", unwired: "needs the background helper; no button yet" },
  { id: "daemon.status", page: "settings" },
  { id: "daemon.signals", page: "settings" },
  { id: "mcp", page: "settings", unwired: "VS Code starts the agent server itself (WS25); no button needed" },
  { id: "build.full", page: "tool" },
  { id: "build.check", page: "tool" },
  { id: "build.test", page: "tool" },
  { id: "build.package", page: "tool" },
  // build.py screens (W2-20) captures the screens for the visual check; it opens its own
  // VS Code window, so it has no button on the old pages.
  { id: "build.screens", page: "tool", unwired: "opens its own VS Code window; no button yet" },
  // Commands added for the screen rebuild: the old pages never get them (src/inventory.ts places
  // them on the new screens).
  { id: "health", page: "overview", unwired: "stub command; the new screens are not built yet" },
  { id: "repair", page: "problems", unwired: "stub command; the new screens are not built yet" },
  { id: "render", page: "problems", unwired: "stub command; the new screens are not built yet" },
  { id: "lookup", page: "problems", unwired: "stub command; the new screens are not built yet" },
  { id: "projconf", page: "project", unwired: "stub command; the new screens are not built yet" },
  { id: "guard", page: "reports", unwired: "stub command; the new screens are not built yet" },
  { id: "engines", page: "engines", unwired: "waits for the new Engines screen" },
  { id: "findings.qa_close", page: "problems", unwired: "waits for the new Problems screen" },
  // translate.py restore (p-write): built, but no screen offers it yet; R34 needs a control.
  { id: "restore", page: "review", unwired: "the command is built; no button on a screen yet" },
  // translate.py levels preview (p-levels), also with --all-projects: built, no screen offers it yet.
  { id: "levels.preview", page: "review", unwired: "the command is built; no button on a screen yet" },
];

// ---- value helpers ---------------------------------------------------------

/** The trimmed text of a field ("" when unset or a checkbox). */
export function text(v: Values, id: string): string {
  const value = v[id];
  return typeof value === "string" ? value.trim() : "";
}

/** True when a checkbox is ticked. */
export function ticked(v: Values, id: string): boolean {
  return v[id] === true;
}

/** ["--flag"] when the checkbox is ticked, else nothing. */
function flag(v: Values, id: string, name: string): string[] {
  return ticked(v, id) ? [name] : [];
}

/** ["--opt", value] when the field has text, else nothing. */
function opt(v: Values, id: string, name: string): string[] {
  const value = text(v, id);
  return value ? [name, value] : [];
}

/** A repeatable option: one ["--opt", item] per comma- or space-separated item. */
function many(v: Values, id: string, name: string): string[] {
  return text(v, id).split(/[\s,]+/).filter(Boolean).flatMap((item) => [name, item]);
}

/** The hub data folder option, appended to hub and models commands when an override is set. */
function sd(c: Ctx): string[] {
  return c.settingsDir ? ["--settings-dir", c.settingsDir] : [];
}

/** A translate.py command line. */
function tr(...args: string[]): Built {
  return { script: "translate", args };
}

/** A missing-input refusal in plain words. */
function missing(t: Translate, label: string): Built {
  return { problem: t("Fill in: {field}", { field: label }) };
}

/** The refusal for a project command before the project is in the hub's list. */
function noProject(t: Translate): Built {
  return { problem: t("Run an audit first: the first audit adds this project.") };
}

// ---- field helpers -------------------------------------------------------------

/** A text field. */
function T(id: string, label: string, hint = "", def = ""): Field {
  return { id, label, kind: "text", hint, def };
}

/** A checkbox. */
function C(id: string, label: string, def = false): Field {
  return { id, label, kind: "check", def };
}

/** A select; the first option is the default. */
function S(id: string, label: string, options: { value: string; label: string }[]): Field {
  return { id, label, kind: "select", options, def: options[0]?.value ?? "" };
}

/** The result format choice most read commands share. */
function formatField(t: Translate): Field {
  return S("format", t("Result format"), [
    { value: "md", label: t("Text document") }, { value: "csv", label: t("Spreadsheet") },
    { value: "json", label: t("Data for other programs") }]);
}

/** The quality level choice of the levels commands (C12 levels). */
function levelField(t: Translate): Field {
  return S("level", t("Quality level"), [
    { value: "", label: t("Any") }, { value: "missing", label: t("Missing") }, { value: "failed", label: t("Failed") },
    { value: "translated", label: t("Translated") }, { value: "blind_approved", label: t("Approved by a model") },
    { value: "native_approved", label: t("Approved by a person") }, { value: "blocked", label: t("Blocked") },
    { value: "outdated", label: t("Outdated") }]);
}

/** The levels filter options shared by every levels action. */
function levelFilters(v: Values): string[] {
  return [...many(v, "resource", "--resource"), ...many(v, "key", "--key"), ...many(v, "locale", "--locale"),
    ...opt(v, "level", "--level"), ...many(v, "check", "--check"), ...flag(v, "hasFinding", "--has-finding"),
    ...flag(v, "sourceChanged", "--source-changed"), ...opt(v, "select", "--select")];
}

/** The project argument, or the refusal when the project is not in the hub's list yet. */
function withProject(c: Ctx, t: Translate, make: (project: string) => Built): Built {
  return c.project ? make(c.project) : noProject(t);
}

// ---- pages -----------------------------------------------------------------------

/** Every page, built in the display language. */
export function pages(t: Translate): Page[] {
  return [projectPage(t), projectsPage(t), toolPage(t), enginesPage(t), settingsPage(t), overviewPage(t), problemsPage(t), reportsPage(t),
    translatePage(t), reviewPage(t), benchmarkPage(t)];
}

/** One page by id. */
export function page(t: Translate, id: PageId): Page {
  return pages(t).find((p) => p.id === id)!;
}

/** Setup > Project: facts about the current project, all in the page header; nothing to choose. */
function projectPage(t: Translate): Page {
  return { id: "project", title: t("Project"), cards: [] };
}

/** Setup menu: the hub's project list (read only). */
function projectsPage(t: Translate): Page {
  return { id: "projects", title: t("All projects"), cards: [
    { id: "projects", title: t("All projects"), fields: [], actions: [
      { id: "projects.list", label: t("Show Projects"), gate: "read", fn: ["projects.list"],
        build: (_v, c) => tr("projects", "list", ...sd(c)) },
    ] },
  ] };
}

/** Setup menu, or the Project page when the tool itself is open: the tool's own build. */
function toolPage(t: Translate): Page {
  return { id: "tool", title: t("Tool developers"), cards: [
    { id: "build", title: t("Tool developers"), fields: [], actions: [
      { id: "build.full", label: t("Check and Test"), gate: "read", fn: ["build.full"], build: () => ({ script: "build", args: ["full"] }) },
      { id: "build.check", label: t("Check Only"), gate: "read", fn: ["build.check"], build: () => ({ script: "build", args: ["check"] }) },
      { id: "build.test", label: t("Test Only"), gate: "read", fn: ["build.test"], build: () => ({ script: "build", args: ["test"] }) },
      { id: "build.package", label: t("Make Install File"), gate: "write", fn: ["build.package"],
        build: () => ({ script: "build", args: ["package"] }),
        confirm: (_v, _c, t) => t("Make the private install file in the extension folder? It is not installed.") },
    ] },
  ] };
}

/** Setup > Engines: engine status, models and service keys. */
function enginesPage(t: Translate): Page {
  const use = S("use", t("Use of the translations"), [{ value: "", label: t("Any") },
    { value: "commercial", label: t("Commercial") }, { value: "noncommercial", label: t("Non-commercial") }]);
  return { id: "engines", title: t("Engines"), cards: [
    { id: "engines", title: t("Engine status"), fields: [], actions: [
      { id: "engines.qwen", label: t("Check Qwen"), gate: "read", fn: ["qwen_status"], build: () => tr("qwen_status") },
      { id: "engines.nllb", label: t("Check NLLB"), gate: "read", fn: ["nllb_status.status"], build: () => tr("nllb_status") },
    ] },
    { id: "table", title: t("Models"), fields: [use, T("territory", t("Country or region"), t("optional")),
      C("wide", t("Show full text in each cell")), T("keysFile", t("Service keys file"), t("default"))], actions: [
      { id: "table.show", label: t("Show Models"), gate: "read", fn: ["models.table"],
        build: (v, c) => tr("models", "table", ...opt(v, "use", "--use"), ...opt(v, "territory", "--territory"),
          ...flag(v, "wide", "--wide"), ...opt(v, "keysFile", "--keys-file"), ...sd(c)) },
    ] },
    { id: "choice", title: t("Model choice"), fields: [T("model", t("Model")), T("version", t("Version"), t("optional")),
      T("locale", t("Language"), t("all languages"))], actions: [
      { id: "choice.show", label: t("Show Choice"), gate: "read", fn: ["models.selection"],
        build: (v, c) => tr("models", "selection", ...opt(v, "locale", "--locale"), ...sd(c)) },
      { id: "choice.quality", label: t("Expected Quality"), gate: "read", fn: ["models.quality"],
        build: (v, c, t) => text(v, "model") ? tr("models", "quality", text(v, "model"), ...opt(v, "version", "--version"),
          ...opt(v, "locale", "--locale"), ...sd(c)) : missing(t, t("Model")) },
      { id: "choice.use", label: t("Use This Model"), gate: "write", fn: ["models.choose"],
        build: (v, c, t) => text(v, "model") ? tr("models", "choose", text(v, "model"), ...opt(v, "version", "--version"),
          ...opt(v, "locale", "--locale"), ...sd(c)) : missing(t, t("Model")),
        confirm: (v, _c, t) => t("Save {model} as the model for {locale}?", { model: text(v, "model"),
          locale: text(v, "locale") || t("all languages") }) },
      { id: "choice.clear", label: t("Remove Language Choice"), gate: "delete", fn: ["models.clear_locale"],
        build: (v, c, t) => text(v, "locale") ? tr("models", "clear-locale", text(v, "locale"), ...sd(c)) : missing(t, t("Language")),
        confirm: (v, _c, t) => t("Remove the model chosen for {locale}? That language then uses the main choice.", { locale: text(v, "locale") }) },
    ] },
    { id: "licenses", title: t("Model licenses"), fields: [T("modelsDir", t("Folder with downloaded models"), t("default")),
      T("licenseFile", t("License file"), t("optional")), T("model", t("Model")), T("url", t("Web address of the license"))], actions: [
      { id: "licenses.learn", label: t("Read Licenses on This PC"), gate: "write", fn: ["models.learn"],
        build: (v, c) => tr("models", "learn", ...opt(v, "modelsDir", "--models-dir"), ...opt(v, "licenseFile", "--license-file"),
          ...opt(v, "model", "--model"), ...sd(c)),
        confirm: (_v, _c, t) => t("Read the license files on this PC and save what is learned in the model list?") },
      { id: "licenses.fetch", label: t("Download License"), gate: "download", fn: ["models.fetch_license"],
        build: (v, c, t) => !text(v, "model") ? missing(t, t("Model")) : !text(v, "url") ? missing(t, t("Web address of the license"))
          : tr("models", "fetch-license", "--model", text(v, "model"), "--url", text(v, "url"), ...sd(c)),
        confirm: (v, _c, t) => t("Download the license text of {model} from {url}? Only this one file is downloaded.",
          { model: text(v, "model"), url: text(v, "url") }) },
    ] },
    { id: "quality", title: t("Quality scores"), fields: [T("path", t("Scores file to import"))], actions: [
      { id: "quality.preview", label: t("Preview Import"), gate: "preview", fn: ["models.quality_import"],
        build: (v, c, t) => text(v, "path") ? tr("models", "quality-import", text(v, "path"), "--dry-run", ...sd(c)) : missing(t, t("Scores file to import")) },
      { id: "quality.import", label: t("Import Scores"), gate: "write", fn: ["models.quality_import"], needs: "quality.preview",
        build: (v, c, t) => text(v, "path") ? tr("models", "quality-import", text(v, "path"), ...sd(c)) : missing(t, t("Scores file to import")) },
    ] },
    { id: "keys", title: t("Service keys"), fields: [T("engine", t("Service")), T("file", t("Keys file"), t("default"))], actions: [
      { id: "keys.list", label: t("Show Stored Keys"), gate: "read", fn: ["keys.list"],
        build: (v) => tr("keys", "list", ...opt(v, "file", "--file")) },
      // The key is typed at the CLI's hidden prompt in a terminal: it never passes through the page.
      { id: "keys.set", label: t("Add or Replace Key"), gate: "terminal", fn: ["keys.set"],
        build: (v, _c, t) => text(v, "engine") ? tr("keys", "set", text(v, "engine"), ...opt(v, "file", "--file")) : missing(t, t("Service")) },
      { id: "keys.delete", label: t("Delete Key"), gate: "delete", fn: ["keys.delete"],
        build: (v, _c, t) => text(v, "engine") ? tr("keys", "delete", text(v, "engine"), ...opt(v, "file", "--file")) : missing(t, t("Service")),
        confirm: (v, _c, t) => t("Delete the stored key for {engine}?", { engine: text(v, "engine") }) },
    ] },
  ] };
}

/** Setup > Settings: hub settings, this PC, the setup check, disk speed and the background helper. */
function settingsPage(t: Translate): Page {
  return { id: "settings", title: t("Settings"), cards: [
    { id: "settings", title: t("Settings"), fields: [
      S("scope", t("Applies to"), [{ value: "shared", label: t("All projects") }, { value: "project", label: t("This project") }]),
      T("path", t("Setting")), T("value", t("New value"), t("empty resets it")), T("reason", t("Reason"), t("optional"))], actions: [
      { id: "settings.show", label: t("Show Settings"), gate: "read", fn: ["settings.show"], build: (_v, c) => tr("settings", "show", ...sd(c)) },
      { id: "project.save", label: t("Save Project Settings"), gate: "write", fn: ["projects.add"],
        // The only step that writes the translation settings file into the project.
        build: (_v, c, t) => c.folder ? tr("projects", "add", c.folder, ...sd(c)) : missing(t, t("Project")),
        confirm: (_v, c, t) => t("Write the translation settings file into {folder}?", { folder: c.folder || "" }) },
      { id: "settings.history", label: t("Show Past Changes"), gate: "read", fn: ["settings.history"], build: (_v, c) => tr("settings", "history", ...sd(c)) },
      { id: "settings.set", label: t("Save Setting"), gate: "write", fn: ["settings.set"],
        build: (v, c, t) => {
          // The project scope needs the project's registered name.
          if (v.scope === "project" && !c.project) {
            return noProject(t);
          }
          if (!text(v, "path")) {
            return missing(t, t("Setting"));
          }
          const scope = v.scope === "project" ? `project:${c.project}` : "shared";
          // An empty value resets the setting (the CLI reads JSON null as a reset).
          return tr("settings", "set", scope, text(v, "path"), text(v, "value") || "null", ...opt(v, "reason", "--reason"), ...sd(c));
        },
        confirm: (v, c, t) => t("Change {setting} for {scope} to {value}?", { setting: text(v, "path"),
          scope: v.scope === "project" ? (c.project || "") : t("all projects"), value: text(v, "value") || t("its default") }) },
    ] },
    { id: "pc", title: t("This PC"), fields: [T("out", t("PC details file"), t("default"))], actions: [
      { id: "pc.check", label: t("Check This PC"), gate: "preview", fn: ["pc_profile.check"],
        build: (v, c) => tr("pc_profile", ...(c.options.onlyMissing ? ["--gaps"] : []), ...opt(v, "out", "--out")) },
      { id: "pc.show", label: t("Show Saved Details"), gate: "read", fn: ["pc_profile.show"],
        build: (v) => tr("pc_profile", "--show", ...opt(v, "out", "--out")) },
      { id: "pc.write", label: t("Save PC Details"), gate: "write", fn: ["pc_profile.write"], needs: "pc.check",
        build: (v) => tr("pc_profile", "--write", ...opt(v, "out", "--out")) },
    ] },
    { id: "setup", title: t("Setup check"), fields: [T("item", t("Item to fix"))], actions: [
      { id: "setup.check", label: t("Check Setup"), gate: "read", fn: ["setup.check"],
        build: (_v, c) => tr("setup", "check", ...(c.options.checkUpdates ? ["--updates"] : []), ...sd(c)) },
      { id: "setup.preview", label: t("Preview Fix"), gate: "preview", fn: ["setup.fix"],
        build: (v, c, t) => text(v, "item") ? tr("setup", "fix", text(v, "item"), "--preview",
          ...(c.options.checkUpdates ? ["--updates"] : []), ...sd(c)) : missing(t, t("Item to fix")) },
      // The CLI applies a fix only after a typed yes on a console, so the person answers in a terminal.
      { id: "setup.fix", label: t("Apply Fix"), gate: "terminal", fn: ["setup.fix"], needs: "setup.preview",
        build: (v, c, t) => text(v, "item") ? tr("setup", "fix", text(v, "item"),
          ...(c.options.checkUpdates ? ["--updates"] : []), ...sd(c)) : missing(t, t("Item to fix")) },
    ] },
    { id: "disk", title: t("Disk speed"), fields: [T("folders", t("Folders to test")), T("size", t("Test file size in MB"), "64"),
      T("maxSeconds", t("Longest test per folder in seconds"), "20"), T("out", t("Results file"), t("default"))], actions: [
      { id: "disk.list", label: t("List Disks"), gate: "read", fn: ["profile_storage.list"], build: () => tr("profile_storage", "--list") },
      { id: "disk.preview", label: t("Preview Test"), gate: "preview", fn: ["profile_storage.dry_run"],
        build: (v, _c, t) => text(v, "folders") ? tr("profile_storage", "--dry-run", ...diskArgs(v)) : missing(t, t("Folders to test")) },
      { id: "disk.run", label: t("Run Test"), gate: "write", fn: ["profile_storage.measure"], needs: "disk.preview",
        build: (v, _c, t) => text(v, "folders") ? tr("profile_storage", ...diskArgs(v)) : missing(t, t("Folders to test")) },
    ] },
    { id: "helper", title: t("Background helper"), fields: [], actions: [
      { id: "helper.status", label: t("Check If Running"), gate: "read", fn: ["daemon.status"],
        build: (_v, c) => tr("daemon", ...sd(c), "status") },
      { id: "helper.signals", label: t("Check Power and Graphics Card"), gate: "read", fn: ["daemon.signals"],
        build: (_v, c) => tr("daemon", ...sd(c), "signals") },
    ] },
  ] };
}

/** The disk test options shared by the preview and the run. */
function diskArgs(v: Values): string[] {
  return [...opt(v, "size", "--size-mib"), ...opt(v, "maxSeconds", "--max-seconds"), ...opt(v, "out", "--out"),
    ...text(v, "folders").split(/[,;]+/).map((f) => f.trim()).filter(Boolean)];
}

/** Audit > Overview: the audit (whose first run adds the project), the scan, the settings check, status. */
function overviewPage(t: Translate): Page {
  return { id: "overview", title: t("Overview"), cards: [
    { id: "audit", title: t("Audit"), fields: [], actions: [
      // The panel runs the first-audit preview (projects add) before this when the project is new.
      { id: "audit.run", label: t("Run Audit"), gate: "read", fn: ["audit", "projects.add"],
        build: (_v, c, t) => withProject(c, t, (p) => tr("audit", p, ...(c.options.includeSettingsCheck ? ["--doctor"] : []), ...sd(c))) },
      { id: "audit.status", label: t("Show Status"), gate: "read", fn: ["status"], build: (_v, c) => tr("status", ...sd(c)) },
    ] },
    { id: "config", title: t("Settings check"), fields: [], actions: [
      { id: "config.check", label: t("Check Project Settings"), gate: "read", fn: ["doctor"],
        build: (_v, c, t) => withProject(c, t, (p) => tr("doctor", "--config", p, ...sd(c))) },
    ] },
    { id: "scan", title: t("Scan all projects"), fields: [T("locale", t("Languages"), t("all")),
      S("scope", t("What to scan"), [{ value: "", label: t("Translation files") },
        { value: "catalogs,cache", label: t("Translation files and saved translations") },
        { value: "catalogs,cache,database", label: t("Everything") }])], actions: [
      { id: "scan.run", label: t("Scan"), gate: "read", fn: ["scan"],
        build: (v, c) => tr("scan", ...many(v, "locale", "--locale"), ...opt(v, "scope", "--scope"), ...sd(c)) },
    ] },
  ] };
}

/** Audit > Problems: findings, broken text and the key scan. */
function problemsPage(t: Translate): Page {
  return { id: "problems", title: t("Problems"), cards: [
    { id: "findings", title: t("Problems found"), fields: [T("locale", t("Languages"), t("all")),
      S("severity", t("How serious"), [{ value: "", label: t("Any") }, { value: "hard", label: t("Errors") }, { value: "soft", label: t("Warnings") }]),
      T("check", t("Problem type"), t("any")), formatField(t)], actions: [
      { id: "findings.list", label: t("Show Problems"), gate: "read", fn: ["findings.list"],
        build: (v, c, t) => withProject(c, t, (p) => tr("findings", "list", "--project", p, ...many(v, "locale", "--locale"),
          ...opt(v, "severity", "--severity"), ...many(v, "check", "--check"), "--format", text(v, "format") || "md", ...sd(c))) },
      // The reported translation bugs of this project (bugs/qa_queue), with the tool status of each.
      { id: "findings.qa", label: t("Show Reported Bugs"), gate: "read", fn: ["findings.qa"],
        build: (v, c, t) => withProject(c, t, (p) => tr("findings", "qa", "--project", p, "--format", text(v, "format") || "md", ...sd(c))) },
    ] },
    { id: "broken", title: t("Broken text"), fields: [C("staged", t("Only files about to be committed")),
      S("failOn", t("Count as failed when"), [{ value: "new", label: t("There is a new problem") }, { value: "any", label: t("There is any problem") }]),
      C("missing", t("Also fail on missing translations")), C("orphans", t("Also fail on translations with no English text"))], actions: [
      { id: "broken.check", label: t("Check"), gate: "read", fn: ["catalog_check.check"],
        build: (v, c, t) => withProject(c, t, (p) => tr("catalog_check", p, ...flag(v, "staged", "--staged"),
          "--fail-on", text(v, "failOn") || "new", ...flag(v, "missing", "--fail-on-missing"), ...flag(v, "orphans", "--fail-on-orphans"), ...sd(c))) },
      { id: "broken.init", label: t("Remember Current Problems as Known"), gate: "write", fn: ["catalog_check.init_baseline"],
        build: (_v, c, t) => withProject(c, t, (p) => tr("catalog_check", p, "--init-baseline", ...sd(c))),
        confirm: (_v, c, t) => t("Create the known-problems file of {project} from the current problems? Later checks then report only new ones.", { project: c.project || "" }) },
      { id: "broken.shrink", label: t("Drop Fixed Problems From the Known List"), gate: "delete", fn: ["catalog_check.shrink_baseline"],
        build: (_v, c, t) => withProject(c, t, (p) => tr("catalog_check", p, "--shrink-baseline", ...sd(c))),
        confirm: (_v, c, t) => t("Remove the fixed entries from the known-problems file of {project}?", { project: c.project || "" }) },
    ] },
    { id: "unused", title: t("Missing and unused text"), fields: [formatField(t), T("resource", t("Translation file name"), t("from the project settings")),
      T("keys", t("Text IDs to remove")), T("reason", t("Reason"), t("optional"))], actions: [
      { id: "unused.scan", label: t("Find"), gate: "read", fn: ["keyscan.scan"],
        build: (v, c, t) => withProject(c, t, (p) => tr("keyscan", "scan", p, "--format", text(v, "format") || "md", ...sd(c))) },
      { id: "unused.preview", label: t("Preview Removal"), gate: "preview", fn: ["keyscan.remove"],
        build: (v, c, t) => keyscanRemove(v, c, t, true) },
      // The CLI removes only after a typed yes on a console, so the person answers in a terminal.
      { id: "unused.remove", label: t("Remove"), gate: "terminal", fn: ["keyscan.remove"], needs: "unused.preview",
        build: (v, c, t) => keyscanRemove(v, c, t, false),
        confirm: (v, _c, t) => t("Remove {keys} from every language file? The terminal asks once more.", { keys: text(v, "keys") }) },
    ] },
  ] };
}

/** The key scan remove command, as a preview or for real. */
function keyscanRemove(v: Values, c: Ctx, t: Translate, preview: boolean): Built {
  if (!c.project) {
    return noProject(t);
  }
  if (!text(v, "resource")) {
    return missing(t, t("Translation file name"));
  }
  const keys = text(v, "keys").split(/[\s,]+/).filter(Boolean);
  if (!keys.length) {
    return missing(t, t("Text IDs to remove"));
  }
  return tr("keyscan", "remove", c.project, ...keys, "--resource", text(v, "resource"), ...(preview ? ["--preview"] : []),
    ...opt(v, "reason", "--reason"), ...sd(c));
}

/** Audit > Reports: one report from the newest audit. */
function reportsPage(t: Translate): Page {
  return { id: "reports", title: t("Reports"), cards: [
    { id: "report", title: t("Create a report"), fields: [
      S("format", t("Format"), [{ value: "html", label: t("Web page") }, { value: "md", label: t("Text document") },
        { value: "csv", label: t("Spreadsheet") }, { value: "json", label: t("Data for other programs") }]),
      T("out", t("Save in folder")), C("all", t("All projects, not only this one")), T("locales", t("Languages"), t("all")),
      T("pageLocale", t("Language of the report"), t("this screen's language")), T("audit", t("Audit file"), t("newest")),
      T("levels", t("Quality levels file"), t("none")), T("profile", t("PC details file"), t("none")),
      T("setup", t("Setup check file"), t("none")), T("jobs", t("Job status file"), t("none"))], actions: [
      { id: "report.create", label: t("Create Report"), gate: "read", fn: ["report"],
        build: (v, c, t) => {
          if (!text(v, "out")) {
            return missing(t, t("Save in folder"));
          }
          // One project unless the box says all; a project not yet added can still be reported with all.
          const projects = ticked(v, "all") ? "all" : c.project;
          if (!projects) {
            return noProject(t);
          }
          return tr("report", "--format", text(v, "format") || "html", "--out", text(v, "out"), "--projects", projects,
            ...opt(v, "locales", "--locales"), ...opt(v, "pageLocale", "--page-locale"), ...opt(v, "audit", "--audit"),
            ...opt(v, "levels", "--levels"), ...opt(v, "profile", "--profile"), ...opt(v, "setup", "--setup"),
            ...opt(v, "jobs", "--jobs"), ...sd(c));
        } },
      { id: "report.view", label: t("Open the Report View"), gate: "command", fn: [], command: "saropaTranslate.openDashboard" },
    ] },
  ] };
}

/** Run > Translate: regional English versions and the Flutter text list. No run button here: the new screen has it. */
function translatePage(t: Translate): Page {
  return { id: "translate", title: t("Translate"), cards: [
    { id: "variants", title: t("Regional English versions"), fields: [T("locale", t("Regions"), t("all, for example en-GB")),
      T("backup", t("Folder for backup copies"), t("default"))], actions: [
      { id: "variants.preview", label: t("Preview"), gate: "preview", fn: ["variants"],
        build: (v, c, t) => withProject(c, t, (p) => tr("variants", p, ...many(v, "locale", "--locale"), "--dry-run", ...sd(c))) },
      { id: "variants.write", label: t("Create Files"), gate: "write", fn: ["variants"], needs: "variants.preview",
        build: (v, c, t) => withProject(c, t, (p) => tr("variants", p, ...many(v, "locale", "--locale"), ...opt(v, "backup", "--backup-root"), ...sd(c))) },
    ] },
    { id: "manifest", title: t("Flutter text list"), fields: [T("arbDir", t("Folder with .arb files"), t("from the project settings")),
      T("template", t("English .arb file"), t("from the project settings"))], actions: [
      { id: "manifest.check", label: t("Check List"), gate: "read", fn: ["manifest.check"],
        build: (v, c, t) => withProject(c, t, (p) => tr("manifest", p, "--check", ...manifestArgs(v), ...sd(c))) },
      { id: "manifest.preview", label: t("Preview"), gate: "preview", fn: ["manifest.dry_run"],
        build: (v, c, t) => withProject(c, t, (p) => tr("manifest", p, "--dry-run", ...manifestArgs(v), ...sd(c))) },
      { id: "manifest.write", label: t("Update List"), gate: "write", fn: ["manifest.write"], needs: "manifest.preview",
        build: (v, c, t) => withProject(c, t, (p) => tr("manifest", p, ...manifestArgs(v), ...sd(c))) },
    ] },
  ] };
}

/** The manifest folder options shared by its three actions. */
function manifestArgs(v: Values): string[] {
  return [...opt(v, "arbDir", "--arb-dir"), ...opt(v, "template", "--template")];
}

/** Run > Review: edit one value, import corrections, quality levels. */
function reviewPage(t: Translate): Page {
  const levelActions = S("what", t("What to do"), [{ value: "queue", label: t("Mark to redo") },
    { value: "approve", label: t("Approve") }, { value: "block", label: t("Lock") }, { value: "unblock", label: t("Unlock") },
    { value: "clear", label: t("Remove the translation") }]);
  return { id: "review", title: t("Review"), cards: [
    { id: "edit", title: t("Edit one translation"), fields: [T("key", t("Text ID")), T("locale", t("Language")),
      T("value", t("Translation")), T("resource", t("Translation file"), t("found automatically")),
      T("accept", t("Problem number to accept"), t("optional")), T("reason", t("Reason")),
      T("backup", t("Folder for backup copies"), t("default"))], actions: [
      { id: "edit.save", label: t("Save Translation"), gate: "write", fn: ["set.value"],
        build: (v, c, t) => setCommand(v, c, t, false),
        confirm: (v, _c, t) => t("Save {value} as the {locale} text of {key}?", { value: text(v, "value"), locale: text(v, "locale"), key: text(v, "key") }) },
      { id: "edit.remove", label: t("Delete Translation"), gate: "delete", fn: ["set.remove"],
        build: (v, c, t) => setCommand(v, c, t, true),
        confirm: (v, _c, t) => t("Delete the {locale} text of {key}? The app then shows English.", { locale: text(v, "locale"), key: text(v, "key") }) },
    ] },
    { id: "import", title: t("Import corrections"), fields: [T("file", t("Corrections file")),
      T("backup", t("Folder for backup copies"), t("default"))], actions: [
      { id: "import.preview", label: t("Preview Import"), gate: "preview", fn: ["import_overrides"],
        build: (v, c, t) => withProject(c, t, (p) => text(v, "file") ? tr("import_overrides", p, text(v, "file"), "--dry-run", ...sd(c))
          : missing(t, t("Corrections file"))) },
      { id: "import.apply", label: t("Import"), gate: "write", fn: ["import_overrides"], needs: "import.preview",
        build: (v, c, t) => withProject(c, t, (p) => text(v, "file") ? tr("import_overrides", p, text(v, "file"),
          ...opt(v, "backup", "--backup-root"), ...sd(c)) : missing(t, t("Corrections file"))) },
    ] },
    { id: "levels", title: t("Review status"), fields: [T("resource", t("Translation file"), t("any")), T("key", t("Text ID"), t("any")),
      T("locale", t("Languages"), t("all")), levelField(t), T("check", t("Problem type"), t("any")),
      C("hasFinding", t("Only with problems")), C("sourceChanged", t("Only where English changed")),
      T("select", t("List of chosen texts (file)"), t("none")), formatField(t), levelActions,
      C("includeTranslated", t("Also redo texts that are translated")), T("reason", t("Reason")),
      T("backup", t("Folder for backup copies"), t("default"))], actions: [
      { id: "levels.list", label: t("Show"), gate: "read", fn: ["levels.list"],
        build: (v, c, t) => withProject(c, t, (p) => tr("levels", "list", p, ...levelFilters(v), "--format", text(v, "format") || "md", ...sd(c))) },
      { id: "levels.detect", label: t("Find Changed English"), gate: "preview", fn: ["levels.detect"],
        build: (_v, c, t) => withProject(c, t, (p) => tr("levels", "detect", p, ...sd(c))) },
      { id: "levels.detectApply", label: t("Mark Changed English as Outdated"), gate: "write", fn: ["levels.detect"], needs: "levels.detect",
        build: (_v, c, t) => withProject(c, t, (p) => tr("levels", "detect", p, "--apply", ...sd(c))) },
      { id: "levels.preview", label: t("Preview"), gate: "preview", fn: ["levels.queue", "levels.approve", "levels.block", "levels.unblock", "levels.clear"],
        build: (v, c, t) => levelsAct(v, c, t, false) },
      { id: "levels.apply", label: t("Apply"), gate: "write", needs: "levels.preview",
        fn: ["levels.queue", "levels.approve", "levels.block", "levels.unblock", "levels.clear"],
        build: (v, c, t) => levelsAct(v, c, t, true),
        // Removing translations is a deletion: it always asks, whatever the confirm option says.
        confirm: (v, _c, t) => v.what === "clear" ? t("Remove the matching translations from the language files? The app then shows English.") : "" },
    ] },
  ] };
}

/** The set command for one value, or its removal. */
function setCommand(v: Values, c: Ctx, t: Translate, remove: boolean): Built {
  if (!c.project) {
    return noProject(t);
  }
  for (const [id, label] of [["key", t("Text ID")], ["locale", t("Language")]] as const) {
    if (!text(v, id)) {
      return missing(t, label);
    }
  }
  // A removal must say why (the CLI refuses it without a reason).
  if (remove && !text(v, "reason")) {
    return missing(t, t("Reason"));
  }
  if (!remove && !text(v, "value")) {
    return missing(t, t("Translation"));
  }
  return tr("set", c.project, text(v, "key"), text(v, "locale"), ...(remove ? ["--remove"] : [text(v, "value")]),
    ...opt(v, "resource", "--resource"), ...opt(v, "accept", "--accept-finding"), ...opt(v, "reason", "--reason"),
    ...opt(v, "backup", "--backup-root"), ...sd(c));
}

/** One levels action (queue, approve, block, unblock, clear) as a dry run or applied. */
function levelsAct(v: Values, c: Ctx, t: Translate, apply: boolean): Built {
  if (!c.project) {
    return noProject(t);
  }
  const what = text(v, "what") || "queue";
  // Clearing, blocking and unblocking record why (the CLI refuses them without a reason).
  if (["clear", "block", "unblock"].includes(what) && !text(v, "reason")) {
    return missing(t, t("Reason"));
  }
  return tr("levels", what, c.project, ...levelFilters(v), ...opt(v, "reason", "--reason"),
    ...(what === "queue" ? flag(v, "includeTranslated", "--include-translated") : []),
    ...(apply ? ["--apply", ...opt(v, "backup", "--backup-root")] : []), ...sd(c));
}

/** Run > Benchmark: the model comparison and its offline tools. */
function benchmarkPage(t: Translate): Page {
  return { id: "benchmark", title: t("Benchmark"), cards: [
    { id: "bench", title: t("Compare models"), fields: [T("round", t("Round number"), "1"), T("candidates", t("Contestants")),
      T("set", t("Test texts file"), t("standard set")), T("locales", t("Languages"), t("all")),
      T("modes", t("Ways to protect placeholders"), t("standard")), T("outputs", t("Answer forms"), t("standard")),
      T("slots", t("Requests at once"), t("standard")), T("phases", t("Parts to run"), t("all")),
      T("fullCombo", t("Fixed method per contestant"), t("optional")), T("numCtx", t("Model memory window"), t("standard")),
      T("out", t("Save results in folder")), T("port", t("Model server port"), t("standard")),
      T("waitGpu", t("Wait for the graphics card, in minutes"), t("standard")), T("showPrompts", t("Sample requests to show"), "0")], actions: [
      { id: "bench.preview", label: t("Preview Requests"), gate: "preview", fn: ["bench_run.dry_run"],
        build: (v) => tr("bench_run", "--dry-run", ...benchArgs(v), ...opt(v, "showPrompts", "--show-prompts")) },
      // A real run: only the inline confirm click sets the owner go-ahead, for that one process.
      { id: "bench.run", label: t("Run Comparison"), gate: "model", fn: ["bench_run.real"], needs: "bench.preview", translationOnly: true,
        build: (v) => tr("bench_run", ...benchArgs(v), "--i-said-run-it"),
        confirm: (v, _c, t) => t("Run the contestant models {candidates} on this PC through the local model server? This click is the go-ahead for this one run only.",
          { candidates: text(v, "candidates") || t("standard") }) },
    ] },
    { id: "blind", title: t("Judging sheets with model names hidden"), fields: [T("in", t("Results folder")),
      T("out", t("Save sheets in folder")), T("set", t("Test texts file"), t("standard set")), T("seed", t("Shuffle number"), t("random"))], actions: [
      { id: "blind.make", label: t("Make Sheets"), gate: "read", fn: ["bench_blind_export"],
        build: (v, _c, t) => !text(v, "in") ? missing(t, t("Results folder")) : !text(v, "out") ? missing(t, t("Save sheets in folder"))
          : tr("bench_blind_export", "--in", text(v, "in"), "--out", text(v, "out"), ...opt(v, "set", "--set"), ...opt(v, "seed", "--seed")) },
    ] },
    { id: "benchReport", title: t("Comparison report"), fields: [T("in", t("Results folder")), T("judgments", t("Filled-in judging file"), t("optional")),
      T("key", t("Answer key file"), t("next to the judging file")), T("out", t("Report file")), T("judge", t("Judged by"), t("optional"))], actions: [
      { id: "benchReport.write", label: t("Write Report"), gate: "read", fn: ["bench_report"],
        build: (v, _c, t) => !text(v, "in") ? missing(t, t("Results folder")) : !text(v, "out") ? missing(t, t("Report file"))
          : tr("bench_report", "--in", text(v, "in"), "--out", text(v, "out"), ...opt(v, "judgments", "--judgments"),
            ...opt(v, "key", "--key"), ...opt(v, "judge", "--judge")) },
    ] },
    { id: "rescore", title: t("Score earlier results again"), fields: [T("in", t("Results folder")),
      T("set", t("Test texts file"), t("standard set")), T("out", t("Save new scores in folder"))], actions: [
      { id: "rescore.run", label: t("Score Again"), gate: "read", fn: ["bench_rescore"],
        build: (v, _c, t) => !text(v, "in") ? missing(t, t("Results folder")) : !text(v, "out") ? missing(t, t("Save new scores in folder"))
          : tr("bench_rescore", "--in", text(v, "in"), "--out", text(v, "out"), ...opt(v, "set", "--set")) },
    ] },
  ] };
}

/** The benchmark options shared by the preview and the real run (the run must match its preview). */
function benchArgs(v: Values): string[] {
  return [...opt(v, "round", "--round"), ...opt(v, "candidates", "--candidates"), ...opt(v, "set", "--set"),
    ...opt(v, "locales", "--locales"), ...opt(v, "modes", "--modes"), ...opt(v, "outputs", "--outputs"),
    ...opt(v, "slots", "--slots"), ...opt(v, "phases", "--phases"), ...opt(v, "fullCombo", "--full-combo"),
    ...opt(v, "numCtx", "--num-ctx"), ...opt(v, "out", "--out"), ...opt(v, "port", "--port"),
    ...opt(v, "waitGpu", "--wait-gpu-minutes")];
}

/** The default values of a card's fields. */
export function defaults(card: Card): Values {
  const out: Values = {};
  card.fields.forEach((f) => { out[f.id] = f.def ?? (f.kind === "check" ? false : ""); });
  return out;
}

/** The functions of one page that are not wired, for the page's plain "not in this version" list. */
export function unwiredOn(pageId: PageId): CliFunction[] {
  return FUNCTIONS.filter((f) => f.page === pageId && f.unwired);
}

/** The words a page shows for an unwired function: its plain name. */
export function functionName(t: Translate, id: string): string {
  const names: Record<string, string> = {
    verify_locales: t("Check translation files"), check_locale_garbage: t("Find unreadable text"),
    "bad_translations.check": t("Look for bad translations"), "bad_translations.purge": t("Forget bad saved translations"),
    "coverage_report.show": t("Progress per language"), "coverage_report.readme": t("Progress table in the README"),
    semantic_check: t("Meaning check"), "nllb_status.setup": t("Download and set up NLLB"),
    "nllb_status.probe": t("Test NLLB"), "bench_run.real": t("Run comparison"), "levels.reject": t("Reject"),
    "redo.attention": t("Translations to review"), "redo.find": t("Engine behind each translation"),
    "redo.check": t("Old generator check"), "redo.preview": t("Preview a redo"), "redo.run": t("Redo with a model"),
    "redo.review": t("Old and new side by side"), "redo.keep": t("Keep new values"), "redo.restore": t("Restore old values"),
    "redo.dismiss": t("Keep as it is"), "projects.approve": t("Allow changes to project files"),
    "projects.revoke": t("Stop changes to project files"),
    "run.dry_run": t("Preview a translation run"), "run.real": t("Translate"),
    "daemon.serve": t("Start background helper"), "daemon.open": t("Open live status page"),
    "build.screens": t("Capture the screens"),
    restore: t("Put back values from a backup"),
    "levels.preview": t("Preview a stricter check"),
  };
  return names[id] || id;
}
