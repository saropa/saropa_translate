/*
 * Which Git programs are running on this computer, asked before a lock file is removed. A lock a live Git holds
 * must not be deleted: that Git would then write the index while another one does. Windows does not say which
 * repository a process works in, so any Git that stays running counts.
 * No vscode import: tested with an injected list.
 */
import { execFile } from "child_process";

/** One process of the list: its id and command line. */
export type GitLister = () => Promise<number[] | null>;

/** The listing may start PowerShell, which is slow on a busy machine. */
const LIST_TIMEOUT_MS = 20_000;
/** Two looks this far apart: an editor's status read ends within it, a commit or rebase does not. */
export const STILL_RUNNING_MS = 2_000;

/**
 * Long-lived helpers that never hold index.lock: an editor keeps `cat-file` readers open for hours and
 * fsmonitor is a daemon, so counting them would refuse the removal for ever.
 */
const HARMLESS = /\b(cat-file|fsmonitor--daemon)\b/;

/** The ids of the Git processes in lines of "<id> <command line>" that could hold a lock. */
export function parseProcessList(text: string): number[] {
  const out: number[] = [];
  for (const line of text.split(/\r?\n/)) {
    const match = /^\s*(\d+)\s+(.*)$/.exec(line);
    if (!match || HARMLESS.test(match[2])) {
      continue;
    }
    // The program is the first word, quoted or not; only git itself, not git-credential-manager or gitk.
    const program = /^"([^"]*)"|^(\S+)/.exec(match[2]);
    const name = (program?.[1] ?? program?.[2] ?? "").split(/[\\/]/).pop() ?? "";
    // Windows may give a process with no readable command line (another user's): that one is counted below.
    if (/^git(\.exe)?$/i.test(name) || !match[2].trim()) {
      out.push(Number(match[1]));
    }
  }
  return out;
}

/** The real listing: PowerShell on Windows, ps elsewhere. null when it cannot be read. */
const systemLister: GitLister = () => new Promise((resolve) => {
  const windows = process.platform === "win32";
  const file = windows ? "powershell.exe" : "ps";
  // Windows filters by image name itself; the path has spaces, so it is quoted to read as one word.
  const args = windows
    ? ["-NoProfile", "-NonInteractive", "-Command",
      "Get-CimInstance Win32_Process -Filter \"Name='git.exe'\" | ForEach-Object { \"$($_.ProcessId) \" + $(if ($_.CommandLine) { $_.CommandLine } else { 'git.exe' }) }"]
    : ["-A", "-o", "pid=,args="];
  try {
    execFile(file, args, { windowsHide: true, timeout: LIST_TIMEOUT_MS, maxBuffer: 16 * 1024 * 1024, encoding: "utf8" },
      (error, stdout) => resolve(error ? null : parseProcessList(stdout)));
  } catch {
    resolve(null);
  }
});

let lister: GitLister = systemLister;
let waitMs = STILL_RUNNING_MS;

/** Replace the listing (tests); null restores the real one. */
export function setGitLister(next: GitLister | null, wait = next ? 0 : STILL_RUNNING_MS): void {
  lister = next ?? systemLister;
  waitMs = wait;
}

/** The Git processes running now and still running a moment later; null when the computer could not be asked. */
export async function runningGit(): Promise<number[] | null> {
  const first = await lister();
  if (!first || !first.length) {
    return first;
  }
  await new Promise((resolve) => setTimeout(resolve, waitMs));
  const second = await lister();
  return second && second.filter((id) => first.includes(id));
}
