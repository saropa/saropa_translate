/*
 * Check logging into Saropa Log Capture, through its public API (saropa-log-capture EXTENSION_API.md, API
 * version 3): the lines the checks log (start, each command, how it ended, errors) are also written with
 * `writeLine()`, so a slow check can be watched live in Capture's viewer. With nothing being captured,
 * Capture opens its own session for them (version 3), which is why older versions are not used.
 *
 * How Capture's viewer reads them: the leading `[saropa-translate]` becomes a message tag chip and the
 * category a filter value; the level comes from the text alone ("Error:", "Warning:"); a check's start
 * and end are also markers; a Python traceback line carries its file and line, which become a link.
 *
 * Owner report 2026-12-10: "no logging while the Review check appeared hung".
 *
 * A soft integration: no extension dependency. Without Capture, or when it fails, every call does nothing.
 * Nothing here is awaited by a check, and nothing throws.
 * No vscode import: the extension hands in the lookup of Capture's extension.
 */
import { safe, t } from "../errorReport";
import { redact } from "../logFile";

/** The tag at the start of every line, and the category: both can be filtered on in Capture's viewer. */
export const CAPTURE_TAG = "saropa-translate";
/** Most lines held while Capture is still activating; older ones are dropped first. */
export const MAX_QUEUED = 200;

/** The first Capture release with API version 3, named when an older one is installed. */
export const MIN_CAPTURE_RELEASE = "9.11.0";
/**
 * A Python traceback frame: `File "<full path of x.py>", line 12`. Capture does not link this shape from the text.
 * The example holds no drive letter on purpose: this comment ships in the compiled file, and the packaging
 * check refuses a drive path there.
 */
const TRACEBACK_FRAME = /File "((?:[A-Za-z]:[\\/]|\/)[^"]+)", line (\d+)/;

/** One thing waiting to be sent: a log line or a marker, with the time it happened. */
interface Entry {
  text: string;
  marker: boolean;
  at: Date;
}

/** The members of Capture's API used here (its guide, section 4.6). */
export interface CaptureWriter {
  apiVersion: number;
  writeLine(text: string, options?: { category?: string; timestamp?: Date; sourcePath?: string; sourceLine?: number }): unknown;
  insertMarker(text?: string): unknown;
  getSessionInfo(): { fileUri?: unknown } | undefined;
}

/** The part of a VS Code extension object used here. */
export interface CaptureExtension {
  isActive: boolean;
  exports: unknown;
  activate(): PromiseLike<unknown>;
}

/** What the writer needs from the extension. */
export interface CaptureLogDeps {
  /** Capture's extension, or undefined when it is not installed. */
  extension(): CaptureExtension | undefined;
  /** False when lines must not be written: Capture writes into the open folder, which may be read-only. */
  allowed(): boolean;
  now(): Date;
  /** Told when Capture's log becomes reachable or goes away (the Open Captured Log command follows it). */
  available(on: boolean): void;
  /** A line for the extension's own log (why nothing is sent to an older Capture). */
  note(line: string): void;
}

/** Capture's API when it can open a session for an extension's lines (version 3 or later), else null. */
export function usableWriter(exports: unknown): CaptureWriter | null {
  const api = exports as Partial<CaptureWriter> | null | undefined;
  return api && typeof api.apiVersion === "number" && api.apiVersion >= 3
    && typeof api.writeLine === "function" && typeof api.insertMarker === "function"
    && typeof api.getSessionInfo === "function" ? api as CaptureWriter : null;
}

export class CaptureLog {
  private api: CaptureWriter | null = null;
  /** The one attempt to reach Capture; kept after a failure so it is not repeated for every line. */
  private connecting: Promise<void> | null = null;
  /** What was written before Capture answered. */
  private queue: Entry[] = [];
  /** The log file the newest line went to, kept for opening it after Capture's session stopped. */
  private lastFile: unknown;

  constructor(private readonly deps: CaptureLogDeps) {}

  /** Send one line to Capture. Returns at once and never throws: logging must not slow or fail a check. */
  write(line: string): void {
    this.add(line, false);
  }

  /** Put a marker (a separator Capture's viewer shows) in the log; same rules as write(). */
  mark(text: string): void {
    this.add(text, true);
  }

  private add(text: string, marker: boolean): void {
    try {
      // Not installed: nothing is queued. Not allowed: the open folder must not be written.
      if (!this.deps.extension() || !this.deps.allowed()) {
        return;
      }
      const entry = { text, marker, at: this.deps.now() };
      if (this.api) {
        this.send(entry);
        return;
      }
      this.queue.push(entry);
      // An activation that never ends must not grow the queue without limit.
      if (this.queue.length > MAX_QUEUED) {
        this.queue.shift();
      }
      // connect never rejects (its own try); the void only marks that the send waits for it.
      void this.connect();
    } catch {
      // Logging is extra: any fault here is ignored.
    }
  }

  /** Reach Capture once (activating it if needed), then send what waited. Never rejects. */
  connect(): Promise<void> {
    if (!this.connecting) {
      const ext = this.deps.extension();
      if (!ext) {
        return Promise.resolve();
      }
      this.connecting = (async () => {
        try {
          // Not named `exports`: that would hide the compiled module's own, and its constants would read as undefined.
          const offered = ext.isActive ? ext.exports : await ext.activate();
          const api = usableWriter(offered);
          const waiting = this.queue;
          this.queue = [];
          const version = (offered as { apiVersion?: unknown } | null | undefined)?.apiVersion;
          // An older Capture gets no lines (it drops them outside a debug session); the own log says why.
          if (!api && typeof version === "number" && version < 3) {
            this.deps.note(`Saropa Log Capture offers API version ${version}: check lines are sent from release ${MIN_CAPTURE_RELEASE} on. `
              + "Update it in the Extensions view to see them there.");
          }
          if (api) {
            this.api = api;
            this.deps.available(true);
            waiting.forEach((entry) => this.send(entry));
          }
        } catch {
          // Capture failed to start: no warning, the extension's own logs are unchanged.
          this.queue = [];
        }
      })();
    }
    return this.connecting;
  }

  /** Extensions were installed, removed or updated: forget the old API and look again. */
  extensionsChanged(): void {
    // A connection that works and whose extension is still there stays.
    if (this.api && this.deps.extension()) {
      return;
    }
    this.api = null;
    this.connecting = null;
    this.queue = [];
    this.lastFile = undefined;
    this.deps.available(false);
    void safe("capture log reconnect", () => this.connect(), { quiet: true, severity: "warning",
      what: t("Saropa Log Capture could not be reconnected.") });
  }

  /** The captured log's file (a vscode.Uri), or undefined when Capture has none yet. */
  logFile(): unknown {
    try {
      return this.api?.getSessionInfo()?.fileUri ?? this.lastFile;
    } catch {
      return this.lastFile;
    }
  }

  private send(entry: Entry): void {
    try {
      // Redacted here too: this log lies in the project folder and may be shared.
      const text = redact(entry.text, process.env);
      if (entry.marker) {
        // Capture stamps a marker with its own time and takes no category.
        this.api?.insertMarker(`${CAPTURE_TAG}: ${text}`);
      } else {
        const frame = TRACEBACK_FRAME.exec(text);
        this.api?.writeLine(`[${CAPTURE_TAG}] ${text}`, { category: CAPTURE_TAG, timestamp: entry.at,
          ...(frame ? { sourcePath: frame[1], sourceLine: Number(frame[2]) } : {}) });
      }
      this.lastFile = this.api?.getSessionInfo()?.fileUri ?? this.lastFile;
    } catch {
      // The API promises not to throw; if it does, the line is lost and nothing else.
    }
  }
}
