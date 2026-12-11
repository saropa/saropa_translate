/*
 * Check logging into Saropa Log Capture, through its public API (saropa-log-capture EXTENSION_API.md, API
 * version 3): the lines the checks log (start, each command, how it ended, errors) are also written with
 * `writeLine()`, so a slow check can be watched live in Capture's viewer. With nothing being captured,
 * Capture opens its own session for them (version 3), which is why older versions are not used.
 *
 * Owner report 2026-12-10: "no logging while the Review check appeared hung".
 *
 * A soft integration: no extension dependency. Without Capture, or when it fails, every call does nothing.
 * Nothing here is awaited by a check, and nothing throws.
 * No vscode import: the extension hands in the lookup of Capture's extension.
 */
import { redact } from "../logFile";

/** The tag at the start of every line, and the category: both can be filtered on in Capture's viewer. */
export const CAPTURE_TAG = "saropa-translate";
/** Most lines held while Capture is still activating; older ones are dropped first. */
export const MAX_QUEUED = 200;

/** The members of Capture's API used here (its guide, section 4.6). */
export interface CaptureWriter {
  apiVersion: number;
  writeLine(text: string, options?: { category?: string; timestamp?: Date }): unknown;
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
}

/** Capture's API when it can open a session for an extension's lines (version 3 or later), else null. */
export function usableWriter(exports: unknown): CaptureWriter | null {
  const api = exports as Partial<CaptureWriter> | null | undefined;
  return api && typeof api.apiVersion === "number" && api.apiVersion >= 3
    && typeof api.writeLine === "function" && typeof api.getSessionInfo === "function" ? api as CaptureWriter : null;
}

export class CaptureLog {
  private api: CaptureWriter | null = null;
  /** The one attempt to reach Capture; kept after a failure so it is not repeated for every line. */
  private connecting: Promise<void> | null = null;
  /** Lines written before Capture answered, with the time each happened. */
  private queue: { line: string; at: Date }[] = [];
  /** The log file the newest line went to, kept for opening it after Capture's session stopped. */
  private lastFile: unknown;

  constructor(private readonly deps: CaptureLogDeps) {}

  /** Send one line to Capture. Returns at once and never throws: logging must not slow or fail a check. */
  write(line: string): void {
    try {
      // Not installed: nothing is queued. Not allowed: the open folder must not be written.
      if (!this.deps.extension() || !this.deps.allowed()) {
        return;
      }
      const entry = { line, at: this.deps.now() };
      if (this.api) {
        this.send(entry);
        return;
      }
      this.queue.push(entry);
      // An activation that never ends must not grow the queue without limit.
      if (this.queue.length > MAX_QUEUED) {
        this.queue.shift();
      }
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
          const api = usableWriter(ext.isActive ? ext.exports : await ext.activate());
          const waiting = this.queue;
          this.queue = [];
          // An older Capture is left alone, and the waiting lines are dropped.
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
    void this.connect();
  }

  /** The captured log's file (a vscode.Uri), or undefined when Capture has none yet. */
  logFile(): unknown {
    try {
      return this.api?.getSessionInfo()?.fileUri ?? this.lastFile;
    } catch {
      return this.lastFile;
    }
  }

  private send(entry: { line: string; at: Date }): void {
    try {
      // Redacted here too: this log lies in the project folder and may be shared.
      this.api?.writeLine(`[${CAPTURE_TAG}] ${redact(entry.line, process.env)}`, { category: CAPTURE_TAG, timestamp: entry.at });
      this.lastFile = this.api?.getSessionInfo()?.fileUri ?? this.lastFile;
    } catch {
      // The API promises not to throw; if it does, the line is lost and nothing else.
    }
  }
}
