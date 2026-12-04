/*
 * Audit > Problems, the doubled plural form card: its count and files, the inline confirmation, the
 * write gate (Allow Changes in the same card), the run and the result line, and what the screen draws.
 *
 * Isolation (repo rule 2): no process starts and no file is written; the run service and checks are fakes.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { controller } from "../../src/screens/tabs/problems";
import { pluralApplyResult } from "../../src/screens/tabs/problemsModel";
import { AT, passed, repairsData, rig } from "./problemsFixtures";

/** A preview with two files to fix: Bengali lists one of its two changes, French comes from an older tool (no rows). */
const PLURALS = { schema: "plural-forms.v1" as const, texts: 3, left: 2,
  files: [{ resource: "lib/l10n/app_bn.arb", locale: "bn", texts: 2, more: 1,
    values: [{ key: "k", before: "{n, plural, =1{a} one{{n} b} other{c}}", after: "{n, plural, one{{n} b} other{c}}" }] },
  { resource: "lib/l10n/app_fr.arb", locale: "fr", texts: 1 }] };

/** Checks with that preview; *approved* false: changes to the project are not allowed yet. */
function checks(approved = true) {
  return { repairs: passed("repairs", repairsData({ plurals: PLURALS })),
    review: passed("review", { approval: { approved, name: "my_app" }, exportFolder: null } as unknown) };
}

describe("Problems: doubled plural forms", () => {
  it("shows the count, the files with each change before and after, and nothing when there is nothing to fix", () => {
    const s = rig({ checks: checks() }).state();
    assert.deepEqual(s.plurals, { texts: 3, left: 2, readOnly: false,
      files: [{ file: "lib/l10n/app_bn.arb", locale: "bn", texts: 2, more: 1,
        changes: [{ key: "k", before: "{n, plural, =1{a} one{{n} b} other{c}}", after: "{n, plural, one{{n} b} other{c}}" }] },
      // An older tool sends no rows: nothing was left out of a list, so the card shows the file and count alone.
      { file: "lib/l10n/app_fr.arb", locale: "fr", texts: 1, more: 0, changes: [] }] });
    assert.equal(rig().state().plurals, null);
  });

  it("after the fix, keeps only the sentence on texts left for a hand edit until a newer check", () => {
    const r = rig({ checks: checks() });
    // The fix ran against this check's counts (doPlurals records the check time it acted on).
    (r.ctx.memory as Record<string, unknown>).pluralsDoneAt = AT;
    assert.deepEqual(r.state().plurals, { texts: 0, files: [], left: 2, readOnly: false });
    // With nothing left for a hand edit the card goes.
    const none = { ...PLURALS, left: 0 };
    const r2 = rig({ checks: { ...checks(), repairs: passed("repairs", repairsData({ plurals: none })) } });
    (r2.ctx.memory as Record<string, unknown>).pluralsDoneAt = AT;
    assert.equal(r2.state().plurals, null);
  });

  it("keeps the card for texts left for a hand edit alone, and its button then asks nothing", async () => {
    const leftOnly = { schema: "plural-forms.v1" as const, texts: 0, files: [], left: 4 };
    const r = rig({ checks: { ...checks(), repairs: passed("repairs", repairsData({ plurals: leftOnly })) } });
    assert.deepEqual(r.state().plurals, { texts: 0, left: 4, readOnly: false, files: [] });
    await controller.handle("fixPlurals", {}, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.equal(r.runs.length, 0);
  });

  it("writes only after the inline confirmation, and keeps the question in the card", async () => {
    const r = rig({ checks: checks() });
    await controller.handle("fixPlurals", {}, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.confirms.length, 1);
    assert.equal(controller.anchor!("fixPlurals", {}, r.ctx), "plurals");
  });

  it("stops at Allow Changes when changes to the project are not allowed", async () => {
    const r = rig({ checks: checks(false) });
    await controller.handle("fixPlurals", {}, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.equal(r.runs.length, 0);
    assert.match(r.state().notice!.text, /Allow Changes/);
  });

  it("reads the apply document and nothing else", () => {
    assert.equal(pluralApplyResult({ schema: "repair-apply.v1" }), null);
    assert.deepEqual(pluralApplyResult({ schema: "plural-forms-apply.v1", texts: 3, files: [{}, {}], failed: [], refused: null, backup: "B" }),
      { texts: 3, files: 2, failed: [], refused: null, backup: "B" });
  });
});
