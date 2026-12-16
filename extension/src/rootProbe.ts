/*
 * The real machine reads behind paths.ts dataRoot(): Windows drives, the saved OLLAMA_MODELS value and the
 * temp folder the extension's own short-lived files use. Kept apart from paths.ts, which stays pure so its tests
 * need no drive. Answers are cached: dataRoot() is called on every screen draw and each read starts a program.
 */
import { execFileSync } from "child_process";
import * as fs from "fs";
import * as os from "os";
import { RootProbe, tempFolder } from "./paths";

/** How long a program may run for one read (a stuck one must not freeze the window). */
const READ_TIMEOUT_MS = 5000;
/** How long an answer is reused: the saved variable can change while the window is open. */
const CACHE_MS = 60_000;

let cachedModels: { at: number; value: string | null } | null = null;

/** OLLAMA_MODELS as saved in the registry (user, then machine), cached for CACHE_MS; null when not set. */
function savedOllamaModels(): string | null {
  const now = Date.now();
  if (cachedModels && now - cachedModels.at < CACHE_MS) {
    return cachedModels.value;
  }
  let value: string | null = null;
  for (const key of ["HKCU\\Environment", "HKLM\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment"]) {
    try {
      const text = execFileSync("reg.exe", ["query", key, "/v", "OLLAMA_MODELS"],
        { encoding: "utf8", timeout: READ_TIMEOUT_MS, windowsHide: true });
      const m = /OLLAMA_MODELS\s+REG_(?:EXPAND_)?SZ\s+(.+)/i.exec(text);
      if (m && m[1].trim()) {
        value = m[1].trim();
        break;
      }
    } catch {
      // Not set in this scope (reg exits non-zero), or unreadable: try the next scope.
    }
  }
  cachedModels = { at: now, value };
  return value;
}

/** The production probe for a checkout (null when none is known). */
export function realProbe(checkout: string | null): RootProbe {
  return {
    windows: process.platform === "win32",
    checkout,
    savedOllamaModels,
    driveExists: (drive) => fs.existsSync(drive + "\\"),
  };
}

/** The folder the extension keeps short-lived files in; the system temp folder until the data root is known. */
let tempRoot: string | null = null;

/** Called with the data root at start and whenever it can change, so every later temp file lands under it. */
export function setTempRoot(data: string): void {
  tempRoot = tempFolder(data);
}

/** The folder for a short-lived file; created on demand. Falls back to the system temp only before setTempRoot ran. */
export function tempDir(): string {
  if (!tempRoot) {
    return os.tmpdir();
  }
  // A folder that cannot be made is not fatal here: the caller's own write then fails with its own message.
  try {
    fs.mkdirSync(tempRoot, { recursive: true });
  } catch {
    return os.tmpdir();
  }
  return tempRoot;
}
