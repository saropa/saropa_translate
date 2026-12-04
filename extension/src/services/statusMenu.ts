/*
 * The status menu (the status bar item's click while the background helper has something to say, and
 * the Status menu command): its entries, its heading, and what a pick does, Cancel This Job included.
 *
 * No vscode import: extension.ts connects the quick pick, the commands, the helper and the
 * notifications, so a test drives the whole flow with fakes.
 */
import { BridgeAnswer } from "../bridge";
import { Action, JobRow, StatusDoc, Translate } from "../types";
import { cancelStuckJob, CancelOutcome, jobName, jobPickItem, stuckJob } from "./cancelStuck";

/** One entry: it runs a command, or cancels the job it carries. */
export interface MenuEntry {
  label: string;
  description?: string;
  command?: string;
  job?: JobRow;
}

/** What the menu needs from the extension. */
export interface MenuHost {
  t: Translate;
  /** False in the reports-only build (features.ts), which offers no job control. */
  translation: boolean;
  /** True when the tool comes inside the extension, so it is not located by hand. */
  toolBundled(): boolean;
  /** True while an alert is off (new wrong translations saved off, or snoozed); optional for older callers. */
  alertsMuted?(): boolean;
  /** The status the last poll read, or null when no helper answered it. */
  lastStatus(): StatusDoc | null;
  /** The status bar item's one-line heading. */
  barHeading(): string;
  /** The one-line heading of the helper's own state in *doc*. */
  stuckHeading(doc: StatusDoc): string | undefined;
  quickPick(items: MenuEntry[], placeHolder: string): Promise<MenuEntry | undefined>;
  run(command: string): Promise<unknown>;
  readStatus(): Promise<StatusDoc>;
  /** Keep a status just read when no poll holds one, so the action has a helper to go to. */
  remember(doc: StatusDoc): void;
  /** One action through the bridge; null when there is no bridge. */
  act(action: Action): Promise<BridgeAnswer | null>;
  notify(severity: CancelOutcome["severity"], text: string): void;
  refresh(): void;
}

/** The menu's entries for the status *doc*, in order. */
export function menuEntries(host: MenuHost, doc: StatusDoc | null): MenuEntry[] {
  const { t, translation } = host;
  const items: MenuEntry[] = [
    // First: the one place that answers "what is running now?" (owner report 2026-12-04).
    { label: t("What Is Running"), command: "saropaTranslate.showRunning" },
    { label: t("Open dashboard"), command: "saropaTranslate.openDashboard" },
    { label: translation ? t("Refresh status") : t("Refresh report"), command: "saropaTranslate.refresh" },
  ];
  // A tool that comes inside the extension is not located by hand.
  if (!host.toolBundled()) {
    items.push({ label: t("Set the translation tool location"), command: "saropaTranslate.chooseRepoFolder" });
  }
  // The setup check prepares translation runs, so the report build does not list it.
  if (translation) {
    items.push({ label: t("Check translation setup"), command: "saropaTranslate.checkSetup" });
  }
  if (doc) {
    items.push({ label: t("Run a job now"), command: "saropaTranslate.runJobNow" },
      { label: t("Pause a job"), command: "saropaTranslate.pauseJob" },
      { label: t("Resume a job"), command: "saropaTranslate.resumeJob" },
      { label: t("Cancel a job"), command: "saropaTranslate.cancelJob" },
      { label: t("Set a job's priority"), command: "saropaTranslate.setJobPriority" },
      { label: t("Move a job in the queue"), command: "saropaTranslate.moveJob" },
      { label: t("Open the dashboard in the browser"), command: "saropaTranslate.openInBrowser" });
  }
  // A muted alert is shown with its fix right here, so a past click never silences alerts unseen.
  if (host.alertsMuted?.()) {
    items.splice(1, 0, { label: t("Turn Alerts Back On"), description: t("Some alerts are off or snoozed"), command: "saropaTranslate.turnAlertsOn" });
  } else if (translation) {
    // Notifications come from the daemon poll, so there is nothing to snooze without it.
    items.push({ label: t("Snooze notifications for 24 hours"), command: "saropaTranslate.snoozeToasts" });
  }
  // First while the helper says the job it waits on cannot start: that is then the thing to do here.
  const stuck = translation ? stuckJob(doc) : null;
  if (stuck) {
    items.unshift({ label: t("Cancel This Job"), description: jobName(stuck), job: stuck });
  }
  return items;
}

/** Show the menu and carry out the pick. */
export async function openStatusMenu(host: MenuHost): Promise<void> {
  const doc = host.lastStatus();
  const items = menuEntries(host, doc);
  // One short line, never the whole tooltip: the rest was cut off. With Cancel This Job on top it is the
  // stuck wait's own line, also while a screen's run holds the bar.
  const heading = items[0].job ? host.stuckHeading(doc!) ?? host.barHeading() : host.barHeading();
  const pick = await host.quickPick(items, heading);
  if (pick?.job) {
    await cancelFromMenu(host, pick.job);
  } else if (pick?.command) {
    await host.run(pick.command);
  }
}

/** Cancel This Job: the pick, the checks and the cancel, then one visible result. */
async function cancelFromMenu(host: MenuHost, offered: JobRow): Promise<void> {
  const { t } = host;
  const outcome = await cancelStuckJob(offered, { t,
    // The same pick Cancel a job shows, with only the offered job in it.
    choose: async (job) => !!(await host.quickPick([jobPickItem(job, t)], t("Choose a job"))),
    // Fix (review): a poll that failed while the menu was open cleared the last status, so no bridge was
    // made and a helper that had just answered was called "not running".
    status: async () => {
      const doc = await host.readStatus();
      host.remember(doc);
      return doc;
    },
    act: (action) => host.act(action) });
  host.notify(outcome.severity, outcome.text);
  // The bar may still show the old wait; every outcome is worth reading again.
  host.refresh();
}
