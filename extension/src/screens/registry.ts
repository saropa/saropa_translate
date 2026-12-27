/*
 * The tab registry: every tab controller, its label and its screen. The one place that lists them,
 * so the screens, the sidebar (W2-1) and the inventory test (W1-C: the union of TABS[*].controls)
 * agree.
 *
 * No vscode import.
 */
import { Translate } from "../types";
import { SECTION_IDS, SECTION_TABS, SectionId, TAB_IDS, TabId } from "./protocol";
import { TabController } from "./tab";
import { controller as activity } from "./tabs/activity";
import { controller as after } from "./tabs/after";
import { controller as benchmark } from "./tabs/benchmark";
import { controller as languages } from "./tabs/languages";
import { controller as logs } from "./tabs/logs";
import { controller as engines } from "./tabs/engines";
import { controller as finish } from "./tabs/finish";
import { controller as issues } from "./tabs/issues";
import { controller as problems } from "./tabs/problems";
import { controller as projects } from "./tabs/projects";
import { controller as status } from "./tabs/status";
import { controller as reports } from "./tabs/reports";
import { controller as review } from "./tabs/review";
import { controller as settings, helperController as helper, projectSettingsController as projectSettings } from "./tabs/settings";
import { controller as translate } from "./tabs/translate";
import { controller as translators } from "./tabs/translators";
import { controller as website } from "./tabs/website";
import { wrapTab } from "./tabs/tabTrap";

/** Every tab controller, in TAB_IDS order. */
// W9: Overview is not a tab any more. Its controller (tabs/overview.ts) is the shared language table and project
// check actions that Translate, Problems, Languages and Reports run with their own context.
// Logs (the dated run logs, read in place) is the last Check tab.
// Activity (the one list of what runs and waits) follows the Translate home.
// Every controller is wrapped once here (audit G4): an op or confirm that throws is logged with the tab and op named and its
// busy state released, then rethrown to the host, whose dispatch catch draws the failure in the clicked card. So no tab op can
// fail unseen, whichever tab it is and whether or not the tab traps its own errors.
export const TABS: readonly TabController[] = [engines, languages, after, settings, helper, projectSettings, projects, benchmark, status, translate, activity, review, finish, problems,
  issues, reports, logs, website, translators].map(wrapTab);

/** The controller of a tab. */
export function controllerOf(tab: TabId): TabController {
  // TABS covers TAB_IDS (a test checks it), so the lookup always succeeds.
  return TABS.find((c) => c.id === tab)!;
}

/**
 * The tab labels (style guide 3.1: tabs are one noun). "Models" (tab id "benchmark") names the model choice, by owner
 * ruling: it was "Compare Models", and "Benchmark" before, which named the tool, not what the tab does. The sidebar uses the same words.
 */
export function tabLabel(tab: TabId, t: Translate): string {
  const labels: Record<TabId, string> = {
    status: t("Status"), engines: t("Engine"), languages: t("Languages"), after: t("After Translating"), benchmark: t("Models"), settings: t("PC Settings"), projects: t("Projects"),
    // W11: the Background Helper and Project Settings screens left Settings.
    helper: t("Background Helper"), projectSettings: t("Project Settings"),
    // W10 (owner decision D4): "Finish" said nothing of the act; the tab commits translation files. The tab id stays
    // "finish" (a contract: links, saved state and the inventory name it).
    translate: t("Translate"), activity: t("Activity"), review: t("Review"), finish: t("Commit"),
    problems: t("Problems"), issues: t("Issues"), reports: t("Reports"), logs: t("Logs"), website: t("Website"), translators: t("For Translators"),
  };
  return labels[tab];
}

/**
 * The screen titles ("Saropa Translate: Check" is the editor tab; the header adds the project). They are
 * the sidebar section names word for word (owner ruling: screen titles equal sidebar names); the sidebar
 * keeps its own copy, without the controllers, and sidebar.test.ts holds the two equal. "Check" replaces "Audit", a word the style guide bans (3.3);
 * "Translate" replaces "Run", which named no stage of the job.
 */
export function sectionLabel(section: SectionId, t: Translate): string {
  const labels: Record<SectionId, string> = { setup: t("Setup"), run: t("Translate"), audit: t("Check"), pc: t("This PC") };
  return labels[section];
}

/** The first tab of a screen, opened when nothing else is asked for. */
export function firstTab(section: SectionId): TabId {
  // The Translate screen still opens on its home: Status is first in the list, but it is opened by a click.
  return section === "run" ? "translate" : SECTION_TABS[section][0];
}

/** Self-check used by the tests: every id has one controller in the right screen. */
export function registryProblems(): string[] {
  const problems: string[] = [];
  for (const id of TAB_IDS) {
    const found = TABS.filter((c) => c.id === id);
    if (found.length !== 1) {
      problems.push(`${id}: ${found.length} controllers`);
    }
  }
  for (const section of SECTION_IDS) {
    for (const id of SECTION_TABS[section]) {
      const c = TABS.find((x) => x.id === id);
      if (c && c.section !== section) {
        problems.push(`${id}: section ${c.section}, expected ${section}`);
      }
    }
  }
  return problems;
}
