/*
 * The What Is Running list (running.ts builds the rows): a native quick pick that stays live while it is
 * open. The window's own work is redrawn every second, so times move; the processes on this PC are read
 * from the operating system every few seconds, one read at a time, and never while the list is closed.
 * A pick opens the screen or the menu that holds the work; the top line and the process rows only
 * refresh. Nothing here stops or starts anything: the list only shows.
 */
import { execFile } from "child_process";
import * as vscode from "vscode";

import { ProcessInfo, RunningRow, parseProcesses, processRows, summaryLine } from "../running";
import { Translate } from "../types";

/** What the list asks the extension for at each redraw. */
export interface RunningHost {
  t: Translate;
  /** The window's checks, runs and helper rows as they stand now (processes are added here). */
  rows(nowMs: number): RunningRow[];
  /** Format helpers for the process rows (same as the other rows). */
  format(nowMs: number): Parameters<typeof processRows>[1];
  /** Open a tab or run a command for a picked row. */
  open(target: NonNullable<RunningRow["open"]>): void;
}

/** How often the processes are read while the list is open; a read takes about a second. */
const PROCESS_READ_MS = 5000;

/**
 * The PowerShell that lists the tool's and the models' processes: Python processes (the tool and NLLB)
 * and Ollama's, with their start time as ISO text so no date format has to be guessed.
 */
const READ_PROCESSES = [
  "$ErrorActionPreference='SilentlyContinue';",
  "Get-CimInstance Win32_Process -Filter \"Name LIKE 'py%' OR Name LIKE 'python%' OR Name LIKE 'ollama%'\" |",
  "Where-Object { $_.CommandLine -match 'translate\\.py|ollama|nllb|ctranslate2' } |",
  "ForEach-Object { [pscustomobject]@{ pid=[int]$_.ProcessId; ppid=[int]$_.ParentProcessId; name=$_.Name;",
  "start=$(if ($_.CreationDate) { $_.CreationDate.ToString('o') } else { '' }); cmd=[string]$_.CommandLine } } |",
  "ConvertTo-Json -Compress",
].join(" ");

/** Read the processes; an empty list on any failure (the window's own rows still show). */
export function readProcesses(): Promise<ProcessInfo[]> {
  // Windows is the only target platform; elsewhere the list shows the window and the helper only.
  if (process.platform !== "win32") {
    return Promise.resolve([]);
  }
  return new Promise((resolve) => {
    execFile("powershell.exe", ["-NoProfile", "-NonInteractive", "-Command", READ_PROCESSES],
      { windowsHide: true, timeout: 15000, maxBuffer: 4 * 1024 * 1024 },
      (err, stdout) => resolve(err ? [] : parseProcesses(String(stdout || "").trim())));
  });
}

/** One quick pick entry, carrying the row it came from. */
interface Item extends vscode.QuickPickItem {
  row?: RunningRow;
}

/** Open the list; it closes on a pick or Escape and stops every timer then. */
export function showRunning(host: RunningHost, read: () => Promise<ProcessInfo[]> = readProcesses): void {
  const { t } = host;
  const pick = vscode.window.createQuickPick<Item>();
  pick.title = t("Saropa Translate: What Is Running");
  pick.placeholder = t("Everything the tool has under way now. Pick a row to open where it is shown.");
  pick.matchOnDescription = true;
  pick.matchOnDetail = true;
  let processes: ProcessInfo[] | null = null;
  let reading = false;
  let closed = false;

  /** Rebuild the items from the newest state; the active row is kept by its label. */
  const draw = () => {
    const now = Date.now();
    const own = host.rows(now);
    const procs = processes === null ? [] : processRows(processes, host.format(now));
    const all = [...own, ...procs];
    const items: Item[] = [{ label: `$(${all.some((r) => r.model) ? "pulse" : "pass"}) ${summaryLine(all, t)}`,
      detail: processes === null ? t("Reading the processes on this PC...") : undefined, alwaysShow: true }];
    const groups: [RunningRow["group"], string][] = [["window", t("This window")], ["helper", t("Background helper")],
      ["processes", t("Tool and model processes on this PC (all windows)")]];
    for (const [id, title] of groups) {
      const rows = all.filter((r) => r.group === id);
      items.push({ label: title, kind: vscode.QuickPickItemKind.Separator });
      // An empty group says so in plain words, so a gap never reads as "still loading".
      if (!rows.length) {
        items.push({ label: id === "window" ? t("No check or run in this window.")
          : id === "processes" && processes === null ? t("Reading...") : t("Nothing."), alwaysShow: true });
        continue;
      }
      items.push(...rows.map((row) => ({ label: `$(${row.icon}) ${row.label}`, description: row.description, detail: row.detail, row,
        alwaysShow: true })));
    }
    // Keep the highlighted row across redraws, or the arrow keys jump back to the top every second.
    // Fix (review): it was found again by its label, but a running row's label carries the time spent and
    // changes every second, so the highlight jumped to the top anyway. Rows are now found by their id.
    const was = pick.activeItems[0];
    const key = (i: Item | undefined) => (i?.row ? `row:${i.row.id}` : i ? `label:${i.label}` : "");
    const active = key(was);
    pick.items = items;
    const again = active ? items.find((i) => key(i) === active) : undefined;
    if (again) {
      pick.activeItems = [again];
    }
  };

  /** One process read at a time; the next waits for this one. */
  const refreshProcesses = async () => {
    if (reading || closed) {
      return;
    }
    reading = true;
    try {
      processes = await read();
    } catch {
      // An injected reader that fails lists no processes rather than leaving the list on "Reading...".
      processes = [];
    } finally {
      reading = false;
    }
    if (!closed) {
      draw();
    }
  };

  const tick = setInterval(draw, 1000);
  const procTick = setInterval(() => void refreshProcesses(), PROCESS_READ_MS);
  pick.onDidAccept(() => {
    const row = pick.selectedItems[0]?.row;
    // A row with somewhere to go opens it; the summary and process rows only refresh the list.
    if (row?.open) {
      host.open(row.open);
      pick.hide();
      return;
    }
    void refreshProcesses();
  });
  pick.onDidHide(() => {
    closed = true;
    clearInterval(tick);
    clearInterval(procTick);
    pick.dispose();
  });
  draw();
  pick.show();
  void refreshProcesses();
}
