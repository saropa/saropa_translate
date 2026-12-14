/*
 * Setup > Models, controller side (W4 of the engine/model split): the Models controller hosts the Engine controller's model
 * tools. The Engine view rides along as `engine`; an op sent as "engine:<op>" is anchored, handled and confirmed by the
 * Engine controller with this tab's context, and the memory it writes is the memory this tab's state reads back.
 *
 * Isolation: no run is started (the context records the request), nothing is downloaded.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult } from "../../src/checks/types";
import { RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext, TabRunRequest } from "../../src/screens/tab";
import { CONTROLS, EnginesView, MODEL_CONTROLS, controller as engines } from "../../src/screens/tabs/engines";
import { benchmarkController } from "../../src/screens/tabs/benchmark";
import { FIXTURES, t } from "./helpers";

const NOW = new Date(2026, 10, 30, 14, 20, 0).getTime();
const models = benchmarkController({ read: () => "", exists: () => false, list: () => [], mtime: () => 0 } as never, () => new Date(NOW));

/** A recording context over the engines fixture state "download": a better model is suggested, nothing is downloaded. */
function harness() {
  const checks = new Map<CheckKind, CheckResult>();
  const dir = path.join(FIXTURES, "screens", "engines", "download", "checks");
  for (const file of fs.readdirSync(dir)) {
    const kind = file.replace(/\.json$/, "") as CheckKind;
    const doc = JSON.parse(fs.readFileSync(path.join(dir, file), "utf8"));
    checks.set(kind, doc && typeof doc.ok === "boolean" && doc.kind ? doc : { kind, at: new Date(NOW).toISOString(), ok: true, data: doc, lastGood: null });
  }
  const asked: ConfirmRequest[] = [];
  const runs: TabRunRequest[] = [];
  let pending: unknown = null;
  let refreshed = 0;
  const ctx = {
    t, tab: "benchmark", project: null, dev: false, translation: true, option: () => false,
    check: (kind: CheckKind) => checks.get(kind) || null,
    requestCheck: () => undefined,
    run: (request: TabRunRequest) => { runs.push(request); return Promise.resolve({ ok: true, code: 0, reason: "exit", json: null, log: "x.log", summary: "Finished." }); },
    askConfirm: (request: ConfirmRequest) => { asked.push(request); return "c1"; },
    confirmData: () => pending,
    clicked: true,
    ref: (file: string) => "ref:" + path.basename(file),
    refresh: () => { refreshed += 1; },
    memory: {} as Record<string, unknown>,
  } as unknown as TabContext;
  return { ctx, asked, runs, refreshed: () => refreshed,
    /** The click on the newest question, as the host delivers it to the tab. */
    confirm: async () => { pending = asked[asked.length - 1].data; await models.confirm!("c1", ctx); } };
}

describe("models tab: hosts the Engine controller", () => {
  it("carries the Engine view as `engine`, built with this tab's context", () => {
    const h = harness();
    const state = models.state(h.ctx) as { engine: EnginesView };
    assert.ok(state.engine && Array.isArray(state.engine.models) && state.engine.models.length > 0);
    assert.deepEqual(state.engine.models.map((m) => m.tag), (engines.state(h.ctx) as EnginesView).models.map((m) => m.tag));
    assert.ok(state.engine.upgrade, "the fixture suggests a better model");
  });

  it("an engine: op runs the Engine controller's handler on this tab's memory, so the next state reflects it", async () => {
    const h = harness();
    const tag = ((models.state(h.ctx) as { engine: EnginesView }).engine.upgrade!).suggested.tag;
    await models.handle("engine:notNow", { tag }, h.ctx);
    assert.ok(h.refreshed() >= 1, "the click ends in a redraw");
    assert.equal((models.state(h.ctx) as { engine: EnginesView }).engine.upgrade, null, "the dismissed offer is gone here");
    // The Engine tab keeps its own memory: the dismissal is a Models-side act, so Engine's view is not changed by it.
    assert.ok((engines.state({ ...h.ctx, memory: {} } as TabContext) as EnginesView).upgrade, "Engine's own state is untouched");
  });

  it("names the card of an engine: op as the Engine controller does, and leaves the tab's own ops alone", () => {
    const h = harness();
    const view = (models.state(h.ctx) as { engine: EnginesView }).engine;
    const suggested = view.upgrade!.suggested.tag;
    assert.equal(models.anchor!("engine:download", { tag: suggested }, h.ctx), "upgrade");
    assert.equal(models.anchor!("engine:speedRun", null, h.ctx), "speed");
    assert.equal(models.anchor!("engine:learn", null, h.ctx), "about");
    assert.equal(models.anchor!("engine:checkModel", { tag: suggested }, h.ctx), "checks");
    assert.equal(models.anchor!("compare", null, h.ctx), "setup");
    assert.equal(models.anchor!("download", { id: "nope" }, h.ctx), null, "the compare cards' own download is not the engine: one");
  });

  it("a question of an engine: op is answered by the Engine controller, which starts the download with the go-ahead", async () => {
    const h = harness();
    const tag = ((models.state(h.ctx) as { engine: EnginesView }).engine.upgrade!).suggested.tag;
    await models.handle("engine:download", { tag }, h.ctx);
    assert.equal(h.asked.length, 1, "the download asks its question first");
    assert.equal((h.asked[0].data as { kind: string }).kind, "download");
    await h.confirm();
    assert.equal(h.runs.length, 1);
    assert.deepEqual((h.runs[0] as RunRequest).args.slice(0, 3), ["engines", "pull", tag]);
    assert.equal((h.runs[0] as { ownerGo?: boolean }).ownerGo, true, "the click is the go-ahead");
  });

  it("a blocked engine: question is asked again through the Engine controller", async () => {
    const h = harness();
    const tag = ((models.state(h.ctx) as { engine: EnginesView }).engine.upgrade!).suggested.tag;
    await models.handle("engine:download", { tag }, h.ctx);
    const request = h.asked[0];
    models.repeat!(request, h.ctx, { failedAt: "2026-12-14T10:00:00" });
    assert.equal(h.asked.length, 2, "Run Again asks the same question");
  });

  it("declares each moved control once, and This PC > Engine no longer declares them", () => {
    const own = models.controls.map((c) => c.fn);
    for (const c of MODEL_CONTROLS) {
      assert.equal(own.filter((fn) => fn === c.fn).length, 1, c.fn + " declared once on Models");
      assert.ok(!CONTROLS.some((x) => x.fn === c.fn), c.fn + " is not on Engine");
    }
    assert.ok(own.includes("bench_run.real"), "the compare controls are kept");
  });

  it("builds no model tools, and says why in the log, when the Engine view cannot be built", () => {
    const h = harness();
    const lines: string[] = [];
    const broken = { ...h.ctx, check: (kind: CheckKind) => (kind === "engines" ? ({ kind, at: "", ok: true, data: { cli: {} }, lastGood: null }) : null),
      log: (line: string) => { lines.push(line); } } as unknown as TabContext;
    const state = models.state(broken) as { engine: unknown };
    assert.equal(state.engine, null);
    assert.ok(lines.some((l) => l.includes("model tools")), lines.join(" | "));
  });
});
