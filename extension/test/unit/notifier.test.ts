/*
 * Toast limits (WS13 task 5, plan 8.2): batching, the hourly cap, the severity filter, snooze, job events,
 * and the merged job notification values (settings UI plan 4.6 item 1: A8 master, B30-B32 kinds, B33 step).
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { LimitOptions, MILESTONES, Notice, NoticeGate, RunEnds, RunNoticeOff, ToastEvent, ToastLimiter, alertSeverity, GoneWatch, holdJobs, keptBefore, keptJobs, summarize, brokenByLanguage,
  endedJobLabel, finishedNoticeOwns, jobAlertChoices, milestones, newBrokenNotice, newBrokenText, runEndNotice, runEndedText, runFinishedNotice, statusEvents, tallyButtonTooltip, tallyRows, turnOffRunNotice, writtenCount }
  from "../../src/notifier";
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

  it("a finished job never shows a raw placeholder, empty parentheses or 0 of 0", () => {
    const end = (job: Partial<JobRow>) => statusEvents(doc([{}]), doc([{ state: "done", ...job }]), t).map((e) => e.text);
    // The reported toast: tool-wide work has no project, no languages and no texts. It is not a translation.
    const download = { kind: "download_model", project: null as unknown as string, locales: [], total: 0, label: "Download the model" };
    assert.deepEqual(end(download), []);
    // A translation with nothing to translate says nothing, from the helper's worker or a child job.
    assert.deepEqual(end({ total: 0 }), []);
    assert.deepEqual(end({ kind: "translate", total: 0, result: { written: 0, held: 0, failed: 0 } }), []);
    assert.deepEqual(end({ kind: "redo", total: 0 }), []);
    // A child job's counts are in its result; its row's done and total stay 0.
    assert.deepEqual(end({ kind: "translate", total: 0, result: { written: 5, held: 1, failed: 0 } }),
      ["Translation finished: app_one (de), 5 of 6. 1 text was not written. Open Activity to see why."]);
    // No languages: no parentheses. No project: the job's label stands in.
    assert.deepEqual(end({ kind: "translate", locales: [], project: null as unknown as string, label: "Translate everything",
      result: { written: 2 } }), ["Translation finished: Translate everything, 2 of 2."]);
  });

  it("a failed job without a project or languages names itself, and only a translation is called one", () => {
    const fail = (job: Partial<JobRow>) => statusEvents(doc([{}]), doc([{ state: "failed", ...job }]), t)[0].text;
    const bare = { project: null as unknown as string, locales: [] };
    assert.equal(fail({ ...bare, kind: "download_model", label: "Download the model", cause: "Disk full" }),
      "The background helper could not finish Download the model: Disk full. The log has every step.");
    assert.equal(fail({ ...bare, kind: "speed_test" }), "The background helper could not finish unnamed job. The log has every step.");
    assert.equal(fail({ locales: [] }), "Translation failed: app_one. The log has every step.");
  });

  it("an ended job is named without a raw placeholder", () => {
    const row = (job: Partial<JobRow>) => doc([job]).jobs![0];
    assert.equal(endedJobLabel(row({}), t), "the background helper's translation of app_one");
    assert.equal(endedJobLabel(row({ kind: "download_model", project: null as unknown as string, label: "Download the model" }), t),
      "Download the model");
    assert.equal(endedJobLabel(row({ kind: "commit" }), t), "the background helper's job");
  });

  it("a failed job a run in this window follows raises no second toast; an unfollowed one still does", () => {
    // The followed job's run raises the one failure toast itself, so this older "Translation failed" one is silent.
    assert.deepEqual(statusEvents(doc([{}]), doc([{ state: "failed" }]), t, new Set(["j1"])), []);
    assert.equal(statusEvents(doc([{}]), doc([{ state: "failed" }]), t, new Set(["other"])).length, 1);
    // A finish is not a failure: still told.
    // The run that follows a finished job tells it itself (never twice for one run).
    assert.deepEqual(statusEvents(doc([{}]), doc([{ state: "done" }]), t, new Set(["j1"])), []);
  });

  it("no progress notice at any step (style guide 7.16: progress is on screen, never in a notice)", () => {
    assert.deepEqual(statusEvents(doc([{ done: 24 }]), doc([{ done: 25 }]), t), []);
    assert.deepEqual(statusEvents(doc([{ done: 10 }]), doc([{ done: 80 }]), t), []);
  });

  it("the tool's progress step (B33) still reads for the helper's own alert list", () => {
    assert.deepEqual(milestones(10), [10, 20, 30, 40, 50, 60, 70, 80, 90]);
    assert.deepEqual(milestones(50), [50]);
    assert.deepEqual([milestones(null), milestones(0), milestones(-5)], [[], [], []]);
    assert.deepEqual(MILESTONES, [25, 50, 75]);
  });

  it("a job starting gives no notice (style guide 7.16); only an end or a failure does", () => {
    assert.deepEqual(statusEvents(doc([{ state: "queued" }]), doc([{ state: "running" }]), t), []);
    assert.deepEqual(statusEvents(doc([]), doc([{ state: "running" }]), t), []);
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

  it("names the project, the earlier check, the files that changed, and the reasons", () => {
    const n = newBrokenNotice({ ...base, before, after }, t, time, words)!;
    assert.match(n.text, /^contacts, since the check at 13:56: 8 more texts translated wrongly in 2 languages\./);
    assert.match(n.text, /3 files changed since then, by a commit, a merge or an edit/);
    assert.match(n.text, /Reasons: Wrong writing system \(5\), Damaged text \(3\)\.$/);
    // Two languages and two reasons: Problems opens on all wrong translations.
    assert.deepEqual(n.focus, { severity: "broken" });
  });

  it("names a run of this window that ended between the two checks", () => {
    const ended = [{ label: "Translate 4 languages", endedAt: "2026-12-04T14:10:00Z" }, { label: "old", endedAt: "2026-12-04T10:00:00Z" }];
    const n = newBrokenNotice({ ...base, before, after, ended }, t, time, words)!;
    assert.match(n.text, /In between, this ran in this window: Translate 4 languages, ended 14:10\./);
  });

  it("blames the updated checker, not changed files, when the check read every file again", () => {
    const n = newBrokenNotice({ ...base, before, after, reread: 23, reused: 0 }, t, time, words)!;
    assert.match(n.text, /The checker was updated/);
    assert.doesNotMatch(n.text, /files changed since then/);
  });

  it("says the check time once and never calls English files language files", () => {
    const n = newBrokenNotice({ ...base, before, after }, t, time, words)!;
    assert.equal((n.text.match(/13:56|14:29/g) || []).length, 1);
    assert.doesNotMatch(n.text, /language files|something else/);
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

// Owner request: a finished translation says how many texts it translated, with Open Review and Show Details, once per
// run. The count is the written count over every part (RunState.tally), never the processed count.
describe("a translation run finished", () => {
  const tally = (written: number, held = 0, failed = 0) => ({ de: { written, held, failed } });
  const translation = (phase: RunState["phase"], over: Partial<RunState> = {}) =>
    run(phase, { tab: "translate", label: "Translating", pausable: true, done: 340, total: 340, tally: tally(340), ...over });
  const n = (v: number) => v.toLocaleString("en-US");
  const text = (r: RunState, ended = true, enabled = true) => runFinishedNotice(r, ended, enabled, t, n)?.text ?? null;

  it("says how many texts were translated, from the written counts of every language", () => {
    assert.equal(text(translation("done", { tally: { de: { written: 1000, held: 3, failed: 1 }, fr: { written: 204, held: 0, failed: 0 } } })),
      "Translation finished: 1,204 texts translated. 4 texts were not written. Select Show Details for the reason and the fix.");
    assert.equal(text(translation("done", { tally: tally(1) })), "Translation finished: 1 text translated.");
    // A redo started from Review is a translation run of the same screen.
    assert.equal(text(translation("done", { tab: "review" })), "Translation finished: 340 texts translated.");
    assert.equal(writtenCount({ tally: { de: { written: 2, held: 5, failed: 1 }, fr: { written: 3, held: 0, failed: 0 } } }), 5);
    assert.equal(writtenCount({}), 0);
  });

  // Hardening fix: the processed count (`done`) was announced, so held, failed and unchanged texts were counted too.
  it("never counts held, failed or unchanged texts; a run that wrote nothing gets no finish notice", () => {
    assert.equal(text(translation("done", { tally: tally(10, 300, 30) })),
      "Translation finished: 10 texts translated. 330 texts were not written. Select Show Details for the reason and the fix.");
    // Every text held back or failed: written 0, whatever `done` says.
    assert.equal(text(translation("done", { tally: tally(0, 300, 40) })), null);
    // Every text unchanged: no counts at all.
    assert.equal(text(translation("done", { tally: undefined })), null);
    assert.equal(text(translation("done", { tally: {} })), null);
  });

  // Review fix: wroteNothing says only that the LAST part wrote nothing; the summed count decides.
  it("a resumed run whose last part wrote nothing still says what the earlier parts wrote", () => {
    assert.equal(text(translation("done", { tally: tally(25, 4), wroteNothing: true })),
      "Translation finished: 25 texts translated. 4 texts were not written. Select Show Details for the reason and the fix.");
  });

  // Review fix: the run's own notice (languages skipped, plural texts held) and its button were dropped.
  it("adds the run's own notice after the count, with its button or Open Translate for one it cannot carry", () => {
    const skipped = "Not translated: Polish. Its translation file cannot be read. Correct the file. Then translate again.";
    const withTab = runFinishedNotice(translation("done", { endNotice: skipped, fix: { label: "Open Problems", tab: "problems" } }), true, true, t, n)!;
    assert.equal(withTab.text, `Translation finished: 340 texts translated. ${skipped}`);
    assert.deepEqual(withTab.fix, { label: "Open Problems", tab: "problems" });
    // A one-click repair (op and token) or a file cannot be carried by a notification: the Translate page shows it.
    const repair = runFinishedNotice(translation("done", { endNotice: skipped, fix: { label: "Remove Duplicate Texts", op: "dupes", token: "x" } }), true, true, t, n)!;
    assert.deepEqual(repair.fix, { label: "Open Translate", tab: "translate" });
    // A notice whose sentence is the whole fix: no button.
    assert.equal(runFinishedNotice(translation("done", { endNotice: skipped }), true, true, t, n)!.fix, undefined);
    // A stale button without a notice is not offered.
    assert.equal(runFinishedNotice(translation("done", { fix: { label: "Open Problems", tab: "problems" } }), true, true, t, n)!.fix, undefined);
  });

  // Owner rule (2026-12-13): the hand-over file of the run's clean-up is handed over by its path.
  it("carries Copy Path of the hand-over file", () => {
    const left = "3 texts still fail. They are listed in the hand-over file: D:/data/failed.md Give that file to an AI to fix.";
    const notice = runFinishedNotice(translation("done", { endNotice: left, fix: { label: "Copy Path", copy: "D:/data/failed.md" } }), true, true, t, n)!;
    assert.deepEqual(notice.fix, { label: "Copy Path", copy: "D:/data/failed.md" });
  });

  it("shows no finish notice when paused, stopped, failed, not just ended, switched off, or not a translation", () => {
    for (const phase of ["paused", "stopped", "failed", "running"] as RunState["phase"][]) {
      assert.equal(text(translation(phase)), null, phase);
    }
    // Not just ended (a reload, a redraw of a run already told): never again.
    assert.equal(text(translation("done"), false), null);
    // The run-end option off ("Do not show again"): silent.
    assert.equal(text(translation("done"), true, false), null);
    // Not a translation of the Translate screen: a preview (not pausable), Problems' Translate Again.
    assert.equal(text(translation("done", { pausable: false })), null);
    assert.equal(text(translation("done", { tab: "problems" })), null);
  });

  it("fires once per run with RunEnds", () => {
    const ends = new RunEnds();
    const told = (r: RunState) => runFinishedNotice(r, ends.ended(r), true, t, n);
    assert.equal(told(translation("running")), null);
    assert.equal(told(translation("paused")), null, "a pause is no finish");
    assert.equal(told(translation("running")), null);
    assert.ok(told(translation("done")));
    assert.equal(told(translation("done")), null, "the same done state again tells nothing");
    assert.equal(finishedNoticeOwns(translation("failed")), false);
    assert.equal(finishedNoticeOwns(run("done")), false);
  });

  // Review fix: a finished translation that wrote nothing got no notice at all; it falls through to the older notice.
  it("chooses the finish notice when it has text, else the older run-ended notice under its own rules", () => {
    const choose = (r: RunState, visible = false, enabled = true) => runEndNotice(r, true, enabled, visible, t, n);
    assert.equal(choose(translation("done"))?.kind, "finished");
    // Wrote nothing: the older notice, unless the screen is visible or the option is off.
    assert.deepEqual(choose(translation("done", { tally: tally(0, 5) })), { kind: "ended" });
    assert.equal(choose(translation("done", { tally: tally(0, 5) }), true), null);
    assert.equal(choose(translation("done", { tally: tally(0, 5) }), false, false), null);
    // A failure is always told; a quiet run never; a run not just ended never.
    assert.deepEqual(choose(translation("failed"), false, false), { kind: "ended" });
    assert.equal(choose(translation("done", { tally: undefined, quiet: true })), null);
    assert.equal(runEndNotice(translation("done"), false, true, false, t, n), null);
  });

  // Owner request: Show Details lists each language's counts; review fix: each held or failed row's fix really works.
  it("lists each language with its counts, held texts to Problems for that language, failed texts to the log", () => {
    const names: Record<string, string> = { de: "German", fr: "French", ar: "Arabic" };
    const rows = tallyRows({ log: "L", tally: { de: { written: 1200, held: 3, failed: 0 }, fr: { written: 5, held: 0, failed: 0 },
      ar: { written: 1, held: 2, failed: 4 } } }, t, n, (l) => names[l] ?? l);
    // Sorted by name; Arabic has held and failed texts, so two rows, one per fix.
    assert.deepEqual(rows.map((r) => r.locale), ["ar", "ar", "fr", "de"]);
    const [arHeld, arFailed, fr, de] = rows;
    assert.equal(de.description, "1,200 translated, 3 held back, 0 failed");
    // One signal: the warning icon on the label of an attention row, its fix in the same row.
    assert.equal(de.label, "$(warning) German");
    assert.deepEqual(de.action, { kind: "problems", locale: "de" });
    assert.match(de.detail!, /Problems page/);
    assert.deepEqual(arHeld.action, { kind: "problems", locale: "ar" });
    assert.equal(arFailed.description, "4 failed at the write");
    assert.deepEqual(arFailed.action, { kind: "log" });
    assert.match(arFailed.detail!, /run's log/);
    // Every text written: neutral, no icon and no fix line; choosing it opens Review.
    assert.deepEqual(fr, { locale: "fr", label: "French", description: "5 translated, 0 held back, 0 failed", attention: false, action: { kind: "review" } });
    // Failed with no log (it could not be written): the fix is to translate again on Translate, which shows the reason.
    const noLog = tallyRows({ tally: { de: { written: 0, held: 0, failed: 2 } } }, t, n, (l) => l);
    assert.equal(noLog.length, 1);
    assert.deepEqual(noLog[0].action, { kind: "translate" });
    assert.match(noLog[0].detail!, /Translate page/);
    assert.deepEqual(tallyRows({}, t, n, (l) => l), []);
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

describe("Do not show again, when the setting cannot be saved", () => {
  /** A window whose save fails `failures` times and whose warning is answered with the given labels in turn. */
  function window(failures: number, answers: (string | undefined)[]) {
    const seen = { saves: 0, warnings: [] as { text: string; labels: string[] }[], opened: 0, logged: [] as string[] };
    const host: RunNoticeOff = {
      save: async () => {
        if (++seen.saves <= failures) {
          throw new Error("Unable to write into user settings");
        }
      },
      warn: async (text, labels) => {
        seen.warnings.push({ text, labels });
        return answers.shift();
      },
      openSettings: () => seen.opened++,
      log: (line) => seen.logged.push(line),
    };
    return { host, seen };
  }

  it("says nothing when the save works", async () => {
    const { host, seen } = window(0, []);
    await turnOffRunNotice(t, host);
    assert.deepEqual([seen.saves, seen.warnings.length], [1, 0]);
  });

  it("says the notices are still on, why, and offers Try Again and Open Settings", async () => {
    const { host, seen } = window(1, [undefined]);
    await turnOffRunNotice(t, host);
    assert.deepEqual(seen.warnings, [{ labels: ["Try Again", "Open Settings"],
      text: "Run notifications are still on. The action did not finish: Unable to write into user settings. Try again, or turn them off in Settings." }]);
    assert.equal(seen.logged.length, 1);
    assert.equal(seen.opened, 0);
  });

  it("Try Again saves again, and warns again while it still fails", async () => {
    const { host, seen } = window(2, ["Try Again", "Try Again"]);
    await turnOffRunNotice(t, host);
    assert.deepEqual([seen.saves, seen.warnings.length], [3, 2]);
  });

  it("Open Settings opens the option", async () => {
    const { host, seen } = window(1, ["Open Settings"]);
    await turnOffRunNotice(t, host);
    assert.deepEqual([seen.saves, seen.opened], [1, 1]);
  });
});

describe("Show Details row link buttons", () => {
  it("names the place each row's fix opens, so the detail's pointer has a link", () => {
    assert.equal(tallyButtonTooltip({ kind: "problems", locale: "de" }, t), "Open the Problems page for this language");
    assert.equal(tallyButtonTooltip({ kind: "log" }, t), "Open the run's log");
    assert.equal(tallyButtonTooltip({ kind: "translate" }, t), "Open the Translate page");
    assert.equal(tallyButtonTooltip({ kind: "review" }, t), "Open the Review page");
  });
});


// Every end is told once, also one that happened while no window was open.
describe("a background translation that ends or stops is told once", () => {
  const texts = (before: StatusDoc | null, after: StatusDoc) => (before ? statusEvents(before, after, t) : []).map((e) => e.text);
  const held = { state: "paused", reason: "helper_closed" };
  const heldText = "Translation stopped: app_one (de). The PC restarted or the background helper closed. Everything written is kept. Open Activity to go on.";

  it("finished while the window was closed: told when it opens, and not again", () => {
    const kept = keptJobs(doc([{}]));
    const after = doc([{ state: "done", done: 100 }]);
    assert.deepEqual(texts(keptBefore(kept, after), after), ["Translation finished: app_one (de), 100 of 100."]);
    assert.deepEqual(texts(keptBefore(keptJobs(after), after), after), []);
  });

  it("a job that came and went unseen is told; the first session ever tells nothing", () => {
    const after = doc([{ state: "done", done: 100 }]);
    assert.equal(keptBefore(undefined, after), null);
    assert.equal(texts(keptBefore(keptJobs(doc([])), after), after).length, 1);
  });

  it("failed while closed names the cause", () => {
    const after = doc([{ state: "failed", cause: "Disk full" }]);
    assert.deepEqual(texts(keptBefore(keptJobs(doc([{}])), after), after), ["Translation failed: app_one (de): Disk full. The log has every step."]);
  });

  it("cut off by a restart: told with its next step, in this window or the next, once", () => {
    const after = doc([held]);
    const [event] = statusEvents(doc([{}]), after, t, new Set(["j1"]));
    assert.equal(event.text, heldText);
    assert.deepEqual(event.fix, { label: "Open Activity", tab: "activity" });
    assert.deepEqual(summarize([event], t).fix, event.fix);
    assert.deepEqual(texts(keptBefore(keptJobs(doc([{}])), after), after), [heldText]);
    assert.deepEqual(texts(keptBefore(keptJobs(after), after), after), []);
  });

  it("a stop or pause the person clicked says nothing; a limit does", () => {
    const end = (job: Partial<JobRow>) => texts(doc([{}]), doc([job]));
    assert.deepEqual(end({ state: "stopped", reason: "canceled" }), []);
    assert.deepEqual(end({ state: "paused", reason: "owner" }), []);
    assert.deepEqual(end({ state: "paused", reason: "force_stopped" }), []);
    assert.deepEqual(end({ state: "stopped", reason: "max_minutes" }),
      ["Translation stopped at a limit: app_one (de). Everything written is kept. Translate again to do the rest."]);
  });

  it("no helper at all: a running job is told after four polls, once, and not again by the next helper", () => {
    const watch = new GoneWatch();
    const kept = keptJobs(doc([{}]));
    for (let i = 0; i < 3; i++) {
      assert.deepEqual(watch.heard(true, kept, 0, t).events, []);
    }
    const told = watch.heard(true, kept, 0, t);
    assert.deepEqual(told.events.map((e) => e.text), [heldText]);
    assert.deepEqual(watch.heard(true, told.kept, 0, t).events, []);
    const after = doc([held]);
    assert.deepEqual(texts(keptBefore(told.kept, after), after), []);
  });

  it("no helper: a short gap, a queued job and a followed job say nothing", () => {
    const watch = new GoneWatch();
    const kept = keptJobs(doc([{}]));
    for (let i = 0; i < 10; i++) {
      // Every third poll is answered, so the absence never lasts.
      assert.deepEqual(watch.heard(i % 3 !== 0, kept, 0, t).events, []);
    }
    for (let i = 0; i < 6; i++) {
      assert.deepEqual(watch.heard(true, keptJobs(doc([{ state: "queued" }])), 0, t).events, []);
      assert.deepEqual(watch.heard(true, kept, 1, t).events, []);
    }
    assert.equal(holdJobs(kept, ["j1", "gone"]).open.j1.state, "paused");
  });

  it("the notification switches apply to these notices", () => {
    const [event] = statusEvents(doc([{}]), doc([held]), t);
    assert.equal(new ToastLimiter({ ...DEFAULTS, failure: false }, () => 0, t).offer(event), null);
    assert.equal(new ToastLimiter({ ...DEFAULTS, jobs: false }, () => 0, t).offer(event), null);
  });
});
