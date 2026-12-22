/*
 * The watchdog's failure card and log (bugs/check_problems_tab_timeout.md section 1.3): a check ended by the wall-clock
 * watchdog says what / why / what to do in the check's own words (no translation-run cause card), and its log names the
 * last progress step reached. Also the shared "Last step reached" line. Fake timers and kinds only: no process, no file.
 */
import * as assert from "node:assert/strict";
import * as path from "node:path";
import { describe, it } from "node:test";

import { Scheduler, lastStepLine, timeoutLine } from "../../src/checks/scheduler";
import { CheckContext, CheckDefinition, PrereqData } from "../../src/checks/types";
import { FakeTimers, flush } from "./fakeChild";

const FOLDER = path.resolve("proj");
const PRE: PrereqData = { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11" };

/** A scheduler whose "project" kind never answers; the failure log text is kept for the test. */
function rig(watchdogMs: number) {
  const timers = new FakeTimers();
  const logged: string[] = [];
  let progress: ((e: { label: string; done?: number; total?: number }) => void) | null = null;
  const defs: CheckDefinition[] = [
    { kind: "prereq", triggers: {}, needsFolder: false, run: () => Promise.resolve(PRE) },
    { kind: "project", triggers: {}, run: () => new Promise(() => undefined) },
  ];
  const s = new Scheduler({
    definitions: defs, cache: null, timers, now: () => new Date(1_800_000_000_000 + timers.now), folder: () => FOLDER,
    watchdogMs, failureLog: (_kind, text) => { logged.push(text); return "reports/project.log"; },
    context: (_kind, prog) => { progress = prog as typeof progress; return { cli: () => new Promise(() => undefined) } as unknown as CheckContext; },
  });
  return { s, timers, logged, progress: (e: { label: string; done?: number; total?: number }) => progress?.(e) };
}

describe("lastStepLine", () => {
  it("names the step and its count; says nothing when no step was reported", () => {
    assert.equal(lastStepLine({ label: "Reading lib/l10n/app_ar.arb", done: 0, total: 33 }),
      "Last step reached: Reading lib/l10n/app_ar.arb (0 of 33)\n\n");
    assert.equal(lastStepLine({ label: "Reading English" }), "Last step reached: Reading English\n\n");
    assert.equal(lastStepLine({ label: "x", done: 2 }), "Last step reached: x (2 of ?)\n\n");
    assert.equal(lastStepLine(undefined), "");
  });
});

describe("a check ended by the watchdog", () => {
  it("uses the check's timeout line with its own limit, no cause card, and a back-off", async () => {
    const r = rig(20 * 60_000);
    r.s.request("prereq", "t");
    await flush();
    r.s.request("project", "t");
    await flush();
    r.timers.advance(21 * 60_000);
    await flush();
    const res = r.s.get("project")!;
    assert.equal(res.ok, false);
    assert.equal(res.error!.line, timeoutLine("project", 5, 20 * 60_000));
    assert.match(res.error!.line, /longer than 20 minutes/);
    assert.equal(res.error!.cause, undefined, "the translation-run timeout card must not show for a check");
    assert.equal(res.error!.log, "reports/project.log");
  });

  it("writes the last progress step into the log", async () => {
    const r = rig(20 * 60_000);
    r.s.request("prereq", "t");
    await flush();
    r.s.request("project", "t");
    await flush();
    r.progress({ label: "Reading lib/l10n/app_ar.arb", done: 0, total: 33 });
    r.timers.advance(21 * 60_000);
    await flush();
    assert.equal(r.logged.length, 1);
    assert.match(r.logged[0], /Last step reached: Reading lib\/l10n\/app_ar\.arb \(0 of 33\)/);
    assert.match(r.logged[0], /Ended by the watchdog at /);
  });

  it("a run that reported no step logs no step line", async () => {
    const r = rig(20 * 60_000);
    r.s.request("prereq", "t");
    await flush();
    r.s.request("project", "t");
    await flush();
    r.timers.advance(21 * 60_000);
    await flush();
    assert.doesNotMatch(r.logged[0], /Last step reached/);
  });
});
