/*
 * Translate > Website: a website project's page texts, localized pages, sitemap, generated pages, translation scope and
 * the German test run, as seven cards over the `site` command (schema site.v1; scripts/.shared/hub/cli/site.py).
 *
 * Owner first principle: every command-line function has a control. `site status` and its scope read fill the tab by
 * themselves (checks/kinds/site.ts, with the publish gate); every other action has its card:
 *   - Page Texts      extract   preview, then Update Page Texts (--apply)
 *   - Languages       gate      per language: percent, ships or not, the gate sentence and, below the bar, the next step
 *   - Build Pages     build     preview, then Build Pages (--apply), with Add Language Links to the English Pages
 *   - Sitemap         sitemap   preview, then Write Sitemap
 *   - Generators      generate  emergency, articles, carousel, feed, each with a preview and a write
 *   - Scope           scope     a switch per translation file: skip it in translation runs (saved to the project's settings)
 *   - German Test     test_run  the plan and its command (never started by the tool), Run German Test behind its own
 *                     question, and Check Result for the texts of the plan
 *
 * Rules this tab keeps (style guide 7.3, 7.11, 7.14, 7.15; owner rulings):
 *   - a preview writes nothing and says so; a write is `--apply` behind an inline question that names what it writes,
 *     and it is blocked (neutral "waits for Allow Changes") until the project's changes are allowed;
 *   - every error appears in the card where the click was, as the document's `refused` sentence (what failed, why, what
 *     to do), with the log one click away; paths in it are links (pathLinks.ts);
 *   - the German test run is a model run: only the click on its own question's button carries the owner go-ahead, and only
 *     inside confirm(). Planning and checking never start a model; the tool itself never starts the run.
 *
 * No vscode import.
 */
import { SiteData } from "../../checks/kinds/site";
import { CheckResult, PrereqData } from "../../checks/types";
import { ApprovalState, ApprovalSwitch, approvalOpLine, approvalRefusal, approvalState, approvalSwitch, changeApproval } from "../approval";
import { RunOutcome } from "../runService";
import { StatusLevel } from "../status";
import { ControlSpec, TabContext, TabController } from "../tab";
import { plainLanguageName } from "./overview";
import {
  ACTION_CARDS, ActionCard, GateRowView, PlanView, ResultView, TEST_DEFAULT, TEST_MAX, TEST_MIN, TEST_STEM, VerdictView, actionArgs,
  cardAnchor, clampCount, failedResult, gateRows, isActionCard, notesOf, planArgs, planView, resultView, scopeArgs, verdictView, verifyArgs,
} from "./websiteModel";
import { pinLog } from "../../pathLinks";

/** One failure shown in a card: the sentence (what failed, why, what to do) and the token of the log, when there is one. */
export interface Failure {
  line: string;
  logRef: string | null;
}

/** The German run's outcome, kept so the card says how it ended even after the run bar steps aside. */
export interface RunEnded {
  ok: boolean;
  /** One plain line: that it finished, or why it did not (with what to do). */
  line: string;
  logRef: string | null;
  /** The run was paused (Activity holds its Resume); the card says so instead of calling it finished. */
  paused: boolean;
}

/** One translation file of the scope card: its switch and what it is. */
export interface ScopeFile {
  stem: string;
  /** The switch: a translation run skips this file. */
  skipped: boolean;
  /** Texts stored in it; null when it was never extracted. */
  texts: number | null;
  /** The site itself skips it unless asked. */
  isDefault: boolean;
}

/** The scope card. */
export interface ScopeView {
  state: "loading" | "ready" | "unavailable";
  /** The sentence of a scope that could not be read, with its fix being Check Again. */
  refused: string | null;
  files: ScopeFile[];
  /** The last switch's outcome in this card (saved, or why not). */
  note: { ok: boolean; line: string; logRef: string | null } | null;
}

/** The German test card. */
export interface TestState {
  stem: string;
  stems: string[];
  count: number;
  min: number;
  max: number;
  plan: PlanView | null;
  planFailed: Failure | null;
  ended: RunEnded | null;
  verdict: VerdictView | null;
  verdictFailed: Failure | null;
  /** The plan's run can start behind its question (safe shape, changes allowed). */
  canRun: boolean;
  /** Why it cannot start now, in the card's own words; null when it can or there is no plan. */
  waiting: string | null;
}

/** The tab's whole view model. */
export interface WebsiteState {
  /** "unavailable": Python or the tool is missing, so nothing below can be read; "ready": the cards are drawn. */
  view: "unavailable" | "ready";
  prereq: { state: PrereqData["state"]; version: string | null; minimum: string; path: string | null } | null;
  project: string | null;
  /** The status read: loading, failed (its sentence and log) or ready. */
  read: { state: "loading" | "failed" | "ready" | "not_applicable"; line: string | null; logRef: string | null };
  /** Whether the tool may write this project, as every tab with a write shows it. */
  approval: { state: ApprovalState; switch: ApprovalSwitch | null; note: { text: string; logRef: string | null } | null };
  /** The publish gate: the bar as a whole percent, a row per started language and the problems met reading them. */
  gate: { bar: number; rows: GateRowView[]; problems: { text: string; path: string | null }[] };
  /** The last result of each action card (a preview or a write). */
  results: Partial<Record<ActionCard, ResultView>>;
  /** The build's checkbox: also add the language links to the English pages. */
  updateSource: boolean;
  scope: ScopeView;
  test: TestState;
}

/** What the tab keeps between calls (ctx.memory.site); cleared with the project. */
interface SiteMemory {
  results: Partial<Record<ActionCard, ResultView>>;
  updateSource: boolean;
  scopeNote: ScopeView["note"];
  stem: string | null;
  count: number;
  plan: PlanView | null;
  planFailed: Failure | null;
  ended: RunEnded | null;
  verdict: VerdictView | null;
  verdictFailed: Failure | null;
  approvalNote: { text: string; logRef: string | null } | null;
}

/** The controls of the tab, by inventory id (owner rule R34: every function is reachable from a control). */
export const CONTROLS: ControlSpec[] = [
  { fn: "site.status", label: "Website files and languages", gate: "auto" },
  { fn: "site.gate", label: "Languages and publish gate", gate: "auto" },
  { fn: "site.extract", label: "Update Page Texts", gate: "write" },
  { fn: "site.build", label: "Build Pages", gate: "write" },
  { fn: "site.sitemap", label: "Write Sitemap", gate: "write" },
  { fn: "site.generate", label: "Generate Pages", gate: "write" },
  { fn: "site.scope", label: "Skip in translation runs", gate: "write" },
  { fn: "site.test_run", label: "Plan German Test", gate: "read" },
  // The test is a real translation run: only the click on its own question's button is the go-ahead (confirm()).
  { fn: "run.real", label: "Run German Test", gate: "model" },
  { fn: "projects.approve", label: "Allow Changes", gate: "write" },
];

/** The data of a check result: this run's, else the last good one, so a failed recheck hides nothing. */
function dataOf<T>(result: CheckResult<T> | null): T | null {
  return result ? (result.ok ? result.data : result.lastGood?.data ?? null) : null;
}

/** This tab's kept state, created on first use. */
function memory(ctx: TabContext): SiteMemory {
  const held = ctx.memory.site as SiteMemory | undefined;
  if (held) {
    return held;
  }
  const fresh: SiteMemory = { results: {}, updateSource: false, scopeNote: null, stem: null, count: TEST_DEFAULT, plan: null, planFailed: null,
    ended: null, verdict: null, verdictFailed: null, approvalNote: null };
  ctx.memory.site = fresh;
  return fresh;
}

/** The language's English name for a code ("de" -> "German"). */
function nameOf(locale: string): string {
  return plainLanguageName(locale);
}

/** The test card: its picks, plan, run outcome and verdict. */
function testState(ctx: TabContext, mem: SiteMemory, stems: string[], canWrite: boolean): TestState {
  const stem = mem.stem && stems.includes(mem.stem) ? mem.stem : stems.includes(TEST_STEM) ? TEST_STEM : stems[0] ?? TEST_STEM;
  const plan = mem.plan;
  let waiting: string | null = null;
  if (plan && !plan.runArgs) {
    // The plan's run did not have the safe shape: the card offers the command to copy and says why there is no button.
    waiting = ctx.t("The tool's run for this test has an unexpected shape, so no button starts it. Copy [the command below](here:next) and run it yourself.");
  } else if (plan && !canWrite) {
    waiting = ctx.t("Waits for Allow Changes: the run writes the German translations into this project.");
  }
  return { stem, stems, count: mem.count, min: TEST_MIN, max: TEST_MAX, plan, planFailed: mem.planFailed, ended: mem.ended, verdict: mem.verdict,
    verdictFailed: mem.verdictFailed, canRun: !!plan?.runArgs && canWrite, waiting };
}

/** The scope card from the check's scope read, the status files and the last switch's note. */
function scopeState(data: SiteData | null, mem: SiteMemory): ScopeView {
  if (!data) {
    return { state: "loading", refused: null, files: [], note: mem.scopeNote };
  }
  if (!data.scope) {
    return { state: "unavailable", refused: data.scopeRefused, files: [], note: mem.scopeNote };
  }
  const texts = new Map(data.status.catalogs.map((c) => [c.stem, c.texts]));
  const skippedNow = new Set(data.scope.skipped);
  const isDefault = new Set(data.scope.default_skipped);
  const files = data.scope.catalogs.map((c) => ({ stem: c.stem, skipped: skippedNow.has(c.stem), texts: texts.get(c.stem) ?? null,
    isDefault: isDefault.has(c.stem) }));
  return { state: "ready", refused: null, files, note: mem.scopeNote };
}

/** The tab's view model from the check results and its kept state (pure, so the tests drive it with plain contexts). */
export function websiteState(ctx: TabContext): WebsiteState {
  const pre = ctx.check<PrereqData>("prereq");
  const prereq = pre?.ok ? pre.data : null;
  const project = ctx.project?.name ?? null;
  const mem = memory(ctx);
  const approval = approvalState(ctx);
  const sw = approvalSwitch(ctx, (allow, name) => ({ kind: "approve", name, allow }));
  const approvalView = { state: approval, switch: sw, note: mem.approvalNote };
  const result = ctx.check<SiteData>("site");
  const data = dataOf(result);
  const canWrite = approval === "ok_or_unknown";
  // A project with no website (no site block) is neutral information with its own sentence, never a failed read.
  const read: WebsiteState["read"] = !result ? { state: "loading", line: null, logRef: null }
    : data?.notApplicable ? { state: "not_applicable", line: data.notApplicable, logRef: null }
    : data ? { state: "ready", line: null, logRef: null }
      : { state: "failed", line: result.error?.line ?? ctx.t("The website could not be read."), logRef: result.error?.log ? ctx.ref(result.error.log) : null };
  const stems = data ? data.status.catalogs.map((c) => c.stem) : [];
  const status = data?.status;
  const state: WebsiteState = {
    view: "ready", prereq: null, project, read, approval: approvalView,
    gate: { bar: status ? Math.round(status.bar * 100) : 0, rows: status ? gateRows(status.gate, status.bar, nameOf) : [],
      problems: status ? notesOf(status.problems, ctx.t, false).map((n) => ({ text: n.text, path: n.path })) : [] },
    results: mem.results, updateSource: mem.updateSource, scope: scopeState(data, mem), test: testState(ctx, mem, stems, canWrite),
  };
  // A missing prerequisite wins, as on every tab: nothing can be read or run until it is fixed.
  if (prereq && prereq.state !== "ok") {
    return { ...state, view: "unavailable",
      prereq: { state: prereq.state, version: prereq.python.version, minimum: prereq.minimum, path: prereq.python.path } };
  }
  return state;
}

/** The sidebar level: the tab shows choices and results, none of which needs the sidebar's attention. */
function level(): StatusLevel | null {
  return null;
}

// ---- the actions ----------------------------------------------------------------------------------------------------

/** What an open question carries back (kept in the extension; the screen only sees its words). */
type ConfirmData =
  | { kind: "approve"; name: string; allow: boolean }
  | { kind: "write"; card: ActionCard; updateSource: boolean }
  | { kind: "test"; project: string; locale: string; args: string[] };

/** The run bar's label of each action, in the present tense. */
function labelOf(ctx: TabContext, card: ActionCard, apply: boolean): string {
  switch (card) {
    case "texts": return apply ? ctx.t("Updating the page texts") : ctx.t("Reading the page texts");
    case "build": return apply ? ctx.t("Building the pages") : ctx.t("Previewing the pages");
    case "sitemap": return apply ? ctx.t("Writing the sitemap") : ctx.t("Previewing the sitemap");
    case "emergency": return apply ? ctx.t("Generating the emergency pages") : ctx.t("Previewing the emergency pages");
    case "articles": return apply ? ctx.t("Generating the article pages") : ctx.t("Previewing the article pages");
    case "carousel": return apply ? ctx.t("Generating the carousel files") : ctx.t("Previewing the carousel files");
    default: return apply ? ctx.t("Generating the feed") : ctx.t("Previewing the feed");
  }
}

/** The question that asks before a write: what it writes, and how it is taken back (whole sentences, never fragments). */
function questionOf(ctx: TabContext, card: ActionCard, updateSource: boolean): { text: string; action: string } {
  switch (card) {
    case "texts":
      return { text: ctx.t("Update the page texts in this project from its pages? The files it writes are listed afterward, and Git takes them back."),
        action: ctx.t("Update Page Texts") };
    case "build":
      return { text: updateSource
        ? ctx.t("Build the localized pages and add the language links to the English pages? The files it writes are listed afterward, and Git takes them back.")
        : ctx.t("Build the localized pages for the languages that ship? The files it writes are listed afterward, and Git takes them back."),
      action: ctx.t("Build Pages") };
    case "sitemap":
      return { text: ctx.t("Write the pages sitemap for the languages that ship? The file it writes is listed afterward, and Git takes it back."),
        action: ctx.t("Write Sitemap") };
    case "emergency":
      return { text: ctx.t("Generate the emergency pages for the languages that ship? The files it writes are listed afterward, and Git takes them back."),
        action: ctx.t("Generate Emergency Pages") };
    case "articles":
      return { text: ctx.t("Generate the article pages for the languages that ship? The files it writes are listed afterward, and Git takes them back."),
        action: ctx.t("Generate Article Pages") };
    case "carousel":
      return { text: ctx.t("Generate the carousel files for the languages that ship? The files it writes are listed afterward, and Git takes them back."),
        action: ctx.t("Generate Carousel Files") };
    default:
      return { text: ctx.t("Generate the feed for the languages that ship? The file it writes is listed afterward, and Git takes it back."),
        action: ctx.t("Generate Feed") };
  }
}

/** The failure of a run that never produced a document: the run's own line, with its log. */
function ranFailure(ctx: TabContext, out: RunOutcome): { line: string; logRef: string | null } {
  return { line: pinLog(out.message || out.summary || ctx.t("The step did not finish. Open [the log](log:last), fix what it says, then try again."), out.log ? ctx.ref(out.log) : null),
    logRef: out.log ? ctx.ref(out.log) : null };
}

/** Run one action card: a preview reads, a write (--apply) is only reached from confirm(). */
async function runCard(ctx: TabContext, card: ActionCard, apply: boolean, updateSource: boolean): Promise<void> {
  const mem = memory(ctx);
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  // The blocked write never reaches the tool: the card says what to do, so the click is not silent.
  const blocked = apply ? approvalState(ctx) : "ok_or_unknown";
  if (blocked !== "ok_or_unknown") {
    mem.results[card] = {
      ...failedResult(card, false, new Date().toISOString(), null, approvalRefusal(ctx, blocked), null),
      // The read-only sentence is drawn without a failure mark: nothing can clear it.
      ...(blocked === "read_only" ? { neutral: true as const } : {}) };
    ctx.refresh();
    return;
  }
  const args = actionArgs(ctx.project.folder, card, apply, updateSource);
  const label = labelOf(ctx, card, apply);
  // A preview touches no file; a write is declared as one that touches no translation file (it writes pages and texts).
  const out = apply
    ? await ctx.run({ label, script: "translate", args, writesProject: true, writesLocales: [], log: "always", resultInTab: true })
    : await ctx.run({ label, script: "translate", args, log: "onFailure", resultInTab: true });
  // Stop on the run bar is the owner's own act: the bar says so, and no result is drawn for it.
  if (out.reason === "cancel") {
    ctx.refresh();
    return;
  }
  const failure = ranFailure(ctx, out);
  mem.results[card] = resultView(card, apply, new Date().toISOString(), out.json, nameOf, ctx.t, failure.line, failure.logRef);
  // The document is the answer even when the run exited 1 (problems were found); only a missing document is a failure.
  if (apply) {
    ctx.requestCheck("site", "website files written");
    // The Commit tab counts the changed files, so it reads Git again.
    ctx.requestCheck("git", "website files written");
  }
  ctx.refresh();
}

/** The Scope switch: save the files a translation run skips, then read again. */
async function setScope(ctx: TabContext, stem: unknown, skip: unknown): Promise<void> {
  const mem = memory(ctx);
  const data = dataOf(ctx.check<SiteData>("site"));
  // Only a file the site lists can be switched (a forged name never reaches the command).
  if (!ctx.project || !data?.scope || typeof stem !== "string" || typeof skip !== "boolean" || !data.scope.catalogs.some((c) => c.stem === stem)) {
    ctx.refresh();
    return;
  }
  const blocked = approvalState(ctx);
  if (blocked !== "ok_or_unknown") {
    mem.scopeNote = { ok: false, line: approvalRefusal(ctx, blocked), logRef: null };
    ctx.refresh();
    return;
  }
  const now = new Set(data.scope.skipped);
  if (skip) {
    now.add(stem);
  } else {
    now.delete(stem);
  }
  // The whole list is sent, in the site's own order, so the saved choice is exactly what the switches show.
  const list = data.scope.catalogs.map((c) => c.stem).filter((s) => now.has(s));
  const out = await ctx.run({ label: ctx.t("Saving which files a translation run skips"), script: "translate",
    args: scopeArgs(ctx.project.folder, list), writesProject: true, writesLocales: [], log: "always", resultInTab: true });
  if (out.reason === "cancel") {
    ctx.refresh();
    return;
  }
  const doc = (out.json && typeof out.json === "object" ? out.json : {}) as { schema?: unknown; refused?: unknown; written?: unknown };
  if (doc.schema === "site.v1" && doc.written === true) {
    mem.scopeNote = { ok: true, line: ctx.t("Saved to the project's settings. A translation run now skips {count} of {total} files.",
      { count: list.length, total: data.scope.catalogs.length }), logRef: null };
  } else {
    const failure = ranFailure(ctx, out);
    mem.scopeNote = { ok: false, line: typeof doc.refused === "string" && doc.refused ? doc.refused : failure.line, logRef: failure.logRef };
  }
  // The settings file changed: both the site read and the settings check show it now.
  ctx.requestCheck("site", "scope saved");
  ctx.requestCheck("projconf", "scope saved");
  ctx.refresh();
}

/** Plan the German test: read the sample texts and the command; nothing is started. */
async function planTest(ctx: TabContext, args: unknown): Promise<void> {
  const mem = memory(ctx);
  if (!ctx.project) {
    ctx.refresh();
    return;
  }
  const data = dataOf(ctx.check<SiteData>("site"));
  const stems = data ? data.status.catalogs.map((c) => c.stem) : [];
  const picked = (args as { stem?: unknown } | null)?.stem;
  // The page comes from the site's own list; anything else is the default page.
  mem.stem = typeof picked === "string" && stems.includes(picked) ? picked : (stems.includes(TEST_STEM) ? TEST_STEM : stems[0] ?? TEST_STEM);
  mem.count = clampCount((args as { count?: unknown } | null)?.count);
  // A new plan replaces the old run's outcome and verdict: they were about other texts.
  mem.ended = null;
  mem.verdict = null;
  mem.verdictFailed = null;
  const out = await ctx.run({ label: ctx.t("Planning the German test"), script: "translate", args: planArgs(ctx.project.folder, mem.stem, mem.count),
    log: "onFailure", resultInTab: true });
  if (out.reason === "cancel") {
    ctx.refresh();
    return;
  }
  const plan = planView(out.json, nameOf);
  mem.plan = plan;
  if (plan) {
    mem.planFailed = null;
  } else {
    const refused = (out.json as { refused?: unknown } | null)?.refused;
    const failure = ranFailure(ctx, out);
    mem.planFailed = { line: typeof refused === "string" && refused ? refused : failure.line, logRef: failure.logRef };
  }
  ctx.refresh();
}

/** Ask before the German run: the click on this question's button is the owner go-ahead for that one run. */
function askTest(ctx: TabContext): void {
  const mem = memory(ctx);
  const plan = mem.plan;
  // The button is drawn only for a plan with a safe run, but a stale click must still answer visibly.
  if (!plan || !plan.runArgs || !plan.project) {
    mem.planFailed = { line: ctx.t("Plan the test first: the run needs its list of texts."), logRef: null };
    ctx.refresh();
    return;
  }
  const blocked = approvalState(ctx);
  if (blocked !== "ok_or_unknown") {
    mem.ended = { ok: false, line: approvalRefusal(ctx, blocked), logRef: null, paused: false };
    ctx.refresh();
    return;
  }
  const data: ConfirmData = { kind: "test", project: plan.project, locale: plan.locale, args: plan.runArgs };
  ctx.askConfirm({ text: ctx.t("Translate {count} texts into {language} with the model? A backup is kept, and Undo This Run on [Translate](tab:translate) takes the run back.",
    { count: plan.keys.length, language: plan.name }), action: ctx.t("Run {language} Test", { language: plan.name }), anchor: cardAnchor("test"), data,
    // Owner ruling: a backup is kept and Undo This Run takes the run back, so the button's click is the go-ahead.
    direct: true });
}

/**
 * The German run, started only from the click on its question (confirm()). The owner go-ahead is added here and nowhere
 * else on this tab; the run is the one the plan named, checked for its shape when the plan was read and again when asked.
 */
async function runTest(ctx: TabContext, data: Extract<ConfirmData, { kind: "test" }>): Promise<void> {
  const mem = memory(ctx);
  const plan = mem.plan;
  // The question was about this plan; a new plan since then means the click is about texts no longer shown.
  if (!plan || !plan.runArgs || plan.runArgs.join("\u0000") !== data.args.join("\u0000")) {
    mem.ended = { ok: false, line: ctx.t("The plan changed after the question was asked, so nothing ran. Press the button again."), logRef: null, paused: false };
    ctx.refresh();
    return;
  }
  mem.ended = null;
  mem.verdict = null;
  mem.verdictFailed = null;
  ctx.refresh();
  // repeat "confirm": Run Again after a stopped Ollama asks this same run again, never starts it by itself.
  const out = await ctx.run({ label: ctx.t("Running the {language} test", { language: plan.name }), script: "translate", args: data.args, ownerGo: true,
    repeat: "confirm", writesProject: true, writesLocales: "args", log: "always", resultInTab: true });
  if (out.reason === "paused") {
    mem.ended = { ok: true, line: ctx.t("The test run is paused. Resume it on [Activity](tab:activity), then check the result."), logRef: null, paused: true };
  } else if (out.reason === "cancel") {
    mem.ended = null;
  } else if (out.ok) {
    mem.ended = { ok: true, line: ctx.t("The test run finished. Check the result."), logRef: null, paused: false };
  } else {
    const failure = ranFailure(ctx, out);
    mem.ended = { ok: false, line: failure.line, logRef: failure.logRef, paused: false };
  }
  ctx.requestCheck("site", "test run ended");
  ctx.refresh();
}

/** Check the test's result: pass or fail per planned text. Reads the translations; starts nothing. */
async function verifyTest(ctx: TabContext): Promise<void> {
  const mem = memory(ctx);
  const plan = mem.plan;
  if (!ctx.project || !plan) {
    mem.verdictFailed = { line: ctx.t("Plan the test first: the check judges the texts the plan names."), logRef: null };
    ctx.refresh();
    return;
  }
  const out = await ctx.run({ label: ctx.t("Checking the test result"), script: "translate",
    args: verifyArgs(ctx.project.folder, plan.stem, plan.locale, plan.keys), log: "onFailure", resultInTab: true });
  if (out.reason === "cancel") {
    ctx.refresh();
    return;
  }
  const verdict = verdictView(out.json);
  mem.verdict = verdict;
  if (verdict) {
    mem.verdictFailed = null;
  } else {
    const refused = (out.json as { refused?: unknown } | null)?.refused;
    const failure = ranFailure(ctx, out);
    mem.verdictFailed = { line: typeof refused === "string" && refused ? refused : failure.line, logRef: failure.logRef };
  }
  ctx.refresh();
}

/** Allow Changes behind the one-click button: the same act every tab offers beside a blocked write. */
async function approve(ctx: TabContext, name: string, allow: boolean): Promise<void> {
  const mem = memory(ctx);
  mem.approvalNote = null;
  ctx.refresh();
  const result = await changeApproval(ctx, name, allow);
  mem.approvalNote = result.ok ? null : { text: result.line, logRef: result.log ? ctx.ref(result.log) : null };
  ctx.requestCheck("review", "changes allowed");
  ctx.refresh();
}

/** The card that owns an op, so its question, run bar and error open beside the click (style guide 7.14). */
function anchorOf(op: string, args: unknown): string | null {
  const card = (args as { card?: unknown } | null)?.card;
  switch (op) {
    case "preview":
    case "write":
      return isActionCard(card) ? cardAnchor(card) : null;
    case "scopeSet":
      return cardAnchor("scope");
    case "planTest":
    case "runTest":
    case "verifyTest":
      return cardAnchor("test");
    case "recheck":
    case "openTranslate":
      return cardAnchor("gate");
    case "openReview":
      return cardAnchor("test");
    case "approveProject":
      return cardAnchor("intro");
    case "oneClick":
      // The approval button's key starts with "approval" (approval.ts approvalKey).
      return typeof args === "string" && args.startsWith("approval") ? cardAnchor("intro") : null;
    default:
      return null;
  }
}

export const controller: TabController = {
  id: "website",
  section: "run",
  // prereq first, as on every tab; site for the files, languages, gate and scope; review for the project's write approval.
  checks: ["prereq", "site", "review"],
  freshness: () => "site",
  controls: CONTROLS,
  state: (ctx) => websiteState(ctx),
  // The sidebar shows numbers only for Translate, Review, Problems and Issues (UI plan 4.1).
  count: () => null,
  level,
  anchor: (op, args) => anchorOf(op, args),
  async handle(op, args, ctx) {
    const mem = memory(ctx);
    switch (op) {
      case "recheck":
        // The failed read's own fix: read the website again.
        ctx.requestCheck("site", "check again");
        ctx.refresh();
        return;
      case "preview": {
        const card = (args as { card?: unknown } | null)?.card;
        if (isActionCard(card)) {
          await runCard(ctx, card, false, mem.updateSource);
          return;
        }
        break;
      }
      case "write": {
        // A write is asked first: the question names what it writes, and only its button runs it (confirm()).
        const card = (args as { card?: unknown } | null)?.card;
        if (!isActionCard(card)) {
          break;
        }
        const blocked = approvalState(ctx);
        if (blocked !== "ok_or_unknown") {
          mem.results[card] = {
            ...failedResult(card, false, new Date().toISOString(), null, approvalRefusal(ctx, blocked), null),
            // The read-only sentence is drawn without a failure mark: nothing can clear it.
            ...(blocked === "read_only" ? { neutral: true as const } : {}) };
          ctx.refresh();
          return;
        }
        const updateSource = card === "build" && mem.updateSource;
        const question = questionOf(ctx, card, updateSource);
        // Owner ruling: the written files are listed afterward and Git takes them back, so the click is the go-ahead.
        ctx.askConfirm({ ...question, anchor: cardAnchor(card), data: { kind: "write", card, updateSource } satisfies ConfirmData, direct: true });
        return;
      }
      case "updateSource":
        // The build's checkbox: kept here so a redraw never loses it.
        mem.updateSource = (args as { on?: unknown } | null)?.on === true;
        ctx.refresh();
        return;
      case "scopeSet":
        await setScope(ctx, (args as { stem?: unknown } | null)?.stem, (args as { skip?: unknown } | null)?.skip);
        return;
      case "planTest":
        await planTest(ctx, args);
        return;
      case "runTest":
        askTest(ctx);
        return;
      case "verifyTest":
        await verifyTest(ctx);
        return;
      case "openTranslate": {
        // The next step of a language below the bar: translate it, on Translate with that language chosen.
        const locale = (args as { locale?: unknown } | null)?.locale;
        ctx.open?.("translate", typeof locale === "string" ? { locale } : undefined);
        ctx.refresh();
        return;
      }
      case "openReview": {
        // A failed text of the test is redone on Review, with the test's language chosen.
        const locale = (args as { locale?: unknown } | null)?.locale;
        ctx.open?.("review", typeof locale === "string" ? { locale } : undefined);
        ctx.refresh();
        return;
      }
      case "approveProject":
        // An op is not a click: Allow Changes acts only through its one-click token (confirm()).
        mem.approvalNote = { text: approvalOpLine(ctx), logRef: null };
        ctx.refresh();
        return;
      default:
        break;
    }
    // An unknown op or a bad argument is not from this tab's screen; the redraw ends any busy button.
    ctx.refresh();
  },
  async confirm(_id, ctx) {
    const data = ctx.confirmData() as ConfirmData | null;
    if (data && data.kind === "approve") {
      // Only a redeemed click changes the approval.
      if (ctx.clicked) {
        await approve(ctx, data.name, data.allow);
      } else {
        ctx.refresh();
      }
      return;
    }
    if (data && data.kind === "write" && isActionCard(data.card)) {
      // The click on the question's button is the owner's own: the write runs once.
      if (ctx.clicked) {
        await runCard(ctx, data.card, true, data.updateSource);
      } else {
        ctx.refresh();
      }
      return;
    }
    if (data && data.kind === "test") {
      // The one place the go-ahead is added: the click on the German question. Without a click nothing runs.
      if (ctx.clicked) {
        await runTest(ctx, data);
      } else {
        ctx.refresh();
      }
      return;
    }
    // Cancel, or an answer this tab did not ask.
    ctx.refresh();
  },
};

// Re-exported so the screen tests and the inventory test read the card list from one place.
export { ACTION_CARDS };
