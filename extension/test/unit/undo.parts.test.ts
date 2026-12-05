/*
 * UX redesign W7: Undo This Run takes back every part of a translation run or redo (a paused and resumed run writes
 * each part under its own backup run), newest first, through screens/undo.ts. A fake tab context records the commands;
 * nothing runs a tool.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { RunOutcome } from "../../src/screens/runService";
import { TabContext } from "../../src/screens/tab";
import { UndoData, offerUndo, runUndo, undoLine } from "../../src/screens/undo";

/** A tab context with only what the Undo path reads; `answers` are the outcomes of the runs, in order. */
function fakeCtx(answers: Partial<RunOutcome>[]): { ctx: TabContext; calls: { args: string[]; locales: unknown }[]; checks: string[] } {
  const calls: { args: string[]; locales: unknown }[] = [];
  const checks: string[] = [];
  const ctx = {
    memory: {},
    clicked: true,
    t: (text: string) => text,
    // No review check: the approval is not known to be missing, so Undo goes ahead.
    check: () => null,
    oneClick: (key: string) => `token:${key}`,
    ref: (file: string) => `ref:${file}`,
    refresh: () => undefined,
    requestCheck: (kind: string) => { checks.push(kind); },
    run: async (input: { args: string[]; writesLocales?: unknown }) => {
      calls.push({ args: input.args, locales: input.writesLocales });
      return { ok: true, summary: "", ...(answers.shift() || {}) } as RunOutcome;
    },
  } as unknown as TabContext;
  return { ctx, calls, checks };
}

const CLICK: UndoData = { kind: "undo", card: "panel", run: "r1" };

describe("Undo This Run (W7)", () => {
  it("takes back every part of a translation run, newest first, then says it is undone", async () => {
    const { ctx, calls, checks } = fakeCtx([]);
    offerUndo(ctx, "panel", { run: "r1", project: "my_app", parts: ["b2", "b1"], locales: ["de"], text: "kept", done: "undone",
      recheck: ["flutter"] });
    assert.equal(undoLine(ctx, "panel")?.label, "Undo This Run");
    await runUndo(ctx, CLICK);
    assert.deepEqual(calls.map((c) => c.args), [
      ["restore", "my_app", "--run", "b2", "--apply", "--json"],
      ["restore", "my_app", "--run", "b1", "--apply", "--json"]]);
    // Each restore declares the languages the run wrote, so the restored files are committed like the run's.
    assert.deepEqual(calls.map((c) => c.locales), [["de"], ["de"]]);
    assert.deepEqual(undoLine(ctx, "panel"), { text: "undone", tone: "ok", token: null });
    assert.deepEqual(checks, ["flutter"]);
  });

  it("takes back a redo's parts from its journal", async () => {
    const { ctx, calls } = fakeCtx([]);
    offerUndo(ctx, "panel", { run: "r1", project: "my_app", parts: ["j1"], redo: true, locales: "all", text: "kept", done: "undone",
      recheck: [] });
    await runUndo(ctx, CLICK);
    assert.deepEqual(calls[0].args, ["redo", "restore", "my_app", "--run", "j1", "--reason", "undo this run"]);
  });

  it("a failed part keeps itself and the older parts for another try, never the part already taken back", async () => {
    const { ctx, calls } = fakeCtx([{}, { ok: false, summary: "The file is open in another program.", log: "undo.log" }]);
    offerUndo(ctx, "panel", { run: "r1", project: "my_app", parts: ["b3", "b2", "b1"], locales: ["de"], text: "kept", done: "undone",
      recheck: [] });
    await runUndo(ctx, CLICK);
    assert.equal(calls.length, 2, "the first failure stops the rest");
    const line = undoLine(ctx, "panel")!;
    assert.equal(line.tone, "bad");
    assert.equal(line.text, "The file is open in another program.");
    assert.equal(line.logRef, "ref:undo.log");
    assert.ok(line.token, "Undo stays offered once the cause is cleared");
    // The next click starts at the part that failed.
    calls.length = 0;
    await runUndo(ctx, CLICK);
    assert.deepEqual(calls.map((c) => c.args[3]), ["b2", "b1"]);
    assert.equal(undoLine(ctx, "panel")?.tone, "ok");
  });

  it("a part the tool refuses for good (changed since) ends the offer with the tool's sentence", async () => {
    const { ctx } = fakeCtx([{ ok: false, json: { refused_reason: "changed", summary: "Changed since the run." } }]);
    offerUndo(ctx, "panel", { run: "r1", project: "my_app", parts: ["b2", "b1"], locales: ["de"], text: "kept", done: "undone",
      recheck: [] });
    await runUndo(ctx, CLICK);
    assert.deepEqual(undoLine(ctx, "panel"), { text: "Changed since the run.", tone: "bad", token: null });
  });
});
