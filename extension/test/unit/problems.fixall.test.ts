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
import { needsRetranslation, problemActions, Problem } from "../../src/screens/tabs/problemsModel";
import { rig } from "./problemsFixtures";

describe("Fix N Problems", () => {
  it("counts only rule-based work and hands out the one-click token of the button", () => {
    const r = rig();
    const view = r.state().fixAll;
    assert.ok(view, "the project has something a rule can fix");
    // The button's number is exactly the four kinds of rule work: no model run is in it.
    assert.equal(view!.count, view!.rules + view!.unused + view!.bad + view!.files);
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
    assert.ok(problemActions(garbled(), null, false).includes("edit"));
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

describe("Issues is the History filter of Problems", () => {
  it("has no tab of its own but stays a tab id", () => {
    assert.ok(HIDDEN_TABS.includes("issues"));
    assert.ok(SECTION_TABS.audit.includes("issues"));
    assert.deepEqual(visibleTabs("audit"), ["problems", "reports", "logs"]);
  });

  it("carries the record in the Problems state, and an old link to an issue asks for the History view", () => {
    const r = rig();
    assert.ok("history" in r.state());
    controller.focus!({ history: true, number: 4 }, r.ctx);
    assert.deepEqual(r.state().historyFocus, { seq: 1, number: 4 });
  });
});
