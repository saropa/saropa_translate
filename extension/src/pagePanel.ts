/*
 * The sidebar pages as webview panels (one panel per page, revealed again when reopened).
 *
 * Each click goes through pageGate.decide (preview first, an inline confirm for deletions, downloads
 * and model runs), then runs scripts/translate.py or scripts/build.py as a child process without a shell, or,
 * for commands that need a person at a console (a hidden key prompt, a typed yes), shows the command
 * to copy. No terminal and no modal dialog is ever opened. Every click ends in visible text on the page: running, done, refused or cancelled.
 *
 * The first audit of a project adds it to the hub's list without writing into the project.
 */
import * as crypto from "crypto";
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";

import { notIgnored, redact, writeLog } from "./logFile";
import { PreviewState, childEnvFor, confirms, decide, valuesKey } from "./pageGate";
import { CardState, PageState, renderPage } from "./pageRender";
import { Action, Ctx, Page, PageId, Values, defaults, page } from "./pageSpecs";
import { samePath, CONFIG_DIR } from "./project";
import { ProgressReader, findingsSummary, summarize } from "./runReport";
import { RunResult, Running, startRun } from "./runner";
import { terminalText } from "./setup";
import { Translate } from "./types";
import { makeNonce } from "./webviewHtml";

/** A child that runs longer than this is stopped (the build's full test run is the longest). */
const CHILD_TIMEOUT_MS = 60 * 60 * 1000;

/** What the panels need from the extension. */
export interface PageHost {
  t: Translate;
  /** The saropa_translate checkout, or null when it is not set (the pages then say so). */
  repo(): string | null;
  /** The checkout for build.py runs (paths.buildCheckout); absent means repo(). */
  buildRepo?(): string | null;
  /** The hub data folder (registry, audits). */
  data(): string;
  /** The data folder override passed to the CLI, or "". */
  settingsDir(): string;
  python(): string[];
  /** Where a page's logs go (logFile.logRoot): the project, or the tool's own folder. */
  logRoot(page: string): string;
  /** The project folder of this window; null when no folder is open. */
  folder(): string | null;
  /** How many folders the window has open. */
  openFolders(): number;
  /** The problem count of the current project, or null when unknown. */
  problems(): number | null;
  /** The registered name of a folder, or null. */
  projectName(folder: string): string | null;
  /** A section option (sidebarModel.sectionOptions). */
  option(key: string, def: boolean): boolean;
  /** The command-line options of the page commands (sidebarModel.ctxOptions). */
  ctxOptions(): Record<string, boolean>;
  /** Translation features on (features.ts). */
  features: boolean;
  /** Folder where page results (reports) go by default. */
  storage: string;
  log(line: string): void;
  /** A tool folder waiting for consent, or null. */
  pendingTool(): string | null;
  /** Called after an audit finished (badge refresh, open Problems when that option is on). */
  afterAudit(): void;
}

/** The state of one page; kept while the page is closed, so a running action is still shown on reopening. */
class PageMemory {
  readonly previews = new PreviewState();
  readonly cards: Record<string, CardState> = {};
  /** Running children by card id. */
  readonly running: Record<string, Running> = {};
}

/** One open page. */
class OpenPage {
  readonly previews: PreviewState;
  readonly cards: Record<string, CardState>;

  constructor(readonly panel: vscode.WebviewPanel, readonly spec: Page, readonly memory: PageMemory) {
    this.previews = memory.previews;
    this.cards = memory.cards;
  }
}

/** How often live progress is sent to a page. */
const PROGRESS_MS = 250;
/** Output kept from one run for its log file. */
const MAX_LOG = 20_000_000;

export class PagePanels {
  private readonly open = new Map<PageId, OpenPage>();
  private readonly memory = new Map<PageId, PageMemory>();
  /** Folders already told that reports/ is not ignored by git (said once). */
  private readonly toldIgnore = new Set<string>();

  constructor(private readonly host: PageHost) {}

  /** Show a page (create it, or bring the open one to the front). */
  show(id: PageId): void {
    const existing = this.open.get(id);
    if (existing) {
      existing.panel.reveal();
      this.render(existing);
      return;
    }
    const spec = page(this.host.t, id);
    const panel = vscode.window.createWebviewPanel(`saropaTranslate.page.${id}`, this.host.t("Saropa: {page}", { page: spec.title }), vscode.ViewColumn.Active, {
      enableScripts: true,
      // The page loads nothing from disk; its markup and script are inline with a nonce.
      localResourceRoots: [],
      enableCommandUris: false,
      enableForms: false,
    });
    const memory = this.memory.get(id) || new PageMemory();
    this.memory.set(id, memory);
    const view = new OpenPage(panel, spec, memory);
    // A hidden webview is rebuilt from its last markup, so it is redrawn when it comes back.
    panel.onDidChangeViewState(() => { if (panel.visible) { this.render(view); } });
    panel.onDidDispose(() => this.open.delete(id));
    panel.webview.onDidReceiveMessage((m: unknown) => void this.message(view, m));
    this.open.set(id, view);
    this.render(view);
  }

  /** Re-render every open page (the project, the folder or an option changed). */
  refreshAll(): void {
    this.open.forEach((view) => this.render(view));
  }

  /** Another project is current: drop every preview (it described the old one) and redraw. */
  projectChanged(): void {
    this.open.forEach((view) => {
      Object.entries(view.cards).forEach(([id, card]) => {
        view.previews.clear(id);
        card.previewed = [];
        card.result = undefined;
        card.summary = undefined;
        card.confirm = undefined;
      });
    });
    this.refreshAll();
  }

  /** Redraw only the Project page (its problem count arrived). */
  refreshProjectPage(): void {
    const view = this.open.get("project");
    if (view) {
      this.render(view);
    }
  }

  /** Close every page and stop every run (deactivation). */
  dispose(): void {
    this.memory.forEach((m) => Object.values(m.running).forEach((run) => run.cancel()));
    this.open.forEach((view) => view.panel.dispose());
  }

  /** Start the audit from outside the page (the Audit section's overflow menu). */
  async runAudit(): Promise<void> {
    this.show("overview");
    const view = this.open.get("overview")!;
    await this.message(view, { type: "run", card: "audit", action: "audit.run", values: view.cards.audit.values });
  }

  /** Defaults that depend on this machine: the report folder starts in the extension's storage. */
  private initialValues(pageId: PageId, card: string, values: Values): Values {
    if (pageId === "reports" && card === "report") {
      return { ...values, out: path.join(this.host.storage, "reports") };
    }
    return values;
  }

  /** The command-line context for this moment. */
  private ctx(): Ctx {
    const folder = this.host.folder();
    const project = folder ? this.host.projectName(folder) : null;
    return { project, folder: folder || undefined, settingsDir: this.host.settingsDir(), options: this.host.ctxOptions() };
  }

  /** The header: which project this window is on; the Project page adds what is known about it. */
  private header(page: PageId): PageState["header"] {
    const t = this.host.t;
    const pending = this.host.pendingTool();
    // The consent for a tool folder is asked here, inline.
    if (pending) {
      return { line: t("Python code from {folder} will run on this PC each time a page runs a command. Use it as the tool folder (not your project)?", { folder: pending }),
        buttons: [{ label: t("Use as Tool Folder"), command: "saropaTranslate.confirmRepoFolder" },
          { label: t("Cancel"), command: "saropaTranslate.cancelRepoFolder" }] };
    }
    if (!this.host.repo()) {
      // The unset tool folder is shown here, not by repeated notifications (owner F5 report).
      return { line: t("The Saropa Translate tool is not located yet. This is the tool's own folder, not your project."),
        buttons: [{ label: t("Set Tool Location"), command: "saropaTranslate.chooseRepoFolder" }] };
    }
    const folder = this.host.folder();
    if (!folder) {
      return { line: t("No folder is open in this window, so there is no project."),
        buttons: [{ label: t("Open Folder"), command: "vscode.openFolder" }] };
    }
    const name = this.host.projectName(folder);
    const line = name ? t("Project: {name} ({folder})", { name, folder })
      : t("Project: {folder}. The first audit adds it to the hub.", { folder });
    return { line, details: page === "project" ? this.details(folder, name) : undefined, buttons: [] };
  }

  /** What the Project page says about the current project. */
  private details(folder: string, name: string | null): string[] {
    const t = this.host.t;
    const config = path.join(folder, CONFIG_DIR, "config.yaml");
    const problems = this.host.problems();
    const lines = [
      name ? t("In the hub's project list as {name}.", { name }) : t("Not in the hub's project list yet."),
      fs.existsSync(config) ? t("Translation settings file: {file}", { file: config }) : t("No translation settings file yet."),
    ];
    // Unknown is left out rather than shown as zero.
    if (problems !== null) {
      lines.push(t("Problems in the newest audit: {count}", { count: problems }));
    }
    // With several folders, say how the one shown was picked.
    if (this.host.openFolders() > 1) {
      lines.push(t("Several folders are open. The one in use follows the active editor; the Setup menu can switch it."));
    }
    return lines;
  }

  /**
   * The cards a page shows now. The Project page shows the tool developer actions only when the open
   * project is the tool itself (owner: they do not belong on a user's project page).
   */
  private shown(view: OpenPage): Page {
    const folder = this.host.folder();
    const repo = this.host.repo();
    const spec = view.spec.id === "project" && folder && repo && samePath(folder, repo)
      ? { ...view.spec, cards: page(this.host.t, "tool").cards } : view.spec;
    spec.cards.forEach((card) => {
      view.cards[card.id] = view.cards[card.id] || { values: this.initialValues(view.spec.id, card.id, defaults(card)), previewed: [] };
    });
    return spec;
  }

  /** Render one page from its state (the open view of that page, which may be a newer one). */
  private render(target: OpenPage): void {
    const view = this.open.get(target.spec.id);
    if (!view) {
      return;
    }
    const spec = this.shown(view);
    const state: PageState = { header: this.header(view.spec.id), cards: view.cards, translationFeatures: this.host.features };
    view.panel.webview.html = renderPage(spec, state, this.host.t, makeNonce(crypto.randomBytes), view.panel.webview.cspSource);
  }

  /** One message from a page. */
  private async message(view: OpenPage, message: unknown): Promise<void> {
    const m = message as { type?: string; card?: string; action?: string; values?: Values; command?: string } | null;
    if (!m || typeof m !== "object") {
      return;
    }
    // Command buttons: only the VS Code commands this extension put on its own pages.
    if (m.type === "command" && typeof m.command === "string") {
      const allowed = new Set(["saropaTranslate.chooseRepoFolder",
        "saropaTranslate.confirmRepoFolder", "saropaTranslate.cancelRepoFolder", "saropaTranslate.openDashboard", "vscode.openFolder"]);
      if (allowed.has(m.command)) {
        await vscode.commands.executeCommand(m.command);
        this.render(view);
      }
      return;
    }
    const card = typeof m.card === "string" ? view.cards[m.card] : undefined;
    if (!card || !m.card) {
      return;
    }
    if (m.type === "cancel") {
      view.memory.running[m.card]?.cancel();
      return;
    }
    if (m.type === "next") {
      await this.next(view, m.card, String(m.action || ""));
      return;
    }
    const values = sanitize(m.values);
    if (m.type === "change") {
      // A changed field makes every preview of the card stale.
      card.values = values;
      card.confirm = undefined;
      view.previews.clear(m.card);
      card.previewed = [];
      this.render(view);
      return;
    }
    // The inline confirm buttons: only the one for the waiting action and unchanged values counts.
    if (m.type === "confirm" || m.type === "decline") {
      const waiting = card.confirm;
      const target = this.shown(view).cards.find((c) => c.id === m.card)?.actions.find((a) => a.id === waiting?.action);
      card.confirm = undefined;
      if (m.type === "confirm" && target && !card.running && confirms(waiting, target.id, card.values)) {
        await this.run(view, m.card, target, card.values, true);
      } else {
        card.summary = undefined;
        card.result = target ? { action: target.id, line: this.host.t("Cancelled; nothing changed."), ok: true } : undefined;
        this.render(view);
      }
      return;
    }
    const spec = this.shown(view).cards.find((c) => c.id === m.card);
    const action = spec?.actions.find((a) => a.id === m.action);
    // A button that is hidden in this build cannot be pressed through a forged message either.
    if (m.type !== "run" || !action || (action.translationOnly && !this.host.features) || card.running) {
      return;
    }
    card.values = values;
    await this.run(view, m.card, action, values);
  }

  /** The buttons and link under a result: retry, open the Problems page, the named file or the log. */
  private async next(view: OpenPage, cardId: string, what: string): Promise<void> {
    const t = this.host.t;
    const card = view.cards[cardId];
    const file = card.summary?.file;
    if (what === "retry" && card.result && !card.running) {
      const action = this.shown(view).cards.find((c) => c.id === cardId)?.actions.find((a) => a.id === card.result!.action);
      if (action) {
        // The same gate as a first click, so a change still needs its preview or its question.
        await this.run(view, cardId, action, card.values);
      }
    } else if (what === "copy" && card.result?.command) {
      await vscode.env.clipboard.writeText(card.result.command);
      void vscode.window.showInformationMessage(t("Command copied."));
    } else if (what === "problems") {
      this.show("problems");
    } else if ((what === "file" && file) || (what === "log" && card.result?.log)) {
      // Only paths the extension itself put on the card are opened, never one from the page message.
      // A build's file names are relative to the checkout it ran in, not to the running tool.
      const base = card.result?.action.startsWith("build.") && this.host.buildRepo ? this.host.buildRepo() : this.host.repo();
      const full = what === "log" ? card.result!.log! : path.resolve(base || "", file!.path);
      try {
        const at = new vscode.Position(what === "file" ? Math.max(0, file!.line - 1) : 0, 0);
        await vscode.window.showTextDocument(vscode.Uri.file(full), { selection: new vscode.Range(at, at) });
      } catch {
        void vscode.window.showWarningMessage(t("The file could not be opened: {file}", { file: full }));
      }
    }
  }

  /** Write the run's log file and note its path on the card; a failure to write is said, not hidden. */
  private async keepLog(page: string, card: CardState, output: string): Promise<void> {
    if (!output || !card.result) {
      return;
    }
    const t = this.host.t;
    try {
      const root = this.host.logRoot(page);
      card.result.log = writeLog(root, output, new Date(), process.env);
      this.host.log(card.result.log);
      if (!this.toldIgnore.has(root) && await notIgnored(root, card.result.log)) {
        this.toldIgnore.add(root);
        card.result.logNote = t("(git does not ignore the reports folder here)");
      }
    } catch (err) {
      card.result.logNote = undefined;
      card.result.line += " " + t("The log file could not be written: {reason}", { reason: String((err as Error)?.message || err) });
      if (card.summary) {
        card.summary.note = card.result.line;
      }
    }
  }

  /** Run one child with live progress on the card. Never rejects. */
  private async stream(view: OpenPage, cardId: string, action: Action, file: string, args: string[],
                       env: Record<string, string>, cwd: string): Promise<RunResult> {
    const t = this.host.t;
    const card = view.cards[cardId];
    const reader = new ProgressReader(t);
    const started = Date.now();
    let sent = 0;
    card.result = card.summary = undefined;
    card.running = { action: action.id, started, progress: reader.now() };
    const run = startRun(file, args, { env: { ...env, PYTHONUNBUFFERED: "1", NO_COLOR: "1" }, cwd, timeoutMs: CHILD_TIMEOUT_MS,
      maxChars: MAX_LOG, onData: (chunk) => {
        const progress = reader.push(chunk);
        // The step can be a line of output, so it is cleaned like the log.
        progress.step = redact(progress.step, process.env);
        card.running = { action: action.id, started, progress };
        if (Date.now() - sent >= PROGRESS_MS) {
          sent = Date.now();
          void this.open.get(view.spec.id)?.panel.webview.postMessage({ type: "progress", card: cardId, running: card.running });
        }
      } });
    view.memory.running[cardId] = run;
    this.render(view);
    const result = await run.done;
    delete view.memory.running[cardId];
    return result;
  }

  /** Run one action through its gate, with the outcome shown on the page. */
  private async run(view: OpenPage, cardId: string, action: Action, values: Values, clicked = false): Promise<void> {
    const card = view.cards[cardId];
    card.confirm = undefined;
    try {
      await this.perform(view, cardId, action, values, clicked);
    } catch (err) {
      // Whatever went wrong, the page must not stay on "Running".
      const reason = String((err as Error)?.message || err);
      this.host.log(reason);
      card.running = undefined;
      card.summary = undefined;
      card.result = { action: action.id, line: this.host.t("Failed: {reason}", { reason }), ok: false };
      this.render(view);
    }
  }

  /** The gate, the child and its summary. */
  private async perform(view: OpenPage, cardId: string, action: Action, values: Values, clicked: boolean): Promise<void> {
    const t = this.host.t;
    const card = view.cards[cardId];
    const repo = this.host.repo();
    const show = async (line: string, output = "", ok = true) => {
      card.running = undefined;
      card.summary = undefined;
      card.result = { action: action.id, line, ok };
      await this.keepLog(view.spec.id, card, output);
      this.render(view);
    };
    if (!repo) {
      show(t("The Saropa Translate tool is not located yet."), "", false);
      return;
    }
    // The first audit adds the project, after showing what that changes.
    if (action.id === "audit.run" && !(await this.ensureProject(view, cardId, action, repo, show))) {
      return;
    }
    const decision = decide(action, cardId, values, this.ctx(), view.previews, t, this.host.option("run.confirmWrites", false));
    if (decision.kind === "refuse") {
      show(decision.reason, "", false);
      return;
    }
    // Nothing runs until the confirm button on the page is clicked; that click is the only go-ahead.
    if (decision.confirm && !clicked) {
      card.running = card.result = card.summary = undefined;
      card.confirm = { action: action.id, text: decision.confirm, key: valuesKey(values) };
      this.render(view);
      return;
    }
    // build.py is for developers and needs a checkout; the bundled tool has no tests or extension sources.
    const isBuild = decision.built.script === "build";
    const root = isBuild && this.host.buildRepo ? this.host.buildRepo() : repo;
    if (!root) {
      await show(t("Open your saropa_translate checkout to run this."), "", false);
      return;
    }
    const script = path.join(root, "scripts", isBuild ? "build.py" : "translate.py");
    const python = this.host.python();
    if (decision.terminal) {
      // These commands accept only a person typing at their own console; no terminal is opened here.
      view.previews.clear(cardId);
      card.previewed = [];
      await show(t("This command needs typing at your own console. Run it in a terminal of your choice:"));
      card.result!.command = terminalText([...python, script, ...decision.built.args]);
      this.render(view);
      return;
    }
    this.host.log(`${new Date().toISOString()} page ${view.spec.id}: ${action.id} started`);
    const env = childEnvFor(process.env, decision.ownerGo, clicked);
    const result = await this.stream(view, cardId, action, python[0], [...python.slice(1), script, ...decision.built.args], env, root);
    const started = card.running!.started;
    this.host.log(`${new Date().toISOString()} page ${view.spec.id}: ${action.id} ended with ${result.reason} ${result.code}`);
    // Exit 0 is done; 1 means the command ran and found problems (checks and dry runs report that way).
    const ran = result.reason === "exit" && (result.code === 0 || result.code === 1);
    if (action.gate === "preview" && ran) {
      view.previews.record(cardId, action.id, values);
      card.previewed = [...new Set([...card.previewed, action.id])];
    } else if (action.gate !== "preview" && action.gate !== "read") {
      // A change used up its preview: the next change needs a new one.
      view.previews.clear(cardId);
      card.previewed = [];
    }
    // Cleaned before it is read, so no key can reach the page either.
    const summary = summarize({ ...result, output: redact(result.output, process.env), error: redact(result.error, process.env) },
      { action: action.id, label: action.label, script: decision.built.script, elapsedMs: Date.now() - started }, t);
    // Audit results are counted from the findings list, never printed (owner: no log on the page).
    if (ran && (action.id === "audit.run" || action.id === "findings.list")) {
      const project = this.ctx().project;
      const dir = this.host.settingsDir();
      // The page's own filters apply to the count; only its result format is replaced by JSON.
      let filters = ["--project", project || ""];
      if (action.id === "findings.list") {
        filters = decision.built.args.slice(2);
        const at = filters.indexOf("--format");
        if (at >= 0) {
          filters.splice(at, 2);
        }
      }
      const listed = await startRun(python[0], [...python.slice(1), script, "findings", "list", ...filters,
        ...(dir && !filters.includes("--settings-dir") ? ["--settings-dir", dir] : []), "--format", "json"],
      { env: childEnvFor(process.env, false, false), cwd: repo, timeoutMs: CHILD_TIMEOUT_MS, maxChars: MAX_LOG }).done;
      Object.assign(summary, findingsSummary(listed.code === 0 ? listed.output : "", t));
    }
    card.running = undefined;
    card.summary = summary;
    card.result = { action: action.id, line: summary.headline, ok: summary.tone === "ok" };
    // A start failure has no output; the log then holds the reason.
    await this.keepLog(view.spec.id, card, result.output || result.error || summary.headline);
    this.render(view);
    if (action.id === "audit.run" && ran) {
      this.host.afterAudit();
    }
  }

  /**
   * Make sure the open folder is in the hub's list before its audit, adding it without a question.
   * The first audit writes nothing into the project: the detected settings stay in the hub data
   * folder (--hub-config) until the person saves them with Save Project Settings.
   */
  private async ensureProject(view: OpenPage, cardId: string, action: Action, repo: string,
                              show: (line: string, output?: string, ok?: boolean) => Promise<void>): Promise<boolean> {
    const t = this.host.t;
    // Read once, so the preview, the add and the check all name the same folder.
    const folder = this.host.folder();
    if (!folder) {
      show(t("No folder is open in this window, so there is no project."), "", false);
      return false;
    }
    if (this.host.projectName(folder)) {
      return true;
    }
    const python = this.host.python();
    const dir = this.host.settingsDir();
    const args = [...python.slice(1), path.join(repo, "scripts", "translate.py"), "projects", "add", folder, "--hub-config",
      ...(dir ? ["--settings-dir", dir] : [])];
    const result = await this.stream(view, cardId, action, python[0], args, childEnvFor(process.env, false, false), repo);
    if (result.code !== 0 || !this.host.projectName(folder)) {
      show(t("The project could not be added."), result.output, false);
      return false;
    }
    return true;
  }
}

/** Keep only text and true/false values from a page message (anything else is not a field value). */
function sanitize(values: unknown): Values {
  const out: Values = {};
  if (values && typeof values === "object" && !Array.isArray(values)) {
    for (const [k, v] of Object.entries(values as Record<string, unknown>)) {
      if (typeof v === "string" || typeof v === "boolean") {
        out[k] = v;
      }
    }
  }
  return out;
}
