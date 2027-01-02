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
 * The process table is read from the first Windows source that answers, in this order: PowerShell; a Windows Script Host
 * script run by cscript (ships with current Windows, needs neither PowerShell nor wmic); wmic (removed on newer Windows 11
 * builds, so it is the last table source). If no source answers, only the live tree is ended and the caller is told
 * (onDegraded) so it can say so in plain words.
 *
 * No vscode import. Spawn and platform are injectable so every path has a test with fake process-table data.
 */
import { ChildProcess, SpawnOptions, spawn as nodeSpawn } from "child_process";
import * as fs from "fs";
import * as path from "path";

import { safeHandler } from "./errorReport";
import { tempDir } from "./rootProbe";

/** The spawn function shape (child_process.spawn, or a test double). */
export type TreeSpawn = (file: string, args: string[], options: SpawnOptions) => ChildProcess;

/** One row of the process table: the process, its recorded parent, and when it was created (ms since 1970). */
export interface ProcRow {
  pid: number;
  ppid: number;
  created: number;
}

/** Longest the PowerShell table query may take before the next source is tried. */
export const SNAPSHOT_TIMEOUT_MS = 8000;
/**
 * Longest the wmic table query (and its re-check before the kill) may take. Shorter than PowerShell's: wmic starts
 * fast when it exists, and the sources run one after the other, so the live-tree kill must not wait long for it.
 */
export const WMIC_TIMEOUT_MS = 4000;
/** Longest the Windows Script Host table query (and its re-check before the kill) may take; cscript starts in well under a second. */
export const WSH_TIMEOUT_MS = 5000;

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

/**
 * The Windows Script Host (JScript) script that prints the process table as csv with the same header and CIM creation
 * text wmic prints, so parseWmicTable reads both. Fixed text, no input. Rows with no creation time (system rows) are
 * skipped here, as the PowerShell source does. This is the only place the script text lives.
 */
const WSH_SCRIPT = "WScript.Echo(\"ProcessId,ParentProcessId,CreationDate\");"
  + "var s=GetObject(\"winmgmts:\\\\\\\\.\\\\root\\\\cimv2\");"
  + "var e=new Enumerator(s.ExecQuery(\"SELECT ProcessId,ParentProcessId,CreationDate FROM Win32_Process\"));"
  + "for(;!e.atEnd();e.moveNext()){var p=e.item();if(p.CreationDate){WScript.Echo(p.ProcessId+\",\"+p.ParentProcessId+\",\"+p.CreationDate);}}";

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
 * Read the wmic table (`wmic process get ProcessId,ParentProcessId,CreationDate /format:csv`), or the Windows Script
 * Host table (same header names and CIM time text), into rows. The csv header
 * names the columns (their order is not fixed), and CreationDate is the CIM text yyyymmddHHMMSS.ffffff+UUU (UUU is the
 * UTC offset in minutes) which is converted to ms since 1970 with the same millisecond floor the PowerShell source uses.
 * Anything unreadable is skipped; an unreadable table is empty and the caller falls back.
 */
export function parseWmicTable(text: string): ProcRow[] {
  // wmic pads its piped output with NULs or stray carriage returns depending on the console code page.
  // eslint-disable-next-line no-control-regex -- the NULs of that padding are what is removed
  const lines = text.replace(/\u0000/g, "").split(/\r*\n/).map((l) => l.trim()).filter((l) => l.length > 0);
  const header = (lines.shift() ?? "").split(",").map((h) => h.trim().toLowerCase());
  const iPid = header.indexOf("processid");
  const iPpid = header.indexOf("parentprocessid");
  const iCreated = header.indexOf("creationdate");
  if (iPid < 0 || iPpid < 0 || iCreated < 0) {
    return [];
  }
  const rows: ProcRow[] = [];
  for (const line of lines) {
    const cells = line.split(",");
    const m = /^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})\.(\d{6})([+-])(\d{3})$/.exec((cells[iCreated] ?? "").trim());
    const pid = Number((cells[iPid] ?? "").trim());
    const ppid = Number((cells[iPpid] ?? "").trim());
    // A system row with no creation time cannot be ordered against its parent, so it is never a descendant.
    if (!m || !Number.isInteger(pid) || !Number.isInteger(ppid) || (cells[iPid] ?? "").trim() === "" || (cells[iPpid] ?? "").trim() === "") {
      continue;
    }
    const offsetMin = (m[8] === "-" ? -1 : 1) * Number(m[9]);
    // The recorded time is local time at that offset; subtracting the offset gives UTC.
    const created = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5]), Number(m[6]))
      - offsetMin * 60000 + Math.floor(Number(m[7]) / 1000);
    rows.push({ pid, ppid, created });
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

/** A Windows source for the process table: the program, its fixed arguments, its time limit and its reader. */
interface TableSource {
  name: "powershell" | "wsh" | "wmic";
  file: string;
  args: string[];
  /** When set, the text is written to a temp file whose path is appended to args (cscript runs files, not inline text). */
  scriptText?: string;
  timeoutMs: number;
  parse: (text: string) => ProcRow[];
}

/** The sources in the order they are tried. Fixed text only; nothing here takes input. */
const SOURCES: readonly TableSource[] = [
  { name: "powershell", file: "powershell", args: ["-NoProfile", "-NonInteractive", "-Command", TABLE_SCRIPT], timeoutMs: SNAPSHOT_TIMEOUT_MS, parse: parseProcessTable },
  { name: "wsh", file: "cscript", args: ["//nologo", "//E:jscript"], scriptText: WSH_SCRIPT, timeoutMs: WSH_TIMEOUT_MS, parse: parseWmicTable },
  { name: "wmic", file: "wmic", args: ["process", "get", "ProcessId,ParentProcessId,CreationDate", "/format:csv"], timeoutMs: WMIC_TIMEOUT_MS, parse: parseWmicTable },
];

/** Which source answered, or none when every source failed (only the live tree is then ended). */
export type TableSourceName = TableSource["name"] | "none";

/** Dependencies of the kill, replaced in tests. */
export interface TreeDeps {
  platform?: NodeJS.Platform;
  spawn?: TreeSpawn;
  /** Signal a pid or a negative group id (process.kill). */
  signal?: (pid: number, signal: NodeJS.Signals) => void;
  setTimeout?: (fn: () => void, ms: number) => unknown;
  clearTimeout?: (handle: unknown) => void;
  hostPid?: number;
  /**
   * Called once when no source could read the process table, so only the live tree was ended and orphans may remain.
   * The caller words it where it already reports kill outcomes.
   */
  onDegraded?: (source: "none") => void;
  /** Temp script file handling (cscript needs a file); replaced in tests. Write returns the path, or null on failure. */
  tempScript?: { write: (text: string) => string | null; remove: (file: string) => void };
}

/** Real temp script handling: a private folder under the temp folder (tempDir) holding one .js file; both are removed afterwards. */
const realTempScript = {
  write(text: string): string | null {
    try {
      // tempDir() is under the data root once known (never the system drive); it falls back to os.tmpdir() only
      // before the root is set, so the throwaway script no longer lands on C: after start-up.
      const dir = fs.mkdtempSync(path.join(tempDir(), "saropa-ptree-"));
      const file = path.join(dir, "table.js");
      fs.writeFileSync(file, text, "utf8");
      return file;
    } catch {
      // No writable temp folder: the source counts as failed and the next one is tried.
      return null;
    }
  },
  remove(file: string): void {
    try {
      fs.rmSync(path.dirname(file), { recursive: true, force: true });
    } catch {
      // Left behind in the temp folder at worst; never blocks the kill.
    }
  },
};

/** Start a fixed program with no window and no shared pipes; never throws. Returns null when it could not start. */
function quiet(spawn: TreeSpawn, file: string, args: string[], stdout: boolean): ChildProcess | null {
  try {
    const p = spawn(file, args, { windowsHide: true, stdio: ["ignore", stdout ? "pipe" : "ignore", "ignore"] });
    // The listener only has to exist (an unhandled error event on a child is an uncaught exception): the failure to start is
    // seen by the caller through the missing exit, and the kill falls back to the plain kill. It is logged, never shown.
    p.on("error", safeHandler("process tree helper error", (err: Error) => {
      console.warn(`[saropa-translate] process tree helper ${file} could not run: ${err.message}`);
    }, { quiet: true, severity: "warning" }));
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
  const hostPid = deps.hostPid ?? process.pid;
  const temp = deps.tempScript ?? realTempScript;

  /**
   * Read the table from one source. Calls back once with the rows, or null when the program could not start, failed,
   * printed nothing readable or ran past its limit (then it is ended), so the next source can be tried.
   */
  const readTable = (source: TableSource, cb: (rows: ProcRow[] | null) => void): void => {
    let done = false;
    let out = "";
    // A script source runs from a temp file that is removed as soon as the read ends, whatever the outcome.
    let scriptFile: string | null = null;
    if (source.scriptText !== undefined) {
      scriptFile = temp.write(source.scriptText);
      if (scriptFile === null) {
        cb(null);
        return;
      }
    }
    const dropScript = (): void => {
      if (scriptFile !== null) {
        temp.remove(scriptFile);
        scriptFile = null;
      }
    };
    const reader = quiet(spawn, source.file, scriptFile === null ? source.args : [...source.args, scriptFile], true);
    if (!reader) {
      dropScript();
      cb(null);
      return;
    }
    const settle = (text: string | null): void => {
      if (done) {
        return;
      }
      done = true;
      clear(timer);
      dropScript();
      const rows = text === null ? [] : source.parse(text);
      // An empty table is a failed read (a live table always lists this process at least).
      cb(rows.length > 0 ? rows : null);
    };
    // Every listener below is trapped; a throw while reading or parsing the table must still end the process, so the failure
    // handler kills the child itself (the same fallback as a table that could not be read).
    const trap = { quiet: true, severity: "warning" as const, onError: () => plain(child) };
    const timer = set(safeHandler("process tree table timeout", () => {
      // The query hung: end the reader so Stop never depends on it.
      plain(reader);
      settle(null);
    }, trap), source.timeoutMs);
    reader.stdout?.on("data", safeHandler("process tree table output", (d: Buffer | string) => { out += String(d); }, trap));
    reader.on("error", safeHandler("process tree table error", () => settle(null), trap));
    reader.on("close", safeHandler("process tree table close", () => settle(out), trap));
  };

  /** End the tree under the root (the live parent links) and the descendants read from the table (the orphans). */
  const finish = (descendants: ProcRow[], via: TableSourceName): void => {
    // The live-tree kill first: it is what ended the tree before, and it needs no table.
    const killer = quiet(spawn, "taskkill", ["/pid", String(pid), "/T", "/F"], false);
    if (!killer) {
      plain(child);
    } else {
      // taskkill could not run: the plain kill is the fallback (plain never throws; the trap covers the listener itself).
      killer.on("error", safeHandler("process tree taskkill error", () => plain(child), { quiet: true, severity: "warning" }));
      killer.unref?.();
    }
    if (via === "none") {
      // No source answered: orphans may remain. Tell the caller so it can say so in plain words.
      try {
        deps.onDegraded?.("none");
      } catch {
        // A reporting failure must never stop the kill.
      }
      return;
    }
    if (descendants.length === 0) {
      return;
    }
    if (via === "powershell") {
      // Each pid is verified against its creation time inside the script, so a pid reused since the read is skipped.
      const ender = quiet(spawn, "powershell", ["-NoProfile", "-NonInteractive", "-Command", killScript(descendants)], false);
      ender?.unref?.();
      return;
    }
    // Script or wmic path: no PowerShell to verify inside, so the table is read again from the same source and only rows
    // whose pid AND creation time are unchanged are ended (a pid reused since the first read has a new creation time and
    // is skipped). A failed re-read ends nothing extra: guessing would risk an unrelated process.
    const source = SOURCES.find((x) => x.name === via) as TableSource;
    readTable(source, (again) => {
      const still = (again ?? []).filter((r) => descendants.some((d) => d.pid === r.pid && d.created === r.created) && r.pid !== hostPid && r.pid !== pid);
      if (still.length === 0) {
        return;
      }
      // taskkill takes repeated /pid; no /T, since the whole descendant set is already named.
      const args = still.flatMap((r) => ["/pid", String(r.pid)]).concat(["/F"]);
      quiet(spawn, "taskkill", args, false)?.unref?.();
    });
  };

  /** Try the sources in order; the first that answers decides, and none answering falls back to the live-tree kill. */
  const attempt = (index: number): void => {
    if (index >= SOURCES.length) {
      finish([], "none");
      return;
    }
    const source = SOURCES[index];
    readTable(source, (rows) => {
      if (rows === null) {
        attempt(index + 1);
        return;
      }
      finish(descendantsOf(pid, rows, startedMs, hostPid), source.name);
    });
  };
  attempt(0);
}
