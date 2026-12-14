/*
 * Problems' "Fix This Language" flow (owner request, plans/non_native_fix_flow.md): one button per language that runs the
 * rule repairs (backup, Undo), makes the briefs for what is left, and after the developer's Check Result says the combined
 * result. The flow composes the existing Fix by rule write and the Brief for AI Tool buttons, so these tests pin the
 * order of the runs, that no run starts a model or queues a text, the verdict sentence, the one Undo line per step, and the
 * screen that draws it in the fake DOM. Nothing runs: the rig answers every run with the hub's documents.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { HandoverData } from "../../src/checks/kinds/handover";
import { controller, problemsFiles } from "../../src/screens/tabs/problems";
import { cardKey } from "../../src/screens/tabs/problemsHandover";
import { ProjectCheck } from "../../src/checks/types";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";
import { fixture, passed, rig } from "./problemsFixtures";

/** The plan: a brand-name brief for German and one for French (the flow of German must leave French alone). */
function plan(over: Partial<HandoverData["plan"]> = {}): HandoverData["plan"] {
  return { schema: "handover-plan.v1", fixable_by_rule: 0, items: 17, briefs: [
    { group: "brand_names", title: "Brand names", locale: "de", language: "German", part: 1, parts: 1, items: 5, items_in_group: 5 },
    { group: "brand_names", title: "Brand names", locale: "fr", language: "French", part: 1, parts: 1, items: 12, items_in_group: 12 }], ...over };
}

const DE = cardKey("brand_names", "de", 1);

/** One handover-make.v1 brief for German. */
function made(over: Record<string, unknown> = {}): Record<string, unknown> {
  return { id: "b1", group: "brand_names", title: "Brand names", locale: "de", language: "German", part: 1, parts: 1, items: 5,
    files: [{ file: "lib/l10n/app_de.arb", path: "/p/lib/l10n/app_de.arb", items: 5 }], json: "/hub/b1/brief.json",
    md: "/hub/b1/brief.md", backup_run: "run-1", markdown: "# Brief\nFix these.", ...over };
}

/** A handover-result.v1 document: 5 texts, 3 fixed, 2 still open, Undo available. */
function result(over: Record<string, unknown> = {}): Record<string, unknown> {
  return { schema: "handover-result.v1", verdict: "some_open", generated_at: "2026-12-14T10:00:00Z",
    counts: { total: 5, fixed: 3, still_open: 2, other_problem: 0, untouched: 0, key_removed: 0 },
    summary: "Fixed 3 of 5. 2 still fail.", reasons: [], items: [], files: [], warnings: [],
    undo: { available: true, run_id: "run-1", undone: false, reason: null, command: "restore my_app --run run-1 --apply" },
    next_actions: [{ id: "followup_brief", label: "x", command: "x" }, { id: "queue_for_next_run", label: "x", command: null },
      { id: "undo", label: "x", command: "x" }], meaning_note: "Checks passed. They cannot confirm the meaning.", ...over };
}

/** Replace the selection file writer for one test (the fix writes its ids to a temp file). */
function captureSelect(): { restore(): void } {
  const saved = { ...problemsFiles };
  problemsFiles.writeTemp = () => "SELECT.json";
  problemsFiles.removeTemp = () => undefined;
  return { restore: () => Object.assign(problemsFiles, saved) };
}

/** A rig whose runs answer by the hub command they carry; unknown commands answer an empty document. */
function flowRig(answers: Record<string, (args: string[]) => Record<string, unknown>> = {}) {
  const all: Record<string, (args: string[]) => Record<string, unknown>> = {
    repair: () => ({ json: fixture("repair-apply.ok.json") }),
    "handover plan": () => ({ json: plan() }),
    "handover make": () => ({ json: { schema: "handover-make.v1", briefs: [made()] } }),
    "handover check": () => ({ json: result() }),
    ...answers };
  return rig({ checks: { handover: passed("handover", { plan: plan(), saved: [] }) }, outcome: (req) => {
    const verb = req.args[0] === "handover" ? `handover ${req.args[2]}` : req.args[0];
    return all[verb] ? all[verb](req.args) : {};
  } });
}

describe("Fix This Language view", () => {
  it("lists each language with problems, its texts and how many a rule fixes, and no flow before the click", () => {
    const g = rig().state().guided!;
    const de = g.offers.find((o) => o.locale === "de")!;
    assert.ok(de.texts > 0, "German has problems in the fixture");
    assert.ok(de.fixable > 0 && de.fixable <= de.texts, "some of them have a rule fix");
    assert.deepEqual(g.flows, []);
    assert.deepEqual(g.claimed, []);
    // Offers are sorted: the language with the most texts first.
    assert.deepEqual(g.offers.map((o) => o.texts), g.offers.map((o) => o.texts).sort((a, b) => b - a));
  });

  it("keeps the flow's buttons in the language's own card", () => {
    const r = rig();
    ["guidedStart", "guidedCheck", "guidedUndoAi", "guidedDismiss"].forEach((op) => {
      assert.equal(controller.anchor!(op, { locale: "de" }, r.ctx), "guided:de", op);
    });
  });
});

describe("Fix This Language run", () => {
  it("runs the rule repair, then the plan, then one brief per group of the language, with no model and no queue", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig();
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const verbs = r.runs.map((x) => x.args[0] === "handover" ? `handover ${x.args[2]}` : x.args[0]);
      assert.deepEqual(verbs.filter((v) => v !== "catalog_check"), ["repair", "handover plan", "handover make"]);
      // Step 1 is the Fix by rule write: backup run, project write, only the language's rows.
      assert.equal(r.runs[0].writesProject, true);
      assert.deepEqual(r.runs[0].writesLocales, ["de"]);
      // Step 2 makes only the German brief, from the fresh plan, and writes nothing into the project.
      const make = r.runs.find((x) => x.args[2] === "make")!;
      assert.deepEqual(make.args, ["handover", "my_app", "make", "--group", "brand_names", "--locale", "de", "--part", "1", "--json"]);
      assert.ok(!make.writesProject);
      // Never a model, never a queue, never a retranslate.
      assert.ok(r.runs.every((x) => !x.ownerGo && x.args[0] !== "levels" && x.args[0] !== "run"), "no step starts a model or queues a text");
      assert.ok(r.requested.includes("project"), "the project is read again");
    } finally {
      sel.restore();
    }
  });

  it("waits for the developer after the briefs: verdict, one next sentence, the brief claimed by the flow and one Undo line", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig();
      // The host sets the clicked card's anchor from controller.anchor; the rig has no host.
      r.ctx.anchor = controller.anchor!("guidedStart", { locale: "de" }, r.ctx);
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const s = r.state();
      const flow = s.guided!.flows[0];
      assert.deepEqual([flow.stage, flow.rules, flow.briefs, flow.check], ["waiting", "done", "done", "waiting"]);
      assert.deepEqual(flow.briefKeys, [DE]);
      assert.deepEqual(s.guided!.claimed, [DE]);
      assert.equal(flow.next, "Paste into your AI coding tool, then press Check Result.");
      // N of M with the brief's 5 texts waiting for the AI tool; the rest of M is for a translator.
      assert.match(flow.verdict!, /^\d+ of \d+ problems fixed; 5 need your AI tool; \d+ left for a translator\.$/);
      assert.equal(flow.fixed + flow.needAi + flow.forTranslator!, flow.total, "the three counts add up to the problems found");
      // Step 1's Undo line is in this language's card; the brief's "Backup made" line was folded into the flow's one sentence.
      assert.deepEqual(s.undos.map((u) => u.anchor), ["guided:de"]);
      assert.equal(s.handover!.cards[0].note, null);
      assert.equal(s.handover!.cards[0].stage, "made");
      assert.ok(flow.startedAt && flow.runningSince === null, "no step is running while the flow waits");
    } finally {
      sel.restore();
    }
  });

  it("Check Result checks every brief, reads the project again and says the combined result and the next action", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig();
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const before = r.runs.length;
      r.requested.length = 0;
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      assert.deepEqual(r.runs.slice(before).map((x) => x.args), [["handover", "my_app", "check", "--brief", "b1", "--json"]]);
      assert.ok(r.requested.includes("project"));
      const flow = r.state().guided!.flows[0];
      assert.equal(flow.stage, "done");
      assert.equal(flow.check, "done");
      // 3 of the brief's 5 texts were fixed; the 2 left still need the AI tool.
      assert.equal(flow.needAi, 2);
      assert.match(flow.verdict!, /problems fixed; 2 need your AI tool; \d+ left for a translator\.$/);
      assert.match(flow.next, /still open after the AI edits/);
      assert.equal(flow.canUndoAi, true);
    } finally {
      sel.restore();
    }
  });

  it("Undo AI Edits is one button for the language: it restores each brief's backup run", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig({ restore: () => ({ json: { schema: "restore.v1", project: "my_app", restored: 1, skipped: 0, files: [] } }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      const before = r.runs.length;
      await controller.handle("guidedUndoAi", { locale: "de" }, r.ctx);
      assert.deepEqual(r.runs[before].args, ["restore", "my_app", "--run=run-1", "--apply", "--json"]);
      assert.equal(r.runs[before].writesProject, true);
    } finally {
      sel.restore();
    }
  });

  it("a follow-up brief inside the flow keeps what the first round fixed: the translator count does not grow", async () => {
    const sel = captureSelect();
    try {
      // Round one: 5 texts, 3 fixed. The follow-up holds the 2 left; its check fixes 1 of them.
      let checks = 0;
      const r = flowRig({
        "handover make": (args) => ({ json: { schema: "handover-make.v1", briefs: [args.includes("--from-brief")
          ? made({ id: "b2", items: 2, backup_run: "run-2" }) : made()] } }),
        "handover check": () => ({ json: ++checks === 1 ? result()
          : result({ counts: { total: 2, fixed: 1, still_open: 1, other_problem: 0, untouched: 0, key_removed: 0 } }) }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      const one = r.state().guided!.flows[0];
      await controller.handle("followupBrief", { card: DE }, r.ctx);
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      const two = r.state().guided!.flows[0];
      // Bug: the card's brief was replaced by the follow-up (2 texts), so the 3 texts the first round fixed fell out of
      // "handled" and were counted as left for a translator.
      assert.equal(two.fixed, one.fixed + 1, "the first round's 3 fixes and this round's 1 all count");
      assert.equal(two.needAi, 1);
      assert.equal(two.forTranslator, one.forTranslator, "the follow-up changes nothing for the translator");
      assert.equal(two.fixed + two.needAi + two.forTranslator!, two.total);
    } finally {
      sel.restore();
    }
  });

  it("a language with nothing a rule fixes skips step 1 without a write or a gate", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig({ "handover plan": () => ({ json: plan({ briefs: [] }) }) });
      // French has problems in the fixture but no rule fix.
      const fr = r.state().guided!.offers.find((o) => o.locale === "fr");
      if (!fr || fr.fixable > 0) {
        return;
      }
      await controller.handle("guidedStart", { locale: "fr" }, r.ctx);
      const flow = r.state().guided!.flows[0];
      assert.equal(flow.rules, "none");
      assert.ok(r.runs.every((x) => x.args[0] !== "repair"));
      // No brief: the flow is done at once, with the translator line.
      assert.equal(flow.briefs, "none");
      assert.equal(flow.stage, "done");
    } finally {
      sel.restore();
    }
  });

  it("a stopped repair ends the flow before any brief, says so, and keeps the Undo line", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig({ repair: () => ({ ok: false, reason: "cancel", code: null, json: null }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const flow = r.state().guided!.flows[0];
      assert.equal(flow.rules, "stopped");
      assert.equal(flow.briefs, "waiting");
      assert.match(flow.note!.text, /Stopped during step 1/);
      // A stopped step is a halted flow: no verdict numbers, no For Translators link, and Try Again is its way on.
      assert.equal(flow.stage, "halted");
      assert.equal(flow.verdict, null);
      assert.equal(flow.toTranslators, false);
      assert.deepEqual(flow.note!.fix, { label: "Try Again", op: "guidedStart" });
      assert.ok(r.runs.every((x) => x.args[0] !== "handover"), "no brief is made after a stop");
    } finally {
      sel.restore();
    }
  });

  it("a refused make says what failed and why in the flow's card, with Try Again, and no brief is claimed", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig({ "handover make": () => ({ ok: false, code: 1, log: "/logs/m.log",
        json: { schema: "handover-make.v1", briefs: [], error: "The backup of app_de.arb failed: disk full." } }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const flow = r.state().guided!.flows[0];
      assert.equal(flow.briefs, "failed");
      assert.equal(flow.note!.tone, "bad");
      assert.match(flow.note!.text, /The backup of app_de\.arb failed: disk full\. Nothing was changed\./);
      assert.deepEqual(flow.note!.fix, { label: "Try Again", op: "guidedStart" });
      assert.ok(flow.note!.logRef);
      assert.deepEqual(flow.briefKeys, []);
      // A failed step is halted: no verdict, no "left for a translator" count, no For Translators link.
      assert.equal(flow.stage, "halted");
      assert.equal(flow.verdict, null);
      assert.equal(flow.toTranslators, false);
      assert.equal(flow.next, "");
    } finally {
      sel.restore();
    }
  });

  it("an unreadable plan says what failed and why, with Try Again and the log", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig({ "handover plan": () => ({ ok: false, code: 1, log: "/logs/p.log", json: null, message: "The project cannot be read." }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const flow = r.state().guided!.flows[0];
      assert.equal(flow.briefs, "failed");
      assert.match(flow.note!.text, /The texts for an AI tool could not be read\. The project cannot be read\. Nothing was changed\./);
      assert.deepEqual(flow.note!.fix, { label: "Try Again", op: "guidedStart" });
      assert.ok(flow.note!.logRef);
    } finally {
      sel.restore();
    }
  });

  it("closing a finished flow hands its briefs back to the Brief for AI Tool card and deletes nothing", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig();
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      await controller.handle("guidedDismiss", { locale: "de" }, r.ctx);
      const s = r.state();
      assert.deepEqual(s.guided!.flows, []);
      assert.deepEqual(s.guided!.claimed, []);
      assert.equal(s.handover!.cards.find((c) => c.key === DE)!.stage, "made");
    } finally {
      sel.restore();
    }
  });
});

// ---- review fixes ---------------------------------------------------------------------------------

/** Two German briefs (parts 1 and 2), so a loop over briefs has a next run to start. */
function twoPlan(): HandoverData["plan"] {
  return plan({ briefs: [
    { group: "brand_names", title: "Brand names", locale: "de", language: "German", part: 1, parts: 2, items: 5, items_in_group: 8 },
    { group: "brand_names", title: "Brand names", locale: "de", language: "German", part: 2, parts: 2, items: 3, items_in_group: 8 }] });
}

/** The fixture check cut short (problems_truncated): French and Spanish rows removed, German rows kept. */
function cutCheck(keep: (locale: string) => boolean): ProjectCheck {
  const data = fixture<ProjectCheck>("project-check.ok.json");
  return { ...data, problems_truncated: true, problems: data.problems.filter((p) => keep(p.locale)) };
}

describe("Fix This Language after a halted step", () => {
  it("never shows the verdict or the For Translators link after a failed make; the step's own note and Try Again stay", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig({ "handover make": () => ({ ok: false, code: 1, json: { schema: "handover-make.v1", briefs: [], error: "disk full." } }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const flow = r.state().guided!.flows[0];
      assert.equal(flow.stage, "halted");
      assert.equal(flow.verdict, null);
      assert.equal(flow.toTranslators, false);
      assert.deepEqual(flow.note!.fix, { label: "Try Again", op: "guidedStart" });
    } finally {
      sel.restore();
    }
  });
});

describe("Fix This Language with a cut project list", () => {
  it("offers a language whose rows were all cut, with floors marked 'at least'", () => {
    const r = rig({ checks: { project: passed("project", cutCheck((l) => l === "de")) } });
    const g = r.state().guided!;
    const es = g.offers.find((o) => o.locale === "es");
    assert.ok(es, "Spanish has no listed row but the check counts a problem there");
    assert.equal(es!.atLeast, true);
    assert.equal(es!.texts, 1);
    assert.equal(g.offers.find((o) => o.locale === "de")!.atLeast, true);
  });

  it("reads the language's own list first; a whole list gives exact counts, a cut one says 'at least'", async () => {
    const sel = captureSelect();
    try {
      const base = cutCheck((l) => l === "de");
      for (const cut of [false, true]) {
        const own = { ...fixture<ProjectCheck>("project-check.ok.json"), problems_truncated: cut };
        // The language's own list answers a run that carries --rows-locale; every other run answers as flowRig does.
        const r = rig({ checks: { project: passed("project", base), handover: passed("handover", { plan: plan(), saved: [] }) }, outcome: (req) => {
          if (req.args.includes("--rows-locale")) {
            return { json: own };
          }
          const verb = req.args[0] === "handover" ? `handover ${req.args[2]}` : req.args[0];
          return verb === "repair" ? { json: fixture("repair-apply.ok.json") } : verb === "handover plan" ? { json: plan() }
            : verb === "handover make" ? { json: { schema: "handover-make.v1", briefs: [made()] } } : {};
        } });
        await controller.handle("guidedStart", { locale: "de" }, r.ctx);
        assert.ok(r.runs.some((x) => x.args.includes("--rows-locale")), "the language list is read before the counts");
        const flow = r.state().guided!.flows[0];
        assert.equal(flow.atLeast, cut, cut ? "a cut own list stays a floor" : "a whole own list is exact");
        assert.equal(flow.forTranslator === null, cut);
        if (cut) {
          assert.match(flow.verdict!, /of at least \d+ problems fixed; 5 need your AI tool\./);
        }
      }
    } finally {
      sel.restore();
    }
  });

  it("raises the total to what the flow handled instead of clamping the translator count to zero (rows cut: still a floor)", async () => {
    const sel = captureSelect();
    try {
      // The plan lists 17 texts for German but the rows hold fewer: the briefs exceed the rows.
      const r = flowRig({ "handover plan": () => ({ json: plan({ briefs: [{ group: "brand_names", title: "Brand names", locale: "de",
        language: "German", part: 1, parts: 1, items: 500, items_in_group: 500 }] }) }),
      "handover make": () => ({ json: { schema: "handover-make.v1", briefs: [made({ items: 500 })] } }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const flow = r.state().guided!.flows[0];
      // Fix: the rows are fully loaded here, so the plan holding more texts than the rows is a different counting basis, not
      // a cut list: the total is raised to the floor but the verdict stays exact (no "at least", translator count 0).
      assert.equal(flow.atLeast, false);
      assert.ok(flow.total >= 500, "the total covers the briefed texts");
      assert.equal(flow.forTranslator, 0);
      assert.doesNotMatch(flow.verdict!, /at least/);
    } finally {
      sel.restore();
    }
  });
});

describe("Fix This Language halted flow and re-make arguments", () => {
  it("Check Result of the briefs a halted flow made keeps the halt while a planned brief was never made", async () => {
    const sel = captureSelect();
    try {
      // Part 1 is made, part 2 fails: the flow halts with one brief claimed and one never made.
      const r = flowRig({ "handover plan": () => ({ json: twoPlan() }),
        "handover make": (args) => args[args.indexOf("--part") + 1] === "1"
          ? { json: { schema: "handover-make.v1", briefs: [made({ id: "b1", part: 1, parts: 2, backup_run: "run-1" })] } }
          : { ok: false, code: 1, json: { schema: "handover-make.v1", briefs: [], error: "disk full." } } });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const halted = r.state().guided!.flows[0];
      assert.equal(halted.stage, "halted");
      assert.equal(halted.verdict, null);
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      const flow = r.state().guided!.flows[0];
      assert.equal(flow.stage, "halted", "part 2 was never made, so checking part 1 does not finish the flow");
      assert.equal(flow.verdict, null);
      assert.equal(flow.forTranslator, null, "the unmade part's texts are not counted as left for a translator");
      assert.deepEqual(flow.note!.fix, { label: "Try Again", op: "guidedStart" });
    } finally {
      sel.restore();
    }
  });

  it("a halted flow that made every planned brief is finished by a Check Result that checked each of them, and only by that", async () => {
    const sel = captureSelect();
    try {
      let checks = 0;
      const r = flowRig({ "handover plan": () => ({ json: twoPlan() }),
        "handover make": (args) => args[args.indexOf("--part") + 1] === "1"
          ? { json: { schema: "handover-make.v1", briefs: [made({ id: "b1", part: 1, parts: 2, backup_run: "run-1" })] } }
          : { ok: false, code: 1, json: { schema: "handover-make.v1", briefs: [], error: "disk full." } },
        // The first check passes (the card holds a result), the next is stopped, then one fails, then all pass.
        "handover check": () => {
          checks += 1;
          return checks === 2 ? { ok: false, reason: "cancel", code: null, json: null }
            : checks === 3 ? { ok: false, code: 1, json: null } : { json: result() };
        } });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      // Simulate the state the finding describes: the flow made everything it planned but is still halted.
      const flow = (r.ctx.memory as { guidedFlows: Record<string, { planned: number; keys: string[] }> }).guidedFlows.de;
      flow.planned = flow.keys.length;
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      assert.equal(r.state().guided!.flows[0].stage, "halted", "a stopped Check Result keeps the halt although the card holds an older result");
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      assert.equal(r.state().guided!.flows[0].stage, "halted", "a failed Check Result keeps the halt too");
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      const done = r.state().guided!.flows[0];
      assert.equal(done.stage, "done", "a Check Result that checked every brief clears the halt");
      assert.ok(done.verdict);
      assert.equal(done.note, null);
    } finally {
      sel.restore();
    }
  });

  it("a stopped Check Result keeps the halt", async () => {    const sel = captureSelect();
    try {
      const r = flowRig({ "handover plan": () => ({ json: twoPlan() }),
        "handover make": (args) => args[args.indexOf("--part") + 1] === "1"
          ? { json: { schema: "handover-make.v1", briefs: [made({ id: "b1", part: 1, parts: 2 })] } }
          : { ok: false, code: 1, json: { schema: "handover-make.v1", briefs: [], error: "disk full." } },
        "handover check": () => ({ ok: false, reason: "cancel", code: null, json: null }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      assert.equal(r.state().guided!.flows[0].stage, "halted");
    } finally {
      sel.restore();
    }
  });

  it("a re-make of a CHECKED first brief passes the first run as --root-run; a first make does not", async () => {
    const sel = captureSelect();
    try {
      let makes = 0;
      const r = flowRig({ "handover make": () => ({ json: { schema: "handover-make.v1", briefs: [made({ id: `b${++makes}`, backup_run: `run-${makes}` })] } }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      // The first brief must be checked before the hub can chain a re-make to its run.
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const mk = r.runs.filter((x) => x.args[2] === "make").map((x) => x.args);
      assert.ok(!mk[0].includes("--root-run"), "a first make names no root run");
      assert.deepEqual(mk[1].slice(mk[1].indexOf("--root-run"), mk[1].indexOf("--root-run") + 2), ["--root-run", "run-1"]);
    } finally {
      sel.restore();
    }
  });
});

describe("Fix This Language make, check and undo outcomes", () => {
  it("Fix This Language Again after the AI edited keeps the first backup run, so Undo restores the state before any edit", async () => {
    const sel = captureSelect();
    try {
      let makes = 0;
      const r = flowRig({ "handover make": () => ({ json: { schema: "handover-make.v1", briefs: [made({ id: `b${++makes}`, backup_run: `run-${makes}` })] } }),
        restore: () => ({ json: { schema: "restore.v1", project: "my_app", restored: 1, skipped: 0, files: [] } }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      // Again: a second brief and a second backup (of the AI-edited files) is made, but its run is not the one to restore.
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      assert.equal(makes, 2);
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      const before = r.runs.length;
      await controller.handle("guidedUndoAi", { locale: "de" }, r.ctx);
      const restore = r.runs.slice(before).find((x) => x.args[0] === "restore");
      assert.ok(restore, "an undo ran");
      assert.deepEqual(restore!.args.slice(0, 3), ["restore", "my_app", "--run=run-1"]);
    } finally {
      sel.restore();
    }
  });

  it("a failed re-make is a failure even when an older record is in the card, and its line is kept", async () => {
    const sel = captureSelect();
    try {
      let first = true;
      const r = flowRig({ "handover make": () => {
        if (first) {
          first = false;
          return { json: { schema: "handover-make.v1", briefs: [made()] } };
        }
        return { ok: false, code: 1, json: { schema: "handover-make.v1", briefs: [], error: "The backup failed: disk full." } };
      } });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const flow = r.state().guided!.flows[0];
      assert.equal(flow.briefs, "failed");
      assert.match(flow.note!.text, /The backup failed: disk full\./);
      assert.deepEqual(flow.briefKeys, []);
      assert.equal(flow.stage, "halted");
    } finally {
      sel.restore();
    }
  });

  it("Stop on a make ends the loop: the next brief's run is not started", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig({ "handover plan": () => ({ json: twoPlan() }), "handover make": () => ({ ok: false, reason: "cancel", code: null, json: null }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      assert.equal(r.runs.filter((x) => x.args[2] === "make").length, 1);
      const flow = r.state().guided!.flows[0];
      assert.equal(flow.briefs, "stopped");
      assert.equal(flow.stage, "halted");
      assert.deepEqual(flow.note!.fix, { label: "Try Again", op: "guidedStart" });
    } finally {
      sel.restore();
    }
  });

  it("Stop on a check ends the loop: the next brief is not checked; Stop on an undo leaves the next brief alone", async () => {
    const sel = captureSelect();
    try {
      let n = 0;
      const r = flowRig({ "handover plan": () => ({ json: twoPlan() }),
        "handover make": (args) => ({ json: { schema: "handover-make.v1", briefs: [made({ id: `b${args[args.indexOf("--part") + 1]}`,
          part: Number(args[args.indexOf("--part") + 1]), parts: 2, backup_run: `run-${args[args.indexOf("--part") + 1]}` })] } }),
        "handover check": () => (++n === 1 ? { ok: false, reason: "cancel", code: null, json: null } : { json: result() }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      assert.equal(r.runs.filter((x) => x.args[2] === "check").length, 1, "the second brief is not checked after Stop");
      assert.match(r.state().guided!.flows[0].note!.text, /Stopped while the briefs were checked/);
    } finally {
      sel.restore();
    }
  });

  it("shows no Undo for a result whose Undo belongs to another backup run, with the reason in its place", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig({ "handover check": () => ({ json: result({ undo: { available: true, run_id: "run-2", undone: false, reason: null, command: "x" } }) }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      const s = r.state();
      assert.equal(s.guided!.flows[0].canUndoAi, false);
      const card = s.handover!.cards.find((c) => c.key === DE)!;
      assert.equal(card.result!.undo.available, false);
      assert.ok(card.result!.undo.reason, "a reason line takes the button's place");
      assert.ok(!card.result!.actions.some((a) => a.id === "undo"));
    } finally {
      sel.restore();
    }
  });
});

describe("Fix This Language owns its briefs while it runs", () => {
  it("lists the language as busy while the flow runs and refuses a stale Make Brief of the same language", async () => {
    const sel = captureSelect();
    try {
      let busy: string[] = [];
      let refused = 0;
      const r = flowRig();
      const answer = r.ctx.run;
      r.ctx.run = async (req) => {
        if (req.args[2] === "make") {
          busy = r.state().guided!.busyLocales;
          const before = r.runs.length;
          await controller.handle("makeBrief", { card: DE }, r.ctx);
          refused = r.runs.length - before;
        }
        return answer(req);
      };
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      assert.deepEqual(busy, ["de"]);
      assert.equal(refused, 0, "no second make started by the stale click");
      assert.deepEqual(r.state().guided!.busyLocales, []);
    } finally {
      sel.restore();
    }
  });
});

// ---- the screen -----------------------------------------------------------------------------------

/** Every screen string fragment, merged as the extension merges them. */
function strings(): Record<string, string> {
  const dir = path.join(DASHBOARD, "strings");
  return Object.assign({}, ...fs.readdirSync(dir).filter((f) => f.endsWith(".en.json"))
    .map((f) => JSON.parse(fs.readFileSync(path.join(dir, f), "utf8"))));
}

/** A loaded Problems screen. */
function screen() {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const send = (msg: Record<string, unknown>) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "audit", active: "problems", dev: false, features: { translation: true, options: {} }, strings: strings(),
    tabs: [{ id: "problems", label: "Problems", count: 9 }],
    frame: { project: { name: "my_app", folder: "D:\\my_app" }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
  let version = 0;
  const panel = () => root.findAll((el) => el.getAttribute("role") === "tabpanel" && el.getAttribute("data-tab") === "problems")[0];
  return { posted, panel, show(state: unknown) { version += 1; send({ type: "tab", tab: "problems", version, state: { ...(state as object), confirm: null } }); },
    ops: () => posted.filter((m) => m.type === "op") };
}

function buttons(node: FakeElement, label: string): FakeElement[] {
  return node.findAll((el) => el.tagName === "button" && el.textContent === label);
}

describe("Fix This Language screen", () => {
  it("draws one Fix This Language button per language, with its texts, and sends the language on the click", () => {
    const s = screen();
    const state = rig().state();
    s.show(state);
    const card = s.panel().findAll((el) => el.classList.contains("pr-guided-fold"))[0];
    assert.ok(card, "the card is drawn");
    assert.match(card.textContent, /For a language you do not read/);
    const start = buttons(card, "Fix This Language");
    assert.equal(start.length, state.guided!.offers.length);
    start[0].click();
    assert.deepEqual(s.ops().map((m) => [m.op, m.args]), [["guidedStart", { locale: state.guided!.offers[0].locale }]]);
    // Each language has its own slot for the run bar, notice and Undo line.
    assert.equal(card.findAll((el) => String(el.getAttribute("data-anchor")).startsWith("guided:")).length, state.guided!.offers.length);
  });

  it("draws the steps, progress, verdict, the brief with Copy Brief and the one paste sentence, and leaves the brief out of the other card", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig();
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const s = screen();
      s.show(r.state());
      const card = s.panel().findAll((el) => el.classList.contains("pr-guided-fold"))[0];
      assert.match(card.textContent, /Fix by rule \(backup and Undo\): done/);
      assert.match(card.textContent, /Make briefs for your AI coding tool \(backup first\): done/);
      assert.match(card.textContent, /Check Result after your AI tool edited the files: waiting/);
      assert.match(card.textContent, /Problems fixed/);
      assert.match(card.textContent, /problems fixed; 5 need your AI tool;/);
      assert.match(card.textContent, /Started \d{1,2}:\d{2} (AM|PM)/);
      assert.equal(buttons(card, "Copy Brief").length, 1);
      assert.equal(buttons(card, "Open Brief File").length, 1);
      // The paste sentence is said once, and the brief's own Check Result button and sentence are left out.
      assert.equal((card.textContent.match(/Paste into your AI coding tool, then press Check Result\./g) || []).length, 1);
      assert.doesNotMatch(card.textContent, /Paste the brief into your AI coding tool/);
      assert.equal(buttons(card, "Check Result").length, 1);
      buttons(card, "Check Result")[0].click();
      buttons(card, "Copy Brief")[0].click();
      assert.deepEqual(s.ops().map((m) => [m.op, m.args]), [["guidedCheck", { locale: "de" }], ["copyBrief", { card: DE }]]);
      // The Brief for AI Tool card no longer draws the brief the flow owns, and says so.
      const brief = s.panel().findAll((el) => el.classList.contains("pr-brief-fold"))[0];
      assert.ok(brief, "the other card still draws the French brief");
      assert.doesNotMatch(brief.textContent, /in German/);
      assert.match(brief.textContent, /1 brief is shown in Fix This Language\./);
      // One data-anchor per brief: the brief's slot is drawn once.
      assert.equal(s.panel().findAll((el) => el.getAttribute("data-anchor") === "handover:" + DE).length, 1);
    } finally {
      sel.restore();
    }
  });

  it("after Check Result shows the combined verdict, the next action and one Undo AI Edits button", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig();
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      await controller.handle("guidedCheck", { locale: "de" }, r.ctx);
      const s = screen();
      s.show(r.state());
      const card = s.panel().findAll((el) => el.classList.contains("pr-guided-fold"))[0];
      assert.match(card.textContent, /problems fixed; 2 need your AI tool;/);
      assert.match(card.textContent, /still open after the AI edits/);
      assert.equal(buttons(card, "Undo AI Edits").length, 1, "one Undo AI Edits for the language");
      buttons(card, "Undo AI Edits")[0].click();
      assert.deepEqual(s.ops().map((m) => m.op), ["guidedUndoAi"]);
    } finally {
      sel.restore();
    }
  });

  it("an error line sits in the flow's card with its Try Again", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig({ "handover make": () => ({ ok: false, code: 1, json: { briefs: [], error: "The backup of app_de.arb failed: disk full." } }) });
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const s = screen();
      s.show(r.state());
      const card = s.panel().findAll((el) => el.classList.contains("pr-guided-fold"))[0];
      assert.match(card.textContent, /The backup of app_de\.arb failed: disk full\. Nothing was changed\./);
      buttons(card, "Try Again")[0].click();
      assert.deepEqual(s.ops().map((m) => [m.op, m.args]), [["guidedStart", { locale: "de" }]]);
    } finally {
      sel.restore();
    }
  });
});

describe("Fix This Language screen, review fixes", () => {
  it("draws the click's run slot above the flow block so 'the line above' is true", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig();
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const s = screen();
      s.show(r.state());
      const card = s.panel().findAll((el) => el.classList.contains("pr-guided-fold"))[0];
      const lang = card.findAll((el) => el.classList.contains("pr-guided-lang"))[0];
      const kids = lang.children as FakeElement[];
      const slot = kids.findIndex((k: FakeElement) => k.getAttribute("data-anchor") === "guided:de");
      const flowAt = kids.findIndex((k: FakeElement) => k.findAll((el) => el.classList.contains("pr-guided-flow")).length > 0 || k.classList.contains("pr-guided-flow"));
      assert.ok(slot >= 0 && flowAt >= 0 && slot < flowAt, "the run slot comes before the flow block");
    } finally {
      sel.restore();
    }
  });

  it("gives the reason Fix This Language is off inside the card, with its Reload Window button", () => {
    const s = screen();
    s.show({ ...rig().state(), outdated: { text: "This window is older than the installed version." } });
    const card = s.panel().findAll((el) => el.classList.contains("pr-guided-fold"))[0];
    assert.match(card.textContent, /This window is older than the installed version\./);
    assert.ok(buttons(card, "Reload Window").length > 0, "the reason carries its fix");
    assert.ok(buttons(card, "Fix This Language").every((b) => b.getAttribute("disabled") !== null && b.getAttribute("disabled") !== undefined));
  });

  it("disables Brief for AI Tool of a language the running flow owns and says why; the progress counts only briefs drawn there", async () => {
    const sel = captureSelect();
    try {
      const r = flowRig();
      await controller.handle("guidedStart", { locale: "de" }, r.ctx);
      const state = r.state();
      // The French brief is drawn in the Brief card; the German one lives in the flow's card and is not counted there.
      const s = screen();
      s.show({ ...state, guided: { ...state.guided!, busyLocales: ["fr"] } });
      const brief = s.panel().findAll((el) => el.classList.contains("pr-brief-fold"))[0];
      assert.match(brief.textContent, /Fix This Language is making the briefs for French/);
      assert.ok(buttons(brief, "Brief for AI Tool").every((b) => b.getAttribute("disabled") !== null && b.getAttribute("disabled") !== undefined));
      assert.match(brief.textContent, /0 of 1/, "only the one brief drawn here is counted");
    } finally {
      sel.restore();
    }
  });
});
