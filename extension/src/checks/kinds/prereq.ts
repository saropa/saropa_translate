/*
 * The prerequisite check (plan 4.2 and 4A.2 step 1): the tool files, Python 3.11 or newer, and an
 * open folder. It runs first; until it passes no other check runs, and the screens show the matching
 * card ("Python is needed", "Open your app's folder") instead of spinners.
 *
 * It reads only: one `python -c` that prints the version and the interpreter path. No network, no
 * install; "Get Python" is a button that opens the download page.
 */
import * as path from "path";

import { REPO_MARKER } from "../../paths";
import { reportError, t } from "../../errorReport";
import { CheckContext, CheckDefinition, PrereqData } from "../types";

/** The lowest Python version the tool supports (plan 4.2: "Python 3.11 or newer"). */
export const MIN_PYTHON: readonly [number, number] = [3, 11];

/** The one-line probe: version parts and the interpreter path, as JSON. */
export const PROBE = "import sys, json; print(json.dumps({'v': list(sys.version_info[:3]), 'exe': sys.executable}))";

/** Parse the probe's output; null when it is not the probe's JSON. */
export function parseProbe(stdout: string): { version: number[]; exe: string } | null {
  try {
    const doc = JSON.parse(stdout.trim().split("\n").pop() || "");
    if (Array.isArray(doc?.v) && doc.v.length >= 2 && doc.v.every((n: unknown) => typeof n === "number")) {
      return { version: doc.v as number[], exe: typeof doc.exe === "string" ? doc.exe : "" };
    }
  } catch (err) {
    // A launcher that prints its own message (no Python installed) is not the probe's output. Reported with the head of
    // what it printed, so "Python is needed" can be traced to the actual launcher text (quiet: the card says it).
    reportError("prereq probe parse", err, { quiet: true, severity: "warning", stderrTail: stdout.slice(0, 500),
      what: t("The Python check printed an answer that could not be read."), todo: t("Open [the log](log:last) to see what it printed.") });
  }
  return null;
}

/** True when a version is at least the minimum. */
export function versionOk(version: readonly number[], min: readonly number[] = MIN_PYTHON): boolean {
  for (let i = 0; i < min.length; i += 1) {
    const part = version[i] ?? 0;
    // The first part that differs decides.
    if (part !== min[i]) {
      return part > min[i];
    }
  }
  return true;
}

/** The check itself. */
export async function runPrereq(ctx: CheckContext): Promise<PrereqData> {
  const minimum = MIN_PYTHON.join(".");
  const toolFound = !!ctx.repo && ctx.exists(path.join(ctx.repo, REPO_MARKER));
  const folder = { open: !!ctx.project, path: ctx.project?.folder || null };
  const python: PrereqData["python"] = { found: false, version: null, path: null, ok: false, command: ctx.python.slice() };
  const probe = await ctx.exec(["-c", PROBE]);
  // A start failure or a non-zero exit both mean no usable Python behind the command.
  const parsed = probe.reason === "exit" && probe.code === 0 ? parseProbe(probe.stdout) : null;
  if (probe.reason === "exit" && probe.code === 0 && !parsed) {
    // Exit 0 but not the probe's JSON (right-shaped JSON of the wrong kind never reaches the catch above): report it.
    reportError("prereq probe shape", new Error("probe output has no version"), { quiet: true, severity: "warning",
      stderrTail: probe.stdout.slice(0, 500), what: t("The Python check printed an answer that could not be read."),
      todo: t("Open [the log](log:last) to see what it printed.") });
  } else if (probe.reason !== "exit" || probe.code !== 0) {
    // A start failure or non-zero exit: runCheckChild reports a start failure; a bad exit is reported here with stderr.
    reportError("prereq probe exit", new Error(`python probe ${probe.reason} ${probe.code ?? ""}`.trim()), { quiet: true,
      severity: "warning", exitCode: probe.code, stderrTail: probe.stderr.slice(-1000),
      what: t("Python could not be started for the check."), todo: t("Open [the log](log:last) to see what it printed.") });
  }
  if (parsed) {
    python.found = true;
    python.version = parsed.version.join(".");
    python.path = parsed.exe || null;
    python.ok = versionOk(parsed.version);
  }
  // Card order of plan 4.2: Python first, then the tool files, then the folder.
  let state: PrereqData["state"] = "ok";
  if (!python.found) {
    state = "no_python";
  } else if (!python.ok) {
    state = "old_python";
  } else if (!toolFound) {
    state = "no_tool";
  } else if (!folder.open) {
    state = "no_folder";
  }
  return { state, python, tool: { found: toolFound, folder: toolFound ? ctx.repo : null }, folder, minimum };
}

export const kind: CheckDefinition<PrereqData> = {
  kind: "prereq",
  run: runPrereq,
  // Start, focus (a just-installed Python is noticed without a button) and at most a minute old on open.
  triggers: { startup: true, focus: true, maxAgeMs: 60_000 },
  needsFolder: false,
};
