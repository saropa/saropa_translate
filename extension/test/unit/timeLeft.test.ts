/*
 * The Status tab's time-left line: only measured speed, honest rounding, and words for waiting and paused runs.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { RunState } from "../../src/screens/protocol";
import { TimeLeftInput, TimeLeftSamples, timeLeftLine } from "../../src/screens/timeLeft";
import { JobRow } from "../../src/types";
import { t } from "./helpers";

// A Saturday noon in the PC's zone, so the expected days and hours hold anywhere.
const NOW = new Date(2027, 0, 2, 12, 0, 0).getTime();
const FIRST = "The time left shows after the first texts.";

function input(over: Partial<TimeLeftInput> = {}): TimeLeftInput {
  return { project: "app", runs: [], jobs: [], lang: "en-US", now: NOW,
    languageName: (c) => (c === "fr" ? "French" : c), number: (v) => v.toLocaleString("en-US"), ...over };
}

/** A translation run of this window: 1,000 of 9,300 done, `perText` ms each. */
function run(perText: number | null, over: Partial<RunState> = {}): RunState {
  return { id: "r1", tab: "translate", label: "Translating", phase: "running", startedAt: "x", pausable: true,
    done: 1000, total: 9300, locale: "fr",
    ...(perText === null ? {} : { speed: { texts: 100, words: 500, ms: 100 * perText } }), ...over };
}

function job(over: Partial<JobRow> = {}): JobRow {
  return { job_id: "j1", project: "app", locales: ["fr"], state: "running", done: 100, failed: 0, total: 700, ...over };
}

const line = (over: Partial<TimeLeftInput>) => timeLeftLine(t, input(over))?.replace(/\u202f/g, " ") ?? null;
/** The line of a run with *ms* left. */
const withLeft = (ms: number) => line({ runs: [run(ms / 8300)] })!;

describe("the time left", () => {
  it("says the language, the counts, the time and the end", () => {
    assert.equal(withLeft(48 * 3_600_000),
      "Translating French: 1,000 of 9,300 texts. About 2 days left, done around Monday 12 PM.");
  });

  it("rounds to minutes under an hour, hours under two days, then days", () => {
    assert.match(withLeft(20_000), /About 1 minute left, done around 12:00 PM\./);
    assert.match(withLeft(25 * 60_000), /About 25 minutes left, done around 12:25 PM\./);
    assert.match(withLeft(61 * 60_000), /About 1 hour left, done around 1 PM\./);
    assert.match(withLeft(47 * 3_600_000), /About 47 hours left, done around Monday 11 AM\./);
    assert.match(withLeft(10 * 24 * 3_600_000), /About 10 days left, done around January 12/);
  });

  it("gives no number before one is measured", () => {
    assert.equal(line({ runs: [run(null)] }), `Translating French: 1,000 of 9,300 texts. ${FIRST}`);
    assert.equal(line({ runs: [run(null, { done: undefined, total: undefined })] }), FIRST);
  });

  it("several languages name the one under way; none named leaves it out", () => {
    assert.match(line({ runs: [run(null, { languages: 3 })] })!, /^Translating, now French: /);
    assert.match(line({ runs: [run(null, { locale: undefined })] })!, /^Translating: 1,000/);
  });

  it("paused and waiting say so, with no time", () => {
    assert.equal(line({ runs: [run(1000, { phase: "paused" })] }),
      "Translation paused at 1,000 of 9,300 texts. The time left shows again after you resume.");
    const waiting = "Translation is waiting for its turn. The time left shows once it runs.";
    assert.equal(line({ runs: [run(null, { waiting: true })] }), waiting);
    assert.equal(line({ jobs: [job({ state: "queued" })] }), waiting);
    assert.match(line({ jobs: [job({ state: "paused" })] })!, /^Translation paused/);
  });

  it("is null with nothing of this project to speak of", () => {
    assert.equal(line({}), null);
    assert.equal(line({ runs: [run(1000, { phase: "done" })] }), null);
    assert.equal(line({ runs: [run(1000, { pausable: false })] }), null);
    assert.equal(line({ jobs: [job({ project: "other" }), job({ kind: "download_model" })] }), null);
  });

  it("times a background job by the helper's pace, then by what is seen here", () => {
    const samples: TimeLeftSamples = {};
    const paced = job({ progress: { done: 100, total: 700, item: null, pace: { per_minute: 10, ends_at: null } } });
    assert.match(line({ jobs: [paced], samples })!, /About 1 hour left/);
    // 60 more texts in one minute: 540 left at 60 a minute.
    assert.match(line({ jobs: [job({ done: 160 })], samples, now: NOW + 60_000 })!, /About 9 minutes left/);
    assert.match(line({ jobs: [job()] })!, new RegExp(FIRST.replace(/\./g, "\\.")));
  });

  it("does not use the helper's pace after a pause, which it counts as work", () => {
    const samples: TimeLeftSamples = {};
    const paced = { progress: { done: 100, total: 700, item: null, pace: { per_minute: 1, ends_at: null } } };
    line({ jobs: [job({ ...paced, state: "paused" })], samples });
    assert.ok(line({ jobs: [job(paced)], samples })!.endsWith(FIRST));
  });

  it("counts a run in the helper's line once, from its job", () => {
    const text = line({ runs: [run(1000, { jobId: "j1" })], jobs: [job()] });
    assert.ok(text!.startsWith("Translating French: 100 of 700 texts."));
  });

  it("a Finish under way keeps its own count with its run's speed", () => {
    // One second a text, 3,600 left over the whole Finish.
    const text = line({ runs: [run(1000)], finish: { runId: "r1", progress: { done: 1400, total: 5000 } } });
    assert.ok(text!.startsWith("Translating French: 1,400 of 5,000 texts. About 1 hour left"));
    assert.equal(line({ finish: { runId: null, progress: null } }), null);
    assert.equal(line({ runs: [run(1000, { phase: "paused", id: "old" })], finish: { runId: null, progress: null } }), null);
  });
});
