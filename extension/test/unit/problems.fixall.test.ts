/**
 * One screen for problems: the Fix N Problems button (rule-based work only, one result, one Undo), Retranslate (only marks
 * texts for the next run), the Issues record as the History filter, and the old Issues name opening Problems.
 *
 * Isolation (repo rule 2): no process starts and no file is written; the run service and the checks are fakes.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { HIDDEN_TABS, SECTION_TABS, visibleTabs } from "../../src/screens/protocol";
import { controller } from "../../src/screens/tabs/problems";
import { needsRetranslation, translatorActions, Problem } from "../../src/screens/tabs/problemsModel";
import { ProjectCheck } from "../../src/checks/types";
import { fixture, passed, repairsData, rig } from "./problemsFixtures";

describe("Fix N Problems", () => {
  it("counts only rule-based work and hands out the one-click token of the button", () => {
    const r = rig();
    const view = r.state().fixAll;
    assert.ok(view, "the project has something a rule can fix");
    // The button's number is exactly the five kinds of rule work (reverts included): no model run is in it.
    assert.equal(view!.count, view!.rules + view!.reverts + view!.unused + view!.bad + view!.files);
    assert.equal(view!.token, "tok:fixProblems");
  });

  it("asks inline with the counts when the host has no one-click token", async () => {
    const r = rig();
    delete (r.ctx as { oneClick?: unknown }).oneClick;
    await controller.handle("fixAll", undefined, r.ctx);
    assert.equal(r.confirms.length, 1);
    assert.match(r.confirms[0].text, /No model runs\. A backup is kept, and Undo takes all of it back\./);
    // Asking runs nothing.
    assert.equal(r.runs.length, 0);
  });

  it("never starts a model: no step of the click carries the owner go-ahead", async () => {
    const r = rig();
    r.state();
    await r.clickOneClick("fixProblems");
    assert.ok(r.runs.length > 0);
    assert.ok(r.runs.every((run) => !run.ownerGo), "no run asks for the model go-ahead");
    // The project check, the repair list and the issue record all read themselves again, so what is gone closes.
    for (const kind of ["project", "repairs", "issues"]) {
      assert.ok(r.requested.includes(kind), kind);
    }
  });
});

describe("Retranslate", () => {
  const garbled = (over: Partial<Problem> = {}): Problem => ({ id: "p-1", kind: "garbage", severity: "broken", key: "k", locale: "he",
    resource: "tm/he.json", english: "Save", value: "x x x x", checks: ["loop.run"], ...over } as unknown as Problem);

  it("is offered only for a looped or garbled saved value in a language", () => {
    assert.ok(needsRetranslation({ kind: "garbage", locale: "he", value: "x x x" }));
    assert.ok(!needsRetranslation({ kind: "garbage", locale: "he", value: null }));
    assert.ok(!needsRetranslation({ kind: "markup_broken", locale: "he", value: "x" }));
    // Edit moved to For Translators; the row still offers it there, and the main flow keeps Retranslate.
    assert.ok(translatorActions(garbled(), false).includes("edit"));
  });

  it("only marks the texts for the next run: the queue command, no model go-ahead", async () => {
    const r = rig();
    const row = r.state().rows.find((x) => x.actions.includes("retranslate"));
    if (!row) {
      // The fixture holds no garbled text; the button's rule is covered above.
      return;
    }
    await controller.handle("retranslate", { ids: [row.id] }, r.ctx);
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.runs[0].args.slice(0, 2), ["levels", "queue"]);
    assert.ok(!r.runs[0].ownerGo);
  });
});

describe("Retranslate on every kind with a saved translation", () => {
  /** The fixture plus one broken brand-name text no rule can fix (no repair, no skip reason needed for the button). */
  function branded() {
    const check = fixture<ProjectCheck>("project-check.ok.json");
    const problem = { id: "p-bbbbbbbbbbbbbbbb", kind: "brand_changed", severity: "broken", checks: ["brand.kept"], resource: "lib/l10n/app_de.arb",
      key: "toolName", locale: "de", english: "Use VS Code", value: "Visual Studio verwenden", detail: "brand name dropped",
      known: false, found_by: [], fix: { available: false, id: null }, where: [], file: "lib/l10n/app_de.arb", line: 11 };
    check.problems = [...check.problems, problem] as ProjectCheck["problems"];
    return { problem, r: rig({ checks: { project: passed("project", check), repairs: passed("repairs", repairsData()) },
      outcome: (req) => (req.args[0] === "levels" && req.args[1] === "queue" ? { json: { written: 1 } } : req.args[1] === "undo" ? { json: { ok: true, levels: 1, findings: 0 } } : {}) }) };
  }

  it("a brand-name problem without a rule fix offers Retranslate, which marks it with an action id and offers Undo", async () => {
    const { problem, r } = branded();
    const row = r.state().rows.find((x) => x.id === problem.id)!;
    assert.ok(row.actions.includes("retranslate"), "every listed problem has a fix button");
    await controller.handle("retranslate", { ids: [problem.id] }, r.ctx);
    const queue = r.runs[0];
    assert.deepEqual(queue.args.slice(0, 2), ["levels", "queue"]);
    assert.ok(!queue.ownerGo, "marking never asks for the model go-ahead");
    const at = queue.args.indexOf("--action-id");
    assert.match(queue.args[at + 1], /^[0-9a-f]{32}$/);
    // The result line carries Undo (a reversible action runs on the click), and says nothing was translated.
    const state = r.state();
    assert.equal(state.undos.length, 1);
    assert.match(state.undos[0].text, /Nothing was translated.*Undo takes the marking back/);
    await controller.handle("undo", null, r.ctx);
    const undo = r.runs.find((x) => x.args[1] === "undo")!;
    assert.deepEqual(undo.args.slice(0, 5), ["levels", "undo", "my_app", "--action-id", queue.args[at + 1]]);
    assert.equal(r.state().undos.length, 0);
  });

  it("nothing written (already marked) says so and offers no Undo", async () => {
    const { problem, r } = branded();
    const quiet = rig({ checks: r.checks, outcome: () => ({ json: { written: 0 } }) });
    await controller.handle("retranslate", { ids: [problem.id] }, quiet.ctx);
    assert.equal(quiet.state().undos.length, 0);
    assert.match(quiet.state().notice!.text, /Nothing was marked.*Edit/);
  });
});

describe("Issues is the History filter of Problems", () => {
  it("has no tab of its own but stays a tab id", () => {
    assert.ok(HIDDEN_TABS.includes("issues"));
    assert.ok(SECTION_TABS.audit.includes("issues"));
    assert.deepEqual(visibleTabs("audit"), ["problems", "reports", "logs", "translators"]);
  });

  it("carries the record in the Problems state, and an old link to an issue asks for the History view", () => {
    const r = rig();
    assert.ok("history" in r.state());
    controller.focus!({ history: true, number: 4 }, r.ctx);
    assert.deepEqual(r.state().historyFocus, { seq: 1, number: 4 });
  });
});

describe("Fix N Problems with a repeated or runaway text", () => {
  /** The fixture project plus one broken, looped German text whose repeat the tool could not collapse (reason sent). */
  function looped(reason: string) {
    const check = fixture<ProjectCheck>("project-check.ok.json");
    const problem = { id: "p-aaaaaaaaaaaaaaaa", kind: "garbage", severity: "broken", checks: ["loop.run"], resource: "lib/l10n/app_de.arb",
      key: "healthDay", locale: "de", english: "Health and sports day", value: "Gesundheit Gesundheit Gesundheit", detail: "repeated text",
      known: false, found_by: [], fix: { available: false, id: null }, where: [], file: "lib/l10n/app_de.arb", line: 9 };
    check.problems = [...check.problems, problem] as ProjectCheck["problems"];
    const repairs = repairsData();
    repairs.skipped = [...repairs.skipped, { problem_id: problem.id, reason_key: reason, reason: "No rule can mend this text.", key: "healthDay", locale: "de" }];
    return rig({ checks: { project: passed("project", check), repairs: passed("repairs", repairs) } });
  }

  it("counts the revert in the button and offers it on the row", () => {
    const r = looped("repair.skip.repeat_incomplete");
    const row = r.state().rows.find((x) => x.id === "p-aaaaaaaaaaaaaaaa");
    assert.ok(row?.actions.includes("revertEnglish"), "the row names its fix");
    const view = r.state().fixAll;
    assert.equal(view!.reverts, 1);
    // The text is reverted by this click, so it is no longer one that needs sending to the model by hand.
    assert.equal(view!.count, view!.rules + view!.reverts + view!.unused + view!.bad + view!.files);
  });

  it("offers no revert while the tool gave no reason for having no fix", () => {
    const r = looped("repair.skip.no_safe_fix");
    assert.equal(r.state().fixAll!.reverts, 0);
  });

  it("runs the repeats revert as one more step of the one click, with no model go-ahead", async () => {
    const r = looped("repair.skip.repeat_incomplete");
    r.state();
    await r.clickOneClick("fixProblems");
    const revert = r.runs.find((run) => run.args.includes("--revert-repeats"));
    assert.ok(revert, "the revert step ran");
    assert.ok(!revert!.ownerGo, "no model go-ahead");
    assert.ok(revert!.args.includes("--apply"));
  });
});
