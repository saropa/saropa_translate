/*
 * Read-only fallback without the daemon (WS13 task 3).
 *
 * When no daemon answers, the reporting pages still show the latest audit and the hub settings,
 * read only. The extension computes nothing itself (hub plan 11: no logic in the extension): it
 * asks the Python core for the same report-data.v1 bundle the static report embeds, with the
 * read-only command
 *
 *     python scripts/translate.py report --format json --out <extension storage> [--settings-dir <data>]
 *
 * which reads the newest audit file and the settings files and writes report.json only. When that
 * command cannot run (no Python, a damaged audit), the last report.json it wrote is used and the
 * reason is shown. The bundle is always served in static mode: the pages then offer no actions.
 */
import * as fs from "fs";
import * as path from "path";

import { SaropaData } from "./dashboardScripts";
import { Action, Backend, HubError, LoadRequest } from "./types";

/** The file the report command writes for --format json (hub/report/render.py FILES). */
export const REPORT_FILE = "report.json";
/** The bundle schema (hub/report/bundle.py SCHEMA). */
export const BUNDLE_SCHEMA = "report-data.v1";
/** Variables removed from the child's environment: the owner go-ahead is never passed on (repo rule 1.2). */
const DROPPED_ENV = ["SAROPA_TRANSLATE_OWNER_GO"];
/** Seconds the report command may take before it is stopped. */
export const REPORT_TIMEOUT_MS = 120_000;

/** What one finished command gave: its exit code and its standard output (setup check --json prints there). */
export interface RunResult {
  code: number;
  stdout: string;
  /** Where the hub CLI says why it refused (for example "No audit file yet."). */
  stderr?: string;
}
/** Runs one command without a shell and without input; the report command exits 1 for an error-state report. */
export type Runner = (file: string, args: string[], env: Record<string, string>, timeoutMs: number) => Promise<RunResult>;

/** What the fallback found. */
export interface FallbackResult {
  bundle: Record<string, unknown> | null;
  /** "fresh": the command just wrote it; "cached": an earlier file; "none": nothing to show. */
  source: "fresh" | "cached" | "none";
  /** Why the fresh run did not give a bundle, when it did not. */
  problem: string | null;
}

export interface FallbackOptions {
  repo: string;
  /** Empty when the data root is the default (the CLI finds it the same way). */
  dataOverride: string;
  outDir: string;
  /** The Python command as argv parts (for example ["py", "-3"]; see pythonCommand). */
  python: string[];
  pageLocale: string;
  /** The setup check items written by setup check --json, for the Setup page (optional). */
  setupFile?: string;
  run: Runner;
  env: Record<string, string | undefined>;
  read?: (file: string) => string;
}

/** The report command line for the fallback (read only; it never translates or writes a catalog). */
export function reportCommand(o: FallbackOptions): { file: string; args: string[] } {
  const args = [...o.python.slice(1), path.join(o.repo, "scripts", "translate.py"), "report", "--format", "json", "--out", o.outDir];
  // Only an explicit data folder is passed; otherwise the CLI's own default applies.
  if (o.dataOverride.trim()) {
    args.push("--settings-dir", o.dataOverride.trim());
  }
  if (o.pageLocale) {
    args.push("--page-locale", o.pageLocale);
  }
  // The Setup page shows the latest setup check when the extension has one.
  if (o.setupFile) {
    args.push("--setup", o.setupFile);
  }
  return { file: o.python[0], args };
}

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

/** Parse and check one report.json; null when it is not a report-data.v1 bundle. */
export function readBundle(file: string, read: (f: string) => string): Record<string, unknown> | null {
  try {
    const data = JSON.parse(read(file));
    return data && typeof data === "object" && data.schema === BUNDLE_SCHEMA && typeof data.views === "object"
      ? data : null;
  } catch {
    return null;
  }
}

/** Run the report command, then read its bundle; fall back to the last one written. */
export async function loadFallback(o: FallbackOptions): Promise<FallbackResult> {
  const read = o.read || ((f: string) => fs.readFileSync(f, "utf8"));
  const file = path.join(o.outDir, REPORT_FILE);
  const cmd = reportCommand(o);
  let problem: string | null = null;
  try {
    const { code, stderr } = await o.run(cmd.file, cmd.args, childEnv(o.env), REPORT_TIMEOUT_MS);
    // 0: written; 1: the audit is damaged and the error-state report was written (cli/report.py).
    if (code !== 0 && code !== 1) {
      // The last line of the error output is the CLI's reason (a traceback ends with the error itself).
      const reason = (stderr || "").trim().split("\n").pop() || "";
      problem = `report command exited ${code}${reason ? ": " + reason.trim().slice(0, 300) : ""}`;
    }
  } catch (err) {
    problem = String((err as Error)?.message || err);
  }
  const bundle = readBundle(file, read);
  if (bundle && !problem) {
    return { bundle, source: "fresh", problem: null };
  }
  return { bundle, source: bundle ? "cached" : "none", problem: problem || "report.json missing or not a report-data.v1 bundle" };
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

/** The read-only backend: views from a bundle through data.js resolveView; every action refused. */
export class FileBackend implements Backend {
  readonly live = false;
  private readonly bundle: Record<string, unknown>;

  constructor(bundle: Record<string, unknown>, private readonly data: SaropaData,
              private readonly strings: (locale: string) => Record<string, string>) {
    // A file can never reach the hub, whatever the bundle says (the same rule as embeddedTransport).
    this.bundle = Object.assign({}, bundle, { mode: "static" });
  }

  load(request: LoadRequest): Promise<unknown> {
    if (request.strings) {
      return Promise.resolve(this.strings(request.locale || ""));
    }
    return Promise.resolve(this.data.resolveView(this.bundle, String(request.view), request.params || {}));
  }

  act(action: Action): Promise<unknown> {
    return Promise.reject(new HubError("static", "static", [`${action.kind}: read only without the daemon`]));
  }
}

/**
 * The bundle every page shows when there is nothing at all: the error state with the reason.
 * The template (media/error-bundle.json) is the Python core's own error-state bundle, written by
 * extension/test/make_fixtures.py from hub.report.bundle.build(None, ...), so its shape is the core's.
 */
export function errorBundle(template: Record<string, unknown>, problem: string): Record<string, unknown> {
  return Object.assign({}, template, { mode: "static", audit: { state: "error", error: problem } });
}
