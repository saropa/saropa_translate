/*
 * The sidebar's shape and what it shows (owner rule R36, UI reorganization plan 4.1, UX redesign 7.1): three
 * sections, Translate, Check and Setup (W4: the daily task first; Setup is a one-time job, collapsed by default in
 * package.json), each a list of entries with an icon and a plain name. The only extra text is a number that asks
 * for attention, and only five entries have one (Translate, Review, Commit, Problems, Issues), each always in the
 * same unit, named in its tooltip. Two exceptions (owner decision D8 and 7.1): a run row shows its progress words, and
 * a blocked Translate row says its first step in a few words. Status is shown by the matching colored codicon
 * (screens/status.ts) with the word in the tooltip. The Check section carries the problem-count badge; the Translate
 * section carries a run's percent badge only while a translation goes or waits paused. Each
 * section's title bar has a gear (its options, shown as checkboxes) and an overflow menu.
 *
 * Fix (UX redesign 3.1): the blue "next step" dot was a third signal beside the status icon and the count; it is
 * gone. The Translate home says the next step; the sidebar keeps icon and count.
 *
 * Pure data and pure functions, no vscode import, so the unit tests check it and package.json
 * against each other.
 */
import { coverageDetail, coverageOf } from "./screens/coverage";
import type { RepairsData } from "./checks/kinds/repairs";
import { CheckKind, CheckResult, EnginesStatus, PrereqData, ProjectCheck } from "./checks/types";
import { GEAR_OPTIONS, RETIRED_TABS, RUN_VIEW, SECTION_TABS, SectionId, TabId, TAB_IDS } from "./screens/protocol";
import { setupLevel, STATUS_ICONS, StatusLevel } from "./screens/status";
import { TabGate } from "./screens/tab";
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
 * The three sections in display order (W4, owner decision D2): Translate, Check, then Setup. The daily task
 * (translate, watch) comes first; Setup is met through the Translate home's fix buttons and sits last, collapsed
 * by default (package.json "visibility"). The titles are the screen titles word for word (registry.sectionLabel;
 * a test holds them equal). The section ids and view ids stay "run" and "audit" so the person's saved layout and
 * options survive the rename. The screens' own order (protocol.SECTION_IDS) is a contract and is not changed here.
 */
export function sections(t: Translate): Section[] {
  const built: Section[] = [
    // The view id is protocol's RUN_VIEW, so the focus command of Show It and Resume names the same view.
    { id: "run", view: RUN_VIEW, title: t("Translate"), entries: [
      // Every project's status, percent and links, first (plans/overview_status_and_finish.md section 1).
      { tab: "status", icon: "dashboard", label: t("Status") },
      { tab: "translate", icon: "globe", label: t("Translate") },
      // Activity plan section 3: the row after the home opens the one list of what runs, waits and finished today.
      { tab: "activity", icon: "history", label: t("Activity") },
      { tab: "review", icon: "checklist", label: t("Review") },
      // The last stage of a translation: see and save the changed files in Git (UI plan 9.1). Its number is the
      // translation files waiting for a commit (UX redesign 7.1, "Commit 3"). W10 (owner decision D4): the
      // label says the act, "Commit" (was "Finish"); the tab id stays "finish".
      { tab: "finish", icon: "git-commit", label: t("Commit") },
      // A website project's page texts, pages, sitemap and publish gate: the steps after the translations are written.
      { tab: "website", icon: "browser", label: t("Website") },
    ] },
    { id: "audit", view: "saropaTranslate.audit", title: t("Check"), entries: [
      // W9: no Overview row; its language table is the Translate home's (owner decision D3).
      // Fix (UX redesign 7.1): the row's own icon is the error icon, as in the spec sketch; it was "warning".
      { tab: "problems", icon: "error", label: t("Problems") },
      { tab: "reports", icon: "file", label: t("Reports") },
      // The dated run logs, read in place (owner: failed work must leave something to inspect). No number.
      { tab: "logs", icon: "output", label: t("Logs") },
      // The manual tools for a person who reads the language (Edit, It's Fine, Allow This Difference, Add to Glossary,
      // Check Meaning). Last, no number, no status: it is opened on purpose and never asks for attention.
      { tab: "translators", icon: "account", label: t("For Translators"),
        hint: t("For people who read the language. Most projects do not need this page.") },
    ] },
    { id: "setup", view: "saropaTranslate.setup", title: t("Setup"), entries: [
      // W11: Setup is the open project only: its languages, what it does once translations are written, and its own settings.
      { tab: "languages", icon: "list-unordered", label: t("Languages") },
      // What the project does once translations are written (publish, code generation): off until the owner turns a step on.
      { tab: "after", icon: "tasklist", label: t("After Translating") },
      { tab: "projectSettings", icon: "settings-gear", label: t("Project Settings") },
    ] },
    // W11: "This PC": what is the same for every project. Engine and Models (owner ruling: Models right after Engine) come
    // first, then the one central Projects list (its count pill is the registered projects), the Background Helper and PC Settings.
    { id: "pc", view: "saropaTranslate.pc", title: t("This PC"), entries: [
      { tab: "engines", icon: "server-process", label: t("Engine") },
      { tab: "benchmark", icon: "pulse", label: t("Models"),
        hint: t("Choose, download and compare the models that translate.") },
      { tab: "projects", icon: "list-ordered", label: t("Projects") },
      { tab: "helper", icon: "sync", label: t("Background Helper"),
        hint: t("Runs translations in the background while this PC is idle.") },
      { tab: "settings", icon: "settings-gear", label: t("PC Settings") },
    ] },
  ];
  // One order for both surfaces: protocol.SECTION_TABS is the single source of truth for the tab order of a section, so
  // the sidebar rows follow the screen's tabs (Translate home first, then Activity). Before this, Activity sat first in
  // the sidebar and second on the screen. A row whose tab is not listed (none today) sorts last, keeping its written order.
  return built.map((section) => {
    const order = SECTION_TABS[section.id];
    const rank = (tab: TabId): number => {
      const i = order.indexOf(tab);
      return i < 0 ? order.length : i;
    };
    return { ...section, entries: [...section.entries].sort((a, b) => rank(a.tab) - rank(b.tab)) };
  });
}

/** The context value of the Translate row while nothing blocks a run: its inline play icon (owner decision D5). */
export const TRANSLATE_READY_CONTEXT = "saropaTranslateReady";

/**
 * The view that carries the problem-count badge. The Translate view (protocol RUN_VIEW) has the other badge, a running
 * or paused translation's percent (running.ts runBadge).
 */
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
export const ENTRY_CHECKS: Readonly<Partial<Record<TabId, CheckKind>>> = {
  engines: "engines",
  // The project settings check: the language list and the translation files the page shows.
  languages: "projconf",
  // The steps after translation (their own check, so only this row spins while it is read).
  after: "after_run",
  // pc, not settings: the Settings count and its "Checked" time come from the PC check.
  settings: "pc",
  // The project list comes from the settings check (`projects list --json`).
  projects: "settings",
  problems: "repairs",
  issues: "issues",
  reports: "reports",
  // Logs is absent: it has no check of its own (the list is read from disk when shown), so its row never spins and
  // shows no "Checked" time; a shared kind would spin two rows for one check.
  // The saved rows of every project.
  status: "status",
  translate: "flutter",
  review: "review",
  finish: "git",
  // The website's files, languages and publish gate (its own check, so only this row spins while it is read).
  website: "site",
  benchmark: "bench",
};

/**
 * The kind whose result time an entry's "Checked" line shows. Problems and Translate take their
 * numbers from the project check (sidebarState), so their time is that check's, not their spin kind's.
 * Null for a row with no check (Logs): it shows no "Checked" time.
 */
function checkedKind(tab: TabId): CheckKind | null {
  // Status shows the project check's count in its tooltip too, so its time is that check's.
  return tab === "problems" || tab === "translate" || tab === "status" ? "project" : ENTRY_CHECKS[tab] ?? null;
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
  /**
   * W4: what stands between the Translate tab and a run (its controller's gate): the play icon when ready, the first
   * blocked step's words otherwise. Absent or null: neither.
   */
  gate?: TabGate | null;
  /**
   * What runs now (Activity plan surface 2: the sidebar has no run rows; the Activity row spins while anything runs):
   * `window` while a run of this window goes or waits paused (the play icon then hides: a second start would be
   * refused), `any` while that or a background helper job runs.
   */
  busy?: { window: boolean; any: boolean };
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
  /**
   * W4 (owner decision D5): the play icon on the row, shown only on Translate and only when nothing blocks a run.
   * It presses the same Translate button as the home.
   */
  play: boolean;
  /** W4: the first blocked step in a few words ("Start Ollama first"), shown in place of the number; "" for none. */
  blocked: string;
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

/**
 * The texts holding a doubled Flutter plural form (gen-l10n: "the plural part is overridden by a later plural part"),
 * from the newest repairs check. Why here: the project totals do not count them, so a project with hundreds of them
 * showed Problems as clean in the sidebar and the card that fixes them was never opened.
 */
export function doubledPluralTexts(result: CheckResult | null): number {
  const found = goodData<RepairsData>(result)?.data?.plurals;
  // Fixable texts plus the ones left for a hand edit: both are on the card.
  return found ? Math.max(0, Number(found.texts) || 0) + Math.max(0, Number(found.left) || 0) : 0;
}

/** The sidebar sentence for doubled plural forms; it names the button so the row carries its own fix. */
function pluralReason(count: number, t: Translate): string {
  return count === 1
    ? t("1 text has a doubled plural form. Press Finish on [Status](tab:status).")
    : t("{count} texts have a doubled plural form. Press Finish on [Status](tab:status).", { count });
}

/** The two entries that read the project check: Problems and Translate. */
function fromProject(tab: TabId, input: SidebarInput, problems: number | null, t: Translate): Judged | null {
  const result = input.check("project");
  const data = goodData<ProjectCheck>(result)?.data;
  const totals = projectTotals(result);
  const n = input.number;
  // The Translate row says when the check itself is the thing that is wrong. W9: Overview said it before; the
  // home now shows the project check's failure card and the no-files card with their fixes.
  if (tab === "translate") {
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
  // Problems: wrong translations are red, doubtful ones yellow.
  if (totals.broken > 0) {
    return { level: "problem", reason: t("Texts translated wrongly: {count}", { count: n(totals.broken) }) };
  }
  if (totals.warnings > 0) {
    return { level: "attention", reason: t("Texts that may be wrong: {count}", { count: n(totals.warnings) }) };
  }
  // Doubled plural forms are not in the totals; they make the row yellow, and the reason names the card's button.
  const plurals = doubledPluralTexts(input.check("repairs"));
  if (plurals > 0) {
    return { level: "attention", reason: pluralReason(plurals, t) };
  }
  return problems === 0 ? { level: "ok", reason: t("No texts are translated wrongly.") } : null;
}

/**
 * The tabs that show a number, each always in one unit (plan 4.1): Translate the texts its next run would
 * translate, Problems the wrong translations, Issues the open issues. Nothing
 * else gets a number: a Settings or Overview count in a unit nobody could name read as noise.
 */
// Fix (UX redesign 7.1, "Commit 3"): Commit joins the counted tabs with the translation files waiting for a commit.
// Projects joins with the number of registered projects: plain information, so no status and no fix.
// Review has no number: reviewing is optional, so nothing there asks for attention (owner ruling).
export const COUNTED_TABS: readonly TabId[] = ["translate", "finish", "problems", "projects"];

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
    case "finish":
      // The Commit row's unit: translation files changed since the last commit (UX redesign 7.3 wording).
      return count === 1 ? t("1 translation file changed since the last commit")
        : t("{count} translation files changed since the last commit", { count: n });
    case "projects":
      // The Projects row's unit: projects in the tool-wide registry.
      return count === 1 ? t("1 registered project") : t("{count} registered projects", { count: n });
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
 * A blocked Translate row's words (W4, UX redesign 7.1): the first step in two to four words for the row, and the
 * whole sentence for the tooltip. The click opens the home, where the step's fix button is (style guide 7.11: the
 * tooltip says where the fix is). Keyed by translate.ts BlockStep ids; an id this build does not know gives null,
 * so the row keeps its number rather than a guess.
 */
export function blockedWords(step: string | null | undefined, t: Translate): { short: string; sentence: string } | null {
  switch (step) {
    case "engine_checked": return { short: t("Check the engine"), sentence: t("The engine could not be checked.") };
    case "ollama_installed": return { short: t("Install Ollama first"), sentence: t("The engine is not installed.") };
    case "ollama_running": return { short: t("Start Ollama first"), sentence: t("The engine is not running.") };
    case "model_chosen": return { short: t("Choose a model first"), sentence: t("No model is chosen.") };
    case "model_downloaded": return { short: t("Download the model first"), sentence: t("The model is not on this PC.") };
    case "model_fits": return { short: t("Choose a smaller model"), sentence: t("The model is too big for the graphics card.") };
    case "approval": return { short: t("Allow changes first"), sentence: t("Changes to this project are not allowed yet.") };
    default: return null;
  }
}

/** Every entry's icon, color, number and tooltip, plus the Check badge. */
export function sidebarState(input: SidebarInput, t: Translate): SidebarState {
  const totals = input.folder ? projectTotals(input.check("project")) : null;
  // The one count (coverage.ts): the Translate row's number and the Status row's tooltip.
  const counted = input.folder ? coverageOf(goodData(input.check("project"))?.data) : null;
  const warnings = input.option("audit.warningsAsProblems");
  const problems = totals ? totals.broken + (warnings ? totals.warnings : 0) : null;
  const blocked = prereqReason(input.check("prereq"), t);
  const all = sections(t).flatMap((s) => s.entries);
  const parts = all.map((entry) => {
    const tab = entry.tab;
    const own = input.tabs.find((x) => x.id === tab);
    // Problems comes from the project check; Translate, Review and Issues are their tabs' own numbers.
    // Fix (plan 2.3): Translate showed the project's missing slots summed over every language (190,740),
    // while its tab showed what the next run does (499); the row now shows the tab's number.
    // One count everywhere: where the check gave it, Translate shows the texts left, as Status does. The tab's own
    // plan count (without rule-made English) stands in only before the first check.
    let count: number | null = !COUNTED_TABS.includes(tab) ? null : tab === "problems" ? problems
      : tab === "translate" && counted ? counted.left : own?.count ?? null;
    // Without a folder there is no project, so no number may linger from the last one. Projects is tool-wide
    // (the registry, not the open folder), so its count stands with no folder open.
    if (!input.folder && tab !== "projects") {
      count = null;
    }
    let judged: Judged | null = null;
    if (tab === "engines") {
      judged = engines(input.check("engines"), t);
    } else if (input.folder && (tab === "problems" || tab === "translate")) {
      judged = fromProject(tab, input, problems, t);
    }
    // A tab that states its own level knows more than the totals do.
    if (own?.level) {
      judged = { level: own.level, reason: judged?.reason || "" };
    }
    // A missing prerequisite marks the entries where the user starts. W9: the home (Translate) shows the
    // not-available card with its fix, as Overview did.
    if (blocked && (tab === "translate" || tab === "engines")) {
      judged = { level: "attention", reason: blocked };
    }
    // A row spins for a run started from its own tab, or while its one check kind runs.
    // A row without a check kind (Logs) spins only for a run of its own tab.
    const kind = ENTRY_CHECKS[tab];
    const spinning = (tab === "activity" && !!input.folder && !!input.busy?.any) || input.runningTabs.includes(tab) || (!!kind && input.running(kind));
    const level: StatusLevel | null = spinning ? "checking" : judged?.level || null;
    return { entry, own, count, judged, level };
  });
  const gate = input.folder ? input.gate ?? null : null;
  // The play icon only when nothing blocks and no run of this window goes: a second start would be refused as busy.
  const play = !!gate?.ready && !input.busy?.window;
  const words = gate && !gate.ready ? blockedWords(gate.step, t) : null;
  const entries = {} as Record<TabId, EntryState>;
  for (const { entry, own, count, judged, level } of parts) {
    const tab = entry.tab;
    // A row with no check kind has no "Checked" time to show.
    const kindOfTime = checkedKind(tab);
    const checked = kindOfTime ? goodData(input.check(kindOfTime))?.at : undefined;
    const shown = count !== null && count > 0;
    // Only the Translate row carries the gate: the home is where its button and its steps are.
    const stepWords = tab === "translate" ? words : null;
    // The unit line names the number; it says what the reason would, so the reason goes when it shows
    // (one fact once per tooltip). A blocked step's sentence and where its fix is come right after it.
    const lines = [level ? `${entry.label}: ${levelWord(level, t)}` : entry.label,
      shown && !(tab === "translate" && counted) ? unitLine(tab, count, own?.languages, tab === "problems" && warnings, input, t)
        : judged?.reason || entry.hint || "",
      // The same words as the Status screen, the tab header and the status bar.
      (tab === "status" || tab === "translate") && counted ? coverageDetail(t, input.number, counted) : "",
      // Problems counts only the wrong ones, so its number is named as part of the one every screen calls left.
      tab === "problems" && shown && counted ? t("Part of the whole: {line}", { line: coverageDetail(t, input.number, counted) }) : "",
      // The count line hides the reason, so the doubled-plural sentence (with its fix) is its own line on Problems.
      tab === "problems" && shown && input.folder && doubledPluralTexts(input.check("repairs")) > 0
        ? pluralReason(doubledPluralTexts(input.check("repairs")), t) : "",
      stepWords ? `${stepWords.sentence} ${t("Open [Translate](tab:translate) for the step that fixes it.")}` : "",
      checked ? t("Checked {time}", { time: input.time(checked) }) : ""];
    entries[tab] = {
      tab, level,
      icon: level ? STATUS_ICONS[level].icon : entry.icon,
      color: level ? STATUS_ICONS[level].color : null,
      count: shown ? input.number(count) : "",
      tooltip: lines.filter(Boolean).join("\n"),
      play: tab === "translate" && play,
      blocked: stepWords?.short || "",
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
      option("setup.onlyAttention", t("Show only what needs attention")),
    ],
    audit: [
      option("audit.includeSettingsCheck", t("Include the project settings check")),
      option("audit.problemBadge", t("Show the problem count")),
      option("audit.warningsAsProblems", t("Count warnings as problems")),
    ],
    // W11: the machine-wide options moved here from the Setup gear: the daily online check and developer functions are the same
    // for every project. The keys are unchanged, so every saved choice holds.
    pc: [
      option("setup.developerFunctions", t("Show tool developer functions")),
      option("setup.onlineModelCheck", t("Look online for newer versions once a day")),
    ],
    run: [
      // Fix (review): the same switch also governs the translation finish notification (notifier.runFinishedNotice), so
      // the label names both; it said only "while its screen is hidden", which a finish notice shown anyway contradicted.
      option("run.notifyOnEnd", t("Notify when a translation finishes or a run ends while its screen is hidden")),
      option("run.confirmWrites", t("Ask before every file change")),
      // Background work is turned on in one place, the switch on Setup > Settings, so the gear has no copy of it.
    ],
  };
}

// ---- page ids from links -------------------------------------------------------------

/** Ids of the removed form pages that are not tab ids, and the tab that took over what each did. */
const OLD_PAGE_TABS: Readonly<Record<string, TabId>> = {
  // The tool's own build is a developer section of Settings. ("projects" is a real tab again: Setup > Projects.)
  tool: "settings",
  // The project's languages and file setup are on Setup > Languages (there is no Project tab).
  project: "languages",
  // W9: Overview merged into the Translate home, so its old links open the home (protocol.RETIRED_TABS).
  ...RETIRED_TABS,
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
  setup: ["refreshSetup", "openToolLogs", "copyToolLogsPath", "openDataFolder", "chooseRepoFolder", "getStarted"],
  // W4 (UX redesign 7.1): Stop, Pause and Resume left this menu, where they were listed whether or not anything ran;
  // they are icons on each run row now (view/item/context) and stay in the Command Palette. Pause After This Language
  // and Keep Going are icons on the run row too (the page's run bar that held them moved into the sidebar); Open Last
  // Log stays on the home's run panel. All of them stay in the Command Palette.
  run: ["refreshRun"],
  audit: ["refreshAudit", "openReport", "openLogs", "copyLogsPath"],
  // W11: This PC's own menu: refresh its status. The tool logs and data folder stay in the Setup menu.
  pc: ["refreshPc"],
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
/** The status bar item's marker on openScreen: its click is a person's click (style guide 7.16). */
export const STATUS_CLICK = "status";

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
