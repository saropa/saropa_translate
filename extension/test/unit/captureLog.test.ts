/*
 * Check lines sent to Saropa Log Capture (siblings/captureLog.ts): queued while it activates, nothing
 * without it, nothing thrown when it fails, secrets removed.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { CaptureExtension, CaptureLog, MAX_QUEUED, usableWriter } from "../../src/siblings/captureLog";
import { flush } from "./fakeChild";

/** A Capture API that records what is written to it. */
function fakeApi(apiVersion = 3) {
  const lines: { text: string; category?: string; source?: string }[] = [];
  return { lines, apiVersion,
    writeLine(text: string, o?: { category?: string; sourcePath?: string; sourceLine?: number }) {
      lines.push({ text, category: o?.category, ...(o?.sourcePath ? { source: `${o.sourcePath}:${o.sourceLine}` } : {}) });
      return "written";
    },
    insertMarker(text?: string) { lines.push({ text: `MARKER ${text}` }); return "m1"; },
    getSessionInfo: () => (lines.length ? { fileUri: "the.log" } : undefined) };
}

/** A writer over a fake extension; `ext` can be swapped to act as an install or removal. */
function make(ext: CaptureExtension | undefined, allowed = true) {
  const state = { ext, available: [] as boolean[], notes: [] as string[] };
  const log = new CaptureLog({ extension: () => state.ext, allowed: () => allowed, now: () => new Date(0),
    available: (on) => state.available.push(on), note: (line) => state.notes.push(line) });
  return { log, state };
}

describe("Saropa Log Capture lines", () => {
  it("lines written while Capture activates are sent in order, tagged, with secrets removed", async () => {
    const api = fakeApi();
    const { log, state } = make({ isActive: false, exports: undefined, activate: () => Promise.resolve(api) });
    log.write("one");
    log.write("token=abcdefgh12345678");
    await flush();
    log.write("three");
    assert.deepEqual(api.lines.map((l) => l.text),
      ["[saropa-translate] one", "[saropa-translate] token=[removed]", "[saropa-translate] three"]);
    assert.equal(api.lines[0].category, "saropa-translate");
    assert.deepEqual(state.available, [true]);
    assert.equal(log.logFile(), "the.log");
  });

  it("not installed, not allowed, an old version or a failed start: nothing written, nothing thrown", async () => {
    const api = fakeApi();
    make(undefined).log.write("x");
    make({ isActive: true, exports: api, activate: () => Promise.resolve(api) }, false).log.write("x");
    const old = fakeApi(2);
    const older = make({ isActive: true, exports: old, activate: () => Promise.resolve(old) });
    older.log.write("x");
    const broken = make({ isActive: false, exports: undefined, activate: () => Promise.reject(new Error("no")) });
    broken.log.write("x");
    await flush();
    assert.equal(api.lines.length + old.lines.length, 0);
    assert.deepEqual(older.state.available.concat(broken.state.available), []);
    // Only the old version is explained, in the extension's own log.
    assert.equal(older.state.notes.length, 1);
    assert.ok(older.state.notes[0].includes("9.11.0"));
    assert.deepEqual(broken.state.notes, []);
    assert.equal(broken.log.logFile(), undefined);
  });

  it("markers keep their place among the lines, and a traceback line carries its source", async () => {
    const api = fakeApi();
    const { log } = make({ isActive: false, exports: undefined, activate: () => Promise.resolve(api) });
    log.mark("check review started");
    log.write('check review: levels list stderr:   File "C:\\a b\\x.py", line 12, in main');
    await flush();
    assert.equal(api.lines[0].text, "MARKER saropa-translate: check review started");
    assert.equal(api.lines[1].source, "C:\\a b\\x.py:12");
  });

  it("an API that throws is ignored", async () => {
    const boom = () => { throw new Error("boom"); };
    const api = { apiVersion: 3, writeLine: boom, insertMarker: boom, getSessionInfo: boom };
    const { log } = make({ isActive: true, exports: api, activate: () => Promise.resolve(api) });
    log.write("x");
    await flush();
    log.write("y");
    log.mark("z");
    assert.equal(log.logFile(), undefined);
  });

  it("the queue is limited, and removing Capture hides the command", async () => {
    const api = fakeApi();
    let start!: (v: unknown) => void;
    const { log, state } = make({ isActive: false, exports: undefined,
      activate: () => new Promise((resolve) => { start = resolve; }) });
    for (let i = 0; i < MAX_QUEUED + 5; i += 1) {
      log.write(`n${i}`);
    }
    start(api);
    await flush();
    assert.equal(api.lines.length, MAX_QUEUED);
    assert.equal(api.lines[0].text, "[saropa-translate] n5");
    state.ext = undefined;
    log.extensionsChanged();
    assert.deepEqual(state.available, [true, false]);
    assert.equal(log.logFile(), undefined);
  });

  it("only version 3 or later with the members used", () => {
    assert.equal(usableWriter(undefined), null);
    assert.equal(usableWriter(fakeApi(2)), null);
    assert.equal(usableWriter({ apiVersion: 3 }), null);
    assert.ok(usableWriter(fakeApi(4)));
  });
});
