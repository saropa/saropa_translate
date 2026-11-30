/*
 * The log file of one page run (no vscode import). Owner rule: the page never shows the raw output;
 * it goes to reports/<date_time>_saropa_translate.log in the open project. Checks of engines and of
 * this PC, and everything for a protected (read-only) project, go to the tool's own reports folder
 * (logRoot). Color codes are removed and anything that looks like a key or secret is replaced
 * before a byte is written. The project's .gitignore is never edited.
 */
import { execFile, execFileSync } from "child_process";
import * as fs from "fs";
import * as path from "path";

import { stripAnsi } from "./runReport";

export const LOG_FOLDER = "reports";

/** Pages, tabs and check kinds that are about the tool or this PC, never about the open project. */
export const TOOL_LOGS: ReadonlySet<string> = new Set(["projects", "tool", "engines", "settings", "benchmark",
  "prereq", "keys", "pc", "bench"]);

/** Where a log goes. */
export interface LogPlace {
  /** The open project folder, or null. */
  project: string | null;
  /** The tool's own folder, or null when it is not located. */
  tool: string | null;
  /** The tool's data folder: the fallback without a tool folder. */
  data: string;
  isProtected(folder: string): boolean;
}

/** The folder whose reports/ takes the log of `about` (a page, tab or check kind). */
export function logRoot(about: string, o: LogPlace): string {
  const own = o.tool || o.data;
  return !o.project || TOOL_LOGS.has(about) || o.isProtected(o.project) ? own : o.project;
}

/** Runs the rule's script; throws on any exit code but 0, as execFileSync does. */
export type RuleRunner = (file: string, args: string[]) => void;
const runRule: RuleRunner = (file, args) =>
  void execFileSync(file, args, { windowsHide: true, timeout: 10_000, stdio: "ignore" });

/** Answers already given, so a project is asked about once. */
const answers = new Map<string, boolean>();

/**
 * Whether a folder is a protected project, as Python's target_paths.is_protected decides it (the one
 * copy of the rule). No tool folder, no Python or any other failure answers true: when unsure,
 * nothing is written into the project.
 */
export function isProtectedFolder(folder: string, tool: string | null, python: string[], run: RuleRunner = runRule): boolean {
  if (!tool) {
    return true;
  }
  const key = `${tool}\n${folder}`;
  const known = answers.get(key);
  if (known !== undefined) {
    return known;
  }
  try {
    run(python[0], [...python.slice(1), "-B", path.join(tool, "scripts", ".shared", "i18n", "target_paths.py"), folder]);
    answers.set(key, false);
    return false;
  } catch (err) {
    // Exit 3 is the rule's own "protected"; other failures are not remembered, so they are retried.
    if ((err as { status?: number }).status === 3) {
      answers.set(key, true);
    }
    return true;
  }
}
const REPLACED = "[removed]";

/** Shapes of keys and tokens, wherever they appear. */
const SHAPES = [
  /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(-----END [A-Z ]*PRIVATE KEY-----|$)/g,
  /\b(sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}|hf_[A-Za-z0-9]{20,})/g,
  // DeepL keys: a UUID, with ":fx" for the free plan.
  /\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:fx\b/gi,
  /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/g,
];
/** "api_key=...", "Authorization: Bearer ...", "password": "...": the name stays, the value goes. */
const NAMED = /((?:api[_-]?key|auth[_-]?key|access[_-]?token|token|secret|password|authorization)["']?\s*[:=]\s*(?:(?:Bearer|Basic|DeepL-Auth-Key)\s+)?["']?)([^\s"',;&]{8,})/gi;
/** Environment variables whose values are secrets whatever their shape. */
const SECRET_NAME = /KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL/i;

/** Replace keys and secrets in a text; *env* adds the values of secret-named variables. */
export function redact(text: string, env: Record<string, string | undefined> = {}): string {
  let out = text;
  for (const [name, value] of Object.entries(env)) {
    // Short values would match ordinary words.
    if (value && value.length >= 8 && SECRET_NAME.test(name)) {
      out = out.split(value).join(REPLACED);
    }
  }
  for (const shape of SHAPES) {
    out = out.replace(shape, REPLACED);
  }
  return out.replace(NAMED, (_m, name: string) => name + REPLACED);
}

/** The date and time part of a log file name: YYYYMMDD_HHMMSS, local time. */
export function stamp(now: Date): string {
  const two = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}${two(now.getMonth() + 1)}${two(now.getDate())}_${two(now.getHours())}${two(now.getMinutes())}${two(now.getSeconds())}`;
}

/** Write one run's output under root/reports and return the file; a second run in a second gets a number. */
export function writeLog(root: string, output: string, now: Date, env: Record<string, string | undefined> = {}): string {
  const folder = path.join(root, LOG_FOLDER);
  fs.mkdirSync(folder, { recursive: true });
  const body = redact(stripAnsi(output), env);
  for (let n = 1; ; n += 1) {
    const file = path.join(folder, `${stamp(now)}${n > 1 ? `_${n}` : ""}_saropa_translate.log`);
    try {
      // "wx" never overwrites an earlier log.
      fs.writeFileSync(file, body, { encoding: "utf8", flag: "wx" });
      return file;
    } catch (err) {
      if ((err as NodeJS.ErrnoException).code !== "EEXIST") {
        throw err;
      }
    }
  }
}

/** True only when git says the file is not ignored; no repository or no git answers false. */
export function notIgnored(root: string, file: string): Promise<boolean> {
  return new Promise((resolve) => {
    execFile("git", ["-C", root, "check-ignore", "-q", file], { windowsHide: true, timeout: 10_000 },
      // Exit 1 is "not ignored"; 0 is ignored; 128 is not a repository.
      (err) => resolve((err as { code?: unknown } | null)?.code === 1));
  });
}
