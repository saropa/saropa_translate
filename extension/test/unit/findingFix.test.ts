/*
 * The editor quick fix on a flagged text's line (services/findingFix.ts) and the shared list of kinds a new translation
 * can clear (problemsModel.RETRANSLATE_KINDS).
 *
 * Why these tests: the quick fix writes the project, so each path must be pinned: a safe rule repair is applied with a
 * backup and an Undo; a suggestion that needs review is never written; with no rule fix the text is only marked for the
 * next run (never a model, never an owner go-ahead) with an Undo; every ending, including a refusal, is a visible
 * notice that says what to do next. No run starts a model, and no real file or process is touched.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { RETRANSLATE_KINDS, canRetranslate } from "../../src/screens/tabs/problemsModel";
import { FIXABLE_RULES, FindingFix, FindingFixTarget, FixNoticeAction, backupRunName, fixTitle, isFixableRule, previewArgs,
  queueRequestArgs, safeRepairId } from "../../src/services/findingFix";
import { t } from "./helpers";

const TARGET: FindingFixTarget = { project: "demo", problemId: "p-1", resource: "lib/l10n/app_de.arb", key: "title", locale: "de",
  language: "German", rule: "brand_name_changed" };
const ACTION_ID = "0123456789abcdef0123456789abcdef";

/** An outcome as the run service answers it. */
const answer = (json: unknown, over: Partial<RunOutcome> = {}): RunOutcome =>
  ({ ok: true, code: 0, reason: "exit", json, log: null, summary: "", ...over }) as RunOutcome;

/** A fix with a scripted run service; each start takes the next answer, and every request is kept. */
function rig(answers: RunOutcome[]) {
  const requests: RunRequest[] = [];
  const notices: { severity: string; text: string; actions: FixNoticeAction[] }[] = [];
  const opened: string[] = [];
  const temps: string[] = [];
  const queue = [...answers];
  const fix = new FindingFix({
    t, log: () => undefined,
    start: async (request) => { requests.push(request); return queue.shift() ?? answer(null, { ok: false, reason: "exit" }); },
    notify: (severity, text, actions) => notices.push({ severity, text, actions }),
    writeTemp: (text) => { temps.push(text); return `/tmp/sel-${temps.length}.json`; }, removeTemp: () => undefined,
    newActionId: () => ACTION_ID,
    openTranslate: () => opened.push("translate"), openProblems: () => opened.push("problems"), openLog: (f) => opened.push(`log:${f}`),
  });
  return { fix, requests, notices, opened, temps };
}

const PREVIEW_SAFE = { repairs: [{ id: "r-1", problem_id: "p-1", needs_review: false }] };

describe("quick fix: what is offered", () => {
  it("offers a fix for every kind the Problems screen's Retranslate takes, and for no other", () => {
    assert.ok(RETRANSLATE_KINDS.length >= 9);
    for (const rule of ["brand_name_changed", "placeholder_changed", "unreadable_text", "markup_broken", "plural_forms_broken",
      "english_left_untranslated", "short_label_suspicious", "wrong_writing_system", "english_changed_since_translated"]) {
      assert.ok(isFixableRule(rule), rule);
    }
    // A missing text is translated by the next run; an unused one is removed; a settings note is not a text.
    for (const rule of ["missing_translation", "unused_text", "settings_note", "more_problems_not_listed"]) {
      assert.ok(!FIXABLE_RULES.has(rule), rule);
    }
  });

  it("names the act: Fix for rules a repair can clear, Re-translate for the rest", () => {
    assert.equal(fixTitle("brand_name_changed", t), "Fix this string");
    assert.equal(fixTitle("placeholder_changed", t), "Fix this string");
    assert.equal(fixTitle("english_left_untranslated", t), "Re-translate this string");
  });

  it("the screen's rule: a row with a saved translation of a listed kind can be retranslated", () => {
    assert.ok(canRetranslate({ kind: "brand_changed", locale: "de", value: "x" }));
    assert.ok(canRetranslate({ kind: "placeholder_changed", locale: "de", value: "x" }));
    assert.ok(!canRetranslate({ kind: "brand_changed", locale: "de", value: null }));
    assert.ok(!canRetranslate({ kind: "missing", locale: "de", value: "x" }));
    assert.ok(!canRetranslate({ kind: "unused", locale: "", value: "x" }));
  });
});

describe("quick fix: command lines and answers", () => {
  it("previews only the chosen problem, and queues with the action id and a JSON answer", () => {
    assert.deepEqual(previewArgs("demo", "/f.json"), ["repair", "--preview", "--select", "/f.json", "--json", "--", "demo"]);
    const queue = queueRequestArgs("demo", "/f.json", ACTION_ID);
    assert.deepEqual(queue.slice(0, 2), ["levels", "queue"]);
    assert.deepEqual(queue.slice(-3), ["--action-id", ACTION_ID, "--json"]);
    assert.ok(queue.includes("--apply"));
  });

  it("picks only a safe repair of that problem, never a suggestion that needs review", () => {
    assert.equal(safeRepairId(PREVIEW_SAFE, "p-1"), "r-1");
    assert.equal(safeRepairId({ repairs: [{ id: "r-2", problem_id: "p-1", needs_review: true }] }, "p-1"), null);
    assert.equal(safeRepairId(PREVIEW_SAFE, "p-9"), null);
    assert.equal(safeRepairId(null, "p-1"), null);
  });

  it("reads the backup run name from the backup folder path", () => {
    assert.equal(backupRunName({ backup: "C:\\data\\backups\\demo\\run-123" }), "run-123");
    assert.equal(backupRunName({ backup: "/b/demo/run-9/" }), "run-9");
    assert.equal(backupRunName({ backup: null }), null);
  });
});

describe("quick fix: rule repair first", () => {
  it("applies the safe repair with a backup, says so, and offers Undo that restores exactly that run", async () => {
    const r = rig([answer(PREVIEW_SAFE), answer({ written: ["r-1"], refused: [], backup: "/b/demo/run-7" }), answer({ ok: true })]);
    await r.fix.fix(TARGET);
    assert.deepEqual(r.requests[0].args.slice(0, 3), ["repair", "--preview", "--select"]);
    assert.deepEqual(r.requests[1].args.slice(0, 3), ["repair", "--apply", "--select"]);
    assert.equal(r.requests.length, 2, "nothing was marked for a run");
    assert.deepEqual(JSON.parse(r.temps[1]), ["r-1"]);
    assert.equal(r.notices.length, 1);
    assert.match(r.notices[0].text, /Fixed title in German by rule\. No model ran\. A backup is kept/);
    const undo = r.notices[0].actions.find((a) => a.label === "Undo")!;
    await undo.run();
    assert.deepEqual(r.requests[2].args.slice(0, 3), ["restore", "demo", "--run=run-7"]);
    assert.match(r.notices[1].text, /Undone: title in German/);
  });

  it("never writes a suggestion that needs review: it marks the text for the next run instead", async () => {
    const r = rig([answer({ repairs: [{ id: "r-2", problem_id: "p-1", needs_review: true }] }), answer({ written: 1, action_id: ACTION_ID })]);
    await r.fix.fix(TARGET);
    assert.deepEqual(r.requests.map((q) => q.args[0]), ["repair", "levels"]);
    assert.ok(r.requests.every((q) => !q.ownerGo), "no model go-ahead is ever used");
  });
});

describe("quick fix: mark for the next run", () => {
  it("marks exactly this text, names where the run starts, and Undo takes back that marking by its action id", async () => {
    // A rule with no repair (english left) goes straight to the marking; the answer says one text was written.
    const r = rig([answer({ written: 1, action_id: ACTION_ID }), answer({ ok: true, levels: 1, findings: 0 })]);
    await r.fix.fix({ ...TARGET, rule: "english_left_untranslated" });
    assert.equal(r.requests.length, 1);
    assert.deepEqual(r.requests[0].args.slice(0, 2), ["levels", "queue"]);
    assert.deepEqual(JSON.parse(r.temps[0]), [{ resource: TARGET.resource, key: "title", locale: "de" }]);
    assert.match(r.notices[0].text, /Marked title in German for the next translation run\. Nothing was translated\. Start the run on Translate/);
    assert.deepEqual(r.notices[0].actions.map((a) => a.label), ["Open Translate", "Undo"]);
    r.notices[0].actions[0].run();
    assert.deepEqual(r.opened, ["translate"]);
    await r.notices[0].actions[1].run();
    assert.deepEqual(r.requests[1].args.slice(0, 5), ["levels", "undo", "demo", "--action-id", ACTION_ID]);
    assert.match(r.notices[1].text, /Undone: title in German is back as it was/);
  });

  it("says why when nothing was marked, instead of claiming a marking", async () => {
    const r = rig([answer({ written: 0 })]);
    await r.fix.fix({ ...TARGET, rule: "english_left_untranslated" });
    assert.match(r.notices[0].text, /not marked: it is already marked, approved or locked/);
    assert.deepEqual(r.notices[0].actions.map((a) => a.label), ["Open Problems"]);
  });

  it("a refused write ends in a notice with what failed, why, and the button that leads to Allow Changes", async () => {
    const r = rig([answer(null, { ok: false, code: 2, reason: "exit", message: "Changes to demo are not allowed.", log: "/logs/a.log" })]);
    await r.fix.fix({ ...TARGET, rule: "english_left_untranslated" });
    assert.equal(r.notices[0].severity, "hard");
    assert.match(r.notices[0].text, /could not be marked for the next run\. Changes to demo are not allowed\..*Allow Changes/);
    assert.deepEqual(r.notices[0].actions.map((a) => a.label), ["Open Problems", "Open Log"]);
    r.notices[0].actions[1].run();
    assert.deepEqual(r.opened, ["log:/logs/a.log"]);
  });

  it("a refused Undo says so with the tool's reason and the way to edit by hand", async () => {
    const r = rig([answer({ written: 1 }), answer({ ok: false, refused_reason: "changed", reason: "The text changed since." }, { ok: false, code: 1 })]);
    await r.fix.fix({ ...TARGET, rule: "english_left_untranslated" });
    await r.notices[0].actions[1].run();
    assert.equal(r.notices[1].severity, "hard");
    assert.match(r.notices[1].text, /could not be put back\. The text changed since\. Open \[Problems\]\(tab:problems\) to edit the text by hand/);
  });

  it("a second click on the same text while it is being fixed is told, not run twice", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const r = rig([]);
    const slow = new FindingFix({
      t, log: () => undefined, start: async (request) => { r.requests.push(request); await gate; return answer({ written: 1 }); },
      notify: (severity, text, actions) => r.notices.push({ severity, text, actions }), writeTemp: () => "/f.json", removeTemp: () => undefined,
      newActionId: () => ACTION_ID, openTranslate: () => undefined, openProblems: () => undefined, openLog: () => undefined,
    });
    const first = slow.fix({ ...TARGET, rule: "english_left_untranslated" });
    await slow.fix({ ...TARGET, rule: "english_left_untranslated" });
    assert.match(r.notices[0].text, /already being fixed/);
    release();
    await first;
    assert.equal(r.requests.length, 1);
  });
});
