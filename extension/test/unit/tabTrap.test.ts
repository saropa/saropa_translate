/*
 * tabTrap.ts and the registry wrap (audit G4): a tab op that throws is logged with the tab and op named, its busy state
 * is released, and the failure is rethrown so the host draws the retryable card line. traced() logs and rethrows.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";

import { configureErrorReporting, errorLogFile, resetErrorReporting } from "../../src/errorReport";
import { TABS } from "../../src/screens/registry";
import { TAB_IDS } from "../../src/screens/protocol";
import { TabContext, TabController } from "../../src/screens/tab";
import { onFailureRelease, traced, wrapTab } from "../../src/screens/tabs/tabTrap";

/** Sinks that record the log file and the notifications; the file is the proof an entry was written. */
function harness() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tabtrap-"));
  const logFile = errorLogFile(dir);
  const toasts: string[] = [];
  configureErrorReporting({
    t: (m, a) => (a ? m.replace(/\{(\w+)\}/g, (_x, k: string) => String(a[k])) : m),
    channel: () => undefined, logFile,
    toast: (_s, text) => { toasts.push(text); return new Promise(() => undefined); },
    showOutput: () => undefined, openLog: () => undefined,
  });
  return { logFile, toasts };
}

/** A tab controller whose handle and confirm run `body`. */
function fake(id: string, body: () => Promise<void>): TabController {
  return { id, section: "audit", checks: [], controls: [], state: () => ({}), count: () => null, handle: body, confirm: body } as unknown as TabController;
}

describe("tabTrap", () => {
  beforeEach(() => resetErrorReporting());
  afterEach(() => resetErrorReporting());

  it("logs a failing op with the tab and op named, releases busy and rethrows", async () => {
    const h = harness();
    let released = 0;
    onFailureRelease("fakeTab", () => { released += 1; });
    const wrapped = wrapTab(fake("fakeTab", async () => { throw new Error("run broke"); }));
    await assert.rejects(() => wrapped.handle("go", null, {} as TabContext), /run broke/);
    assert.equal(released, 1);
    assert.match(fs.readFileSync(h.logFile, "utf8"), /tab fakeTab op go/);
    // Quiet: the host's dispatch catch raises the one notification, so the wrapper raises none.
    assert.equal(h.toasts.length, 0);
  });

  it("traps a failing confirm the same way", async () => {
    const h = harness();
    const wrapped = wrapTab(fake("fakeTab2", async () => { throw new Error("confirm broke"); }));
    await assert.rejects(() => wrapped.confirm!("id", {} as TabContext), /confirm broke/);
    assert.match(fs.readFileSync(h.logFile, "utf8"), /tab fakeTab2 confirm/);
  });

  it("passes a good op through untouched", async () => {
    harness();
    let ran = 0;
    const wrapped = wrapTab(fake("fakeTab3", async () => { ran += 1; }));
    await wrapped.handle("go", null, {} as TabContext);
    assert.equal(ran, 1);
  });

  it("a release that throws does not hide the original failure", async () => {
    harness();
    onFailureRelease("fakeTab4", () => { throw new Error("release broke"); });
    const wrapped = wrapTab(fake("fakeTab4", async () => { throw new Error("first"); }));
    await assert.rejects(() => wrapped.handle("go", null, {} as TabContext), /first/);
  });

  it("traced logs the failure with its paths and rethrows", () => {
    const h = harness();
    assert.throws(() => traced("test write", "The file could not be written.", ["C:\\x\\a.json"], () => { throw new Error("ENOSPC"); }), /ENOSPC/);
    const log = fs.readFileSync(h.logFile, "utf8");
    assert.match(log, /test write/);
    assert.match(log, /C:\\x\\a\.json/);
    assert.equal(traced("test ok", "x", [], () => 7), 7);
  });

  it("every registered tab is wrapped, so each id still has one controller", () => {
    for (const id of TAB_IDS) {
      assert.equal(TABS.filter((c) => c.id === id).length, 1, id);
    }
  });
});
