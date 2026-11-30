/*
 * Saropa Translate for VS Code (WS13): status bar, toasts, commands, the dashboard webview and the
 * setup check. The extension holds no translation logic (hub plan 11): every number, check and
 * write is the Python core's, reached through the daemon's loopback API (WS11) or, without the
 * daemon, through read-only hub commands.
 *
 * features.ts decides which of that this build offers: with TRANSLATION_FEATURES off it is audit
 * reports only (no daemon, no job control, no setup check or fix).
 *
 * The rebuilt UI (W1-A) lives beside the old pages until Wave 4: three screens (screens/screenPanel.ts)
 * fed by tab controllers, the check scheduler (checks/scheduler.ts) that runs read-only checks by
 * itself, and the run service (screens/runService.ts) for user-started runs. Commands openScreen,
 * stopRun and refreshScreen reach them; the sidebar is rewired to them in W2-1.
 *
 * Every user-facing string goes through vscode.l10n.t (bundles in l10n/, manifest strings in
 * package.nls.json); no first-person voice; every command gives a visible outcome.
 */
import { execFile, spawn } from "child_process";
import * as crypto from "crypto";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import * as vscode from "vscode";

import { Bridge } from "./bridge";
import { loadDataLayer } from "./dashboardScripts";
import { DaemonClient, readSession } from "./daemonClient";
import { FileBackend, Runner, childEnv, errorBundle, loadFallback, pageStrings, pythonCommand, readBundle } from "./fallback";
import { TRANSLATION_CONTEXT, TRANSLATION_FEATURES } from "./features";
import { LimitOptions, Severity, ToastLimiter, statusEvents } from "./notifier";
import { SETTINGS_ENV, buildCheckout, bundledTool, dashboardFolder, dataRoot, exportDataRoot, hubCatalog, isRepo, repoRoot,
  sessionFile, suggestedRepo, writableRoot } from "./paths";
import { SetupItem, attentionText, checkCommand, consentText, fixCommand, fixable, needsAttention, parseItems, terminalText } from "./setup";
import { catalogReasons, statusModel } from "./statusBar";
import { DashboardPanel } from "./panel";
import { PagePanels } from "./pagePanel";
import { PageId } from "./pageSpecs";
import { currentFolder, registeredName, samePath } from "./project";
import { PAGE_IDS, Sidebar } from "./sidebar";
import { OncePerSession, Section, ctxOptions, sections } from "./sidebarModel";
import { Action, Backend, HubError, JobRow, StatusDoc, Translate } from "./types";
import { CheckCache } from "./checks/cache";
import { KINDS } from "./checks/kinds";
import { Scheduler, runCheckChild } from "./checks/scheduler";
import { CheckContext, CheckKind, CheckResult, ProjectRef } from "./checks/types";
import { REAL_TIMERS } from "./checks/watch";
import { hoverProviders } from "./hover";
import { isProtectedFolder, logRoot, writeLog } from "./logFile";
import { childEnvFor } from "./pageGate";
import { PROGRESS_ENV, PROGRESS_VALUE, ProgressEvent } from "./progressLine";
import { loadFixtures } from "./screens/fixtures";
import { GEAR_OPTIONS, SectionId, TabId, isSectionId, isTabId } from "./screens/protocol";
import { RunService } from "./screens/runService";
import { PanelFactory, ScreenHost } from "./screens/screenPanel";
import { ServiceRouter } from "./screens/services";
import { LookupContext, LookupService } from "./services/lookup";
import { RenderService } from "./services/render";
import { buildScreenHtml, makeNonce } from "./webviewHtml";

/** Longest a read-only check child may run before it is stopped (a hang must not block its kind forever). */
const CHECK_TIMEOUT_MS = 30 * 60 * 1000;
/** Wait after activation before the start-up checks, so VS Code start-up settles first (plan 4A.1). */
const STARTUP_DELAY_MS = 3000;

/** vscode.l10n.t with the one signature the shared modules use ({name} placeholders). */
const t: Translate = (message, args) => (args ? vscode.l10n.t(message, args) : vscode.l10n.t(message));
const SECTION = "saropaTranslate";
/** Snooze length for the toast button (plan 8.2: Snooze 24 h). */
const SNOOZE_MS = 24 * 60 * 60 * 1000;
/** How often waiting toast events are offered again (the batch window is checked inside). */
const FLUSH_MS = 60_000;
/** Largest output read from a hub command (a setup check is a few kilobytes). */
const MAX_OUTPUT = 8 * 1024 * 1024;
/** Job states that never change again (daemon/status.py FINAL_STATES). */
const FINAL = new Set(["done", "failed", "stopped"]);

/** Run a hub command without a shell, collecting its standard output. */
const runner: Runner = (file, args, env, timeoutMs) => new Promise((resolve, reject) => {
  execFile(file, args, { env, timeout: timeoutMs, maxBuffer: MAX_OUTPUT, windowsHide: true, encoding: "utf8" },
    (err, stdout, stderr) => {
      // A non-zero exit is an answer (the report command exits 1 for an error-state report).
      if (err && typeof (err as NodeJS.ErrnoException & { code?: unknown }).code !== "number") {
        reject(err);
        return;
      }
      resolve({ code: err ? Number((err as { code?: unknown }).code) : 0, stdout: String(stdout || ""),
        stderr: String(stderr || "") });
    });
});

/** Everything one activation holds. */
class Extension {
  private readonly bar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
  /** Diagnostic lines go to the developer console: no output channel, so no bottom tab. */
  private readonly log = { appendLine: (line: string) => console.log(`[saropa-translate] ${line}`) };
  private readonly client: DaemonClient;
  private readonly limiter: ToastLimiter;
  private readonly panel: DashboardPanel;
  private lastStatus: StatusDoc | null = null;
  private liveBridge: Bridge | null = null;
  private fileBridge: Bridge | null = null;
  private setupItems: SetupItem[] | null = null;
  private timers: NodeJS.Timeout[] = [];
  /** The activity-bar sections and their pages. */
  private readonly sidebar: Sidebar;
  private readonly pages: PagePanels;
  /** The "folder not set" notification is shown at most once per session (owner F5 report). */
  private readonly repoNotice = new OncePerSession();
  /** The read-only checks that run by themselves (plan 4A). */
  private readonly scheduler: Scheduler;
  /** User-started runs from the screens (contract C-C). */
  private readonly runs: RunService;
  /** The three screens (Setup, Audit, Run); the old pages above stay reachable until Wave 4. */
  private readonly screens: ScreenHost;

  /** The settings folder variable as VS Code was started with it, restored when the setting is cleared. */
  private readonly startSettingsEnv = process.env[SETTINGS_ENV];

  constructor(private readonly context: vscode.ExtensionContext) {
    this.exportDataFolder();
    this.client = new DaemonClient(() => readSession(sessionFile(this.data())));
    this.limiter = new ToastLimiter(this.limits(), () => Date.now(), t);
    this.panel = new DashboardPanel(context.extensionUri, t);
    this.bar.command = "saropaTranslate.statusMenu";
    this.bar.name = t("Saropa Translate status");
    this.bar.show();
    // The Project entry names the current project, so the first entry informs instead of asking.
    this.sidebar = new Sidebar(t, () => this.repo() !== null, () => {
      const folder = this.projectFolder();
      return folder ? this.projectName(folder) || path.basename(folder) : t("no folder open");
    });
    this.pages = new PagePanels({
      t, repo: () => this.repo(), buildRepo: () => this.buildRepo(), data: () => this.data(), settingsDir: () => this.config().get<string>("dataPath", "").trim(),
      python: () => this.python(), folder: () => this.projectFolder(), projectName: (folder) => this.projectName(folder),
      logRoot: (page) => this.logRootFor(page),
      openFolders: () => this.openFolders().length, problems: () => this.problemCount,
      option: (key, def) => this.config().get<boolean>(key, def),
      ctxOptions: () => ctxOptions((key, def) => this.config().get<boolean>(key, def)),
      features: TRANSLATION_FEATURES, storage: context.globalStorageUri.fsPath,
      log: (line) => this.log.appendLine(line), pendingTool: () => this.pendingTool, afterAudit: () => this.afterAudit(),
    });
    const newId = () => crypto.randomBytes(12).toString("hex");
    const readOrNull = (file: string): string | null => {
      try {
        return fs.readFileSync(file, "utf8");
      } catch {
        // A missing file is a normal answer for the cache and the fixtures.
        return null;
      }
    };
    // Fixture mode (screenshots): files feed the screens and nothing runs.
    const fixtures = loadFixtures(process.env, readOrNull, new Date());
    this.scheduler = new Scheduler({
      definitions: KINDS,
      context: (kind, progress, previous) => this.checkContext(kind, progress, previous),
      cache: new CheckCache({ read: readOrNull, write: (file, body) => {
        fs.mkdirSync(path.dirname(file), { recursive: true });
        fs.writeFileSync(file, body, "utf8");
      } }, () => this.data(), () => this.projectFolder()),
      timers: REAL_TIMERS,
      now: () => new Date(),
      folder: () => this.projectFolder(),
      failureLog: (kind, text) => this.checkFailureLog(kind, text),
      log: (line) => this.log.appendLine(line),
      frozen: fixtures ? fixtures.checks : null,
    });
    this.runs = new RunService({
      t, repo: () => this.repo(), buildRepo: () => this.buildRepo(), python: () => this.python(),
      logRoot: (tab) => this.logRootFor(tab),
      env: () => process.env, now: () => new Date(), suspendWatch: () => this.scheduler.suspendWatch(),
      requestCheck: (kind, reason) => this.scheduler.request(kind, reason),
      onChange: (section) => this.screens.runChanged(section),
      disabled: () => fixtures !== null, newId,
    });
    this.screens = new ScreenHost({
      t, factory: this.panelFactory(), scheduler: this.scheduler, runs: this.runs,
      // Integrator fix: both services were made without their deps. RenderService then answered
      // "not available yet" to every preview, and LookupService guessed the folder from the active
      // editor instead of using this window's project (the same folder the screens show).
      services: new ServiceRouter({
        render: new RenderService({ repo: () => this.repo(), python: () => this.python(), log: (l) => this.log.appendLine(l) }),
        lookup: new LookupService(() => this.lookupContext()),
      }),
      project: () => this.projectRef(), dev: () => this.developerFunctions(), translation: TRANSLATION_FEATURES,
      options: () => this.gearOptions(), strings: () => this.screenStrings(), lang: vscode.env.language,
      flags: () => this.config().get<Record<string, string>>("flags", {}),
      openFile: (file, line) => this.openFile(file, line), executeCommand: (command, ...args) => vscode.commands.executeCommand(command, ...args),
      newId, fixtures, log: (line) => this.log.appendLine(line),
    });
  }

  // ---- screens and checks (W1-A) ---------------------------------------------------

  /** The open project as the screens name it: the folder name, never a chosen or registered name. */
  private projectRef(): ProjectRef | null {
    const folder = this.projectFolder();
    return folder ? { name: path.basename(folder), folder } : null;
  }

  /** The C-F gear options from the settings, each with its contract default. */
  private gearOptions(): Record<string, boolean> {
    const c = this.config();
    return Object.fromEntries(Object.entries(GEAR_OPTIONS).map(([key, def]) => [key, c.get<boolean>(key, def)]));
  }

  /** Developer functions: the Setup gear option, or on by itself when the open folder is the tool (C-F). */
  private developerFunctions(): boolean {
    const folder = this.projectFolder();
    // The build checkout, not the running tool: an installed copy runs its bundle, never the open folder.
    const repo = this.buildRepo();
    return this.config().get<boolean>("setup.developerFunctions", false) || (!!folder && !!repo && samePath(folder, repo));
  }

  /** The screen strings for the display language (fallback.pageStrings merges the fragments, W1-C). */
  private screenStrings(): Record<string, string> {
    const repo = this.repo();
    // Without the tool files the screens show the prerequisite card, whose words the screen kit carries.
    return repo ? pageStrings(dashboardFolder(repo), vscode.env.language, (f) => fs.readFileSync(f, "utf8")) : {};
  }

  /** Open a file in an editor tab (Open Log, a problem's line); a failure is logged, not thrown at the screen. */
  private async openFile(file: string, line?: number): Promise<void> {
    const at = new vscode.Position(Math.max(0, (line || 1) - 1), 0);
    try {
      await vscode.window.showTextDocument(vscode.Uri.file(file), { selection: new vscode.Range(at, at), preview: false });
    } catch (err) {
      this.log.appendLine(`open ${file}: ${String((err as Error)?.message || err)}`);
    }
  }

  /** The context of one check run: read-only children only, never the owner go-ahead. */
  private checkContext(kind: CheckKind, progress: (event: ProgressEvent) => void, previous: CheckResult | null): CheckContext {
    const repo = this.repo();
    const python = this.python();
    // Both conditions false: a check never hands on the owner go-ahead (contract C-C).
    const env = { ...childEnvFor(process.env, false, false), [PROGRESS_ENV]: PROGRESS_VALUE, PYTHONUNBUFFERED: "1", NO_COLOR: "1" };
    const cwd = repo || this.projectFolder() || os.homedir();
    const child = (args: string[]) => runCheckChild(spawn, python[0], [...python.slice(1), ...args], { cwd, env, timeoutMs: CHECK_TIMEOUT_MS, progress });
    this.log.appendLine(`check ${kind}: context for ${this.projectFolder() || "no folder"}`);
    return {
      project: this.projectRef(), repo, data: this.data(), python, previous, progress, exists: fs.existsSync,
      exec: (args: string[]) => child(args),
      // Without the tool files there is no script; the prerequisite check gates every kind that calls this.
      cli: (args: string[]) => child([path.join(repo || "", "scripts", "translate.py"), ...args]),
    };
  }

  /** Where logs about `about` (page, tab or check kind) go; never into a protected project. */
  private logRootFor(about: string): string {
    const repo = this.repo();
    // A bundled tool's own logs go to the data folder: an update deletes the extension folder.
    const tool = repo && writableRoot(repo, this.context.extensionPath, this.data(), fs.existsSync);
    return logRoot(about, {
      project: this.projectFolder(), tool, data: this.data(),
      isProtected: (folder) => isProtectedFolder(folder, this.repo(), this.python()),
    });
  }

  /** The log of a failed automatic check (choice C6): only failures write one. */
  private checkFailureLog(kind: CheckKind, text: string): string | undefined {
    try {
      return writeLog(this.logRootFor(kind), `check ${kind}\n${text}`, new Date(), process.env);
    } catch {
      // The failure line still reaches the screen; only the log path is missing.
      return undefined;
    }
  }

  /** The real webview panels of the three screens, loading dashboard/screens.html once each. */
  private panelFactory(): PanelFactory {
    return {
      create: (section, title, events) => {
        const repo = this.repo();
        const dashboard = repo ? dashboardFolder(repo) : path.join(this.context.extensionPath, "media");
        const panel = vscode.window.createWebviewPanel(`saropaTranslate.screen.${section}`, title, vscode.ViewColumn.Active, {
          enableScripts: true,
          // Kept while hidden so animations and the selection survive a tab switch; only three exist.
          retainContextWhenHidden: true,
          // The icon font is the one thing the screens load from outside dashboard/.
          localResourceRoots: [vscode.Uri.file(dashboard), vscode.Uri.file(this.codiconFolder())],
          enableCommandUris: false,
          enableForms: false,
        });
        panel.webview.html = this.screenHtml(panel.webview, dashboard, section);
        panel.webview.onDidReceiveMessage(events.message);
        panel.onDidDispose(events.disposed);
        panel.onDidChangeViewState((e) => events.visibility(e.webviewPanel.visible));
        return {
          post: (message) => void panel.webview.postMessage(message),
          reveal: () => panel.reveal(),
          get visible() { return panel.visible; },
          dispose: () => panel.dispose(),
        };
      },
    };
  }

  /** Where VS Code's icon font is: the extension's own @vscode/codicons dependency. */
  private codiconFolder(): string {
    return path.join(this.context.extensionPath, "node_modules", "@vscode", "codicons", "dist");
  }

  /** dashboard/screens.html for one screen; a missing or broken template shows the reason (a build defect). */
  private screenHtml(webview: vscode.Webview, dashboard: string, section: SectionId): string {
    try {
      const template = fs.readFileSync(path.join(dashboard, "screens.html"), "utf8");
      return buildScreenHtml(template, {
        asUri: (rel) => webview.asWebviewUri(vscode.Uri.file(path.join(dashboard, ...rel.split("/")))).toString(),
        cspSource: webview.cspSource, nonce: makeNonce(crypto.randomBytes),
        lang: vscode.env.language, section,
        // Flags are pictures under dashboard/, already a resource root; img-src covers them.
        flagsBase: webview.asWebviewUri(vscode.Uri.file(path.join(dashboard, "flags"))).toString() + "/",
        // A checkout without npm install has no font; the screens then keep their stand-in shapes.
        codiconCss: fs.existsSync(path.join(this.codiconFolder(), "codicon.css"))
          ? webview.asWebviewUri(vscode.Uri.file(path.join(this.codiconFolder(), "codicon.css"))).toString()
          : undefined,
      });
    } catch (err) {
      const reason = String((err as Error)?.message || err).replace(/[&<>"]/g, "");
      this.log.appendLine(`screen ${section}: ${reason}`);
      return `<!DOCTYPE html><html><head><meta http-equiv="Content-Security-Policy" content="default-src 'none'"></head>`
        + `<body><h1>Saropa Translate</h1><p>${reason}</p></body></html>`;
    }
  }

  /**
   * The openScreen command: a tab id or a screen id; from the palette (no id) the Audit screen.
   * The second argument is a focus for the tab (the hover's {problemId, key, locale} for Problems);
   * it used to be dropped, so the hover's problem link only opened the tab.
   */
  private openScreen(target: unknown, focus?: unknown): void {
    const id: SectionId | TabId = isTabId(target) || isSectionId(target) ? target : "overview";
    this.screens.open(id, focus);
  }

  // ---- project of this window ----------------------------------------------------

  /** The workspace-state key of the quiet switch (Setup overflow menu); unset follows the editor. */
  private static readonly SWITCH_KEY = "saropaTranslate.switchedFolder";

  /**
   * The workspace folder of the last file editor that had focus. Remembered because a webview page
   * with focus leaves no active editor, which must not move the project back to the first folder.
   */
  private activeFolder: string | undefined;

  /** The folder the screens and checks last worked on (undefined before the first look). */
  private screensFolder: string | null | undefined;

  /** The newest problem count of the current project, shown on the Project page. */
  private problemCount: number | null = null;

  private openFolders(): string[] {
    return (vscode.workspace.workspaceFolders || []).map((f) => f.uri.fsPath);
  }

  /** The project folder of this window (owner rule R37): derived, never asked for. */
  /** Where a screen's lookup runs: this window's project and tool, or null without either. */
  private lookupContext(): LookupContext | null {
    const folder = this.projectFolder();
    const repo = this.repo();
    if (!folder || !repo) {
      return null;
    }
    // The same plain trim the rest of the extension applies to the dataPath setting.
    return { folder, repo, python: this.python(), dataOverride: this.config().get<string>("dataPath", "").trim() };
  }

  private projectFolder(): string | null {
    return currentFolder(this.openFolders(), this.activeFolder, this.context.workspaceState.get<string>(Extension.SWITCH_KEY));
  }

  /** Follow the active editor; redraw only when that moves the project to another folder. */
  private editorChanged(editor: vscode.TextEditor | undefined): void {
    const folder = editor && vscode.workspace.getWorkspaceFolder(editor.document.uri);
    // Output panes, untitled files and files outside the window keep the current project.
    if (!folder) {
      return;
    }
    const before = this.projectFolder();
    this.activeFolder = folder.uri.fsPath;
    if (this.projectFolder() !== before) {
      this.projectChanged();
    }
  }

  /** The registered name of a folder, read from the hub registry; null when it is not registered. */
  private projectName(folder: string): string | null {
    return registeredName(this.data(), folder, (file) => {
      try {
        return fs.readFileSync(file, "utf8");
      } catch {
        // A missing file reads as "no registry here"; the next name is tried.
        return null;
      }
    });
  }

  /**
   * The optional switch in the Setup overflow menu (shown only with several folders). Nothing else
   * offers it, and no flow waits for it.
   */
  private async switchProject(): Promise<void> {
    const folders = this.openFolders();
    if (folders.length < 2) {
      void vscode.window.showInformationMessage(t("Only one folder or none is open; there is nothing to switch."));
      return;
    }
    const current = this.projectFolder();
    const follow = { label: t("Follow the active editor"), folder: undefined as string | undefined };
    const items = [follow, ...folders.map((f) => ({ label: f, folder: f as string | undefined,
      description: current && samePath(f, current) ? t("in use") : "" }))];
    const pick = await vscode.window.showQuickPick(items, { placeHolder: t("Switch the folder in use") });
    if (!pick) {
      void vscode.window.showInformationMessage(t("Cancelled; nothing changed."));
      return;
    }
    await this.context.workspaceState.update(Extension.SWITCH_KEY, pick.folder);
    this.projectChanged();
    void vscode.window.showInformationMessage(t("Project: {folder}", { folder: this.projectFolder() || "" }));
  }

  /** Something about the project changed: redraw the sections and pages, and recount problems. */
  private projectChanged(): void {
    // The screens and checks drop their state only when the folder really changed: this method also
    // runs for a refresh or a settings edit, which must not throw away every check result.
    const folder = this.projectFolder();
    if (folder !== this.screensFolder) {
      this.screensFolder = folder;
      this.scheduler.projectChanged();
      this.screens.projectChanged();
    }
    this.sidebar.refresh();
    // Previews are dropped too: one made for the previous project must not unlock a change here.
    this.pages.projectChanged();
    // An open dashboard takes the new default filter without reloading or stealing focus.
    this.panel.setProject(this.currentName());
    void this.countProblems();
  }

  /** The registered name of the current project, or "" (no folder, or not audited yet). */
  private currentName(): string {
    const folder = this.projectFolder();
    return (folder && this.projectName(folder)) || "";
  }

  /** After an audit: recount problems and, when that option is on, open the Problems page. */
  private afterAudit(): void {
    void this.countProblems();
    if (this.config().get<boolean>("audit.openProblems", false)) {
      this.pages.show("problems");
    }
  }

  /** The Audit badge: the number of findings for this project in the newest audit (read only). */
  private async countProblems(): Promise<void> {
    const enabled = this.config().get<boolean>("audit.problemBadge", true);
    const repo = this.repo();
    const name = this.currentName();
    // No badge without a folder, a registered project, or with the option off.
    if (!enabled || !repo || !name) {
      this.problemCount = null;
      this.sidebar.setProblems(null, enabled);
      return;
    }
    const python = this.python();
    const dir = this.config().get<string>("dataPath", "").trim();
    const args = [...python.slice(1), path.join(repo, "scripts", "translate.py"), "findings", "list", "--project", name,
      "--format", "json", ...(dir ? ["--settings-dir", dir] : [])];
    let count: number | null = null;
    try {
      const result = await runner(python[0], args, childEnv(process.env), 60_000);
      const rows = result.code === 0 ? JSON.parse(result.stdout) : null;
      count = Array.isArray(rows) ? rows.length : null;
    } catch {
      // No audit yet or no Python: no badge; the Problems page says why when it runs.
      count = null;
    }
    // A slow count for a project that is no longer current is thrown away.
    if (name !== this.currentName()) {
      return;
    }
    this.problemCount = count;
    this.sidebar.setProblems(count, enabled);
    this.sidebar.refresh();
    this.pages.refreshProjectPage();
  }

  /** A section's gear: its options as checkboxes. */
  private sectionOptions(id: Section["id"]): Promise<void> {
    return this.sidebar.options(id, () => this.config());
  }

  /** Open one page; from the command palette (no id) the person picks the page from a list. */
  private async openPage(id: unknown): Promise<void> {
    if (typeof id === "string" && (PAGE_IDS as readonly string[]).includes(id)) {
      this.pages.show(id as PageId);
      return;
    }
    // Run from the palette: offer every sidebar entry under its section.
    if (id === undefined) {
      const items = sections(t).flatMap((s) => s.entries.map((e) => ({ label: e.label, description: s.title, page: e.page })));
      const pick = await vscode.window.showQuickPick(items, { placeHolder: t("Choose a page") });
      if (pick) {
        this.pages.show(pick.page);
      } else {
        void vscode.window.showInformationMessage(t("Cancelled; nothing changed."));
      }
      return;
    }
    void vscode.window.showWarningMessage(t("Unknown page."));
  }

  // ---- settings and paths --------------------------------------------------

  private config(): vscode.WorkspaceConfiguration {
    return vscode.workspace.getConfiguration(SECTION);
  }

  /** The per-machine hub data folder (settings, audits, daemon session). */
  private data(): string {
    return dataRoot(this.config().get<string>("dataPath", ""), process.env, os.homedir());
  }

  /** The hub repository, or null when it is unset or wrong (callers then offer the folder picker). */
  private repo(): string | null {
    return repoRoot(this.config().get<string>("repoPath", ""), this.context.extensionPath, fs.existsSync);
  }

  /** The checkout the developer build commands run in, or null (paths.buildCheckout). */
  private buildRepo(): string | null {
    return buildCheckout(this.config().get<string>("repoPath", ""), this.context.extensionPath, this.openFolders(),
      fs.existsSync);
  }

  /** Give child processes the data folder setting; only a bundled tool decides its write folder by it. */
  private exportDataFolder(): void {
    // A checkout writes beside its own code, so its children keep the environment as it was.
    if (bundledTool(this.context.extensionPath, fs.existsSync)) {
      exportDataRoot(this.config().get<string>("dataPath", ""), process.env, this.startSettingsEnv);
    }
  }

  /**
   * Say that the folder is unset or wrong and offer the picker, at most once per session.
   *
   * Fix (owner F5 report): start-up, the report refresh, the dashboard and the setup check each called
   * this, so one missing folder stacked several warnings. Later calls now stay silent; the Setup
   * section and every page show the folder picker for as long as the folder is missing.
   */
  private promptForRepo(): void {
    if (!this.repoNotice.take()) {
      return;
    }
    // Detection only offers: an open folder that looks like the tool still needs the consent below,
    // because the extension runs Python from it.
    const found = suggestedRepo(this.openFolders(), fs.existsSync);
    const use = found ? t("Use Found Tool") : t("Locate Tool");
    void vscode.window.showWarningMessage(found
      ? t("The Saropa Translate tool was found at {folder}. This sets where the tool is, not your project.", { folder: found })
      : t("The Saropa Translate tool is not located yet. This is the tool's own folder, not your project."), use).then((choice) => {
      // A dismissed message changes nothing; the status bar keeps showing that the tool is needed.
      if (choice === use) {
        void (found ? this.useRepoFolder(found) : this.chooseRepoFolder());
      }
    });
  }

  /** Pick the checkout folder and store it in the user settings, refusing a folder that is not one. */
  private async chooseRepoFolder(): Promise<void> {
    // Open the picker at the best known default: the current checkout, else one open in this window.
    const start = this.repo() || suggestedRepo(this.openFolders(), fs.existsSync);
    // Hardening (review): the picker may start at an open workspace folder, so its title says plainly
    // that Python code from the chosen folder will run on this PC.
    const picked = await vscode.window.showOpenDialog({ canSelectFolders: true, canSelectFiles: false,
      canSelectMany: false, title: t("Locate the Saropa Translate tool (the saropa_translate download), not your project. Python code from it will run on this PC."),
      openLabel: t("Use as Tool Folder"), defaultUri: start ? vscode.Uri.file(start) : undefined });
    if (!picked || !picked.length) {
      void vscode.window.showInformationMessage(t("Cancelled; nothing changed."));
      return;
    }
    await this.useRepoFolder(picked[0].fsPath);
  }

  /** Save a picked or detected tool folder after checking it and getting consent to run its code. */
  private async useRepoFolder(folder: string): Promise<void> {
    // Checked before saving, so a wrong pick never becomes the setting.
    if (!isRepo(folder, fs.existsSync)) {
      const again = t("Locate Tool");
      const choice = await vscode.window.showErrorMessage(
        t("That folder does not hold the Saropa Translate tool: {folder}", { folder }), again);
      if (choice === again) {
        await this.chooseRepoFolder();
      }
      return;
    }
    // The marker files only show the folder looks like the tool, not that it is trusted: ask once on
    // the Project page, naming the folder whose Python code the pages will run (no modal dialog).
    this.pendingTool = folder;
    this.pages.show("project");
  }

  /** A tool folder waiting for the inline consent on the Project page. */
  private pendingTool: string | null = null;

  /** The consent click on the page: save the waiting tool folder. */
  private async confirmRepoFolder(): Promise<void> {
    const folder = this.pendingTool;
    this.pendingTool = null;
    // A forged or stale click with nothing waiting changes nothing.
    if (!folder || !isRepo(folder, fs.existsSync)) {
      void vscode.window.showInformationMessage(t("Cancelled; nothing changed."));
      return;
    }
    // The setting is machine scoped, so it is written to the user (global) settings.
    await this.config().update("repoPath", folder, vscode.ConfigurationTarget.Global);
    void vscode.window.showInformationMessage(t("Saropa Translate tool folder set to {folder}.", { folder }));
    // A later problem with the new folder deserves its own single notice.
    this.repoNotice.reset();
    this.projectChanged();
  }

  private cancelRepoFolder(): void {
    this.pendingTool = null;
    this.projectChanged();
  }

  private python(): string[] {
    return pythonCommand(this.config().get<string>("pythonPath", ""), process.platform);
  }

  /** Whether the setup check also looks for newer Ollama and Python versions (WS22 --updates). */
  private updates(): boolean {
    return this.config().get<boolean>("setup.checkUpdates", true);
  }

  private limits(): LimitOptions {
    const c = this.config();
    return { batchMinutes: c.get<number>("toast.batchMinutes", 10), maxPerHour: c.get<number>("toast.maxPerHour", 3),
      minSeverity: c.get<Severity>("toast.minSeverity", "hard"), jobs: c.get<boolean>("toast.jobs", true) };
  }

  // ---- start ---------------------------------------------------------------

  start(): void {
    const register = (id: string, fn: () => unknown) =>
      this.context.subscriptions.push(vscode.commands.registerCommand(id, fn));
    register("saropaTranslate.openDashboard", () => this.openDashboard());
    register("saropaTranslate.openFindings", () => this.openDashboard("findings"));
    register("saropaTranslate.refresh", () => this.refresh(true));
    register("saropaTranslate.statusMenu", () => this.statusMenu());
    register("saropaTranslate.chooseRepoFolder", () => this.chooseRepoFolder());
    // Only the Project page's consent buttons run these two.
    register("saropaTranslate.confirmRepoFolder", () => this.confirmRepoFolder());
    register("saropaTranslate.cancelRepoFolder", () => this.cancelRepoFolder());
    // The sidebar: pages, the optional project switch, each section's gear and its overflow actions.
    register("saropaTranslate.openPage", (id?: unknown) => this.openPage(id));
    register("saropaTranslate.switchProject", () => this.switchProject());
    register("saropaTranslate.showProjects", () => this.pages.show("projects"));
    register("saropaTranslate.showToolActions", () => this.pages.show("tool"));
    register("saropaTranslate.refreshSidebar", () => {
      this.projectChanged();
      void vscode.window.showInformationMessage(t("Refreshed."));
    });
    register("saropaTranslate.runAudit", () => this.pages.runAudit());
    register("saropaTranslate.setupOptions", () => this.sectionOptions("setup"));
    register("saropaTranslate.auditOptions", () => this.sectionOptions("audit"));
    register("saropaTranslate.runOptions", () => this.sectionOptions("run"));
    // The three screens (W1-A): open at a tab or screen, stop a screen's run, recheck what it shows.
    register("saropaTranslate.openScreen", (target?: unknown, focus?: unknown) => this.openScreen(target, focus));
    register("saropaTranslate.stopRun", (section?: unknown) => this.screens.stopRun(isSectionId(section) ? section : undefined));
    register("saropaTranslate.refreshScreen", (section?: unknown) => this.screens.refresh(isSectionId(section) ? section : undefined));
    this.startChecks();
    // The palette hides the translation commands until this key is true (package.json menus).
    void vscode.commands.executeCommand("setContext", TRANSLATION_CONTEXT, TRANSLATION_FEATURES);
    if (TRANSLATION_FEATURES) {
      this.registerTranslation(register);
    }
    this.context.subscriptions.push(this.bar, { dispose: () => this.stop() }, ...this.sidebar.disposables,
      { dispose: () => this.pages.dispose() },
      vscode.workspace.onDidChangeConfiguration((e) => this.settingsChanged(e)),
      // A folder opened or closed can change which folder is the project.
      vscode.workspace.onDidChangeWorkspaceFolders(() => this.projectChanged()),
      vscode.window.onDidChangeActiveTextEditor((editor) => this.editorChanged(editor)));
    // The editor already open at start decides the project, before the first count.
    this.editorChanged(vscode.window.activeTextEditor);
    void this.countProblems();
    // The daemon poll feeds job status and toasts; the report build never contacts the daemon.
    if (TRANSLATION_FEATURES) {
      this.schedule();
    }
    void this.refresh(false);
    // The setup check on start (owner: prerequisites are managed like the original scripts did).
    if (TRANSLATION_FEATURES) {
      void this.checkSetup(false);
    }
    // First run of an installed copy: the folder is unset, so offer the picker.
    if (!this.repo()) {
      this.promptForRepo();
    }
  }

  /**
   * Wire the checks to VS Code: file changes (debounced in the scheduler's watch), window focus, the
   * hover stub, and the start-up checks once start-up settled. Nothing here writes into the project.
   */
  private startChecks(): void {
    this.screensFolder = this.projectFolder();
    // Every file event of the window goes to the watch, which keeps only the project's relevant ones.
    this.scheduler.watch.attach((onChange) => {
      const watcher = vscode.workspace.createFileSystemWatcher("**/*");
      const changed = (uri: vscode.Uri) => onChange(uri.fsPath);
      return vscode.Disposable.from(watcher, watcher.onDidChange(changed), watcher.onDidCreate(changed), watcher.onDidDelete(changed));
    });
    this.context.subscriptions.push(
      // A Python installed meanwhile is noticed when the window comes back (plan 4.2, no "check again" button).
      vscode.window.onDidChangeWindowState((state) => { if (state.focused) { this.scheduler.focus(); } }),
      ...hoverProviders(),
      { dispose: () => { this.screens.dispose(); this.runs.dispose(); this.scheduler.dispose(); } });
    const timer = setTimeout(() => this.scheduler.start(), STARTUP_DELAY_MS);
    this.context.subscriptions.push({ dispose: () => clearTimeout(timer) });
  }

  /** Commands that start, steer or prepare a translation (features.ts TRANSLATION_COMMANDS). */
  private registerTranslation(register: (id: string, fn: () => unknown) => void): void {
    register("saropaTranslate.openInBrowser", () => this.openInBrowser());
    register("saropaTranslate.runJobNow", () => this.jobCommand("jobs.run_now"));
    register("saropaTranslate.pauseJob", () => this.jobCommand("jobs.pause"));
    register("saropaTranslate.resumeJob", () => this.jobCommand("jobs.resume"));
    register("saropaTranslate.cancelJob", () => this.jobCommand("jobs.cancel"));
    register("saropaTranslate.setJobPriority", () => this.jobCommand("jobs.priority"));
    register("saropaTranslate.moveJob", () => this.jobCommand("jobs.reorder"));
    register("saropaTranslate.snoozeToasts", () => this.snooze());
    register("saropaTranslate.checkSetup", () => this.checkSetup(true));
    register("saropaTranslate.fixSetupItem", () => this.fixSetupItem());
  }

  /** React to a settings edit: new folders drop the cached report; limits and poll apply at once. */
  private settingsChanged(e: vscode.ConfigurationChangeEvent): void {
    if (!e.affectsConfiguration(SECTION)) {
      return;
    }
    // Before anything below starts a child, so it sees the new data folder.
    this.exportDataFolder();
    // A panel keeps the resource roots it was created with, so a new folder needs a new panel.
    if (["repoPath", "dataPath", "pythonPath"].some((key) => e.affectsConfiguration(`${SECTION}.${key}`))) {
      this.fileBridge = null;
      this.panel.dispose();
    }
    if (TRANSLATION_FEATURES) {
      this.limiter.configure(this.limits());
      this.schedule();
    }
    // Section options change page command lines and the badge; a new folder changes everything.
    this.projectChanged();
    // The screens read the gear options and the developer flag at init, so they start again.
    this.screens.optionsChanged();
    void this.refresh(false);
  }

  /** (Re)start the status poll and the toast flush timers. */
  private schedule(): void {
    this.stop();
    const seconds = Math.max(2, this.config().get<number>("statusPollSeconds", 5));
    this.timers.push(setInterval(() => void this.refresh(false), seconds * 1000));
    this.timers.push(setInterval(() => this.showToast(this.limiter.flush()), FLUSH_MS));
  }

  private stop(): void {
    this.timers.forEach(clearInterval);
    this.timers = [];
  }

  // ---- status bar and toasts ------------------------------------------------

  /** One poll: status bar, toasts, and the panel's mode when the daemon came or went. */
  private async refresh(fromCommand: boolean): Promise<void> {
    // The report build has no daemon to poll; lastStatus stays null, so every page stays read only.
    if (!TRANSLATION_FEATURES) {
      await this.refreshReport(fromCommand);
      return;
    }
    let doc: StatusDoc | null = null;
    let failure: HubError | null = null;
    try {
      doc = await this.client.status();
    } catch (err) {
      failure = err instanceof HubError ? err : new HubError(String(err), "offline");
    }
    const wasLive = this.lastStatus !== null;
    for (const event of doc ? statusEvents(this.lastStatus, doc, t) : []) {
      this.showToast(this.limiter.offer(event));
    }
    this.lastStatus = doc;
    const model = statusModel(doc, failure, t, this.reasons());
    this.bar.text = model.text;
    this.bar.tooltip = model.tooltip;
    this.bar.backgroundColor = model.alert ? new vscode.ThemeColor(`statusBarItem.${model.alert}Background`) : undefined;
    // Going live or offline changes what the pages may do: reload an open panel in the new mode.
    if (this.panel.open && (wasLive !== (doc !== null) || fromCommand)) {
      if (fromCommand) {
        this.fileBridge = null;
      }
      await this.openDashboard();
    }
    if (fromCommand) {
      void vscode.window.showInformationMessage(doc ? t("Status refreshed: {state}.", { state: model.state })
        : t("The translation daemon is not running; reports are read only."));
    }
  }

  /** The report build's status bar, and on request a fresh read of the newest audit. */
  private async refreshReport(fromCommand: boolean): Promise<void> {
    const ready = this.repo() !== null;
    const missing = t("The Saropa Translate tool is not located yet. This is the tool's own folder, not your project.");
    this.bar.text = ready ? `$(graph) ${t("Translate: reports")}` : `$(warning) ${t("Translate: locate tool")}`;
    this.bar.tooltip = ready ? t("Audit reports, read only. Click for the menu.") : missing;
    this.bar.backgroundColor = ready ? undefined : new vscode.ThemeColor("statusBarItem.warningBackground");
    // Only an explicit Refresh drops the cached report; a settings change already did.
    if (!fromCommand) {
      return;
    }
    if (!ready) {
      this.promptForRepo();
      return;
    }
    this.fileBridge = null;
    if (this.panel.open) {
      await this.openDashboard();
      void vscode.window.showInformationMessage(t("Report reloaded."));
    } else {
      void vscode.window.showInformationMessage(t("The latest report is read when the dashboard opens."));
    }
  }

  /** Reason words from the hub catalog in the display language, English last. */
  private reasons() {
    const repo = this.repo();
    const read = (tag: string): Record<string, string> => {
      try {
        return repo ? JSON.parse(fs.readFileSync(hubCatalog(repo, tag), "utf8")) : {};
      } catch {
        return {};
      }
    };
    return catalogReasons([read(vscode.env.language), read("en")]);
  }

  /** Show one toast with the plan 8.2 buttons. */
  private showToast(toast: ReturnType<ToastLimiter["flush"]>): void {
    if (!toast) {
      return;
    }
    const show = toast.severity === "hard" ? vscode.window.showErrorMessage
      : toast.severity === "soft" ? vscode.window.showWarningMessage : vscode.window.showInformationMessage;
    const findings = t("Show findings");
    const snooze = t("Snooze 24 h");
    const pause = t("Pause automatic actions");
    void show(toast.text, findings, snooze, pause).then((choice) => {
      if (choice === findings) {
        void this.openDashboard("findings");
      } else if (choice === snooze) {
        void this.snooze();
      } else if (choice === pause) {
        void this.config().update("corruption.pauseAutomaticActions", true, vscode.ConfigurationTarget.Global)
          .then(() => vscode.window.showInformationMessage(t("Automatic actions are paused.")));
      }
    });
  }

  private snooze(): Thenable<unknown> {
    this.limiter.snooze(SNOOZE_MS);
    return vscode.window.showInformationMessage(t("Translation notifications are snoozed for 24 hours."));
  }

  // ---- dashboard -------------------------------------------------------------

  /** The bridge for the current mode: live through the daemon, else read only from files. */
  private async bridge(): Promise<Bridge | null> {
    const logAction = (kind: string, outcome: string, code: string) =>
      this.log.appendLine(`${new Date().toISOString()} action ${kind}: ${outcome}${code ? " (" + code + ")" : ""}`);
    if (this.lastStatus) {
      if (!this.liveBridge) {
        const client = this.client;
        const live: Backend = { live: true, load: (r) => client.load(r), act: (a) => client.act(a) };
        this.liveBridge = new Bridge(live, logAction);
      }
      return this.liveBridge;
    }
    this.liveBridge = null;
    if (!this.fileBridge) {
      const backend = await this.fileBackend();
      this.fileBridge = backend ? new Bridge(backend, logAction) : null;
    }
    return this.fileBridge;
  }

  /** The read-only backend from the report command (task 3). */
  private async fileBackend(): Promise<Backend | null> {
    const repo = this.repo();
    if (!repo) {
      this.promptForRepo();
      return null;
    }
    const dashboard = dashboardFolder(repo);
    const storage = this.context.globalStorageUri.fsPath;
    fs.mkdirSync(storage, { recursive: true });
    const setupFile = path.join(storage, "setup.json");
    const result = await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification,
      title: t("Reading the latest translation report") }, () => loadFallback({
      repo, dataOverride: this.config().get<string>("dataPath", ""), outDir: storage, python: this.python(),
      pageLocale: vscode.env.language, run: runner, env: process.env,
      setupFile: fs.existsSync(setupFile) ? setupFile : undefined,
    }));
    if (result.problem) {
      this.log.appendLine(`${new Date().toISOString()} report: ${result.problem}`);
      void vscode.window.showWarningMessage(result.source === "cached"
        ? t("The report could not be refreshed; showing the last one. {problem}", { problem: result.problem })
        : t("No report could be read. {problem}", { problem: result.problem }));
    }
    const read = (f: string) => fs.readFileSync(f, "utf8");
    const template = readBundle(path.join(this.context.extensionPath, "media", "error-bundle.json"), read) || {};
    const bundle = result.bundle || errorBundle(template, result.problem || "");
    return new FileBackend(bundle, loadDataLayer(dashboard), (locale) => pageStrings(dashboard, locale, read));
  }

  private async openDashboard(route?: string): Promise<void> {
    const repo = this.repo();
    // Checked first: without the folder there are no pages, so offer the picker instead.
    if (!repo) {
      this.promptForRepo();
      return;
    }
    const bridge = await this.bridge();
    if (!bridge) {
      return;
    }
    this.panel.show(dashboardFolder(repo), bridge, route, this.currentName());
  }

  /** The live dashboard in the system browser, through a one-time link (no token in the URL). */
  private async openInBrowser(): Promise<void> {
    try {
      const url = await this.client.openUrl();
      await vscode.env.openExternal(vscode.Uri.parse(url));
      void vscode.window.showInformationMessage(t("The dashboard opened in the browser."));
    } catch (err) {
      void vscode.window.showWarningMessage(this.failText(err));
    }
  }

  // ---- job controls (task 4, plan 6.9) ----------------------------------------

  private async statusMenu(): Promise<void> {
    const items: { label: string; command: string }[] = [
      { label: t("Open dashboard"), command: "saropaTranslate.openDashboard" },
      { label: TRANSLATION_FEATURES ? t("Refresh status") : t("Refresh report"), command: "saropaTranslate.refresh" },
      { label: t("Set the translation tool location"), command: "saropaTranslate.chooseRepoFolder" },
    ];
    // The setup check prepares translation runs, so the report build does not list it.
    if (TRANSLATION_FEATURES) {
      items.push({ label: t("Check translation setup"), command: "saropaTranslate.checkSetup" });
    }
    if (this.lastStatus) {
      items.push({ label: t("Run a job now"), command: "saropaTranslate.runJobNow" },
        { label: t("Pause a job"), command: "saropaTranslate.pauseJob" },
        { label: t("Resume a job"), command: "saropaTranslate.resumeJob" },
        { label: t("Cancel a job"), command: "saropaTranslate.cancelJob" },
        { label: t("Set a job's priority"), command: "saropaTranslate.setJobPriority" },
        { label: t("Move a job in the queue"), command: "saropaTranslate.moveJob" },
        { label: t("Open the dashboard in the browser"), command: "saropaTranslate.openInBrowser" });
    }
    // Notifications come from the daemon poll, so there is nothing to snooze without it.
    if (TRANSLATION_FEATURES) {
      items.push({ label: t("Snooze notifications for 24 hours"), command: "saropaTranslate.snoozeToasts" });
    }
    const pick = await vscode.window.showQuickPick(items, { placeHolder: this.bar.tooltip as string });
    if (pick) {
      await vscode.commands.executeCommand(pick.command);
    }
  }

  /** Jobs one control applies to (a paused job resumes; a final job takes no control). */
  private jobsFor(kind: string): JobRow[] {
    const jobs = this.lastStatus?.jobs || [];
    const open = jobs.filter((j) => !FINAL.has(j.state));
    if (kind === "jobs.resume") {
      return open.filter((j) => j.state === "paused");
    }
    if (kind === "jobs.pause") {
      return open.filter((j) => j.state === "running" || j.state === "queued");
    }
    if (kind === "jobs.run_now") {
      return open.filter((j) => j.state !== "running");
    }
    return open;
  }

  /** One job control through the live bridge, with its outcome shown. */
  private async jobCommand(kind: string): Promise<void> {
    if (!this.lastStatus) {
      void vscode.window.showWarningMessage(t("Job controls need the translation daemon, which is not running."));
      return;
    }
    const jobs = this.jobsFor(kind);
    if (!jobs.length) {
      void vscode.window.showInformationMessage(t("No job can take this action right now."));
      return;
    }
    const pick = await vscode.window.showQuickPick(jobs.map((j) => ({
      label: `${j.project} (${(j.locales || []).join(", ")})`, description: t("{state}, {done} of {total}", { state: j.state, done: j.done, total: j.total }),
      job: j })), { placeHolder: t("Choose a job") });
    if (!pick) {
      void vscode.window.showInformationMessage(t("Cancelled; nothing changed."));
      return;
    }
    const action: Action = { kind, job_id: pick.job.job_id };
    if (kind === "jobs.priority" || kind === "jobs.reorder") {
      const value = await vscode.window.showInputBox({ prompt: kind === "jobs.priority" ? t("Priority (0 or more)")
        : t("Queue position (0 is first)"), validateInput: (v) => /^\d+$/.test(v.trim()) ? null : t("Enter a whole number of 0 or more.") });
      if (value === undefined) {
        void vscode.window.showInformationMessage(t("Cancelled; nothing changed."));
        return;
      }
      action[kind === "jobs.priority" ? "priority" : "position"] = Number(value.trim());
    }
    // Before a translation starts, the setup must be ready (owner: prerequisites first, with consent).
    if ((kind === "jobs.run_now" || kind === "jobs.resume") && !(await this.setupReady())) {
      return;
    }
    const bridge = await this.bridge();
    const answer = await bridge!.handle({ type: "act", id: 0, request: action });
    if (answer?.ok) {
      void vscode.window.showInformationMessage(t("Done: {action} for {job}.", { action: kind, job: pick.label }));
      void this.refresh(false);
    } else {
      void vscode.window.showErrorMessage(t("Refused: {problems}", { problems: (answer?.error?.problems || [answer?.error?.code || ""]).join("; ") }));
    }
  }

  // ---- setup check and fixes (prerequisites) --------------------------------

  /** Run the read-only setup check; tell the user when something needs attention. */
  private async checkSetup(fromCommand: boolean): Promise<SetupItem[] | null> {
    const repo = this.repo();
    if (!repo) {
      // Only a clicked check interrupts; start() shows the start-up prompt once.
      if (fromCommand) {
        this.promptForRepo();
      }
      return null;
    }
    const cmd = checkCommand(repo, this.python(), this.config().get<string>("dataPath", ""), this.updates());
    let items: SetupItem[] | null = null;
    let output = "";
    try {
      // The same child environment as the report: the owner go-ahead is never passed on.
      const result = await runner(cmd.file, cmd.args, childEnv(process.env), 60_000);
      output = result.stdout;
      items = parseItems(result.stdout);
    } catch (err) {
      output = String((err as Error)?.message || err);
    }
    if (!items) {
      this.log.appendLine(`${new Date().toISOString()} setup check: ${output.trim().slice(0, 500)}`);
      void vscode.window.showWarningMessage(t("The translation setup could not be checked. {detail}", { detail: output.trim().split("\n")[0] || "" }));
      return null;
    }
    this.setupItems = items;
    // The Setup page of the read-only dashboard shows this check.
    const storage = this.context.globalStorageUri.fsPath;
    fs.mkdirSync(storage, { recursive: true });
    fs.writeFileSync(path.join(storage, "setup.json"), JSON.stringify(items), "utf8");
    this.fileBridge = null;
    const attention = needsAttention(items);
    if (attention.length) {
      const fix = t("Fix now");
      const show = t("Show setup");
      const buttons = fixable(attention).length ? [fix, show] : [show];
      void vscode.window.showWarningMessage(attentionText(attention, t), ...buttons).then((choice) => {
        if (choice === fix) {
          void this.fixSetupItem();
        } else if (choice === show) {
          void this.openDashboard("setup");
        }
      });
    } else if (fromCommand) {
      void vscode.window.showInformationMessage(t("The translation setup is ready."));
    }
    return items;
  }

  /** True when the setup has nothing to act on, or the user chose to run anyway. */
  private async setupReady(): Promise<boolean> {
    const items = await this.checkSetup(false);
    const attention = items ? needsAttention(items) : [];
    if (!attention.length) {
      return true;
    }
    const run = t("Run anyway");
    const show = t("Show setup");
    const choice = await vscode.window.showWarningMessage(attentionText(attention, t), show, run);
    if (choice === show) {
      void this.openDashboard("setup");
    }
    return choice === run;
  }

  /** Pick a fixable item, show its preview, and fix it only after the user's click. */
  private async fixSetupItem(): Promise<void> {
    const items = fixable(this.setupItems || (await this.checkSetup(false)) || []);
    if (!items.length) {
      void vscode.window.showInformationMessage(t("No setup item can be fixed with a click right now."));
      return;
    }
    const pick = await vscode.window.showQuickPick(items.map((i) => ({ label: i.item_id, detail: i.preview.join(" "), item: i })),
      { placeHolder: t("Choose a setup item to fix") });
    if (!pick) {
      void vscode.window.showInformationMessage(t("Cancelled; nothing changed."));
      return;
    }
    const apply = t("Apply fix");
    // The preview (and the download size) is shown before anything changes (WS22, R30).
    const choice = await vscode.window.showWarningMessage(consentText(pick.item, t), apply);
    if (choice !== apply) {
      void vscode.window.showInformationMessage(t("Cancelled; nothing changed."));
      return;
    }
    if (this.lastStatus) {
      const bridge = await this.bridge();
      const answer = await bridge!.handle({ type: "act", id: 0,
        request: { kind: "setup.apply", item_id: pick.item.item_id, confirmed_by: "click" } });
      const result = answer?.result as { applied?: boolean; text?: string } | undefined;
      if (answer?.ok && result?.applied) {
        void vscode.window.showInformationMessage(result.text || t("Fixed: {item}.", { item: pick.item.item_id }));
      } else {
        void vscode.window.showErrorMessage(result?.text || t("Not fixed: {problems}", {
          problems: (answer?.error?.problems || []).join("; ") || pick.item.item_id }));
      }
      void this.checkSetup(false);
      return;
    }
    // Without the daemon the CLI applies the fix only after its own typed "yes", so the command is
    // handed over; the extension opens no terminal.
    const repo = this.repo()!;
    const command = terminalText(fixCommand(repo, this.python(), this.config().get<string>("dataPath", ""), pick.item.item_id, this.updates()));
    const copy = t("Copy Command");
    if (await vscode.window.showInformationMessage(t("Run this in your own terminal: {command}", { command }), copy) === copy) {
      await vscode.env.clipboard.writeText(command);
    }
  }

  /** The words for a failed call. */
  private failText(err: unknown): string {
    if (err instanceof HubError && err.code === "offline") {
      return t("The translation daemon is not running.");
    }
    const problems = err instanceof HubError ? err.problems.join("; ") : String((err as Error)?.message || err);
    return t("Refused: {problems}", { problems });
  }
}

let current: Extension | null = null;

/** VS Code entry: start the status bar, the poll, the commands and the setup check. */
export function activate(context: vscode.ExtensionContext): void {
  current = new Extension(context);
  current.start();
}

/** VS Code exit: timers and items are disposed through the context subscriptions. */
export function deactivate(): void {
  current = null;
}
