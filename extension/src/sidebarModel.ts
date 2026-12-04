/*
 * The sidebar's shape and what it shows (owner rule R36, UI reorganization plan 4.1): three sections in
 * job order, Setup, Translate and Check, each a list of entries with an icon and a plain name. The only
 * extra text is a number that asks for attention, and only four entries have one (Translate, Review,
 * Problems, Issues), each always in the same unit, named in its tooltip. Status is shown by the matching
 * colored codicon (screens/status.ts) with the word in the tooltip. The Check section carries one badge,
 * the problem count. The blue dot marks the first stage of the job that is not done. Each section's title
 * bar has a gear (its options, shown as checkboxes) and an overflow menu.
 *
 * Pure data and pure functions, no vscode import, so the unit tests check it and package.json
 * against each other.
 */
import { CheckKind, CheckResult, EnginesStatus, PrereqData, ProjectCheck } from "./checks/types";
import { GEAR_OPTIONS, SectionId, TabId, TAB_IDS } from "./screens/protocol";
import { setupLevel, STATUS_ICONS, StatusLevel } from "./screens/status";
import { Translate } from "./types";

/** One sidebar entry: the screen tab it opens, its icon (a codicon name) and its label. */
export interface Entry {
  tab: TabId;
  icon: string;
  label: string;
  /** A tooltip line that says what the entry is for, when its name alone does not (Compare Models). */
  hint?: string;
}

/** One section: its view id (package.json views) and its entries. */
export interface Section {
  id: SectionId;
  view: string;
  title: string;
  entries: Entry[];
}

/**
 * The three sections in display order: the order of the job (set up, translate, then check). The titles
 * are the screen titles word for word (registry.sectionLabel; a test holds them equal). The section ids
 * and view ids stay "run" and "audit" so the person's saved layout and options survive the rename.
 */
export function sections(t: Translate): Section[] {
  return [
    { id: "setup", view: "saropaTranslate.setup", title: t("Setup"), entries: [
      { tab: "engines", icon: "server-process", label: t("Engine") },
      // The project's own setup (UI plan 4.3a): its languages, file changes, translation files and choices.
      { tab: "languages", icon: "list-unordered", label: t("Languages") },
      // Optional, so it never gets the next-step dot; the tooltip says so (plan 4.1).
      { tab: "benchmark", icon: "pulse", label: t("Compare Models"),
        hint: t("Optional: compare models on this PC before the first translation.") },
      { tab: "settings", icon: "settings-gear", label: t("Settings") },
      // The one tool-wide list of projects (UI plan 4.3b): on/off for background runs and their priority. No number.
      { tab: "projects", icon: "list-ordered", label: t("Projects") },
    ] },
    { id: "run", view: "saropaTranslate.run", title: t("Translate"), entries: [
      { tab: "translate", icon: "globe", label: t("Translate") },
      { tab: "review", icon: "checklist", label: t("Review") },
      // The last stage of a translation: see and save the changed files in Git (UI plan 9.1). No number: the
      // sidebar counts only Translate, Review, Problems and Issues (style guide 2.2).
      { tab: "finish", icon: "git-commit", label: t("Finish") },
    ] },
    { id: "audit", view: "saropaTranslate.audit", title: t("Check"), entries: [
      { tab: "overview", icon: "dashboard", label: t("Overview") },
      { tab: "problems", icon: "warning", label: t("Problems") },
      // The tool's own record of the project's issues; its number is the open broken issues.
      { tab: "issues", icon: "issues", label: t("Issues") },
      { tab: "reports", icon: "file", label: t("Reports") },
    ] },
  ];
}

/** The one view that carries a badge (the problem count). */
export const BADGE_VIEW = "saropaTranslate.audit";

/**
 * The badge for a problem count: none when the count is zero, unknown, or the option is off.
 * VS Code shows a view's badge on the activity-bar icon too.
 */
export function badgeFor(count: number | null, enabled: boolean, t: Translate): { value: number; tooltip: string } | undefined {
  if (!enabled || count === null || count <= 0) {
    return undefined;
  }
  // "1 problems" would be wrong English, so one problem has its own text.
  return { value: count, tooltip: count === 1 ? t("1 problem in this project") : t("{count} problems in this project", { count }) };
}

// ---- what the entries show -------------------------------------------------------

/**
 * The one check kind that makes an entry spin while it runs (its own area, plan 6).
 *
 * Fix: Overview, Problems and Translate all listed the project check, and Settings listed two kinds,
 * so one long project check spun three rows at once and a selected row showed the spinner in a second
 * color. Each row now follows exactly one kind: the project check spins Overview only, and the step
 * itself is told in one place (the activity line, plan section 5.6).
 */
export const ENTRY_CHECKS: Readonly<Record<TabId, CheckKind>> = {
  engines: "engines",
  // The project settings check: the language list and the translation files the page shows.
  languages: "projconf",
  // pc, not settings: the Settings count and its "Checked" time come from the PC check.
  settings: "pc",
  // The project list comes from the settings check (`projects list --json`).
  projects: "settings",
  overview: "project",
  problems: "repairs",
  issues: "issues",
  reports: "reports",
  translate: "flutter",
  review: "review",
  finish: "git",
  benchmark: "bench",
};

/**
 * The kind whose result time an entry's "Checked" line shows. Problems and Translate take their
 * numbers from the project check (sidebarState), so their time is that check's, not their spin kind's.
 */
function checkedKind(tab: TabId): CheckKind {
  return tab === "problems" || tab === "translate" ? "project" : ENTRY_CHECKS[tab];
}

/** What the sidebar is worked out from. */
export interface SidebarInput {
  /** The newest result of a kind, or null (scheduler.get). */
  check(kind: CheckKind): CheckResult | null;
  running(kind: CheckKind): boolean;
  /** The tabs with a run under way. */
  runningTabs: readonly TabId[];
  /**
   * Each tab controller's own count and level (the same numbers the tab strips show). `languages` is how
   * many languages a count spans, given only by Translate, for its tooltip.
   */
  tabs: readonly { id: TabId; count: number | null; level?: StatusLevel; languages?: number }[];
  /** A C-F gear option. */
  option(key: string): boolean;
  /** True when a folder is open. */
  folder: boolean;
  /** A clock time or date for a tooltip. */
  time(iso: string): string;
  /** Digits with thousands separators. */
  number(value: number): string;
}

/** How one entry looks. */
export interface EntryState {
  tab: TabId;
  /** The codicon: the status icon when the entry has a status, else its own. */
  icon: string;
  /** Theme color id of the status, or null for the normal color. */
  color: string | null;
  level: StatusLevel | null;
  /** The number beside the label, or "" for none. */
  count: string;
  tooltip: string;
  /** The blue "next step" dot: on the first entry of the job that is not done (firstUnfinished). */
  dot: boolean;
}

export interface SidebarState {
  entries: Record<TabId, EntryState>;
  /** The Check badge count, or null. */
  badge: number | null;
  /** The problem count of the project (broken, plus warnings when that option is on), or null. */
  problems: number | null;
}

/** The status word of a level (style guide 5.4). */
export function levelWord(level: StatusLevel, t: Translate): string {
  const words: Record<StatusLevel, string> = {
    ok: t("OK"), attention: t("Needs attention"), problem: t("Problem"), checking: t("Checking"),
  };
  return words[level];
}

/**
 * The data of a result that is safe to count: this check's data, else the last good one kept beside a
 * failure. Its time goes with it.
 */
export function goodData<T>(result: CheckResult | null): { at: string; data: T } | null {
  if (!result) {
    return null;
  }
  if (result.ok && result.data) {
    return { at: result.at, data: result.data as T };
  }
  return (result.lastGood as { at: string; data: T } | null) || null;
}

/** The project check's counts, or null when it has none (never checked, failed, or no translation files). */
export function projectTotals(result: CheckResult | null): ProjectCheck["totals"] | null {
  const good = goodData<ProjectCheck>(result);
  // A failed or empty state carries zeros that must not read as a clean project (contract).
  if (!good || good.data.state === "failed" || good.data.state === "no_files") {
    return null;
  }
  return good.data.totals || null;
}

/** One level and the one-line reason behind it. */
interface Judged {
  level: StatusLevel;
  reason: string;
}

/** Why nothing can be checked, when the prerequisite check says so. */
export function prereqReason(result: CheckResult | null, t: Translate): string | null {
  const state = result?.ok ? (result.data as PrereqData | null)?.state : null;
  switch (state) {
    case "no_python": return t("Python is needed.");
    case "old_python": return t("A newer Python is needed.");
    case "no_tool": return t("The tool files are missing.");
    // No folder is not a fault of any entry; the screens show their own card.
    default: return null;
  }
}

/** The Engines entry: not ready, or a better model is available (plan 6 and 8). */
function engines(result: CheckResult | null, t: Translate): Judged | null {
  const data = goodData<EnginesStatus>(result)?.data;
  if (!data) {
    return null;
  }
  if (data.ollama?.installed === false) {
    // Not set up yet is a warning, decided in one place with the Setup screens.
    return { level: setupLevel("ollama.missing"), reason: t("The engine is not installed.") };
  }
  if (data.ollama?.running === false) {
    return { level: "attention", reason: t("The engine is not running.") };
  }
  switch (data.default?.state) {
    case "old": return { level: "attention", reason: t("A better model is available.") };
    case "not_installed": return { level: "attention", reason: t("The model is not on this PC.") };
    case "too_big": return { level: "attention", reason: t("The model is too big for the graphics card.") };
    case "current": return { level: "ok", reason: t("The engine is ready.") };
    // A shape this build does not know gets no color rather than a false green.
    default: return null;
  }
}

/** The three entries that read the project check: Overview, Problems and Translate. */
function fromProject(tab: TabId, input: SidebarInput, problems: number | null, t: Translate): Judged | null {
  const result = input.check("project");
  const data = goodData<ProjectCheck>(result)?.data;
  const totals = projectTotals(result);
  const n = input.number;
  // Overview says when the check itself is the thing that is wrong.
  if (tab === "overview") {
    if ((result && !result.ok) || data?.state === "failed") {
      return { level: "problem", reason: t("The check did not finish.") };
    }
    if (data?.state === "no_files") {
      return { level: "attention", reason: t("No translation files found.") };
    }
  }
  // No counts means no color: never a green for a project that was not read.
  if (!totals) {
    return null;
  }
  if (tab === "translate") {
    // Yellow comes only from the Translate tab's own level, which its Translate button clears (plan 4.1:
    // a row is yellow only when its tab shows the same level with the fix). The project totals count
    // texts the next run may not cover, so here they only give the green of a fully translated project.
    return totals.missing === 0 ? { level: "ok", reason: t("Every text is translated.") } : null;
  }
  // Overview and Problems: wrong translations are red, doubtful or not yet translated ones yellow.
  if (totals.broken > 0) {
    return { level: "problem", reason: t("Texts translated wrongly: {count}", { count: n(totals.broken) }) };
  }
  if (totals.warnings > 0) {
    return { level: "attention", reason: t("Texts that may be wrong: {count}", { count: n(totals.warnings) }) };
  }
  if (tab === "overview" && totals.missing > 0) {
    return { level: "attention", reason: t("Texts not translated yet: {count}", { count: n(totals.missing) }) };
  }
  return problems === 0 ? { level: "ok", reason: t("No texts are translated wrongly.") } : null;
}

/**
 * The tabs that show a number, each always in one unit (plan 4.1): Translate the texts its next run would
 * translate, Review the texts waiting, Problems the wrong translations, Issues the open issues. Nothing
 * else gets a number: a Settings or Overview count in a unit nobody could name read as noise.
 */
export const COUNTED_TABS: readonly TabId[] = ["translate", "review", "problems", "issues"];

/**
 * The tooltip line that names a number's unit, so "499" beside Translate is never a guess. One text has
 * its own sentence, since "1 texts" is wrong English.
 */
function unitLine(tab: TabId, count: number, languages: number | undefined, warnings: boolean, input: SidebarInput,
  t: Translate): string {
  const n = input.number(count);
  switch (tab) {
    case "translate":
      // The language count is known only from the Translate tab's own plan; without it the unit still holds.
      if (languages === undefined || languages <= 0) {
        return count === 1 ? t("1 text to translate") : t("{count} texts to translate", { count: n });
      }
      if (languages === 1) {
        return count === 1 ? t("1 text to translate in 1 language") : t("{count} texts to translate in 1 language", { count: n });
      }
      return count === 1 ? t("1 text to translate in {languages} languages", { languages: input.number(languages) })
        : t("{count} texts to translate in {languages} languages", { count: n, languages: input.number(languages) });
    case "review":
      return count === 1 ? t("1 text waiting for review") : t("{count} texts waiting for review", { count: n });
    case "problems":
      // With the gear option on, the number also holds texts that may be wrong, and the unit says so.
      if (warnings) {
        return count === 1 ? t("1 text translated wrongly or that may be wrong")
          : t("{count} texts translated wrongly or that may be wrong", { count: n });
      }
      return count === 1 ? t("1 text translated wrongly") : t("{count} texts translated wrongly", { count: n });
    default:
      return count === 1 ? t("1 open issue") : t("{count} open issues", { count: n });
  }
}

/**
 * The entry that gets the blue dot: the first entry of the first stage of the job that is not done (plan
 * 4.1), or null when nothing known is left to do. A stage whose state is not known yet is passed over, so
 * the dot never guesses.
 *
 *   1. Setup: the engine is not ready, or the tool cannot run (a missing prerequisite).
 *   2. Translate: texts to translate, then texts waiting for review.
 *   3. Check: the project was never checked (where a new user starts), then wrong translations.
 *
 * Compare Models and Settings are never a stage: both are optional.
 */
function firstUnfinished(levels: Partial<Record<TabId, StatusLevel | null>>, counts: Partial<Record<TabId, number | null>>,
  input: SidebarInput, blocked: boolean): TabId | null {
  const engine = levels.engines;
  // A spinning engine row has no verdict yet; only a known warning or failure keeps Setup open.
  if (blocked || engine === "attention" || engine === "problem") {
    return "engines";
  }
  // Every later stage is about the open project; without a folder there is nothing to point at.
  if (!input.folder) {
    return null;
  }
  if ((counts.translate ?? 0) > 0) {
    return "translate";
  }
  if ((counts.review ?? 0) > 0) {
    return "review";
  }
  if (!input.check("project")) {
    return "overview";
  }
  return (counts.problems ?? 0) > 0 ? "problems" : null;
}

/** Every entry's icon, color, number and tooltip, plus the Check badge. */
export function sidebarState(input: SidebarInput, t: Translate): SidebarState {
  const totals = input.folder ? projectTotals(input.check("project")) : null;
  const warnings = input.option("audit.warningsAsProblems");
  const problems = totals ? totals.broken + (warnings ? totals.warnings : 0) : null;
  const blocked = prereqReason(input.check("prereq"), t);
  const all = sections(t).flatMap((s) => s.entries);
  // Worked out for every entry first, so the dot can look across stages before any row is drawn.
  const parts = all.map((entry) => {
    const tab = entry.tab;
    const own = input.tabs.find((x) => x.id === tab);
    // Problems comes from the project check; Translate, Review and Issues are their tabs' own numbers.
    // Fix (plan 2.3): Translate showed the project's missing slots summed over every language (190,740),
    // while its tab showed what the next run does (499); the row now shows the tab's number.
    let count: number | null = !COUNTED_TABS.includes(tab) ? null : tab === "problems" ? problems : own?.count ?? null;
    // Without a folder there is no project, so no number may linger from the last one.
    if (!input.folder) {
      count = null;
    }
    let judged: Judged | null = null;
    if (tab === "engines") {
      judged = engines(input.check("engines"), t);
    } else if (input.folder && (tab === "overview" || tab === "problems" || tab === "translate")) {
      judged = fromProject(tab, input, problems, t);
    } else if (tab === "review" && count !== null) {
      // No reason line beside a number: the unit line below already says how many texts wait.
      judged = count > 0 ? { level: "attention", reason: "" }
        : { level: "ok", reason: t("Nothing is waiting.") };
    }
    // A tab that states its own level knows more than the totals do.
    if (own?.level) {
      judged = { level: own.level, reason: judged?.reason || "" };
    }
    // A missing prerequisite marks the entries where the user starts.
    if (blocked && (tab === "overview" || tab === "engines")) {
      judged = { level: "attention", reason: blocked };
    }
    // A row spins for a run started from its own tab, or while its one check kind runs.
    const spinning = input.runningTabs.includes(tab) || input.running(ENTRY_CHECKS[tab]);
    const level: StatusLevel | null = spinning ? "checking" : judged?.level || null;
    return { entry, own, count, judged, level };
  });
  const levels = Object.fromEntries(parts.map((p) => [p.entry.tab, p.judged?.level ?? null]));
  const counts = Object.fromEntries(parts.map((p) => [p.entry.tab, p.count]));
  const next = firstUnfinished(levels, counts, input, !!blocked);
  const entries = {} as Record<TabId, EntryState>;
  for (const { entry, own, count, judged, level } of parts) {
    const tab = entry.tab;
    const checked = goodData(input.check(checkedKind(tab)))?.at;
    const dot = tab === next;
    const shown = count !== null && count > 0;
    // The unit line names the number; it says what the reason would, so the reason goes when it shows
    // (one fact once per tooltip).
    const lines = [level ? `${entry.label}: ${levelWord(level, t)}` : entry.label,
      shown ? unitLine(tab, count, own?.languages, tab === "problems" && warnings, input, t) : judged?.reason || entry.hint || "",
      dot ? t("Next step.") : "",
      checked ? t("Checked {time}", { time: input.time(checked) }) : ""];
    entries[tab] = {
      tab, level, dot,
      icon: level ? STATUS_ICONS[level].icon : entry.icon,
      color: level ? STATUS_ICONS[level].color : null,
      count: shown ? input.number(count) : "",
      tooltip: lines.filter(Boolean).join("\n"),
    };
  }
  return { entries, problems, badge: input.option("audit.problemBadge") && problems ? problems : null };
}

/** A tooltip time: the 12-hour clock for today, else the date. */
export function clockTime(iso: string, now: Date, lang: string): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) {
    return iso;
  }
  return at.toDateString() === now.toDateString()
    ? at.toLocaleTimeString(lang, { hour: "numeric", minute: "2-digit", hour12: true })
    : at.toLocaleDateString(lang, { month: "short", day: "numeric", year: "numeric" });
}

// ---- opening a row ---------------------------------------------------------------------

/** The row a link asks a tab to select: the second argument of the openScreen command. */
export interface RowSelection {
  problemId?: string;
  key?: string;
  locale?: string;
}

/**
 * Keep only the three known text fields; null when there is nothing to select. A command link can
 * carry anything, so nothing else is passed on to a tab.
 */
export function rowSelection(value: unknown): RowSelection | null {
  if (!value || typeof value !== "object") {
    return null;
  }
  const row: RowSelection = {};
  for (const name of ["problemId", "key", "locale"] as const) {
    const field = (value as Record<string, unknown>)[name];
    // Long enough for any text ID; longer is not something this extension made.
    if (typeof field === "string" && field && field.length <= 500) {
      row[name] = field;
    }
  }
  return Object.keys(row).length ? row : null;
}

// ---- gear options and overflow menus -------------------------------------------------

/** One section option: a real extension setting (package.json configuration) shown as a checkbox. */
export interface SectionOption {
  /** Setting key under saropaTranslate. */
  key: string;
  label: string;
  /** Default when the setting is unset (screens/protocol.ts GEAR_OPTIONS; package.json repeats it). */
  def: boolean;
  /** Why the option cannot be turned on yet; its tick is ignored. */
  disabled?: string;
}

/** The options behind each section's gear (contract C-F), by section id. */
export function sectionOptions(t: Translate): Record<SectionId, SectionOption[]> {
  // The default comes from the one list the screens read, so menu and screen cannot disagree.
  const option = (key: string, label: string, disabled?: string): SectionOption => ({ key, label, def: GEAR_OPTIONS[key], disabled });
  return {
    setup: [
      option("setup.developerFunctions", t("Show tool developer functions")),
      option("setup.onlineModelCheck", t("Look online for newer versions once a day")),
      option("setup.onlyAttention", t("Show only what needs attention")),
    ],
    audit: [
      option("audit.includeSettingsCheck", t("Include the project settings check")),
      option("audit.problemBadge", t("Show the problem count")),
      option("audit.warningsAsProblems", t("Count warnings as problems")),
    ],
    run: [
      option("run.notifyOnEnd", t("Notify when a run ends while its screen is hidden")),
      option("run.confirmWrites", t("Ask before every file change")),
      // Idle runs work now (plan 9.2): a plain switch, off by default; Settings shows what stops them and the fix.
      option("run.backgroundWhenIdle", t("Translate in the background when the PC is idle")),
    ],
  };
}

// ---- page ids from links -------------------------------------------------------------

/** Ids of the removed form pages that are not tab ids, and the tab that took over what each did. */
const OLD_PAGE_TABS: Readonly<Record<string, TabId>> = {
  // The tool's own build is a developer section of Settings. ("projects" is a real tab again: Setup > Projects.)
  tool: "settings",
  // The project's languages and file setup are on Overview (there is no Project tab).
  project: "overview",
};

/** The tab for a page id given to openPage (a tab id, or an old page id); null for anything else. */
export function tabOfPage(id: unknown): TabId | null {
  if (typeof id !== "string") {
    return null;
  }
  if ((TAB_IDS as readonly string[]).includes(id)) {
    return id as TabId;
  }
  // hasOwnProperty: an id such as "constructor" from a link must not read the prototype.
  return Object.prototype.hasOwnProperty.call(OLD_PAGE_TABS, id) ? OLD_PAGE_TABS[id] : null;
}

/** The overflow (...) actions of each section's title bar, in menu order: command id suffixes. */
export const OVERFLOW_ACTIONS: Readonly<Record<SectionId, readonly string[]>> = {
  // chooseRepoFolder is shown only while the tool does not come inside the extension (package.json `when`).
  // Get Started is the first stage's guide, so it lives in Setup's menu (plan 4.1), last as the optional item.
  setup: ["refreshSetup", "openToolLogs", "openDataFolder", "chooseRepoFolder", "getStarted"],
  // Pause and Resume sit beside Stop: the same run, the same menu (owner bug "need pause+resume"). Pause After
  // This Language shows only while a run over several languages goes (package.json `when`).
  run: ["refreshRun", "stopRun", "pauseRun", "pauseRunAfterLanguage", "keepRunGoing", "resumeRun", "openLastLog"],
  audit: ["refreshAudit", "openReport", "openLogs"],
};

/**
 * The optional Get Started walkthrough (plan choice C4). Its `when` clause in package.json is this key,
 * which only the Setup menu item sets: until then VS Code has no walkthrough to list or open by itself.
 */
export const GET_STARTED_CONTEXT = "saropaTranslate.getStarted";

/**
 * The third openScreen argument of a sidebar row's click. Only that click clears the sidebar's selection
 * afterwards; links, the palette and notifications open screens without touching the sidebar.
 */
export const SIDEBAR_CLICK = "sidebar";

/** The walkthrough id in package.json; VS Code addresses it as "<extension id>#<this>". */
export const WALKTHROUGH_ID = "getStarted";

/**
 * The key set when a tab is opened; a walkthrough step is done when its tab's key is set. Needed
 * because every step button runs the same command, so completion by command would tick them all.
 */
export function openedContext(tab: string): string {
  return `saropaTranslate.opened.${tab}`;
}

/** The context key that hides the "locate the tool" actions when the tool is inside the extension. */
export const BUNDLED_CONTEXT = "saropaTranslate.toolBundled";

/**
 * Says something at most once per session (owner F5 report: one warning per caller stacked up).
 * The first call returns true; every later call returns false until reset (a new folder was set).
 */
export class OncePerSession {
  private said = false;

  /** True only the first time. */
  take(): boolean {
    if (this.said) {
      return false;
    }
    this.said = true;
    return true;
  }

  /** Allow one more notice (after the folder changed, a new problem deserves one). */
  reset(): void {
    this.said = false;
  }
}
