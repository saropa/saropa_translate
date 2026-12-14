/*
 * processTree: end a child this extension started together with everything that child started, and nothing else.
 *
 * Why a module of its own: `taskkill /T` walks the parent links that are live at that moment. A launcher that already
 * exited (the Python launcher handing over to the interpreter, a shim) leaves grandchildren whose parent is gone, so
 * `taskkill /pid <launcher> /T` finds nothing and they keep running. The fix is to read the process table BEFORE ending
 * anything, walk it downward from the spawned pid (a dead parent's pid is still recorded in its children's rows), and
 * end exactly the pids found there. On POSIX the child is its own process group (spawn with detached), so the group is
 * ended with one signal.
 *
 * The bound on what can be ended, in order:
 *   1. only pids found below the spawned pid in the table read just before the kill;
 *   2. a descendant must have been created after the spawned child (its own creation time when alive, else the moment
 *      this extension spawned it) and after its own parent, so a recycled pid is never taken for a descendant;
 *   3. each pid is checked once more, with its creation time, right before it is ended (a pid reused in between is skipped);
 *   4. this process and the pid being walked from are never in the list.
 *
 * No vscode import. Spawn and platform are injectable so every path has a test with fake process-table data.
 */
import { ChildProcess, SpawnOptions, spawn as nodeSpawn } from "child_process";

/** The spawn function shape (child_process.spawn, or a test double). */
export type TreeSpawn = (file: string, args: string[], options: SpawnOptions) => ChildProcess;

/** One row of the process table: the process, its recorded parent, and when it was created (ms since 1970). */
export interface ProcRow {
  pid: number;
  ppid: number;
  created: number;
}

/** Longest the table query may take before the kill falls back to the plain tree kill. */
export const SNAPSHOT_TIMEOUT_MS = 8000;

/** When this extension spawned each child (ms), and which children lead their own process group (POSIX). */
const spawnedAt = new WeakMap<object, number>();
const groupLeaders = new WeakSet<object>();

/**
 * Spawn options that let the child be ended as a group: on POSIX the child leads its own process group. On Windows
 * `detached` would open a console window and does nothing for the tree walk, so it is left off there.
 */
export function groupOptions(platform: NodeJS.Platform = process.platform): { detached: boolean } {
  return { detached: platform !== "win32" };
}

/**
 * Record a child this extension just spawned: the time (the lower bound for its descendants' creation times) and
 * whether it leads a process group. Call it right after spawn, with the options spawn was given.
 */
export function noteSpawned(child: ChildProcess, options?: { detached?: boolean }, now: () => number = Date.now): void {
  // A child the extension did not start is never recorded, so it can never be walked.
  spawnedAt.set(child, now());
  if (options?.detached) {
    groupLeaders.add(child);
  }
}

/** The script that prints the process table as JSON: pid, parent pid and creation time in ms. Fixed text, no input. */
const TABLE_SCRIPT = "Get-CimInstance Win32_Process | Where-Object { $_.CreationDate } | ForEach-Object { "
  + "[pscustomobject]@{ p = [int]$_.ProcessId; pp = [int]$_.ParentProcessId; c = ([DateTimeOffset]$_.CreationDate).ToUnixTimeMilliseconds() } } "
  + "| ConvertTo-Json -Compress";

/** Read the process table text into rows; anything unreadable is an empty table (the caller then falls back). */
export function parseProcessTable(text: string): ProcRow[] {
  let data: unknown;
  try {
    data = JSON.parse(text.trim());
  } catch {
    return [];
  }
  // ConvertTo-Json prints a single object, not an array, when the table has one row.
  const list = Array.isArray(data) ? data : [data];
  const rows: ProcRow[] = [];
  for (const item of list) {
    const r = item as { p?: unknown; pp?: unknown; c?: unknown } | null;
    if (r && Number.isInteger(r.p) && Number.isInteger(r.pp) && typeof r.c === "number" && Number.isFinite(r.c)) {
      rows.push({ pid: r.p as number, ppid: r.pp as number, created: r.c });
    }
  }
  return rows;
}

/**
 * Every process below `root` in the table, found by walking the recorded parent links downward. A dead parent's pid is
 * still the parent of its orphans, which is what a live-tree kill misses. `spawnedAtMs` is the fallback lower bound
 * when the root itself has already exited; with neither, nothing is returned (an unbounded walk could meet a recycled pid).
 */
export function descendantsOf(root: number, rows: readonly ProcRow[], spawnedAtMs: number | undefined, hostPid: number = process.pid): ProcRow[] {
  const rootRow = rows.find((r) => r.pid === root);
  // Alive: its own creation time is the exact bound. Exited: only the spawn moment can bound the walk.
  const lowerBound = rootRow ? rootRow.created : spawnedAtMs;
  if (lowerBound === undefined) {
    return [];
  }
  const found: ProcRow[] = [];
  const seen = new Set<number>([root]);
  // Breadth first; the creation test keeps a recycled pid out and also stops any cycle in stale data.
  let frontier: Array<{ pid: number; created: number }> = [{ pid: root, created: lowerBound }];
  while (frontier.length > 0) {
    const next: Array<{ pid: number; created: number }> = [];
    for (const parent of frontier) {
      for (const row of rows) {
        if (row.ppid !== parent.pid || seen.has(row.pid) || row.pid === hostPid || row.created < parent.created) {
          continue;
        }
        seen.add(row.pid);
        found.push(row);
        next.push({ pid: row.pid, created: row.created });
      }
    }
    frontier = next;
  }
  return found;
}

/** The script that ends each listed process only while its creation time still matches; pids and times are digits only. */
export function killScript(rows: readonly ProcRow[]): string {
  const pairs = rows
    .filter((r) => Number.isSafeInteger(r.pid) && r.pid > 0 && Number.isSafeInteger(r.created) && r.created > 0)
    .map((r) => `@(${r.pid},${r.created})`);
  return `foreach ($x in @(${pairs.join(",")})) { $q = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $x[0]); `
    + "if ($q -and $q.CreationDate -and (([DateTimeOffset]$q.CreationDate).ToUnixTimeMilliseconds() -eq $x[1])) { Stop-Process -Id $x[0] -Force -ErrorAction SilentlyContinue } }";
}

/** Dependencies of the kill, replaced in tests. */
export interface TreeDeps {
  platform?: NodeJS.Platform;
  spawn?: TreeSpawn;
  /** Signal a pid or a negative group id (process.kill). */
  signal?: (pid: number, signal: NodeJS.Signals) => void;
  setTimeout?: (fn: () => void, ms: number) => unknown;
  clearTimeout?: (handle: unknown) => void;
  hostPid?: number;
}

/** Start a fixed program with no window and no shared pipes; never throws. Returns null when it could not start. */
function quiet(spawn: TreeSpawn, file: string, args: string[], stdout: boolean): ChildProcess | null {
  try {
    const p = spawn(file, args, { windowsHide: true, stdio: ["ignore", stdout ? "pipe" : "ignore", "ignore"] });
    p.on("error", () => undefined);
    return p;
  } catch {
    return null;
  }
}

/** Plain kill of the child itself: the last resort when the table cannot be read. */
function plain(child: ChildProcess): void {
  try {
    child.kill();
  } catch {
    // The child is already gone.
  }
}

/**
 * End the child and every process below it. Returns at once; on Windows the work finishes in the background after the
 * process table has been read. Stop and the timeouts call this, so none of them waits on it.
 */
export function killTree(child: ChildProcess, deps: TreeDeps = {}): void {
  const platform = deps.platform ?? process.platform;
  const pid = child.pid;
  if (typeof pid !== "number" || !Number.isInteger(pid) || pid <= 0) {
    // Never started or already gone: there is no tree to name.
    plain(child);
    return;
  }
  if (platform !== "win32") {
    // The child leads its own group (groupOptions), so one signal reaches it and everything below it, reparented or not.
    // A child that does not lead a group is never signalled by group: -pid would then name a group this extension did not make.
    if (groupLeaders.has(child)) {
      try {
        (deps.signal ?? ((p, s) => process.kill(p, s)))(-pid, "SIGKILL");
        return;
      } catch {
        // The group is already gone or the signal was refused: the plain kill below is the fallback.
      }
    }
    plain(child);
    return;
  }

  const spawn = deps.spawn ?? nodeSpawn;
  const set = deps.setTimeout ?? ((fn, ms) => setTimeout(fn, ms));
  const clear = deps.clearTimeout ?? ((h) => clearTimeout(h as ReturnType<typeof setTimeout>));
  const startedMs = spawnedAt.get(child);

  /** End the tree under the root (the live parent links) and the descendants read from the table (the orphans). */
  const finish = (descendants: ProcRow[]): void => {
    // The live-tree kill first: it is what ended the tree before, and it needs no table.
    const killer = quiet(spawn, "taskkill", ["/pid", String(pid), "/T", "/F"], false);
    if (!killer) {
      plain(child);
    } else {
      killer.on("error", () => plain(child));
      killer.unref?.();
    }
    if (descendants.length > 0) {
      // Each pid is verified against its creation time inside the script, so a pid reused since the read is skipped.
      const ender = quiet(spawn, "powershell", ["-NoProfile", "-NonInteractive", "-Command", killScript(descendants)], false);
      ender?.unref?.();
    }
  };

  let done = false;
  let out = "";
  const reader = quiet(spawn, "powershell", ["-NoProfile", "-NonInteractive", "-Command", TABLE_SCRIPT], true);
  if (!reader) {
    finish([]);
    return;
  }
  /** Run the kill once, with what was read (or nothing when the read failed or ran out of time). */
  const settle = (text: string | null): void => {
    if (done) {
      return;
    }
    done = true;
    clear(timer);
    const rows = text === null ? [] : parseProcessTable(text);
    finish(descendantsOf(pid, rows, startedMs, deps.hostPid ?? process.pid));
  };
  const timer = set(() => {
    // The table query hung: end the reader and fall back to the live-tree kill so Stop never depends on it.
    plain(reader);
    settle(null);
  }, SNAPSHOT_TIMEOUT_MS);
  reader.stdout?.on("data", (d: Buffer | string) => { out += String(d); });
  reader.on("error", () => settle(null));
  reader.on("close", () => settle(out));
}
