/*
 * The Saropa Suite integration in VS Code (WS26 tasks 1 to 4): the part that needs vscode.
 *
 *   - the API object activate() returns (suiteApi.ts), fed by the cached checks, the daemon status
 *     and the day journal (suiteDays.ts);
 *   - the public deep-link commands (deepLinks.ts);
 *   - the envelope file translate.json after each project check (envelope.ts);
 *   - the siblings, each joined only when it is installed and speaks the version read here: a
 *     Capture integration provider, a Workspace Release Board group, the Chats lookup.
 *
 * Everything a sibling can reach is read only; the one write is the envelope file, off with the
 * setting saropaTranslate.writeEnvelope and never into a protected project.
 */
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";

import { cacheFile } from "./checks/cache";
import { CHECK_KINDS, CheckKind, CheckResult, ProjectCheck } from "./checks/types";
import { DEEP_LINKS, isTab, parseFinding, parsePage, parseProject, parseRun, resolveProject } from "./deepLinks";
import { reportError, safe, safeHandler, t } from "./errorReport";
import { buildEnvelope, relativeFile, writeEnvelope } from "./envelope";
import { isProtectedFolder } from "./logFile";
import { linkTargets } from "./pathLinks";
import { CAPTURE_EXTENSIONS, MAX_LOG_BYTES, captureProvider, usableCapture } from "./siblings/capture";
import { CHATS_EXTENSION, ChatsApi, EditedBy, editedBy, usableChats } from "./siblings/chats";
import { WORKSPACE_EXTENSION, boardGroup, usableWorkspace } from "./siblings/workspace";
import { prereqReason } from "./sidebarModel";
import { KnownProject, SaropaTranslateApi, TranslateStatus, createSuiteApi, knownProjects, registeredProjects, resultData,
  toStatus } from "./suiteApi";
import { DayJournal } from "./suiteDays";
import { ReviewCheck } from "./screens/tabs/reviewModel";
import { RunState, TabId } from "./screens/protocol";
import { StatusDoc, Translate } from "./types";

/** The journal file in the extension's global storage (never in a project). */
const JOURNAL_FILE = "suite-days.json";
/** Most catalog files asked of Saropa Chats per envelope (one question per file). */
const MAX_CHATS_FILES = 20;
/** Job states that end a job. */
const JOB_FINAL = new Set(["done", "failed"]);

/** What the host needs from the extension. */
export interface SuiteHostDeps {
  context: vscode.ExtensionContext;
  t: Translate;
  log(line: string): void;
  data(): string;
  repo(): string | null;
  python(): string[];
  openFolders(): string[];
  /** The project of this window, or null. */
  projectFolder(): string | null;
  /** Whether an open folder holds translation files. */
  hasFiles(folder: string): boolean;
  /** The registered name of a folder, or null. */
  projectName(folder: string): string | null;
  /** Make an open folder this window's project. */
  setProject(folder: string): void;
  openScreen(tab: TabId, focus?: unknown): void;
  /** The sidebar's own openPage (a page id string, or undefined for the picker). */
  openPage(id: unknown): Promise<void>;
  status(): Promise<StatusDoc | null>;
  /** The prerequisite check's newest result. */
  prereq(): CheckResult | null;
}

/** Read a file's text, or null. */
function readOrNull(file: string): string | null {
  try {
    return fs.readFileSync(file, "utf8");
  } catch {
    // A missing file is a normal answer (no cache yet, no registry, no catalog).
    return null;
  }
}

/** True when a parsed value has the CheckResult shape of that kind (a hand-edited file is ignored). */
function isResult(value: unknown, kind: CheckKind): value is CheckResult {
  const r = value as Record<string, unknown> | null;
  return !!r && typeof r === "object" && r.kind === kind && typeof r.at === "string" && typeof r.ok === "boolean";
}

export class SuiteHost {
  readonly journal: DayJournal;
  readonly api: SaropaTranslateApi;
  private readonly emitter = new vscode.EventEmitter<TranslateStatus>();
  /** The last status handed to listeners, as JSON, so an unchanged poll fires nothing. */
  private lastStatus = "";
  /** When the poll first saw each job running (for its model minutes). */
  private readonly jobStarts = new Map<string, string>();
  /** Sibling connections, keyed by the sibling's extension id. */
  private readonly joined = new Map<string, vscode.Disposable>();
  private readonly disposables: vscode.Disposable[] = [];

  constructor(private readonly deps: SuiteHostDeps) {
    // The journal lives under the data root (never VS Code's globalStorage, which sits on the system drive). The
    // folder is read on each call because the data folder setting can change while the window is open.
    const storage = (): string => path.join(deps.data(), "suite");
    // The old place, read once so a journal written by an earlier version is not lost.
    const oldStorage = deps.context.globalStorageUri.fsPath;
    this.journal = new DayJournal({
      read: () => readOrNull(path.join(storage(), JOURNAL_FILE)) ?? readOrNull(path.join(oldStorage, JOURNAL_FILE)),
      write: (body) => {
        try {
          fs.mkdirSync(storage(), { recursive: true });
          fs.writeFileSync(path.join(storage(), JOURNAL_FILE), body, "utf8");
        } catch (err) {
          // DayJournal swallows a failed write (the journal stays in memory), so the failure is reported here, with the
          // file named, then rethrown for DayJournal's own handling. A warning in the log only: the day journal is a convenience.
          reportError("day journal write", err, { what: deps.t("The daily activity journal could not be saved."),
            todo: deps.t("Free disk space or fix the folder rights; past days are lost after a restart until it saves."),
            paths: [path.join(storage(), JOURNAL_FILE)], severity: "warning", quiet: true });
          throw err;
        }
      },
    });
    this.api = createSuiteApi({
      t: deps.t, now: () => new Date(), status: () => deps.status(), projects: () => this.projects(),
      check: (folder, kind) => this.check(folder, kind), journal: this.journal,
      setupGap: () => prereqReason(deps.prereq(), deps.t),
      editedBy: (file) => this.editedBy(file),
      onStatus: this.emitter.event,
    });
    this.disposables.push(this.emitter);
  }

  // ---- reading -------------------------------------------------------------------

  /** The cached result of one kind for a folder (the data folder's ui-cache, written by the scheduler). */
  check<T>(folder: string, kind: CheckKind): CheckResult<T> | null {
    if (!(CHECK_KINDS as readonly string[]).includes(kind)) {
      return null;
    }
    const body = readOrNull(cacheFile(this.deps.data(), folder, kind));
    try {
      const parsed = body ? JSON.parse(body) : null;
      return isResult(parsed, kind) ? parsed as CheckResult<T> : null;
    } catch (err) {
      // A damaged cache file is no result (the next check rewrites it); the file is named in the log.
      reportError("check cache read", err, { what: this.deps.t("A saved check result could not be read."),
        todo: this.deps.t("It is checked again; no action is needed."), paths: [cacheFile(this.deps.data(), folder, kind)],
        severity: "warning", quiet: true });
      return null;
    }
  }

  /** Registered projects and the open folders with translation files. */
  private projects(): KnownProject[] {
    const open = this.deps.openFolders().filter((f) => this.deps.hasFiles(f) || f === this.deps.projectFolder())
      .map((f) => ({ name: this.deps.projectName(f) || path.basename(f), folder: f }));
    return knownProjects(registeredProjects(this.deps.data(), readOrNull), open);
  }

  /** Saropa Chats' API when installed and active-able, else null. */
  private async chats(): Promise<ChatsApi | null> {
    const ext = vscode.extensions.getExtension(CHATS_EXTENSION);
    if (!ext) {
      return null;
    }
    try {
      return usableChats(ext.isActive ? ext.exports : await ext.activate());
    } catch {
      // A sibling that fails to start is treated as absent.
      return null;
    }
  }

  /** The Claude Code session that last edited a file, or null. */
  private async editedBy(file: string): Promise<EditedBy | null> {
    return editedBy(await this.chats(), file);
  }

  // ---- events from the extension ----------------------------------------------------

  /** A check finished for the project folder: the journal, and the envelope after a project check. */
  checkDone(result: CheckResult, folder: string | null): void {
    if (!folder || !result.ok || !result.data) {
      return;
    }
    try {
      if (result.kind === "project") {
        this.journal.recordCheck(folder, result.data as ProjectCheck, new Date(result.at));
        // The envelope write is async: a failure is reported here instead of becoming an unhandled rejection (the enclosing try
        // only sees the synchronous part). Quiet: the check card is the notice; the sibling tools simply keep the old file.
        void safe("suite envelope", () => this.envelope(folder, result.data as ProjectCheck), { quiet: true, severity: "warning",
          what: this.deps.t("The problem list for the other Saropa tools could not be written."), paths: [folder] });
      } else if (result.kind === "review") {
        this.journal.recordReview(folder, result.data as ReviewCheck, new Date(result.at));
      }
    } catch (err) {
      // The Suite side must never break the checks.
      this.deps.log(`suite: ${String((err as Error)?.message || err)}`);
    }
  }

  /** A user-started run changed. */
  runChanged(run: RunState): void {
    this.journal.recordRun(run);
  }

  /** A daemon poll: ended jobs go to the journal; a changed status goes to listeners. */
  statusChanged(doc: StatusDoc | null): void {
    const now = new Date().toISOString();
    for (const job of doc?.jobs || []) {
      if (JOB_FINAL.has(job.state)) {
        this.journal.recordJob(job, this.deps.t, this.jobStarts.get(job.job_id));
        this.jobStarts.delete(job.job_id);
      } else if (job.state === "running" && !this.jobStarts.has(job.job_id)) {
        this.jobStarts.set(job.job_id, now);
      }
    }
    const status = toStatus(doc);
    const key = JSON.stringify(status);
    if (key !== this.lastStatus) {
      this.lastStatus = key;
      this.emitter.fire(status);
    }
  }

  // ---- the envelope -------------------------------------------------------------------

  /** Write translate.json for a project check, unless the setting is off or the project is protected. */
  private async envelope(folder: string, check: ProjectCheck): Promise<void> {
    if (!vscode.workspace.getConfiguration("saropaTranslate").get<boolean>("writeEnvelope", true)) {
      return;
    }
    // saropa_lints and the tool's own folder are never written (target_paths.is_protected).
    if (isProtectedFolder(folder, this.deps.repo(), this.deps.python())) {
      return;
    }
    try {
      const broken = [...new Set((check.problems || []).filter((p) => p.severity === "broken").map((p) => p.resource))]
        .slice(0, MAX_CHATS_FILES);
      const editors = new Map<string, EditedBy>();
      const api = broken.length ? await this.chats() : null;
      for (const resource of broken) {
        const rel = relativeFile(resource);
        const who = rel && api ? await editedBy(api, path.join(folder, ...rel.split("/"))) : null;
        if (who) {
          editors.set(resource, who);
        }
      }
      const version = String(this.deps.context.extension?.packageJSON?.version || "0.0.0");
      // Key lines come from the check itself (the hub's `line`); no catalog file is read again here.
      const envelope = buildEnvelope(check, { version, now: new Date(), t: this.deps.t, editors });
      writeEnvelope(folder, envelope, {
        read: readOrNull,
        write: (file, body) => fs.writeFileSync(file, body, "utf8"),
        mkdir: (dir) => fs.mkdirSync(dir, { recursive: true }),
        rename: (from, to) => fs.renameSync(from, to),
      });
    } catch (err) {
      // A read-only folder or a locked file: the Problems tab still has everything.
      this.deps.log(`envelope ${folder}: ${String((err as Error)?.message || err)}`);
      // Wording fix: the plain-words style guard bans "finding" in user-facing text, and this
      // screen family calls the same concept "problems" (the Problems tab). The internal
      // operation label above is a log tag, not user text, so it stays unchanged.
      reportError("findings envelope write", err, { what: this.deps.t("The problems file for other tools could not be written."),
        todo: this.deps.t("The [Problems tab](tab:problems) still shows everything; fix the folder rights to share the problems."),
        paths: [folder], severity: "warning", quiet: true });
    }
  }

  // ---- deep links -------------------------------------------------------------------

  /** Register the public deep-link commands (openDashboard and openPage are registered by the extension). */
  registerCommands(register: (id: string, fn: (...args: unknown[]) => unknown) => void): void {
    // register is the extension's safeCommand wrapper, so a throw in a link handler already reports.
    register(DEEP_LINKS.openFinding, (args) => this.openFinding(args));
    register(DEEP_LINKS.openProject, (args) => this.openProject(args));
    register(DEEP_LINKS.prepareRun, (args) => this.prepareRun(args));
  }

  /** openPage with an object {page, project?, locale?}; a plain string stays the sidebar's call. */
  async openPage(args: unknown): Promise<void> {
    const link = parsePage(args);
    if (!link) {
      await this.deps.openPage(args);
      return;
    }
    if (link.project && !this.useProject(link.project)) {
      return;
    }
    if (isTab(link.page)) {
      const focus = { ...(link.locale ? { locale: link.locale } : {}), ...(link.section ? { section: link.section } : {}) };
      this.deps.openScreen(link.page, link.locale || link.section ? focus : undefined);
      return;
    }
    await this.deps.openPage(link.page);
  }

  private openFinding(args: unknown): void {
    const link = parseFinding(args);
    if (!link) {
      void safe("suite open finding link", () => vscode.window.showWarningMessage(linkTargets(this.deps.t("This link does not name a text to open. Find the text on the [Problems page](tab:problems)."))));
      return;
    }
    if (this.useProject(link.project)) {
      this.deps.openScreen("problems", { key: link.key, locale: link.locale, problemId: link.problemId });
    }
  }

  private openProject(args: unknown): void {
    const link = parseProject(args);
    if (!link) {
      void safe("suite open project link", () => vscode.window.showWarningMessage(this.deps.t("This link does not name a project. Open the project folder in this window.")));
      return;
    }
    if (this.useProject(link.folder)) {
      // W9: a project opens on the Translate home, which holds Overview's language table now.
      this.deps.openScreen("translate");
    }
  }

  /** Opens Run > Translate for the project: the preview. Nothing starts until a person clicks there. */
  private prepareRun(args: unknown): void {
    const link = parseRun(args);
    if (!link) {
      void safe("suite prepare run link", () => vscode.window.showWarningMessage(this.deps.t("This link does not name a project. Open the project folder in this window.")));
      return;
    }
    if (this.useProject(link.folder)) {
      this.deps.openScreen("translate", link.locales.length ? { locales: link.locales } : undefined);
    }
  }

  /**
   * Make the named project this window's project. A project not open here gets a message with a way
   * to open its folder in a new window (only for a folder path that exists); false then.
   */
  private useProject(project: string): boolean {
    const folder = resolveProject(project, this.deps.openFolders(), (f) => this.deps.projectName(f));
    if (folder) {
      this.deps.setProject(folder);
      return true;
    }
    const exists = path.isAbsolute(project) && fs.existsSync(project);
    const open = this.deps.t("Open Folder");
    void safe("suite project not open notice", () => vscode.window.showInformationMessage(this.deps.t("The project {project} is not open in this window.", { project }),
      ...(exists ? [open] : [])).then((pick) => {
      if (pick === open) {
        void safe("suite open project folder", () => vscode.commands.executeCommand("vscode.openFolder", vscode.Uri.file(project), { forceNewWindow: true }));
      }
    }));
    return false;
  }

  // ---- siblings ---------------------------------------------------------------------

  /** Join every sibling that is installed now, and again whenever extensions change. */
  connectSiblings(): void {
    // join never rejects for one bad sibling (joinOne reports it), but the loop around it is trapped too.
    void safe("suite join siblings", () => this.join());
    this.disposables.push(vscode.extensions.onDidChange(safeHandler("suite extensions changed", () => void safe("suite join siblings", () => this.join()))));
  }

  /** One pass over the siblings; each is joined once and left when it is uninstalled. */
  private async join(): Promise<void> {
    for (const [id, joined] of [...this.joined]) {
      // A sibling that went away takes its connection with it.
      if (!vscode.extensions.getExtension(id)) {
        joined.dispose();
        this.joined.delete(id);
      }
    }
    for (const id of CAPTURE_EXTENSIONS) {
      await this.joinOne(id, (exports) => {
        const api = usableCapture(exports);
        return api ? api.registerIntegrationProvider(captureProvider({
          t: this.deps.t,
          check: (folder) => {
            const result = this.check<ProjectCheck>(folder, "project");
            const data = resultData(result);
            return data && result ? { data, at: result.at } : null;
          },
          readLog: (file) => readTail(file, MAX_LOG_BYTES),
        })) : null;
      });
    }
    await this.joinOne(WORKSPACE_EXTENSION, (exports) => {
      const api = usableWorkspace(exports);
      return api ? api.addBoardGroup(boardGroup(() => this.api.listProjects(), this.deps.t)) : null;
    });
  }

  /** Join one sibling with its API, once. */
  private async joinOne(id: string, connect: (exports: unknown) => { dispose(): unknown } | null): Promise<void> {
    const ext = vscode.extensions.getExtension(id);
    if (!ext || this.joined.has(id)) {
      return;
    }
    try {
      const handle = connect(ext.isActive ? ext.exports : await ext.activate());
      if (handle) {
        this.joined.set(id, new vscode.Disposable(() => handle.dispose()));
        this.deps.log(`suite: joined ${id}`);
      }
    } catch (err) {
      // A sibling that fails to start or refuses the call is left alone; nothing changes here.
      this.deps.log(`suite: ${id}: ${String((err as Error)?.message || err)}`);
      reportError(`suite join ${id}`, err, { what: this.deps.t("A companion extension could not be connected."),
        todo: this.deps.t("Saropa Translate works without it; reload the window to try again."), severity: "warning", quiet: true });
    }
  }

  dispose(): void {
    for (const d of this.joined.values()) {
      d.dispose();
    }
    this.joined.clear();
    this.disposables.forEach((d) => d.dispose());
  }
}

/** The last `max` bytes of a file as text, or null when it cannot be read. */
async function readTail(file: string, max: number): Promise<string | null> {
  try {
    const handle = await fs.promises.open(file, "r");
    try {
      const size = (await handle.stat()).size;
      const length = Math.min(size, max);
      const buffer = Buffer.alloc(length);
      await handle.read(buffer, 0, length, size - length);
      return buffer.toString("utf8");
    } finally {
      await handle.close();
    }
  } catch (err) {
    // A log moved or deleted at session end: nothing to match (not reported). Any other failure (rights, a damaged disk) is.
    const code = (err as NodeJS.ErrnoException | undefined)?.code;
    if (code !== "ENOENT") {
      reportError("capture log tail read", err, { what: t("A captured log could not be read."), paths: [file], severity: "warning", quiet: true });
    }
    return null;
  }
}
