/*
 * The one activity line (reorganization plan 5.6): what is running now, shared by the screen header and
 * the status bar. It names the check, shows done of total when the work counts, and the time already
 * spent. Never an estimate of what is left.
 *
 * Pure (state in, text out), so both users and the tests read the same rules. No vscode import.
 */
import { CheckKind } from "./checks/types";
import { ProgressEvent } from "./progressLine";
import { TabId } from "./screens/protocol";
import { Translate } from "./types";

/** The plain name of each check, used when it reports no step of its own and in failure lines. */
export function checkName(kind: CheckKind, t: Translate): string {
  const names: Record<CheckKind, string> = {
    prereq: t("Python and tool files"),
    project: t("Project texts"),
    history: t("Progress over time"),
    repairs: t("Safe repairs"),
    projconf: t("Project settings"),
    engines: t("Engine"),
    keys: t("Online service access"),
    pc: t("This PC"),
    settings: t("Tool settings"),
    review: t("Review list"),
    flutter: t("Flutter text list"),
    reports: t("Reports"),
    bench: t("Model comparisons"),
    review_all: t("Review list for all projects"),
    issues: t("Reported issues"),
    git: t("Changed files in Git"),
    after_run: t("Steps after translation"),
    app_files: t("App's copies of the translation files"),
    holding: t("Texts waiting to be saved"),
    failed: t("Failed translations report"),
    site: t("Website pages and languages"),
    readiness: t("Translation readiness"),
    brands: t("Brand words"),
    handover: t("Texts for an AI tool"),
    status: t("Status of every project"),
  };
  return names[kind];
}

/**
 * The plain words of one declared step (CheckStep.id), or undefined for an id with no words: the step part is then left
 * out of the line rather than showing an internal ID. Each kind declares its own ids; this is the one place with words.
 */
export function stepName(id: string, t: Translate): string | undefined {
  const names: Record<string, string> = {
    progress_history: t("Reading progress over time"),
    bad_translations: t("Looking for wrong translations"),
    review_all_levels: t("Reading every project"),
    review_all_stricter: t("Checking every project against newer checks"),
    reports_guard: t("Reading the check before saving"),
    reports_publish: t("Reading the check before every publish"),
    reports_merge: t("Reading the check before every merge"),
    reports_readme: t("Reading the coverage summary"),
    reports_gate: t("Checking release readiness"),
    pc_profile: t("Reading this PC's hardware"),
    pc_live: t("Measuring free memory and disk space"),
    pc_setup: t("Checking the tool's setup"),
    pc_helper: t("Checking the background helper"),
    pc_signals: t("Reading the helper's signals"),
    settings_show: t("Reading the tool's settings"),
    settings_history: t("Reading past settings changes"),
    settings_projects: t("Listing the projects"),
    site_status: t("Reading the website's pages"),
    site_scope: t("Reading the website's languages"),
    engines_status: t("Checking the installed engines"),
    engines_online: t("Looking up engines online"),
    engines_old: t("Counting texts made by an earlier engine"),
    engines_llama: t("Checking the local model runner"),
    flutter_plan: t("Counting the texts to translate"),
    flutter_regional: t("Checking regional English"),
    flutter_varieties: t("Comparing regional differences"),
    flutter_manifest: t("Checking the Flutter text list"),
    after_run_list: t("Reading the steps after translating"),
    after_run_presets: t("Reading the ready-made steps"),
    after_run_interpreters: t("Looking for installed Python"),
    brands_list: t("Reading the project's own terms"),
    brands_suggest: t("Looking through the English texts for names"),
    handover_plan: t("Working out the handover plan"),
    handover_list: t("Reading the saved handover briefs"),
    projconf_show: t("Reading the project's settings"),
    projconf_save: t("Checking for unsaved settings"),
  };
  return names[id];
}

/** The tab whose screen shows a check's result and its failure card: where a click on a failure goes. */
export const CHECK_TAB: Readonly<Record<CheckKind, TabId>> = {
  // W9: Overview's checks are shown by the Translate home (the language table, Progress over time and the not-available
  // card), and the project settings check by Setup > Languages (its list, files and notes).
  prereq: "translate", project: "translate", history: "translate", repairs: "problems", projconf: "languages",
  engines: "engines", keys: "engines", pc: "settings", settings: "settings", review: "review",
  flutter: "translate", reports: "reports", bench: "benchmark", review_all: "review", issues: "issues",
  // The Git state is shown on Translate > Finish, so a failed read is fixed there.
  git: "finish",
  // The steps after translation are shown on Setup > After Translating, so a failed read is fixed there.
  after_run: "after",
  // The texts not yet in the app's files are shown in Problems' Repairs card, beside Run Update.
  app_files: "problems",
  // The Translate home shows texts waiting to be saved, with the button that saves them.
  holding: "translate",
  // The report of failed translations is Problems' Failed translations card.
  failed: "problems",
  // The website's files, languages and publish gate are shown on Translate > Website.
  site: "website",
  // The readiness line stands above the Translate button.
  readiness: "translate",
  // The brand words and their suggested words are the Brand words fold of Setup > Languages.
  brands: "languages",
  // The texts that need an AI coding tool are Problems' Brief for AI Tool card.
  handover: "problems",
  status: "status",
};

/** What the scheduler is asked about running checks. */
export interface RunningChecks {
  isRunning(kind: CheckKind): boolean;
  /** ISO time the kind's current run began, or null. */
  runningSince?(kind: CheckKind): string | null;
}

/** What the scheduler is asked about the step a running check is in. */
export interface RunningSteps {
  step?(kind: CheckKind): { id: string; index: number; total: number; since: string } | null;
}

/**
 * The check the activity line speaks for, among `kinds`: the one running longest, so the line does not
 * jump to every short check started after it. The prerequisite check is named only when nothing else
 * runs: it is the quick first step of everything.
 */
export function leadingCheck(kinds: readonly CheckKind[], checks: RunningChecks): CheckKind | undefined {
  const running = kinds.filter((k) => checks.isRunning(k));
  const real = running.filter((k) => k !== "prereq");
  // A kind with no known start sorts last; the sort is stable, so ties keep the caller's order.
  const since = (k: CheckKind) => checks.runningSince?.(k) || "\uffff";
  return (real.length ? real : running).sort((a, b) => (since(a) < since(b) ? -1 : since(a) > since(b) ? 1 : 0))[0];
}

/** The activity of one running check. */
export interface Activity {
  /** The step the check reports, else "Checking: <the check's name>". */
  label: string;
  /**
   * The check's name alone, only when the label is that name with "Checking:" in front. A screen with its own
   * lead-in ("Checking for the first time: ...", kit.js firstCheck) uses it, so "Checking" is said once.
   */
  name?: string;
  done?: number;
  total?: number;
  /** ISO time the work began; absent when unknown, and then no elapsed time is shown. */
  since?: string;
  /**
   * The command of several the check is on, in plain words, with when it began (ISO, the scheduler's clock). Absent
   * for a check that declares no steps or an unknown one.
   */
  step?: { label: string; index: number; total: number; since?: string };
}

/**
 * The activity of a running check, from its newest progress line. `step` is the scheduler's declared step for the
 * kind (Scheduler.step), if any.
 */
export function checkActivity(kind: CheckKind, progress: ProgressEvent | null, since: string | null, t: Translate,
  step?: { id: string; index: number; total: number; since: string } | null): Activity {
  const stepLabel = step ? stepName(step.id, t) : undefined;
  const counted = progress && progress.total !== undefined;
  const name = checkName(kind, t);
  return {
    // A reported step is already a whole statement ("Reading German translations"). A check's name alone is not,
    // so only then is "Checking:" added; always adding it gave "Checking: Reading ..." (owner report).
    // The bare name travels beside it, or the first-check card read "Checking for the first time: Checking: ...".
    ...(progress?.label ? { label: progress.label } : { label: t("Checking: {step}", { step: name }), name }),
    // Counts only with a total: "3 of unknown" says nothing.
    ...(counted ? { done: progress.done ?? 0, total: progress.total } : {}),
    ...(since ? { since } : {}),
    // Only a step with words is shown; a single-step "1 of 1" says nothing more than the name.
    ...(step && stepLabel && step.total > 1
      ? { step: { label: stepLabel, index: step.index, total: step.total, since: step.since } } : {}),
  };
}

/** Time already spent as m:ss or h:mm:ss (the same form as dashboard/js/screens/kit.js duration). */
export function spent(ms: number): string {
  const total = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const two = (n: number) => (n < 10 ? "0" : "") + n;
  return h > 0 ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`;
}

/** Milliseconds from an ISO time to now, or null when the time cannot be read. */
export function since(iso: string | undefined, nowMs: number): number | null {
  const from = iso ? Date.parse(iso) : NaN;
  return Number.isNaN(from) ? null : nowMs - from;
}

/**
 * The line itself, the same for a check and a run, from whole sentences so each stays translatable:
 * "Looking for unused text (3 of 7) · 2:14".
 */
export function activityLine(activity: { label: string; done?: number; total?: number;
  step?: { label: string; index: number; total: number } }, workMs: number | null,
  t: Translate, number: (value: number) => string, stepMs: number | null = null): string {
  const { label, done, total } = activity;
  const counted = done !== undefined && total !== undefined;
  const params = { step: label, done: counted ? number(done) : "", total: counted ? number(total) : "" };
  // Without both counts the step stands alone.
  const what = counted ? t("{step} ({done} of {total})", params) : label;
  const withTime = workMs === null ? what : t("{activity} · {time}", { activity: what, time: spent(workMs) });
  const step = activity.step;
  if (!step) {
    return withTime;
  }
  // The current command and how long it alone has run, so a slow check shows which command is slow.
  const named = t("{activity} · step {index} of {total}: {name}",
    { activity: withTime, index: number(step.index), total: number(step.total), name: step.label });
  return stepMs === null ? named : t("{activity} · {time}", { activity: named, time: spent(stepMs) });
}
