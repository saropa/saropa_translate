/*
 * The sidebar pages as webview panels (one panel per page, revealed again when reopened).
 *
 * Each click goes through pageGate.decide (preview first, modals for deletions, downloads and model
 * runs), then runs scripts/translate.py or scripts/build.py as a child process without a shell, or,
 * for commands that need a person at a console (a hidden key prompt, a typed yes), puts the command
 * in a terminal. Every click ends in visible text on the page: running, done, refused or cancelled.
 *
 * The first audit of a project that is not in the hub's list yet shows the file changes in a modal,
 * then adds the project (projects add) and audits it.
 */
import { execFile } from "child_process";
import * as crypto from "crypto";
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";

import { PreviewState, childEnvFor, decide } from "./pageGate";
import { CardState, PageState, renderPage } from "./pageRender";
import { Action, Ctx, Page, PageId, Values, defaults, page } from "./pageSpecs";
import { Choice, firstAuditPlan, registryTarget, CONFIG_DIR } from "./project";
import { terminalText } from "./setup";
import { Translate } from "./types";
import { makeNonce } from "./webviewHtml";

/** Largest output kept from one command (a settings view or an audit list is well under this). */
const MAX_OUTPUT = 8 * 1024 * 1024;
/** Largest output shown on the page; the full text goes to the output log. */
const MAX_SHOWN = 200_000;
/** A child that runs longer than this is stopped (the build's full test run is the longest). */
const CHILD_TIMEOUT_MS = 60 * 60 * 1000;

/** What the panels need from the extension. */
export interface PageHost {
  t: Translate;
  /** The saropa_translate checkout, or null when it is not set (the pages then say so). */
  repo(): string | null;
  /** The hub data folder (registry, audits). */
  data(): string;
  /** The data folder override passed to the CLI, or "". */
  settingsDir(): string;
  python(): string[];
  /** The project folder of this window. */
  folder(): Choice;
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
  showOutput(): void;
  /** Called after an audit finished (badge refresh, open Problems when that option is on). */
  afterAudit(): void;
}

/** The exit of one child: code (null when it could not start) and its combined output. */
interface ChildResult { code: number | null; output: string }

/** One open page. */
class OpenPage {
  readonly previews = new PreviewState();
  readonly cards: Record<string, CardState> = {};

  constructor(readonly panel: vscode.WebviewPanel, readonly spec: Page) {}
}

export class PagePanels {
  private readonly open = new Map<PageId, OpenPage>();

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
    const panel = vscode.window.createWebviewPanel(`saropaTranslate.page.${id}`, spec.title, vscode.ViewColumn.Active, {
      enableScripts: true,
      // The page loads nothing from disk; its markup and script are inline with a nonce.
      localResourceRoots: [],
      enableCommandUris: false,
      enableForms: false,
    });
    const view = new OpenPage(panel, spec);
    spec.cards.forEach((card) => { view.cards[card.id] = { values: this.initialValues(id, card.id, defaults(card)), previewed: [] }; });
    panel.onDidDispose(() => this.open.delete(id));
    panel.webview.onDidReceiveMessage((m: unknown) => void this.message(view, m));
    this.open.set(id, view);
    this.render(view);
  }

  /** Re-render every open page (the project, the folder or an option changed). */
  refreshAll(): void {
    this.open.forEach((view) => this.render(view));
  }

  /** Close every page (deactivation). */
  dispose(): void {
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
    const choice = this.host.folder();
    const project = choice.kind === "folder" ? this.host.projectName(choice.folder) : null;
    return { project, settingsDir: this.host.settingsDir(), options: this.host.ctxOptions() };
  }

  /** The header line: which project this window is on, and what to do when there is none. */
  private header(): PageState["header"] {
    const t = this.host.t;
    if (!this.host.repo()) {
      // The unset folder is shown here, not by repeated notifications (owner F5 report).
      return { line: t("The saropa_translate folder is not set."),
        buttons: [{ label: t("Choose the saropa_translate Folder"), command: "saropaTranslate.chooseRepoFolder" }] };
    }
    const choice = this.host.folder();
    if (choice.kind === "none") {
      return { line: t("No folder is open in this window."), buttons: [{ label: t("Open Folder"), command: "vscode.openFolder" }] };
    }
    if (choice.kind === "choose") {
      return { line: t("Several folders are open. Choose the project."),
        buttons: [{ label: t("Choose Project Folder"), command: "saropaTranslate.chooseProject" }] };
    }
    const name = this.host.projectName(choice.folder);
    return { line: name ? t("Project: {name} ({folder})", { name, folder: choice.folder })
      : t("Project: {folder}. The first audit adds it to the hub.", { folder: choice.folder }), buttons: [] };
  }

  /** Render one page from its state. */
  private render(view: OpenPage): void {
    const state: PageState = { header: this.header(), cards: view.cards, translationFeatures: this.host.features };
    view.panel.webview.html = renderPage(view.spec, state, this.host.t, makeNonce(crypto.randomBytes), view.panel.webview.cspSource);
  }

  /** One message from a page. */
  private async message(view: OpenPage, message: unknown): Promise<void> {
    const m = message as { type?: string; card?: string; action?: string; values?: Values; command?: string } | null;
    if (!m || typeof m !== "object") {
      return;
    }
    // Command buttons: only the VS Code commands this extension put on its own pages.
    if (m.type === "command" && typeof m.command === "string") {
      const allowed = new Set(["saropaTranslate.chooseRepoFolder", "saropaTranslate.chooseProject",
        "saropaTranslate.openDashboard", "vscode.openFolder"]);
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
    const values = sanitize(m.values);
    if (m.type === "change") {
      // A changed field makes every preview of the card stale.
      card.values = values;
      view.previews.clear(m.card);
      card.previewed = [];
      this.render(view);
      return;
    }
    const spec = view.spec.cards.find((c) => c.id === m.card);
    const action = spec?.actions.find((a) => a.id === m.action);
    // A button that is hidden in this build cannot be pressed through a forged message either.
    if (m.type !== "run" || !action || (action.translationOnly && !this.host.features) || card.running) {
      return;
    }
    card.values = values;
    await this.run(view, m.card, action, values);
  }

  /** Run one action through its gate, with the outcome shown on the page. */
  private async run(view: OpenPage, cardId: string, action: Action, values: Values): Promise<void> {
    const t = this.host.t;
    const card = view.cards[cardId];
    const repo = this.host.repo();
    const show = (line: string, output = "", ok = true) => {
      card.running = undefined;
      card.result = { action: action.id, line, output: output.length > MAX_SHOWN ? output.slice(0, MAX_SHOWN) + "\n" + t("(cut; the full text is in the output log)") : output, ok };
      this.render(view);
    };
    if (!repo) {
      show(t("The saropa_translate folder is not set."), "", false);
      return;
    }
    // The first audit adds the project, after showing what that changes.
    if (action.id === "audit.run" && !(await this.ensureProject(repo, show))) {
      return;
    }
    const decision = decide(action, cardId, values, this.ctx(), view.previews, t, this.host.option("run.confirmWrites", false));
    if (decision.kind === "refuse") {
      show(decision.reason, "", false);
      return;
    }
    let clicked = false;
    if (decision.modal) {
      const choice = await vscode.window.showWarningMessage(decision.modal, { modal: true }, action.label);
      if (choice !== action.label) {
        show(t("Cancelled; nothing changed."));
        return;
      }
      clicked = true;
    }
    const script = path.join(repo, "scripts", decision.built.script === "build" ? "build.py" : "translate.py");
    const python = this.host.python();
    if (decision.terminal) {
      // The person answers the prompt or the typed yes in the terminal; the page only hands it over.
      const terminal = vscode.window.createTerminal({ name: t("Saropa Translate"), cwd: repo });
      terminal.show();
      terminal.sendText(terminalText([...python, script, ...decision.built.args]));
      view.previews.clear(cardId);
      card.previewed = [];
      show(t("The command is waiting in the terminal: answer there."));
      return;
    }
    card.running = action.id;
    card.result = undefined;
    this.render(view);
    this.host.log(`${new Date().toISOString()} page ${view.spec.id}: ${action.id} started`);
    const env = childEnvFor(process.env, decision.ownerGo, clicked);
    const result = await vscode.window.withProgress({ location: vscode.ProgressLocation.Window, title: action.label },
      () => runChild(python[0], [...python.slice(1), script, ...decision.built.args], env, repo));
    this.host.log(`${new Date().toISOString()} page ${view.spec.id}: ${action.id} ended with ${result.code}`);
    this.host.log(result.output);
    if (this.host.option("run.showOutput", false)) {
      this.host.showOutput();
    }
    // Exit 0 is done; 1 means the command ran and found problems (checks and dry runs report that way).
    const ran = result.code === 0 || result.code === 1;
    if (action.gate === "preview" && ran) {
      view.previews.record(cardId, action.id, values);
      card.previewed = [...new Set([...card.previewed, action.id])];
    } else if (action.gate !== "preview" && action.gate !== "read") {
      // A change used up its preview: the next change needs a new one.
      view.previews.clear(cardId);
      card.previewed = [];
    }
    show(result.code === 0 ? t("Done.") : result.code === 1 ? t("Done; problems were reported.")
      : result.code === null ? t("Could not start Python. Check the Python command in the settings.")
      : t("Stopped with result {code}.", { code: result.code }), result.output, result.code === 0);
    if (action.id === "audit.run" && ran) {
      this.host.afterAudit();
    }
  }

  /**
   * Make sure the open folder is in the hub's list before its audit. True when it is (or was just
   * added after the person confirmed the preview of the changes); false when the audit cannot go on.
   */
  private async ensureProject(repo: string, show: (line: string, output?: string, ok?: boolean) => void): Promise<boolean> {
    const t = this.host.t;
    const choice = this.host.folder();
    if (choice.kind === "none") {
      show(t("No folder is open in this window."), "", false);
      return false;
    }
    if (choice.kind === "choose") {
      show(t("Several folders are open. Choose the project."), "", false);
      return false;
    }
    if (this.host.projectName(choice.folder)) {
      return true;
    }
    const registry = registryTarget(this.host.data(), fs.existsSync);
    const plan = firstAuditPlan(choice.folder, registry, fs.existsSync(path.join(choice.folder, CONFIG_DIR, "config.yaml")), t);
    const ok = t("Add and Audit");
    const pick = await vscode.window.showWarningMessage(t("The first audit of this project changes these files:"),
      { modal: true, detail: plan.join("\n") }, ok);
    if (pick !== ok) {
      show(t("Cancelled; nothing changed."));
      return false;
    }
    const python = this.host.python();
    const dir = this.host.settingsDir();
    const args = [...python.slice(1), path.join(repo, "scripts", "translate.py"), "projects", "add", choice.folder,
      ...(dir ? ["--settings-dir", dir] : [])];
    const result = await runChild(python[0], args, childEnvFor(process.env, false, false), repo);
    this.host.log(result.output);
    if (result.code !== 0 || !this.host.projectName(choice.folder)) {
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

/** Run one child without a shell; never rejects (a start failure is code null). */
function runChild(file: string, args: string[], env: Record<string, string>, cwd: string): Promise<ChildResult> {
  return new Promise((resolve) => {
    execFile(file, args, { env, cwd, timeout: CHILD_TIMEOUT_MS, maxBuffer: MAX_OUTPUT, windowsHide: true, encoding: "utf8" },
      (err, stdout, stderr) => {
        const output = [String(stdout || "").trimEnd(), String(stderr || "").trimEnd()].filter(Boolean).join("\n");
        const code = (err as { code?: unknown } | null)?.code;
        // A numeric code is the child's exit; any other error means it never ran (no Python).
        resolve({ code: !err ? 0 : typeof code === "number" ? code : null, output: output || String(err?.message || "") });
      });
  });
}
