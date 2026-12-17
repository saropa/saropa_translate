/*
 * Engine tab, Export Settings (enginesExport.ts): the click runs `engines export-settings`, the card says where the file
 * is or what failed and what to do, and the host's toast (TabContext.exportedFile) is raised on success only. The run
 * service is a fake: no process starts.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { TabContext } from "../../src/screens/tab";
import { EXPORT_ANCHOR, EXPORT_OPS, exportView, handleExportOp, releaseExportBusy } from "../../src/screens/tabs/enginesExport";
import { t } from "./helpers";

const FILE = "D:\\hub\\exports\\engine-settings-20261216T201530Z.json";

/** A fake host; runs answer from `answer`, toasts are recorded. */
function harness(answer: () => Partial<RunOutcome>, opts: { throws?: boolean; noToast?: boolean } = {}) {
  const runs: Omit<RunRequest, "tab" | "click">[] = [];
  const toasts: string[] = [];
  let refreshed = 0;
  const ctx = {
    t, tab: "engines", project: null, dev: false, translation: true, option: () => false,
    run: async (request: Omit<RunRequest, "tab" | "click">) => {
      runs.push(request);
      if (opts.throws) { throw new Error("spawn failed"); }
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done", ...answer() } as RunOutcome;
    },
    ref: (f: string) => `ref:${f}`, refresh: () => { refreshed += 1; }, memory: {} as Record<string, unknown>,
    exportedFile: opts.noToast ? undefined : (file: string) => { toasts.push(file); },
  } as unknown as TabContext;
  return { ctx, runs, toasts, refreshed: () => refreshed };
}

describe("Export Settings", () => {
  it("owns its op and its card", () => {
    assert.deepEqual(EXPORT_OPS, ["exportSettings"]);
    assert.equal(EXPORT_ANCHOR, "exportSettings");
  });

  it("ignores another tab part's op", async () => {
    const h = harness(() => ({}));
    assert.equal(await handleExportOp("logsClean", null, h.ctx), false);
    assert.equal(h.runs.length, 0);
  });

  it("runs the export subcommand, says where the file is and raises the toast", async () => {
    const h = harness(() => ({ json: { schema: "engines-settings-export-result.v1", file: FILE } }));
    assert.equal(await handleExportOp("exportSettings", null, h.ctx), true);
    assert.deepEqual(h.runs[0].args, ["engines", "export-settings", "--format", "json"]);
    const view = exportView(h.ctx);
    assert.equal(view.busy, false);
    assert.equal(view.outcome?.ok, true);
    assert.match(view.outcome!.text, /Engine settings saved to D:\\hub\\exports\\engine-settings-/);
    assert.deepEqual(h.toasts, [FILE]);
  });

  it("works with a host that has no toast (the card line still says it)", async () => {
    const h = harness(() => ({ json: { file: FILE } }), { noToast: true });
    await handleExportOp("exportSettings", null, h.ctx);
    assert.equal(exportView(h.ctx).outcome?.ok, true);
  });

  it("a refused export says why in the card, offers the log and raises no toast", async () => {
    const h = harness(() => ({ ok: false, code: 1, json: { summary: "The engine settings file could not be written to D:\\hub\\exports (disk full)." }, log: "L.log" }));
    await handleExportOp("exportSettings", null, h.ctx);
    const out = exportView(h.ctx).outcome!;
    assert.equal(out.ok, false);
    assert.match(out.text, /could not be written/);
    assert.equal(out.logRef, "ref:L.log");
    assert.deepEqual(h.toasts, []);
  });

  it("a run that stops with no sentence still gets a plain failure line", async () => {
    const h = harness(() => ({ ok: false, code: 1, json: null }));
    await handleExportOp("exportSettings", null, h.ctx);
    assert.match(exportView(h.ctx).outcome!.text, /not exported.*Press Export Settings again/);
  });

  it("a rejected run releases busy and says what to do", async () => {
    const h = harness(() => ({}), { throws: true });
    await handleExportOp("exportSettings", null, h.ctx);
    const view = exportView(h.ctx);
    assert.equal(view.busy, false);
    assert.equal(view.outcome?.ok, false);
    assert.match(view.outcome!.text, /spawn failed/);
  });

  it("a second click while busy starts nothing", async () => {
    const h = harness(() => ({ json: { file: FILE } }));
    (h.ctx.memory as Record<string, unknown>)["engines.exportSettings"] = { busy: true, outcome: null };
    await handleExportOp("exportSettings", null, h.ctx);
    assert.equal(h.runs.length, 0);
    releaseExportBusy(h.ctx);
    assert.equal(exportView(h.ctx).busy, false);
  });
});
