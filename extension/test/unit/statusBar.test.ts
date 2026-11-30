/* Status bar states (WS13 task 1, plan 6.8): one test per state against a mocked daemon document. */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { BarInput, barItem, catalogReasons, progress, statusModel } from "../../src/statusBar";
import { STATUS_ICONS } from "../../src/screens/status";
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
    assert.equal(m.text, "$(check) Saropa: idle");
    assert.equal(m.alert, null);
  });

  it("waiting names the blocking signal from the hub catalog", () => {
    const m = statusModel(doc({ state: "waiting", reason: "gpu_busy", reason_params: { program: "Chrome", size: "1.4 GB" } }), null, t, REASONS);
    assert.equal(m.text, "$(watch) Saropa: waiting (GPU busy (Chrome 1.4 GB))");
  });

  it("waiting falls back to a later catalog, then to the code", () => {
    assert.ok(statusModel(doc({ state: "waiting", reason: "ram" }), null, t, REASONS).text.includes("not enough free memory"));
    assert.ok(statusModel(doc({ state: "waiting", reason: "power" }), null, t, REASONS).text.includes("(power)"));
  });

  it("translating n of m counts the current job", () => {
    const m = statusModel(doc({ state: "translating", current: { job_id: "j1", project: "app_one", locale: "de" }, model: "m:q4" }), null, t, REASONS);
    assert.equal(m.text, "$(sync~spin) Saropa: translating 120 of 480");
    assert.ok(m.tooltip.includes("app_one, de"));
    assert.ok(m.tooltip.includes("Model: m:q4"));
  });

  it("translating without a named job sums the running jobs", () => {
    assert.deepEqual(progress(doc({ state: "translating" })), { done: 125, total: 490 });
  });

  it("paused", () => {
    const m = statusModel(doc({ state: "paused" }), null, t, REASONS);
    assert.equal(m.text, "$(debug-pause) Saropa: paused");
  });

  it("error shows the last error and the error color", () => {
    const m = statusModel(doc({ state: "error", last_error: "engine_down" }), null, t, REASONS);
    assert.equal(m.text, "$(error) Saropa: error");
    assert.ok(m.tooltip.includes("engine_down"));
    assert.equal(m.alert, "error");
  });

  it("an unknown state reads as an error, never as idle", () => {
    const m = statusModel(doc({ state: "sleeping" as never }), null, t, REASONS);
    assert.equal(m.state, "error");
  });

  it("no daemon: not running; a refused token says so", () => {
    assert.equal(statusModel(null, new HubError("offline", "offline"), t, REASONS).text, "$(circle-slash) Saropa: not running");
    const refused = statusModel(null, new HubError("http-403", "token"), t, REASONS);
    assert.equal(refused.alert, "warning");
    assert.ok(refused.tooltip.includes("refused"));
  });
});

/** A quiet window: a folder, the tool, nothing running and nothing wrong. */
function quiet(over: Partial<BarInput> = {}): BarInput {
  return { folder: true, toolFound: true, run: null, daemon: null, checking: false, blocked: null, failed: false, broken: 0,
    warnings: 0, checked: "", number: (v) => v.toLocaleString("en-US"), ...over };
}

describe("the one status bar item (plan 4A.7)", () => {
  it("is gone when all is clean, and with an idle or absent helper", () => {
    assert.equal(barItem(quiet(), t), null);
    assert.equal(barItem(quiet({ daemon: statusModel(doc({ state: "idle" }), null, t, REASONS) }), t), null);
    assert.equal(barItem(quiet({ folder: false, broken: 3 }), t), null);
  });

  it("spins while a check runs, and shows broken text after one, in the matching color", () => {
    assert.equal(barItem(quiet({ checking: true, broken: 3 }), t)!.text, "$(loading~spin) Saropa: checking");
    const broken = barItem(quiet({ broken: 1620, checked: "2:03 PM" }), t)!;
    assert.equal(broken.text, "$(error) Saropa: 1,620 broken");
    assert.equal(broken.color, STATUS_ICONS.problem.color);
    assert.equal(broken.click, "overview");
    assert.ok(broken.tooltip.startsWith("Problem\n"));
    assert.ok(broken.tooltip.endsWith("Checked 2:03 PM"));
  });

  it("counted warnings read as problems; warnings alone are yellow", () => {
    assert.equal(barItem(quiet({ broken: 1, warnings: 2 }), t)!.text, "$(error) Saropa: 3 problems");
    const warned = barItem(quiet({ warnings: 2 }), t)!;
    assert.equal(warned.level, "attention");
    assert.equal(warned.color, STATUS_ICONS.attention.color);
  });

  it("a run comes first, with done of total", () => {
    const run = barItem(quiet({ run: { label: "Writing fixes", done: 2, total: 8 }, broken: 5 }), t)!;
    assert.equal(run.text, "$(loading~spin) Saropa: Writing fixes 2 of 8");
  });

  it("says what is in the way: the tool, the setup, a failed check, a busy helper", () => {
    assert.equal(barItem(quiet({ toolFound: false }), t)!.click, "locateTool");
    assert.equal(barItem(quiet({ blocked: "Python is needed." }), t)!.text, "$(warning) Saropa: setup needed");
    assert.equal(barItem(quiet({ failed: true }), t)!.text, "$(error) Saropa: check failed");
    const helper = barItem(quiet({ daemon: statusModel(doc({ state: "paused" }), null, t, REASONS) }), t)!;
    assert.equal(helper.click, "statusMenu");
    assert.equal(helper.level, "attention");
  });
});
