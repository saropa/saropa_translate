/*
 * Toast limits (WS13 task 5, plan 8.2): batching, the hourly cap, the severity filter, snooze, job events,
 * and the merged job notification values (settings UI plan 4.6 item 1: A8 master, B30-B32 kinds, B33 step).
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { LimitOptions, MILESTONES, Notice, NoticeGate, RunEnds, ToastEvent, ToastLimiter, alertSeverity, brokenByLanguage,
  jobAlertChoices, milestones, newBrokenNotice, newBrokenText, runEndedText, statusEvents } from "../../src/notifier";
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

describe("snooze is visible and can be ended (Turn Alerts Back On)", () => {
  it("reports when the snooze ends, and unsnooze lets the next toast show", () => {
    const { clock, l } = limiter();
    assert.equal(l.snoozedTill, null);
    l.snooze(60 * MIN);
    assert.equal(l.snoozedTill, 60 * MIN);
    assert.equal(l.offer(hard("held")), null);
    l.unsnooze();
    assert.equal(l.snoozedTill, null);
    clock.now = 1;
    assert.equal(l.flush()!.text, "held");
  });
});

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

  it("each job kind follows its own switch (B30-B32) under the master switch (A8)", () => {
    const event = (job: ToastEvent["job"]): ToastEvent => ({ source: "job", job, severity: "info", text: String(job) });
    // Master on, one kind off: only that kind stays out.
    assert.equal(limiter({ start: false }).l.offer(event("start")), null);
    assert.ok(limiter({ start: false }).l.offer(event("finish")));
    assert.equal(limiter({ finish: false }).l.offer(event("finish")), null);
    assert.equal(limiter({ failure: false }).l.offer(event("failure")), null);
    assert.ok(limiter({ start: false, finish: false, failure: false }).l.offer(event("progress")));
    // Master off: every kind stays out, whatever the kind switches say.
    for (const kind of ["start", "finish", "failure", "progress"] as const) {
      assert.equal(limiter({ jobs: false, start: true, finish: true, failure: true }).l.offer(event(kind)), null, kind);
    }
  });

  it("reads B30-B33 from the settings check, with the tool's defaults before the first check", () => {
    const all = { start: true, finish: true, failure: true };
    assert.deepEqual(jobAlertChoices(null), { ...all, progressPct: 25 });
    assert.deepEqual(jobAlertChoices({}), { ...all, progressPct: 25 });
    assert.deepEqual(jobAlertChoices({ B30: { value: false }, B32: { value: false }, B33: { value: 10 } }),
      { start: false, finish: true, failure: false, progressPct: 10 });
    assert.equal(jobAlertChoices({ B33: { value: 0 } }).progressPct, null);
    // Null is "use the default" in the tool (a saved null removes the value), never "Never".
    assert.equal(jobAlertChoices({ B33: { value: null } }).progressPct, 25);
    // A value of the wrong kind falls back to the default.
    assert.deepEqual(jobAlertChoices({ B31: { value: "no" }, B33: { value: "x" } }), { ...all, progressPct: 25 });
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

  it("progress follows the tool's step (B33): every 10 percent, or none for Never (0; null inside the notifier)", () => {
    assert.deepEqual(milestones(10), [10, 20, 30, 40, 50, 60, 70, 80, 90]);
    assert.deepEqual(milestones(50), [50]);
    assert.deepEqual([milestones(null), milestones(0), milestones(-5)], [[], [], []]);
    assert.deepEqual(MILESTONES, [25, 50, 75]);
    assert.equal(statusEvents(doc([{ done: 9 }]), doc([{ done: 10 }]), t, 10)[0].text, "Translating app_one (de): 10% done.");
    assert.deepEqual(statusEvents(doc([{ done: 9 }]), doc([{ done: 80 }]), t, null), []);
    assert.deepEqual(statusEvents(doc([{ done: 9 }]), doc([{ done: 80 }]), t, 0), []);
  });

  it("a job leaving the queue, or first seen running, gives a started event; a resume does not", () => {
    const started = statusEvents(doc([{ state: "queued" }]), doc([{ state: "running" }]), t);
    assert.deepEqual(started, [{ source: "job", job: "start", severity: "info", text: "Translation started: app_one (de)." }]);
    assert.equal(statusEvents(doc([]), doc([{ state: "running" }]), t)[0].job, "start");
    assert.deepEqual(statusEvents(doc([]), doc([{ state: "queued" }]), t), []);
    assert.deepEqual(statusEvents(doc([{ state: "paused" }]), doc([{ state: "running" }]), t), []);
    assert.equal(statusEvents(doc([{}]), doc([{ state: "done", done: 100 }]), t)[0].job, "finish");
    assert.equal(statusEvents(doc([{}]), doc([{ state: "failed" }]), t)[0].job, "failure");
  });

  it("daemon job alerts are not offered again: the job events say the same", () => {
    const job = { time: "t1", severity: "info" as const, code: "job_finished", text: "finished" };
    const other = { time: "t2", severity: "error" as const, code: "engine_down", text: "engine down" };
    assert.deepEqual(statusEvents(doc([]), doc([], [job, other]), t), [{ source: "alert", severity: "hard", text: "engine down" }]);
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
    assert.equal(text(check({ de: 1, fr: 5 }), check({ de: 13, fr: 0 })), "12 more texts translated wrongly in German.");
    assert.equal(text(check({ de: 0 }), check({ de: 1 })), "1 more text translated wrongly in German.");
    assert.equal(text(check({ de: 0, fr: 0 }), check({ de: 2, fr: 1 })), "3 more texts translated wrongly in 2 languages.");
  });

  it("is silent on the first check, on no change, on fixes and on a failed check", () => {
    assert.equal(newBrokenText(null, brokenByLanguage(check({ de: 5 })), t), null);
    assert.equal(text(check({ de: 5 }), check({ de: 5 })), null);
    assert.equal(text(check({ de: 5 }), check({ de: 4 })), null);
    assert.equal(brokenByLanguage(check({}, "failed")), null);
    assert.equal(brokenByLanguage(undefined), null);
  });
});

/** A project check with broken counts per reason, per language. */
function reasoned(by: Record<string, Record<string, number>>): ProjectCheck {
  const names: Record<string, string> = { ar: "Arabic", he: "Hebrew" };
  return { state: "ok", languages: Object.entries(by).map(([locale, kinds]) => ({ locale, name: names[locale],
    broken: Object.values(kinds).reduce((a, b) => a + b, 0),
    reasons: Object.entries(kinds).map(([kind, count]) => ({ kind, severity: "broken", count })) })) } as unknown as ProjectCheck;
}

describe("the new-broken notice says it was a check, since when, and why (owner report 2026-12-04)", () => {
  const time = (iso: string) => iso.slice(11, 16);
  const words = (kind: string) => ({ garbage: "Damaged text", script_wrong: "Wrong writing system" }[kind] || kind);
  const base = { project: "contacts", beforeAt: "2026-12-04T13:56:10Z", afterAt: "2026-12-04T14:29:16Z", ended: [],
    reread: 3, reused: 20 };
  const before = brokenByLanguage(reasoned({ ar: { garbage: 1 }, he: { garbage: 2 } }));
  const after = brokenByLanguage(reasoned({ ar: { garbage: 2 }, he: { garbage: 4, script_wrong: 5 } }));

  it("names the check, the earlier check, files changed outside the tool, and the reasons", () => {
    const n = newBrokenNotice({ ...base, before, after }, t, time, words)!;
    assert.match(n.text, /^Found by a check of contacts at 14:29, compared with the check at 13:56: 8 more texts translated wrongly in 2 languages\./);
    assert.match(n.text, /3 language files were changed by something else/);
    assert.match(n.text, /Reasons: Wrong writing system \(5\), Damaged text \(3\)\.$/);
    // Two languages and two reasons: Problems opens on all wrong translations.
    assert.deepEqual(n.focus, { severity: "broken" });
  });

  it("names a run of this window that ended between the two checks", () => {
    const ended = [{ label: "Translate 4 languages", endedAt: "2026-12-04T14:10:00Z" }, { label: "old", endedAt: "2026-12-04T10:00:00Z" }];
    const n = newBrokenNotice({ ...base, before, after, ended }, t, time, words)!;
    assert.match(n.text, /In between, this ran in this window: Translate 4 languages, ended 14:10\./);
  });

  it("does not claim the files changed when the check read every file again", () => {
    const n = newBrokenNotice({ ...base, before, after, reread: 23, reused: 0 }, t, time, words)!;
    assert.match(n.text, /read every file again/);
    assert.doesNotMatch(n.text, /were changed by something else/);
  });

  it("narrows Show These Texts to one language and one reason when only those grew", () => {
    const n = newBrokenNotice({ ...base, before, after: brokenByLanguage(reasoned({ ar: { garbage: 4 }, he: { garbage: 2 } })) }, t, time, words)!;
    assert.deepEqual(n.focus, { severity: "broken", locale: "ar", kind: "garbage" });
  });

  it("is null when nothing grew or there is no earlier check", () => {
    assert.equal(newBrokenNotice({ ...base, before, after: before }, t, time, words), null);
    assert.equal(newBrokenNotice({ ...base, before: null, after }, t, time, words), null);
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
