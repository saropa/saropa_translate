/*
 * The machine's process list (services/processes.ts readProcesses): a failed or unreadable PowerShell answer must
 * give an empty list AND be reported (log entry plus warning), never swallowed. Pins the reportError calls that
 * replaced a silent catch: without them "Also on this PC" would be empty with no trace of why.
 */
import * as assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import { configureErrorReporting, resetErrorReporting } from "../../src/errorReport";
import { readProcesses } from "../../src/services/processes";

type ExecCb = (err: Error | null, stdout: string, stderr: string) => void;

describe("readProcesses reports a failed or unreadable list", () => {
  // The real module object (the import wrapper has getters only), so the reader's own call is the one replaced.
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const cp = require("child_process") as { execFile: unknown };
  const realExec = cp.execFile;
  const platform = Object.getOwnPropertyDescriptor(process, "platform")!;
  let channel: string[];
  let toasts: { severity: string; text: string }[];
  let undo: () => void;

  /** Make the next PowerShell call answer as given; the real one is never started. */
  function answer(err: Error | null, stdout: string, stderr = ""): void {
    cp.execFile = (_file: string, _args: string[], _opts: unknown, cb: ExecCb) => { cb(err, stdout, stderr); return {}; };
  }

  beforeEach(() => {
    // The reader is Windows-only; pretend to be Windows so the test is the same on any machine.
    Object.defineProperty(process, "platform", { value: "win32" });
    channel = [];
    toasts = [];
    undo = configureErrorReporting({
      t: (m, a) => m.replace(/\{(\w+)\}/g, (_x, k) => String(a?.[k] ?? "")),
      channel: (entry) => { channel.push(entry); },
      logFile: null,
      toast: (severity, text) => { toasts.push({ severity, text }); return Promise.resolve(undefined); },
      showOutput: () => undefined, openLog: () => undefined,
    });
  });

  afterEach(() => {
    cp.execFile = realExec;
    Object.defineProperty(process, "platform", platform);
    undo();
    resetErrorReporting();
  });

  it("a failed PowerShell call gives an empty list and one warning with the stderr tail", async () => {
    answer(new Error("spawn powershell.exe ENOENT"), "", "access denied");
    assert.deepEqual(await readProcesses(), []);
    assert.equal(channel.length, 1);
    // The log entry names the context and keeps the child's stderr for the person who opens the log.
    assert.match(channel[0], /process list/);
    assert.match(channel[0], /access denied/);
    assert.equal(toasts.length, 1);
    assert.equal(toasts[0].severity, "warning");
    assert.match(toasts[0].text, /list of running programs could not be read/);
  });

  it("an answer that cannot be parsed gives an empty list and its own report", async () => {
    // A null row passes the JSON step but breaks the row reader: the parse-failure branch, not the failed-call one.
    answer(null, "[null]");
    assert.deepEqual(await readProcesses(), []);
    assert.equal(channel.length, 1);
    assert.match(channel[0], /process list parse/);
    assert.equal(toasts[0].severity, "warning");
  });

  it("a good answer reports nothing", async () => {
    answer(null, JSON.stringify([{ pid: 4, ppid: 1, name: "python.exe", start: "", cmd: "python translate.py" }]));
    const list = await readProcesses();
    assert.equal(list.length, 1);
    assert.equal(list[0].pid, 4);
    assert.equal(channel.length, 0);
    assert.equal(toasts.length, 0);
  });
});
