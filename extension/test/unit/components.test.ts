/* The shared page components (dashboard/js/components.js): job panel, meters, states, no estimates. */
import * as assert from "node:assert/strict";
import * as path from "path";
import { describe, it } from "node:test";

import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, pageCatalog, text } from "./helpers";

/** The parts of window.SaropaComponents these tests call. */
interface Parts {
  jobPanel(job: object, live: boolean): { node: FakeElement; update(job: object): void };
  coverageTone(row: object): string;
  elapsedMs(job: object, live: boolean, now: number): number | null;
  duration(ms: number): string;
}

/** A window with the i18n, ui and components scripts loaded. */
function load(): Parts {
  const win = new FakeWindow();
  runScripts(win, ["i18n.js", "ui.js", "components.js"].map((f) => path.join(DASHBOARD, "js", f)));
  (win.SaropaI18n as { setStrings(s: Record<string, string>): void }).setStrings(pageCatalog());
  return win.SaropaComponents as Parts;
}

const JOB = { job_id: "j1", project: "app_one", locales: ["fr"], state: "running", done: 1, failed: 0, total: 4,
  progress_pct: "25.0", started_at: "2026-12-01T09:00:00Z", updated_at: "2026-12-01T10:05:09Z", eta: { low_s: 60, high_s: 90 } };

const byClass = (root: FakeElement, name: string) => root.findAll((el) => el.classList.contains(name));

describe("job panel", () => {
  it("shows count, percent and time elapsed, and no estimate", () => {
    const panel = load().jobPanel(JOB, false);
    const shown = text(panel.node);
    assert.ok(shown.includes("1 of 4 (25.0%)"), shown);
    assert.ok(shown.includes("Time elapsed: 1:05:09"), shown);
    assert.ok(!/time left|remaining| min\b/i.test(shown), shown);
    assert.equal(byClass(panel.node, "bar-fill")[0].styles.get("width"), "25.0%");
  });

  it("an update moves the bar, changes the state and logs one line", () => {
    const panel = load().jobPanel(JOB, false);
    panel.update({ ...JOB, state: "done", done: 4, failed: 1, progress_pct: "100.0" });
    assert.ok(panel.node.classList.contains("tone-warn"), "done with failures is a warning");
    assert.equal(byClass(panel.node, "bar-fill")[0].styles.get("width"), "100.0%");
    assert.equal(byClass(panel.node, "log-line").length, 2);
    assert.equal(byClass(panel.node, "step-warning").length, 1);
    assert.ok(text(panel.node).includes("1 failed"));
    // The same row again adds nothing.
    panel.update({ ...JOB, state: "done", done: 4, failed: 1, progress_pct: "100.0" });
    assert.equal(byClass(panel.node, "log-line").length, 2);
  });
});

describe("job panel cause words", () => {
  // A failed job with a known cause code says the dashboard's plain sentence, not the helper's raw line.
  it("a failed job with a known cause code shows the plain sentence", () => {
    const panel = load().jobPanel({ ...JOB, state: "failed", cause: "raw helper line", cause_code: "ollama_not_running" }, false);
    const shown = text(panel.node);
    assert.ok(shown.includes("Ollama is not running."), shown);
    assert.ok(!shown.includes("raw helper line"), shown);
  });

  // A code the dashboard has no sentence for keeps the helper's own line, so no cause is ever hidden.
  it("an unknown cause code keeps the helper's own line", () => {
    const panel = load().jobPanel({ ...JOB, state: "failed", cause: "raw helper line", cause_code: "no_such_code" }, false);
    assert.ok(text(panel.node).includes("raw helper line"));
  });
});

describe("states and times", () => {
  it("coverage tone follows the row, with no threshold", () => {
    const parts = load();
    assert.equal(parts.coverageTone({ total: 0, is_clean: false, hard: 0 }), "muted");
    assert.equal(parts.coverageTone({ total: 3, is_clean: true, hard: 0 }), "ok");
    assert.equal(parts.coverageTone({ total: 3, is_clean: false, hard: 1 }), "bad");
    assert.equal(parts.coverageTone({ total: 3, is_clean: false, hard: 0 }), "warn");
  });

  it("only a live running job counts up to now", () => {
    const parts = load();
    const now = Date.parse("2026-12-01T11:00:00Z");
    assert.equal(parts.elapsedMs(JOB, true, now), 2 * 3600 * 1000);
    assert.equal(parts.elapsedMs(JOB, false, now), (3600 + 5 * 60 + 9) * 1000);
    assert.equal(parts.elapsedMs({ ...JOB, started_at: null }, true, now), null);
    assert.equal(parts.duration(59000), "0:00:59");
  });
});
