/* Status bar states (WS13 task 1, plan 6.8): one test per state against a mocked daemon document. */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { catalogReasons, progress, statusModel } from "../../src/statusBar";
import { DaemonBlock, HubError, StatusDoc } from "../../src/types";
import { t } from "./helpers";

const REASONS = catalogReasons([{ "daemon.reason.gpu_busy": "GPU busy ({program} {size})" }, { "daemon.reason.ram": "not enough free memory" }]);

/** A jobs.v1 document with one daemon block and two jobs. */
function doc(daemon: Partial<DaemonBlock>): StatusDoc {
  return { schema: "jobs.v1", generated_at: "2026-11-29T12:00:00Z",
    daemon: { state: "idle", reason: null, reason_params: {}, current: null, model: null, vram_bytes: null, last_error: null, ...daemon },
    jobs: [{ job_id: "j1", project: "app_one", locales: ["de"], state: "running", done: 120, failed: 0, total: 480 },
      { job_id: "j2", project: "web_two", locales: ["fr"], state: "running", done: 5, failed: 0, total: 10 }],
    alerts: [] };
}

describe("status bar states", () => {
  it("idle", () => {
    const m = statusModel(doc({ state: "idle" }), null, t, REASONS);
    assert.equal(m.state, "idle");
    assert.equal(m.text, "$(check) Translate: idle");
    assert.equal(m.alert, null);
  });

  it("waiting names the blocking signal from the hub catalog", () => {
    const m = statusModel(doc({ state: "waiting", reason: "gpu_busy", reason_params: { program: "Chrome", size: "1.4 GB" } }), null, t, REASONS);
    assert.equal(m.text, "$(watch) Translate: waiting (GPU busy (Chrome 1.4 GB))");
  });

  it("waiting falls back to a later catalog, then to the code", () => {
    assert.ok(statusModel(doc({ state: "waiting", reason: "ram" }), null, t, REASONS).text.includes("not enough free memory"));
    assert.ok(statusModel(doc({ state: "waiting", reason: "power" }), null, t, REASONS).text.includes("(power)"));
  });

  it("translating n of m counts the current job", () => {
    const m = statusModel(doc({ state: "translating", current: { job_id: "j1", project: "app_one", locale: "de" }, model: "m:q4" }), null, t, REASONS);
    assert.equal(m.text, "$(sync~spin) Translate: 120 of 480");
    assert.ok(m.tooltip.includes("app_one, de"));
    assert.ok(m.tooltip.includes("Model: m:q4"));
  });

  it("translating without a named job sums the running jobs", () => {
    assert.deepEqual(progress(doc({ state: "translating" })), { done: 125, total: 490 });
  });

  it("paused", () => {
    const m = statusModel(doc({ state: "paused" }), null, t, REASONS);
    assert.equal(m.text, "$(debug-pause) Translate: paused");
  });

  it("error shows the last error and the error color", () => {
    const m = statusModel(doc({ state: "error", last_error: "engine_down" }), null, t, REASONS);
    assert.equal(m.text, "$(error) Translate: error");
    assert.ok(m.tooltip.includes("engine_down"));
    assert.equal(m.alert, "error");
  });

  it("an unknown state reads as an error, never as idle", () => {
    const m = statusModel(doc({ state: "sleeping" as never }), null, t, REASONS);
    assert.equal(m.state, "error");
  });

  it("no daemon: not running; a refused token says so", () => {
    assert.equal(statusModel(null, new HubError("offline", "offline"), t, REASONS).text, "$(circle-slash) Translate: not running");
    const refused = statusModel(null, new HubError("http-403", "token"), t, REASONS);
    assert.equal(refused.alert, "warning");
    assert.ok(refused.tooltip.includes("refused"));
  });
});
