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
import { passed, repairsData, rig } from "./problemsFixtures";

/** A preview with two files to fix. */
const PLURALS = { schema: "plural-forms.v1" as const, texts: 3,
  files: [{ resource: "lib/l10n/app_bn.arb", locale: "bn", texts: 2 }, { resource: "lib/l10n/app_fr.arb", locale: "fr", texts: 1 }] };

/** Checks with that preview; *approved* false: changes to the project are not allowed yet. */
function checks(approved = true) {
  return { repairs: passed("repairs", repairsData({ plurals: PLURALS })),
    review: passed("review", { approval: { approved, name: "my_app" }, exportFolder: null } as unknown) };
}

describe("Problems: doubled plural forms", () => {
  it("shows the count and files, and nothing when there is nothing to fix", () => {
    const s = rig({ checks: checks() }).state();
    assert.deepEqual(s.plurals, { texts: 3, readOnly: false,
      files: [{ file: "lib/l10n/app_bn.arb", texts: 2 }, { file: "lib/l10n/app_fr.arb", texts: 1 }] });
    assert.equal(rig().state().plurals, null);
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
