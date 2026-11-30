/*
 * The sidebar's shape (owner rule R36): three sections, Setup, Audit and Run, each a list of entries
 * with an icon and one plain word. At most one badge: the problem count, on the Audit section.
 * Each section's title bar has a gear (its options, shown as checkboxes) and an overflow menu of its
 * secondary actions.
 *
 * Pure data, no vscode import, so the unit tests check it and package.json against each other.
 */
import { PageId } from "./pageSpecs";
import { Translate } from "./types";

/** One sidebar entry: the page it opens, its icon (a VS Code codicon name) and its one-word label. */
export interface Entry {
  page: PageId;
  icon: string;
  label: string;
}

/** One section: its view id (package.json views) and its entries. */
export interface Section {
  id: "setup" | "audit" | "run";
  view: string;
  title: string;
  entries: Entry[];
}

/** The three sections in display order. */
export function sections(t: Translate): Section[] {
  return [
    { id: "setup", view: "saropaTranslate.setup", title: t("Setup"), entries: [
      { page: "project", icon: "folder", label: t("Project") },
      { page: "engines", icon: "server-process", label: t("Engines") },
      { page: "settings", icon: "settings-gear", label: t("Settings") },
    ] },
    { id: "audit", view: "saropaTranslate.audit", title: t("Audit"), entries: [
      { page: "overview", icon: "dashboard", label: t("Overview") },
      { page: "problems", icon: "warning", label: t("Problems") },
      { page: "reports", icon: "file", label: t("Reports") },
    ] },
    { id: "run", view: "saropaTranslate.run", title: t("Run"), entries: [
      { page: "translate", icon: "globe", label: t("Translate") },
      { page: "review", icon: "checklist", label: t("Review") },
      { page: "benchmark", icon: "pulse", label: t("Benchmark") },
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
  return { value: count, tooltip: t("{count} problems in this project", { count }) };
}

/** One section option: a real extension setting (package.json configuration) shown as a checkbox. */
export interface SectionOption {
  /** Setting key under saropaTranslate. */
  key: string;
  label: string;
  /** Default when the setting is unset (must equal the package.json default). */
  def: boolean;
}

/** The options behind each section's gear, by section id. Each one changes what a page does. */
export function sectionOptions(t: Translate): Record<Section["id"], SectionOption[]> {
  return {
    setup: [
      // Passed as --updates to the setup check (and the fix that follows it).
      { key: "setup.checkUpdates", label: t("Look online for newer versions"), def: true },
      // Passed as --gaps to the PC check.
      { key: "setup.onlyMissing", label: t("Show only what needs a fix"), def: false },
    ],
    audit: [
      // Passed as --doctor to the audit.
      { key: "audit.includeSettingsCheck", label: t("Include the settings check in audits"), def: true },
      // Opens the Problems page when an audit finishes.
      { key: "audit.openProblems", label: t("Open problems after an audit"), def: false },
      // The badge on the Audit section.
      { key: "audit.problemBadge", label: t("Show the problem count"), def: true },
    ],
    run: [
      // Asks in a modal before every change, also after its preview.
      { key: "run.confirmWrites", label: t("Ask before every change"), def: false },
      // Shows the output log after each command.
      { key: "run.showOutput", label: t("Show the output log after each command"), def: false },
    ],
  };
}

/** The option values the page command lines read (pageSpecs Ctx.options), by short name. */
export function ctxOptions(get: (key: string, def: boolean) => boolean): Record<string, boolean> {
  return {
    checkUpdates: get("setup.checkUpdates", true),
    onlyMissing: get("setup.onlyMissing", false),
    includeSettingsCheck: get("audit.includeSettingsCheck", true),
  };
}

/** The overflow (...) actions of each section's title bar: command id suffix and label. */
export function overflowActions(t: Translate): Record<Section["id"], { command: string; label: string }[]> {
  return {
    setup: [
      { command: "chooseProject", label: t("Choose project folder") },
      { command: "chooseRepoFolder", label: t("Choose the saropa_translate folder") },
      { command: "refreshSidebar", label: t("Refresh") },
    ],
    audit: [
      { command: "runAudit", label: t("Run audit") },
      { command: "openDashboard", label: t("Open the report view") },
      { command: "refreshSidebar", label: t("Refresh") },
    ],
    run: [
      { command: "showOutput", label: t("Show the output log") },
      { command: "refreshSidebar", label: t("Refresh") },
    ],
  };
}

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
