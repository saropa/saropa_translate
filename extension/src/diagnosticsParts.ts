/*
 * The sections of Save Diagnostics (diagnosticsDump.ts writes them) that need no editor: the checks, what failed, this
 * PC, the environment and the project's Git. extension.ts adds what only it holds (settings, the helper, the screens).
 *
 * Section titles and facts are in US English on purpose: the files are for debugging, by a person or an AI.
 *
 * No vscode import, so the unit tests run it without an editor.
 */
import * as os from "node:os";

import type { Scheduler } from "./checks/scheduler";
import { CHECK_KINDS, CheckDefinition, CheckKind } from "./checks/types";
import { DumpPart, DumpTrouble } from "./diagnosticsDump";
import type { GitRun } from "./git/gitCli";
import type { RunState } from "./screens/protocol";
import type { JobRow } from "./types";

/** The scheduler as these sections use it. */
export type ChecksOf = Pick<Scheduler, "get" | "isRunning" | "runningSince" | "progress" | "step" | "stopped" | "isStale"
  | "deferred" | "blockedBy" | "request" | "onResult">;

/** Variables whose values explain how the tool runs; of every other one only the name is saved. */
const TOOL_VARIABLE = /^(SAROPA|OLLAMA|LLAMA|PYTHON|PYENV|VIRTUAL_ENV|CUDA|NVIDIA|HF_|HUGGINGFACE|LANG$|LANGUAGE$|LC_|PATH$|PATHEXT$|TEMP$|TMP$|LOCALAPPDATA$|APPDATA$|COMSPEC$|SHELL$|PROCESSOR_|NUMBER_OF_PROCESSORS$|HTTPS?_PROXY$|NO_PROXY$|FLUTTER|DART|VSCODE_)/i;

/** One section per check: its last result in full, the last good one, its error, and whether it runs, waits or is old. */
export function checkParts(checks: ChecksOf): DumpPart[] {
  return CHECK_KINDS.map((kind) => ({ id: `check_${kind}`, title: `Check ${kind}`, read: () => ({
    never_ran: !checks.get(kind),
    running: checks.isRunning(kind), running_since: checks.runningSince(kind), progress: checks.progress(kind), step: checks.step(kind),
    stopped_by_user_at: checks.stopped(kind), out_of_date: checks.isStale(kind), waits_for_window_focus: checks.deferred(kind),
    blocked_by: checks.blockedBy(kind), result: checks.get(kind),
  }) }));
}

/** Wait until none of the kinds runs any more, or the limit passes. */
function settled(checks: ChecksOf, kinds: readonly CheckKind[], waitMs: number): Promise<void> {
  return new Promise((resolve) => {
    let listener: { dispose(): void } | null = null;
    /** End the wait once. */
    const end = () => {
      clearTimeout(limit);
      listener?.dispose();
      resolve();
    };
    const limit = setTimeout(end, waitMs);
    /** True when nothing is left to wait for. The check that just answered counts as ended. */
    const idle = (just?: CheckKind) => !kinds.some((kind) => kind !== just && checks.isRunning(kind));
    listener = checks.onResult((result) => {
      if (idle(result.kind)) {
        end();
      }
    });
    if (idle()) {
      end();
    }
  });
}

/**
 * Run the quick checks that have no result yet and wait for them and for what runs already, at most `waitMs` in all,
 * so the dump is not empty in a window where nobody opened their screen. Long checks (the whole project) are never
 * started for it: each section says when its check never ran.
 */
export async function readMissing(checks: ChecksOf, definitions: readonly Pick<CheckDefinition, "kind" | "heavy">[], waitMs: number): Promise<void> {
  const until = Date.now() + waitMs;
  // The setup check first: the others cannot start before it has found Python and the tool.
  if (!checks.get("prereq")) {
    checks.request("prereq", "refresh");
    await settled(checks, ["prereq"], waitMs);
  }
  for (const { kind, heavy } of definitions) {
    if (!heavy && kind !== "prereq" && !checks.get(kind) && !checks.isRunning(kind)) {
      checks.request(kind, "refresh");
    }
  }
  await settled(checks, definitions.map((d) => d.kind), Math.max(0, until - Date.now()));
}

/** Everything that went wrong, newest first: failed checks, runs and helper jobs, each with its reason and log. */
export function whatFailed(checks: ChecksOf, runs: readonly RunState[], jobs: readonly JobRow[]): DumpTrouble[] {
  const found: DumpTrouble[] = [];
  for (const kind of CHECK_KINDS) {
    const result = checks.get(kind);
    if (result && !result.ok) {
      const e = result.error;
      found.push({ what: `Check ${kind}`, at: result.at, why: [e?.line, e?.cause && `cause: ${e.cause.code} ${JSON.stringify(e.cause.facts)}`,
        e?.log && `log: ${e.log}`].filter(Boolean).join(" | ") || "no reason given" });
    }
  }
  for (const run of runs) {
    if (run.phase === "failed") {
      found.push({ what: `Run ${run.label}`, at: run.endedAt, why: [run.summary, run.log && `log: ${run.log}`].filter(Boolean).join(" | ") || "no reason given" });
    }
  }
  for (const job of jobs) {
    if (job.state === "failed") {
      found.push({ what: `Helper job ${job.job_id}`, why: JSON.stringify(job) });
    }
  }
  return found.sort((a, b) => (b.at ?? "").localeCompare(a.at ?? ""));
}

/** The names of every setting a manifest's `contributes.configuration` declares (one block or several). */
export function settingKeys(configuration: unknown): string[] {
  const blocks = Array.isArray(configuration) ? configuration : [configuration];
  return blocks.flatMap((b) => Object.keys((b as { properties?: object } | null | undefined)?.properties ?? {}));
}

/** This PC and the program the extension runs in. */
export function systemPart(): DumpPart {
  return { id: "system", title: "This PC", read: () => ({
    platform: process.platform, release: os.release(), version: os.version(), arch: process.arch,
    processors: os.cpus().length, processor: os.cpus()[0]?.model ?? null, memory_bytes: os.totalmem(), free_memory_bytes: os.freemem(),
    up_seconds: Math.round(os.uptime()), load: os.loadavg(), time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    process: { pid: process.pid, versions: process.versions, memory: process.memoryUsage(), up_seconds: Math.round(process.uptime()), cwd: process.cwd() },
  }) };
}

/** The environment: the values of the variables the tool or its programs read, and the names of all others. */
export function environmentPart(env: Record<string, string | undefined>): DumpPart {
  return { id: "environment", title: "Environment variables", read: () => {
    const names = Object.keys(env).sort();
    return { values: Object.fromEntries(names.filter((n) => TOOL_VARIABLE.test(n)).map((n) => [n, env[n]])),
      other_names: names.filter((n) => !TOOL_VARIABLE.test(n)) };
  } };
}

/** What the project's Git says: branch, changed files, the last commits. Reads only. */
export function gitPart(run: GitRun, folder: string | null): DumpPart {
  const asks: Record<string, string[]> = {
    version: ["--version"], status: ["status", "--porcelain=v1", "--branch"], changes: ["diff", "--stat", "HEAD"],
    last_commits: ["log", "-20", "--format=%h %cI %s"], worktrees: ["worktree", "list"],
  };
  return { id: "git", title: "The project's Git", read: async () => {
    if (!folder) {
      return "no project is open";
    }
    const answers = await Promise.all(Object.entries(asks).map(async ([name, args]) => {
      const r = await run(args, folder);
      // One line per list entry, so the files are readable in the JSON too.
      return [name, r.code === 0 ? r.stdout.trimEnd().split(/\r?\n/) : { failed: r.reason, code: r.code, message: r.stderr.trim() }];
    }));
    return Object.fromEntries(answers) as unknown;
  } };
}
