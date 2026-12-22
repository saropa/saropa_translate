/*
 * The Saropa processes on this PC (the tool, Ollama and NLLB), for Activity's "Also on this PC" fold (Activity plan
 * section 3, item 6). It took the reader over from the What Is Running list, which Activity replaced. Read-only: it
 * lists, it never stops or starts anything.
 */
import { execFile } from "child_process";

import { reportError, t } from "../errorReport";
import { ProcessInfo, parseProcesses } from "../running";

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
      (err, stdout, stderr) => {
        if (err) {
          // The list stays empty (the window's own rows still show); the log says why the machine's list is missing.
          reportError("process list", err, { severity: "warning", command: "powershell.exe Get-CimInstance", stderrTail: String(stderr || "").slice(-1000),
            what: t("The list of running programs could not be read."), todo: t("Try Refresh; open [the log](log:last) if it keeps failing.") });
          resolve([]);
          return;
        }
        try {
          resolve(parseProcesses(String(stdout || "").trim()));
        } catch (parseErr) {
          // PowerShell printed something that is not the expected JSON (a profile banner, a policy message).
          reportError("process list parse", parseErr, { severity: "warning", stderrTail: String(stdout || "").slice(0, 500),
            what: t("The list of running programs could not be read."), todo: t("Open [the log](log:last) to see what it printed.") });
          resolve([]);
        }
      });
  });
}

