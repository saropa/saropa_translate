/* Toast limits (WS13 task 5, plan 8.2): batching, the hourly cap, the severity filter, snooze, job events. */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { LimitOptions, Notice, NoticeGate, RunEnds, ToastEvent, ToastLimiter, alertSeverity, brokenByLanguage, newBrokenText,
  runEndedText, statusEvents } from "../../src/notifier";
import { ProjectCheck } from "../../src/checks/types";
import { RunState } from "../../src/screens/protocol";
import { JobRow, StatusDoc } from "../../src/types";
import { t } from "./helpers";

const MIN = 60_000;
const DEFAULTS: LimitOptions = { batchMinutes: 10, maxPerHour: 3, minSeverity: "hard", jobs: true };

/** A limiter on a clock the test moves. */
function limiter(options: Partial<LimitOptions> = {}) {
  const clock = { now: 0 };
  return { clock, l: new ToastLimiter({ ...DEFAULTS, ...options }, () => clock.now, t) };
}

const hard = (text = "hard finding"): ToastEvent => ({ source: "alert", severity: "hard", text });

describe("plan 8.2 limits", () => {
  it("the first event shows at once; later ones in the window wait for one summary", () => {
    const { clock, l } = limiter();
    assert.equal(l.offer(hard("one"))!.text, "one");
    for (let i = 0; i < 5; i++) {
      clock.now += MIN;
      assert.equal(l.offer(hard("more " + i)), null);
    }
    clock.now = 10 * MIN;
    const summary = l.flush()!;
    assert.equal(summary.count, 5);
    assert.equal(summary.text, "more 0 (and 4 more translation updates)");
  });

  it("1,000 findings of one cause in one window give one toast", () => {
    const { l } = limiter();
    const shown = Array.from({ length: 1000 }, () => l.offer(hard())).filter(Boolean);
    assert.equal(shown.length, 1);
  });

  it("5,000 findings over three hours never pass 3 toasts in any hour", () => {
    const { clock, l } = limiter({ batchMinutes: 0 });
    const times: number[] = [];
    for (let i = 0; i < 5000; i++) {
      clock.now = Math.floor((i * 3 * 60 * MIN) / 5000);
      if (l.offer(hard()) || l.flush()) {
        times.push(clock.now);
      }
    }
    for (const start of times) {
      assert.ok(times.filter((x) => x >= start && x < start + 60 * MIN).length <= 3);
    }
    assert.ok(times.length >= 3 && times.length <= 9, String(times.length));
  });

  it("the severity filter keeps soft and info findings out by default", () => {
    const { l } = limiter();
    assert.equal(l.offer({ source: "alert", severity: "soft", text: "s" }), null);
    assert.equal(l.offer({ source: "alert", severity: "info", text: "i" }), null);
    assert.equal(l.waiting, 0);
    const soft = limiter({ minSeverity: "soft" }).l;
    assert.ok(soft.offer({ source: "alert", severity: "soft", text: "s" }));
  });

  it("job events pass with toast.jobs on and stay out with it off", () => {
    const job: ToastEvent = { source: "job", severity: "info", text: "done" };
    assert.ok(limiter().l.offer(job));
    assert.equal(limiter({ jobs: false }).l.offer(job), null);
  });

  it("a summary takes the most severe event's level and text", () => {
    const { clock, l } = limiter();
    l.offer(hard("first"));
    clock.now += MIN;
    l.offer({ source: "job", severity: "info", text: "finished" });
    l.offer(hard("failed"));
    clock.now = 11 * MIN;
    const s = l.flush()!;
    assert.equal(s.severity, "hard");
    assert.ok(s.text.startsWith("failed"));
  });

  it("snooze holds every toast for its length, then the waiting events come as one", () => {
    const { clock, l } = limiter();
    l.snooze(24 * 60 * MIN);
    assert.equal(l.offer(hard()), null);
    clock.now = 23 * 60 * MIN;
    assert.equal(l.flush(), null);
    clock.now = 24 * 60 * MIN;
    assert.equal(l.flush()!.count, 1);
  });
});

/** A jobs.v1 document with the given jobs and alerts. */
function doc(jobs: Partial<JobRow>[], alerts: StatusDoc["alerts"] = []): StatusDoc {
  return { schema: "jobs.v1", generated_at: "x", daemon: { state: "translating" } as StatusDoc["daemon"],
    jobs: jobs.map((j) => ({ job_id: "j1", project: "app_one", locales: ["de"], state: "running", done: 0, failed: 0, total: 100, ...j })),
    alerts };
}

describe("events from status changes", () => {
  it("the first document gives no event", () => {
    assert.deepEqual(statusEvents(null, doc([{ state: "done" }]), t), []);
  });

  it("success and failure", () => {
    const done = statusEvents(doc([{}]), doc([{ state: "done", done: 100 }]), t);
    assert.equal(done.length, 1);
    assert.equal(done[0].text, "Translation finished: app_one (de), 100 of 100.");
    const failed = statusEvents(doc([{}]), doc([{ state: "failed" }]), t);
    assert.equal(failed[0].severity, "hard");
  });

  it("progress at 25, 50 and 75 percent, one event naming the highest milestone passed", () => {
    assert.deepEqual(statusEvents(doc([{ done: 10 }]), doc([{ done: 24 }]), t), []);
    assert.equal(statusEvents(doc([{ done: 24 }]), doc([{ done: 25 }]), t)[0].text, "Translating app_one (de): 25% done.");
    const jump = statusEvents(doc([{ done: 10 }]), doc([{ done: 80 }]), t);
    assert.equal(jump.length, 1);
    assert.ok(jump[0].text.includes("75%"));
  });

  it("new daemon alerts only, mapped to the 8.2 scale", () => {
    const a = { time: "t1", severity: "error" as const, code: "c", text: "engine down" };
    const b = { time: "t2", severity: "warning" as const, code: "c", text: "slow" };
    const events = statusEvents(doc([], [a]), doc([], [a, b]), t);
    assert.deepEqual(events, [{ source: "alert", severity: "soft", text: "slow" }]);
    assert.equal(alertSeverity("error"), "hard");
    assert.equal(alertSeverity("info"), "info");
  });
});

/** A project check with these broken counts per language code. */
function check(broken: Record<string, number>, state = "ok"): ProjectCheck {
  const names: Record<string, string> = { de: "German", fr: "French" };
  return { state, languages: Object.entries(broken).map(([locale, n]) => ({ locale, name: names[locale], broken: n })) } as unknown as ProjectCheck;
}

describe("new broken text (plan 4A.6)", () => {
  const text = (a: ProjectCheck, b: ProjectCheck) => newBrokenText(brokenByLanguage(a), brokenByLanguage(b), t);

  it("counts only what grew, per language, so one language's fixes hide nothing", () => {
    assert.equal(text(check({ de: 1, fr: 5 }), check({ de: 13, fr: 0 })), "12 new broken texts in German.");
    assert.equal(text(check({ de: 0 }), check({ de: 1 })), "1 new broken text in German.");
    assert.equal(text(check({ de: 0, fr: 0 }), check({ de: 2, fr: 1 })), "3 new broken texts in 2 languages.");
  });

  it("is silent on the first check, on no change, on fixes and on a failed check", () => {
    assert.equal(newBrokenText(null, brokenByLanguage(check({ de: 5 })), t), null);
    assert.equal(text(check({ de: 5 }), check({ de: 5 })), null);
    assert.equal(text(check({ de: 5 }), check({ de: 4 })), null);
    assert.equal(brokenByLanguage(check({}, "failed")), null);
    assert.equal(brokenByLanguage(undefined), null);
  });
});

/** A run in one phase. */
const run = (phase: RunState["phase"], over: Partial<RunState> = {}): RunState =>
  ({ id: "r1", tab: "problems", label: "Writing fixes", phase, startedAt: "x", ...over });

describe("a run ended (choice C11)", () => {
  it("is spotted once, only after it was seen running, and not when the user stopped it", () => {
    const ends = new RunEnds();
    assert.equal(ends.ended(run("failed")), false);
    assert.equal(ends.ended(run("running")), false);
    assert.equal(ends.ended(run("done")), true);
    assert.equal(ends.ended(run("done")), false);
    ends.ended(run("running"));
    assert.equal(ends.ended(run("stopped")), false);
  });

  it("names the run and how it ended", () => {
    assert.equal(runEndedText(run("done", { summary: "12 fixes written." }), t), "Saropa: Writing fixes. 12 fixes written.");
    assert.equal(runEndedText(run("failed"), t), "Saropa: Writing fixes. The run did not finish.");
  });
});

describe("one notification at a time", () => {
  it("holds the newest waiting one until the open one closes, then runs the clicked button", async () => {
    const shown: string[] = [];
    const clicked: string[] = [];
    let close: (label?: string) => void = () => undefined;
    const gate = new NoticeGate((_severity, message) => new Promise<string | undefined>((resolve) => {
      shown.push(message);
      close = resolve;
    }));
    const notice = (text: string): Notice => ({ text, severity: "info", actions: [{ label: "Open", run: () => clicked.push(text) }] });
    gate.offer(notice("one"));
    gate.offer(notice("two"));
    gate.offer(notice("three"));
    assert.deepEqual(shown, ["one"]);
    close("Open");
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual([shown, clicked], [["one", "three"], ["one"]]);
    close(undefined);
    await new Promise((resolve) => setImmediate(resolve));
    gate.offer(notice("four"));
    assert.deepEqual([shown, clicked], [["one", "three", "four"], ["one"]]);
  });
});
