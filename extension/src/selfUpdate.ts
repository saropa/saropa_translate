/*
 * The extension updates itself: it notices that the extension source in the configured tool folder differs from the
 * installed copy, and one click compiles, packages, installs and verifies.
 *
 * Why a content stamp and not the version number: the owner edits the source without raising the version, so the
 * installed copy and the source are both "0.6.6" while their code differs. Every package run writes a hash of its
 * sources into the install file (tools/stamp.js, through npm's vscode:prepublish); the check hashes the sources
 * again and compares. One function makes both, so an update that just ran can never read as out of date.
 *
 * No vscode import: tools/stamp.js loads this file with plain node, and the tests need no editor. The extension
 * hands in what needs VS Code (the install call, the redraw).
 */
import { execFile, spawn } from "child_process";
import * as crypto from "crypto";
import * as fs from "fs";
import * as path from "path";

import { LiveLog } from "./logFile";
import { INSTALL_FOLDER, RELOAD_COMMAND, compareVersions } from "./outdated";
import { isRepo } from "./paths";
import { Translate } from "./types";

/** The command behind Update Extension (screen card, sidebar row and Command Palette). */
export const UPDATE_COMMAND = "saropaTranslate.updateExtension";
/** Opens the log of the last update; a target of the failure card only, not a palette entry. */
export const OPEN_UPDATE_LOG_COMMAND = "saropaTranslate.openUpdateLog";
/** Where the stamp sits, relative to an extension folder (source or installed). */
export const STAMP_FILE = path.join("out", "src", "buildStamp.json");

/** Longest one step may run; a hung npm must end as a failure with a retry, not spin forever. */
const STEP_TIMEOUT_MS = 10 * 60 * 1000;
/** Parts of extension/ whose content ends up in the install file. Generated files (CHANGELOG.md, out/) stay out. */
const SOURCE_FOLDERS = ["src", "l10n", "media"];
const SOURCE_FILES = /^(package\.json|package\.nls(\.[A-Za-z-]+)?\.json|tsconfig\.json|README\.md|\.vscodeignore)$/;
/** What git is asked for when listing the bundled tool's files (cmd_package.py TOOL_FOLDERS and TOOL_DATA). */
const TOOL_PATHS = ["scripts", "dashboard", "bench/sets/round1.jsonl"];
/** Tool files that ship (cmd_package.py shippable): code and data; tests and notes never reach the install file. */
const TOOL_SHIPPED = /(\.(py|json|jsonl|js|css|html|svg)|\/LICENSE)$/;
const TOOL_SKIPPED = /(^|\/)(tests|research|bugs|reports)\//;

/** The hashes of one build: the extension's own sources, and the tool files a bundled build carries. */
export interface Stamp {
  extension: string;
  tool: string;
}

/** The steps of one update, in order. */
export const STEPS = ["compile", "package", "install", "verify"] as const;
export type Step = typeof STEPS[number];

/**
 * Where the update stands.
 *   none          nothing to show: current, or updating does not apply here;
 *   stale         the source differs from the installed copy;
 *   needsPackages the same, but the source folder has no node packages, so it cannot be built;
 *   running       an update is under way;
 *   failed        a step failed; retry is offered;
 *   installed     the new copy is on disk and this window still runs the old one.
 */
export type UpdateState =
  | { kind: "none" }
  | { kind: "stale" }
  | { kind: "needsPackages"; folder: string }
  | { kind: "running"; step: Step }
  | { kind: "failed"; step: Step; command: string; log: string }
  | { kind: "installed" };

/** What the card on a screen and the sidebar row show. */
export interface UpdateCard {
  tone: "attention" | "busy" | "problem" | "ok";
  /** The card's sentence. */
  text: string;
  /** The card's buttons, in order; none when only the sentence can say what to do. */
  buttons: { label: string; command: string }[];
  /** The sidebar row: its short label and the command a click runs. */
  row: { label: string; command: string };
}

/** A file's hash input: its name, then its bytes with Windows line ends evened out (git may rewrite them). */
async function addFile(hash: crypto.Hash, root: string, name: string): Promise<void> {
  let body: Buffer;
  try {
    body = await fs.promises.readFile(path.join(root, name));
  } catch {
    // A tracked file deleted from the working tree does not ship, so it counts as absent.
    return;
  }
  // latin1 maps every byte to one character, so binary files (the icon) pass through unchanged in meaning.
  hash.update(`${name}\0`).update(body.toString("latin1").replace(/\r\n/g, "\n"), "latin1").update("\0");
}

/** Every file under `folder` (relative to `root`, forward slashes), or none when the folder is missing. */
async function walk(root: string, folder: string): Promise<string[]> {
  let entries: fs.Dirent[];
  try {
    entries = await fs.promises.readdir(path.join(root, folder), { withFileTypes: true });
  } catch {
    return [];
  }
  const found = await Promise.all(entries.map((e) => (e.isDirectory() ? walk(root, `${folder}/${e.name}`)
    : Promise.resolve([`${folder}/${e.name}`]))));
  return found.flat();
}

/** One hash over the named files; sorted first, so the order the disk lists them in does not matter. */
async function hashFiles(root: string, names: string[]): Promise<string> {
  const hash = crypto.createHash("sha256");
  for (const name of [...names].sort()) {
    await addFile(hash, root, name);
  }
  return hash.digest("hex");
}

/** The git-tracked tool files, the same list the packaging copies; empty when git cannot answer. */
export function gitToolFiles(repo: string): Promise<string[]> {
  return new Promise((resolve) => {
    execFile("git", ["-C", repo, "ls-files", "-z", "--", ...TOOL_PATHS], { windowsHide: true, maxBuffer: 8 * 1024 * 1024 },
      (err, stdout) => resolve(err ? [] : String(stdout).split("\0").filter(Boolean)));
  });
}

/** The stamp of the sources in the checkout `repo`, as they are now. */
export async function sourceStamp(repo: string, toolFiles: (repo: string) => Promise<string[]> = gitToolFiles): Promise<Stamp> {
  const extension = path.join(repo, "extension");
  const top = (await fs.promises.readdir(extension)).filter((name) => SOURCE_FILES.test(name));
  const nested = (await Promise.all(SOURCE_FOLDERS.map((f) => walk(extension, f)))).flat();
  const tool = (await toolFiles(repo)).filter((n) => TOOL_SHIPPED.test(n) && !TOOL_SKIPPED.test(n));
  return { extension: await hashFiles(extension, [...top, ...nested]), tool: await hashFiles(repo, tool) };
}

/** The stamp inside an extension folder, or null (a build from before this feature, or half written). */
export function readStamp(folder: string): Stamp | null {
  try {
    const doc = JSON.parse(fs.readFileSync(path.join(folder, STAMP_FILE), "utf8")) as Partial<Stamp>;
    return typeof doc.extension === "string" && typeof doc.tool === "string" ? { extension: doc.extension, tool: doc.tool } : null;
  } catch {
    return null;
  }
}

/** Write the stamp of the checkout holding `extensionFolder` into its build output (run at package time). */
export async function writeStamp(extensionFolder: string): Promise<void> {
  const stamp = await sourceStamp(path.dirname(extensionFolder));
  await fs.promises.writeFile(path.join(extensionFolder, STAMP_FILE), JSON.stringify(stamp) + "\n", "utf8");
}

/** True when two stamps describe the same build; the tool part counts only for a copy that carries the tool. */
function same(a: Stamp | null, b: Stamp, bundled: boolean): boolean {
  return !!a && a.extension === b.extension && (!bundled || a.tool === b.tool);
}

/** What one update needs from VS Code and the machine. */
export interface UpdateDeps {
  /** The running extension's own folder. */
  extensionPath: string;
  /** The saved tool folder setting; only this folder is ever built, never whatever is open in the window. */
  toolFolder(): string;
  /** The Python command, as an argument list. */
  python(): string[];
  /** The environment for child processes, without the owner go-ahead. */
  env(): Record<string, string | undefined>;
  /** Where the built install file goes. */
  vsix(): string;
  /** A new log for one update. */
  openLog(): LiveLog;
  /** Install a .vsix into this VS Code. */
  install(vsix: string): Thenable<unknown>;
  /** The state changed: redraw the card and the sidebar row. */
  changed(): void;
  /** Replaced by the tests, so no process runs and no git is needed. */
  run?: typeof runStep;
  toolFiles?: (repo: string) => Promise<string[]>;
}

/** Run one command with its output in the log; resolves with the exit code (-1 when it could not start). */
export function runStep(command: string[], cwd: string, env: Record<string, string | undefined>, log: LiveLog): Promise<number> {
  return new Promise((resolve) => {
    const child = spawn(command[0], command.slice(1), { cwd, env, windowsHide: true, timeout: STEP_TIMEOUT_MS,
      // No input: a tool that asks a question gets end-of-file and fails, rather than waiting unseen.
      stdio: ["ignore", "pipe", "pipe"] });
    child.stdout?.on("data", (chunk) => log.write(String(chunk)));
    child.stderr?.on("data", (chunk) => log.write(String(chunk)));
    // A missing program arrives here; its message is the reason the log needs.
    child.on("error", (err) => { log.line(err.message); resolve(-1); });
    child.on("close", (code) => resolve(code ?? -1));
  });
}

/** One command as a person could type it; arguments with spaces are quoted. */
export function commandLine(command: string[]): string {
  return command.map((part) => (/\s/.test(part) ? `"${part}"` : part)).join(" ");
}

/** The self-update of one window: its state, the check and the update itself. */
export class SelfUpdater {
  state: UpdateState = { kind: "none" };
  /** The last log written, for Open Log. */
  logPath: string | null = null;
  /** The stamp of the code this window loaded, read before any update can replace the file. */
  private readonly loaded: Stamp | null;
  private checking: Promise<void> | null = null;

  constructor(private readonly deps: UpdateDeps) {
    this.loaded = readStamp(deps.extensionPath);
  }

  /**
   * The checkout this copy can be updated from, or null when updating does not apply: a run from source (F5) is
   * already the newest code, and without a saved tool folder holding extension sources there is nothing to build.
   */
  source(): string | null {
    if (!INSTALL_FOLDER.test(path.basename(this.deps.extensionPath))) {
      return null;
    }
    const repo = this.deps.toolFolder().trim();
    return repo && isRepo(repo, fs.existsSync) && fs.existsSync(path.join(repo, "extension", "src", "extension.ts")) ? repo : null;
  }

  /** Look again; a check already under way is shared, and a running update is never overwritten. */
  check(): Promise<void> {
    if (this.state.kind === "running") {
      return Promise.resolve();
    }
    this.checking ??= this.detect().then((next) => {
      // A failure stays on screen (with its log) while the copy is still out of date; any other answer replaces it.
      const keep = this.state.kind === "running" || (this.state.kind === "failed" && next.kind === "stale");
      if (!keep) {
        this.set(next);
      }
    }).catch(() => {
      // Sources being rewritten this instant cannot be read; the next check reads them whole.
    }).finally(() => { this.checking = null; });
    return this.checking;
  }

  /** The state the disk shows now. */
  private async detect(): Promise<UpdateState> {
    const repo = this.source();
    if (!repo) {
      return { kind: "none" };
    }
    const folder = path.join(repo, "extension");
    const version = this.version(folder);
    const running = this.version(this.deps.extensionPath);
    // A source older than the installed copy (an old branch checked out) must not be offered as an update.
    if (!version || compareVersions(version, running || version) < 0) {
      return { kind: "none" };
    }
    const source = await sourceStamp(repo, this.deps.toolFiles);
    const bundled = this.bundled();
    const installed = this.installedFolder(version);
    const disk = readStamp(installed);
    if (same(disk, source, bundled)) {
      // On disk but not what this window loaded: an update here or in another window waits for a reload.
      const loaded = installed === this.deps.extensionPath && this.loaded !== null && same(this.loaded, source, bundled);
      return loaded ? { kind: "none" } : { kind: "installed" };
    }
    // Both build tools must be there; vsce alone cannot compile, tsc alone cannot package.
    const tools = ["typescript/bin/tsc", "@vscode/vsce/vsce"];
    return tools.every((t) => fs.existsSync(path.join(folder, "node_modules", ...t.split("/"))))
      ? { kind: "stale" } : { kind: "needsPackages", folder };
  }

  /** Compile, package, install and verify. Each failure names its step, command and log. */
  async update(): Promise<void> {
    const repo = this.source();
    // A second click while one runs changes nothing; without a source there is nothing to build.
    if (this.state.kind === "running" || !repo) {
      return;
    }
    const extension = path.join(repo, "extension");
    this.set({ kind: "running", step: "compile" });
    let step: Step = "compile";
    let command = "";
    let log: LiveLog | null = null;
    try {
      log = this.deps.openLog();
      this.logPath = log.path;
      const vsix = this.deps.vsix();
      await fs.promises.mkdir(path.dirname(vsix), { recursive: true });
      // NODE_OPTIONS from VS Code's own process breaks or warns in child node programs.
      const env = { ...this.deps.env() };
      delete env.NODE_OPTIONS;
      delete env.ELECTRON_RUN_AS_NODE;
      const exec = async (args: string[], cwd: string): Promise<void> => {
        command = commandLine(args);
        log!.line(command);
        const code = await (this.deps.run ?? runStep)(args, cwd, env, log!);
        if (code !== 0) {
          throw new Error(`exit code ${code}`);
        }
      };
      await exec(["node", path.join(extension, "node_modules", "typescript", "bin", "tsc"), "-p", "."], extension);

      step = "package";
      this.set({ kind: "running", step });
      // The same kind of copy as the installed one: with the tool inside, or reading it from the tool folder.
      await exec([...this.deps.python(), path.join(repo, "scripts", ".shared", "commands", "cmd_package.py"), "--local", vsix,
        ...(this.bundled() ? ["--bundle"] : [])], repo);

      step = "install";
      this.set({ kind: "running", step });
      command = `workbench.extensions.installExtension ${vsix}`;
      log.line(command);
      await this.deps.install(vsix);

      step = "verify";
      this.set({ kind: "running", step });
      // The install call returning is not proof: the installed files must carry the stamp that was just packaged.
      const built = readStamp(extension);
      const target = this.installedFolder(this.version(extension));
      command = `compare ${path.join(target, STAMP_FILE)}`;
      log.line(command);
      if (!built || !same(readStamp(target), built, true)) {
        throw new Error(`the installed files in ${target} did not change`);
      }
      log.close({ reason: "exit", code: 0 });
      this.set({ kind: "installed" });
    } catch (err) {
      const cause = String((err as Error)?.message || err);
      log?.line(cause);
      log?.close({ reason: "exit", code: 1, cause });
      this.set({ kind: "failed", step, command, log: log?.path ?? "" });
    }
  }

  /** True when the installed copy carries its own tool folder, which an update must then carry too. */
  private bundled(): boolean {
    return fs.existsSync(path.join(this.deps.extensionPath, "tool", "scripts", "translate.py"));
  }

  /** The version in a folder's package.json, or "" when it cannot be read. */
  private version(folder: string): string {
    try {
      return String(JSON.parse(fs.readFileSync(path.join(folder, "package.json"), "utf8")).version || "");
    } catch {
      return "";
    }
  }

  /** Where VS Code puts `version` of this extension; the running folder while that one is not there. */
  private installedFolder(version: string): string {
    const folder = path.join(path.dirname(this.deps.extensionPath), `saropa.saropa-translate-${version}`);
    return fs.existsSync(folder) ? folder : this.deps.extensionPath;
  }

  private set(next: UpdateState): void {
    const changed = JSON.stringify(next) !== JSON.stringify(this.state);
    this.state = next;
    // An unchanged answer redraws nothing, so a focus check does not flicker the screens.
    if (changed) {
      this.deps.changed();
    }
  }
}

/** The step's name as the card says it. */
function stepName(step: Step, t: Translate): string {
  switch (step) {
    case "compile": return t("Compiling");
    case "package": return t("Packaging");
    case "install": return t("Installing");
    case "verify": return t("Checking the installed files");
  }
}

/** The card and sidebar row for a state, or null when there is nothing to show. */
export function updateCard(state: UpdateState, t: Translate): UpdateCard | null {
  const update = t("Update Extension");
  switch (state.kind) {
    case "none":
      return null;
    case "stale":
      return { tone: "attention", text: t("The installed extension is older than the source in the tool folder."),
        buttons: [{ label: update, command: UPDATE_COMMAND }], row: { label: update, command: UPDATE_COMMAND } };
    case "needsPackages":
      // No button can run npm install safely (it downloads), so the sentence says what to do and where (7.11).
      return { tone: "attention",
        text: t("The installed extension is older than its source. To update it, run npm install in {folder}.", { folder: state.folder }),
        buttons: [], row: { label: t("Extension out of date"), command: "saropaTranslate.openScreen" } };
    case "running": {
      const text = t("{step} (step {number} of {total})",
        { step: stepName(state.step, t), number: STEPS.indexOf(state.step) + 1, total: STEPS.length });
      return { tone: "busy", text, buttons: [], row: { label: text, command: "saropaTranslate.openScreen" } };
    }
    case "failed":
      return { tone: "problem",
        text: t("Update failed: {step}. Command: {command}. Log: {log}",
          { step: stepName(state.step, t), command: state.command, log: state.log }),
        buttons: [{ label: t("Try Again"), command: UPDATE_COMMAND }, { label: t("Open Log"), command: OPEN_UPDATE_LOG_COMMAND }],
        row: { label: t("Update failed"), command: "saropaTranslate.openScreen" } };
    case "installed": {
      const reload = t("Reload Window");
      return { tone: "ok", text: t("The extension is updated. This window still runs the old copy."),
        buttons: [{ label: reload, command: RELOAD_COMMAND }], row: { label: reload, command: RELOAD_COMMAND } };
    }
  }
}
