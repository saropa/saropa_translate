/*
 * Silent failures (plan "overview status and finish", section 5): each case was a click or a failed step that ended
 * with no sentence. Nothing runs and no model is ever started: the rig answers every run.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { controller, problemsFiles } from "../../src/screens/tabs/problems";
import { fixAllFiles } from "../../src/screens/tabs/problemsFixAll";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";
import { fixture, rig } from "./problemsFixtures";

/** Run `body` with the selection files faked; `full` makes every write fail as a full disk does. */
async function withFiles(full: boolean, body: () => Promise<void>): Promise<void> {
  const saved = { ...problemsFiles };
  const savedAll = { ...fixAllFiles };
  problemsFiles.writeTemp = () => {
    if (full) {
      throw new Error("ENOSPC: no space left on device");
    }
    return "SELECT.json";
  };
  problemsFiles.removeTemp = () => undefined;
  fixAllFiles.writeTemp = () => "ALL.json";
  fixAllFiles.removeTemp = () => undefined;
  try {
    await body();
  } finally {
    Object.assign(problemsFiles, saved);
    Object.assign(fixAllFiles, savedAll);
  }
}

describe("silent failures", () => {
  it("Fix All marks the step that threw as failed, with the reason, and never reads done", async () => {
    await withFiles(false, async () => {
      const r = rig({ outcome: (req: RunRequest): Partial<RunOutcome> => {
        // The translation run itself throws; every earlier run answers.
        if (req.args[0] === "run" && !req.args.includes("--dry-run")) {
          throw new Error("the run service broke");
        }
        if (req.args[0] === "run") {
          return { json: { schema: "run-dry.v1", held_total: 0, by_locale: { de: { missing: 3, model: "m" } } } };
        }
        if (req.args[0] === "repair") {
          return { json: fixture("repair-apply.ok.json") };
        }
        return req.args[0] === "after_run" ? { json: { schema: "after-run-result.v1", runs: [], refused: [], skipped: [] } } : {};
      } });
      r.state();
      await r.clickOneClick("everything");
      const flow = r.state().everything!.flow!;
      assert.deepEqual([flow.translate, flow.stage], ["failed", "halted"]);
      assert.ok(flow.notes.some((n) => n.tone === "bad" && /did not finish.*press Fix All/.test(n.text)));
    });
  });

  it("rows stop spinning when the selection file cannot be written, and the card says why", async () => {
    await withFiles(true, async () => {
      const r = rig();
      const row = r.state().rows.find((x) => x.repair && !x.repair.needsReview)!;
      await controller.handle("fix", { ids: [row.id] }, r.ctx);
      const after = r.state();
      assert.deepEqual(after.busy, []);
      assert.match(after.notice!.text, /could not be saved.*Free some disk space/);
      assert.equal(r.runs.length, 0);
    });
  });

  it("a Fix click on rows that left the list says they are dealt with, not that no safe fix exists", async () => {
    const r = rig();
    r.state();
    await controller.handle("fix", { ids: ["gone"] }, r.ctx);
    assert.equal(r.state().notice!.text, "Already dealt with. The list is updated.");
  });

  it("a stale Fix All or Fix N click says nothing was started", () => {
    for (const key of ["everything", "fixProblems"]) {
      const r = rig();
      r.state();
      controller.stale!(key, r.ctx);
      assert.match(r.state().notice!.text, /^Nothing was started/);
    }
  });

  it("the screen draws a failed click's line beside the running one", () => {
    const win = new FakeWindow();
    win.useFakeTimers();
    const holder = win.document.createElement("div");
    holder.setAttribute("id", "screen");
    win.document.body.appendChild(holder);
    win.acquireVsCodeApi = () => ({ postMessage: () => undefined, getState: () => undefined, setState: () => undefined });
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
    win.advance(0);
    const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "kit.en.json"), "utf8")) as Record<string, string>;
    const run = { id: "a", tab: "issues", label: "Writing", phase: "running", startedAt: "2026-12-26T12:00:00Z" };
    const clickLine = { id: "b", tab: "issues", label: "Action", phase: "failed", summary: "The action did not finish: disk." };
    win.emit("message", JSON.parse(JSON.stringify({ type: "init", section: "audit", tabs: [{ id: "issues", label: "Issues", count: null }],
      active: "issues", frame: { project: null, run, tabs: [], clickLine }, dev: false, features: {}, strings })));
    const shown = holder.findAll((e) => e.classList.contains("run-bar") && !(e as unknown as { hidden: boolean }).hidden);
    assert.equal(shown.length, 2);
    assert.ok(shown.some((e) => e.textContent.includes("The action did not finish: disk.")));
  });
});
