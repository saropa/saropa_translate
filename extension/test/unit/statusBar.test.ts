/* Status bar states (WS13 task 1, plan 6.8): one test per state against a mocked daemon document. */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { BarInput, barItem, catalogReasons, paintBar, progress, sparkline, statusModel, Trend } from "../../src/statusBar";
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
    // Icon only on the bar; the words live in the tooltip's first line.
    const checking = barItem(quiet({ checking: true, broken: 3 }), t)!;
    assert.equal(checking.text, "$(loading~spin)");
    assert.ok(checking.tooltip.startsWith("Saropa: checking\n"));
    assert.equal(checking.background, null);
    const broken = barItem(quiet({ broken: 1620, checked: "2:03 PM" }), t)!;
    assert.equal(broken.text, "$(error)");
    assert.equal(broken.background, "statusBarItem.errorBackground");
    assert.equal(broken.click, "overview");
    assert.ok(broken.tooltip.startsWith("Saropa: 1,620 translated wrongly\nProblem\n"));
    assert.ok(broken.tooltip.endsWith("Checked 2:03 PM"));
  });

  // Fix: a paused run (also one loaded after an editor restart) was invisible on the bar. It shows a pause
  // icon in plain colors and a click opens the screen whose paused bar holds Resume, when nothing more urgent
  // is on; a running run still comes first, and without the tool (Resume cannot run) "tool needed" does.
  it("a paused run shows the pause icon, plain colors, and opens its own screen", () => {
    const paused = barItem(quiet({ paused: { tab: "translate", done: 40, total: 100 }, checking: true }), t)!;
    assert.equal(paused.text, "$(debug-pause)");
    assert.equal(paused.background, null);
    assert.equal(paused.click, "paused");
    assert.ok(paused.tooltip.startsWith("Saropa: translation paused, 40 of 100 texts done\n"));
    const running = barItem(quiet({ paused: { tab: "translate", done: 40, total: 100 }, run: { label: "Translating", done: 41, total: 100 } }), t)!;
    assert.equal(running.click, "overview");
    const noTool = barItem(quiet({ paused: { tab: "translate", done: 40, total: 100 }, toolFound: false }), t)!;
    assert.equal(noTool.click, "locateTool");
  });

  // Review fix: the paused run returned before the helper's error, setup needed, a failed check and the
  // problem counts, so a paused run hid a red state. Those now win the icon and click; the paused run is a
  // tooltip line that names the Resume command.
  it("a helper error, setup needed, a failed check and problem counts outrank a paused run", () => {
    const paused = { tab: "translate", done: 40, total: 100 };
    const error = statusModel(doc({ state: "error", last_error: "engine_down" }), null, t, REASONS);
    const cases: [Partial<BarInput>, string][] = [
      [{ daemon: error }, "statusMenu"], [{ blocked: "Python is not installed." }, "overview"],
      [{ failed: true }, "overview"], [{ broken: 3 }, "overview"], [{ warnings: 2 }, "overview"],
    ];
    for (const [over, click] of cases) {
      const item = barItem(quiet({ paused, ...over }), t)!;
      const alone = barItem(quiet(over), t)!;
      // Hardening: the urgent item keeps its own icon and colors, and the pause icon follows it, so the
      // paused run is seen without hovering; one icon per status, never the pause icon alone.
      assert.equal(item.text, `${alone.text} $(debug-pause)`, JSON.stringify(over));
      assert.equal(item.color, alone.color, JSON.stringify(over));
      assert.equal(item.background, alone.background, JSON.stringify(over));
      assert.equal(item.click, click, JSON.stringify(over));
      assert.match(item.tooltip, /translation paused, 40 of 100 texts done/);
      assert.match(item.tooltip, /Resume the paused translation run/);
    }
    // A run under way on another screen keeps its spinner and shows the pause icon beside it too.
    const running = barItem(quiet({ paused, run: { label: "Translating", done: 1, total: 9 } }), t)!;
    assert.equal(running.text, "$(loading~spin) $(debug-pause)");
    // Without the tool Resume cannot run: "tool needed" stays alone, with its own fix (Locate Tool).
    const noTool = barItem(quiet({ paused, toolFound: false }), t)!;
    assert.doesNotMatch(noTool.text, /debug-pause/);
    assert.doesNotMatch(noTool.tooltip, /paused/);
    // Nothing paused: no paused line in the tooltip, and a running check still shows over the counts.
    assert.doesNotMatch(barItem(quiet({ broken: 3 }), t)!.tooltip, /paused/);
    assert.doesNotMatch(barItem(quiet({ broken: 3 }), t)!.text, /debug-pause/);
    assert.equal(barItem(quiet({ broken: 3, checking: true }), t)!.text, "$(loading~spin)");
  });

  it("counted warnings read as problems; warnings alone are yellow", () => {
    const mixed = barItem(quiet({ broken: 1, warnings: 2 }), t)!;
    assert.equal(mixed.text, "$(error)");
    assert.ok(mixed.tooltip.startsWith("Saropa: 3 problems"));
    const warned = barItem(quiet({ warnings: 2 }), t)!;
    assert.equal(warned.level, "attention");
    assert.equal(warned.background, "statusBarItem.warningBackground");
  });

  it("a run comes first, with done of total", () => {
    const run = barItem(quiet({ run: { label: "Writing fixes", done: 2, total: 8 }, broken: 5 }), t)!;
    assert.equal(run.text, "$(loading~spin)");
    assert.ok(run.tooltip.startsWith("Saropa: Writing fixes 2 of 8\n"));
  });

  it("says what is in the way: the tool, the setup, a failed check, a busy helper", () => {
    assert.equal(barItem(quiet({ toolFound: false }), t)!.click, "locateTool");
    const setup = barItem(quiet({ blocked: "Python is needed." }), t)!;
    assert.equal(setup.text, "$(warning)");
    assert.ok(setup.tooltip.startsWith("Saropa: setup needed"));
    const failed = barItem(quiet({ failed: true }), t)!;
    assert.equal(failed.text, "$(error)");
    assert.ok(failed.tooltip.startsWith("Saropa: check failed"));
    const helper = barItem(quiet({ daemon: statusModel(doc({ state: "paused" }), null, t, REASONS) }), t)!;
    assert.equal(helper.click, "statusMenu");
    assert.equal(helper.level, "attention");
  });
});

describe("status bar painting", () => {
  // A quiet project; each case overrides what it needs.
  const input = (over: Partial<BarInput>): BarInput => ({ folder: true, toolFound: true, run: null, daemon: null,
    checking: false, blocked: null, failed: false, broken: 0, warnings: 0, checked: "", number: String, ...over });

  it("clears the red background once the state recovers", () => {
    const bar: { text: string; tooltip?: unknown; color?: unknown; backgroundColor?: string } = { text: "" };
    paintBar(bar, barItem(input({ broken: 1 }), t)!, (id) => id);
    assert.equal(bar.backgroundColor, "statusBarItem.errorBackground");
    paintBar(bar, barItem(input({ checking: true }), t)!, (id) => id);
    assert.equal(bar.backgroundColor, undefined);
    assert.equal(bar.color, "statusBar.foreground");
  });

  it("falls back to the level icon when a daemon line has no leading icon", () => {
    const daemon = { state: "paused" as const, text: "Saropa: paused", tooltip: "why", alert: null };
    const item = barItem(input({ daemon }), t)!;
    assert.equal(item.text, "$(warning)");
    assert.equal(item.tooltip, "Saropa: paused\nwhy");
  });
});

describe("status bar trend", () => {
  // The chart without the thin spaces between bars, so the expected shapes stay readable.
  const drawn = (counts: number[]) => sparkline(counts).replace(/\u2009/g, "");

  // A stand-in for workspace state; sharing the map between two Trends is a window reload.
  const store = (map = new Map<string, unknown>()) => ({ get: (k: string) => map.get(k),
    update: (k: string, v: unknown) => map.set(k, v) });

  it("compares each new check with the one before, per project", () => {
    const trend = new Trend(store());
    assert.equal(trend.observe("a", "1", 10, false), null);
    assert.equal(trend.observe("a", "2", 7, false), -3);
    // A repaint of the same check keeps the same answer.
    assert.equal(trend.observe("a", "2", 7, false), -3);
    assert.equal(trend.observe("b", "3", 50, false), null);
    assert.equal(trend.observe("a", "4", null, false), null);
    assert.equal(trend.observe("a", "5", 7, false), 0);
  });

  it("restarts when the warnings rule changes", () => {
    const trend = new Trend(store());
    trend.observe("a", "1", 10, false);
    assert.equal(trend.observe("a", "1", 25, true), null);
    assert.equal(trend.observe("a", "2", 20, true), -5);
  });

  it("survives a window reload", () => {
    const map = new Map<string, unknown>();
    new Trend(store(map)).observe("a", "1", 10, false);
    assert.equal(new Trend(store(map)).observe("a", "2", 12, false), 2);
  });

  it("keeps the last eight counts and draws them", () => {
    const trend = new Trend(store());
    for (let i = 1; i <= 10; i++) {
      trend.observe("a", String(i), i, false);
    }
    assert.deepEqual(trend.history("a"), [3, 4, 5, 6, 7, 8, 9, 10]);
    assert.deepEqual(trend.history("b"), []);
    assert.equal(drawn([0, 7, 14]), "▁▃▇");
  });

  // Fix: equal counts, and counts close to the highest, were drawn as a row of full blocks (one white box).
  it("draws no chart for counts with no shape", () => {
    for (const counts of [[], [5], [0, 0], [5, 5, 5, 5, 5, 5, 5, 5], [1, 1, 1]]) {
      assert.equal(sparkline(counts), "", JSON.stringify(counts));
    }
  });

  it("shows a change near the highest count, and keeps a tiny one small", () => {
    assert.equal(drawn([1000, 990, 980, 970, 960, 950, 940, 930]), "▇▆▆▅▅▃▃▂");
    assert.equal(drawn([100, 93, 100, 93]), "▇▂▇▂");
    assert.equal(drawn([100, 92, 100, 100]), "▇▂▇▇");
    assert.equal(drawn([1000, 999]), "▇▆");
    assert.equal(drawn([0, 10]), "▁▇");
    // Bars are held apart, and the full block is never used.
    assert.equal(sparkline([1, 2]).split("\u2009").length, 2);
    assert.ok(!sparkline([0, 50, 100]).includes("█"));
  });

  it("leaves the chart line out of the tooltip for a flat history", () => {
    const flat = barItem(quiet({ broken: 5, change: 0, history: [5, 5, 5, 5, 5, 5, 5, 5], checked: "9:27 PM" }), t)!;
    assert.ok(flat.tooltip.endsWith("Same as at the check before\nChecked 9:27 PM"));
    assert.doesNotMatch(flat.tooltip, /Recent checks/);
    const moved = barItem(quiet({ broken: 4, history: [5, 4] }), t)!;
    assert.match(moved.tooltip, /Recent checks: ▇\u2009▁/);
  });

  // Style guide 7.11: every warning the bar can show says what to do about it.
  it("every warning tooltip says what the click does", () => {
    assert.match(barItem(quiet({ toolFound: false }), t)!.tooltip, /Click to set the translation tool location\./);
    assert.match(barItem(quiet({ blocked: "Python is needed." }), t)!.tooltip, /Python is needed\.\nClick to open Overview\./);
    for (const state of ["waiting", "error"] as const) {
      const daemon = statusModel(doc({ state }), null, t, REASONS);
      assert.match(barItem(quiet({ daemon }), t)!.tooltip, /Click to open the status menu, then Open dashboard\./, state);
    }
    // A translating helper is not a warning.
    const busy = statusModel(doc({ state: "translating" }), null, t, REASONS);
    assert.doesNotMatch(barItem(quiet({ daemon: busy }), t)!.tooltip, /Click to open/);
  });

  it("says the change in the tooltip", () => {
    const input = (change: number | null): BarInput => ({ folder: true, toolFound: true, run: null, daemon: null,
      checking: false, blocked: null, failed: false, broken: 4, warnings: 0, checked: "", change, number: String });
    assert.ok(barItem(input(2), t)!.tooltip.endsWith("2 more than at the check before"));
    assert.ok(barItem(input(-3), t)!.tooltip.endsWith("3 fewer than at the check before"));
    assert.ok(barItem(input(0), t)!.tooltip.endsWith("Same as at the check before"));
    assert.ok(!barItem(input(null), t)!.tooltip.includes("check before"));
  });
});
