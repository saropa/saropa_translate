/*
 * Running a short hub command, and the screen strings (no vscode import).
 *
 * Holds what several parts of the extension share: the Python command, a child environment without
 * the owner go-ahead, the shape of a command runner and the merged string catalog of the screens.
 */
import * as fs from "fs";
import * as path from "path";

/** Variables removed from the child's environment: the owner go-ahead is never passed on (repo rule 1.2). */
const DROPPED_ENV = ["SAROPA_TRANSLATE_OWNER_GO"];
/** What one finished command gave: its exit code and its standard output (setup check --json prints there). */
export interface RunResult {
  code: number;
  stdout: string;
  /** Where the hub CLI says why it refused (for example "No audit file yet."). */
  stderr?: string;
}
/** Runs one command without a shell and without input; a non-zero exit is an answer, not a failure. */
export type Runner = (file: string, args: string[], env: Record<string, string>, timeoutMs: number) => Promise<RunResult>;

/**
 * The Python command: the setting when given (split on spaces, so "py -3" works), else the Windows
 * launcher "py -3" (the hub hooks prefer it too), else python3.
 */
export function pythonCommand(setting: string, platform: string): string[] {
  const parts = setting.trim().split(/\s+/).filter(Boolean);
  if (parts.length) {
    return parts;
  }
  return platform === "win32" ? ["py", "-3"] : ["python3"];
}

/** The child environment: the extension's own, without the owner go-ahead. */
export function childEnv(env: Record<string, string | undefined>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(env)) {
    if (v !== undefined && !DROPPED_ENV.includes(k)) {
      out[k] = v;
    }
  }
  return out;
}

/** The folder of per-area string files inside the dashboard: strings/<area>.<tag>.json. */
export const FRAGMENTS_DIR = "strings";

/** The file names in a folder; none when it does not exist (a checkout without fragments). */
function listDir(dir: string): string[] {
  try {
    return fs.readdirSync(dir);
  } catch {
    return [];
  }
}

/**
 * Merge a page catalog over English, as the dashboard expects (missing keys fall back to English).
 * A catalog is strings.<tag>.json plus every strings/<area>.<tag>.json: screens are built in
 * parallel and each keeps its own file. The same merge is in hub/report/html_out.py load_strings.
 */
export function pageStrings(dashboard: string, locale: string, read: (f: string) => string,
                            list: (dir: string) => string[] = listDir): Record<string, string> {
  const parse = (file: string): Record<string, string> => {
    try {
      return JSON.parse(read(file));
    } catch {
      // A missing or damaged file adds nothing; English keys from the other files still show.
      return {};
    }
  };
  const folder = path.join(dashboard, FRAGMENTS_DIR);
  // Sorted, so a key repeated by mistake resolves the same way on every machine.
  const names = list(folder).slice().sort();
  const load = (tag: string): Record<string, string> => {
    const merged = parse(path.join(dashboard, `strings.${tag}.json`));
    // <area>.<tag>.json: exactly three dot parts, so another tag's file is never picked up.
    for (const name of names) {
      const parts = name.split(".");
      if (parts.length === 3 && parts[1] === tag && parts[2] === "json") {
        Object.assign(merged, parse(path.join(folder, name)));
      }
    }
    return merged;
  };
  const base = load("en");
  // Only a plain tag can name a file (no path parts from a page request).
  const tag = /^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$/.test(locale) ? locale : "";
  return tag && tag !== "en" ? Object.assign({}, base, load(tag)) : base;
}
