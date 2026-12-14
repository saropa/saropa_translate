/**
 * Problems rows carry the repair tool's data: why a row has no safe fix (so it can say so and offer the next
 * step), and the split of the fixes into those written by rule and those a person reads first (needs_review).
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { ProjectCheck } from "../../src/checks/types";
import { buildRows, splitFixes } from "../../src/screens/tabs/problemsModel";
import { fixture, repairsData } from "./problemsFixtures";

/** The rows of the fixture check joined with the given repairs. */
function rows(repairs = repairsData()) {
  return buildRows(fixture<ProjectCheck>("project-check.ok.json"), repairs, () => "ref", false);
}

describe("problem rows: repair reasons and the review split", () => {
  it("puts the skip reason and its sentence on the row without a fix, and only there", () => {
    const all = rows();
    assert.deepEqual(all.find((r) => r.id === "p-07a8a3536d3d47fe")!.skip,
      { reasonKey: "repair.skip.ambiguous_position", reason: "The place for the missing part is not certain." });
    assert.deepEqual(all.filter((r) => r.skip).map((r) => r.id).sort(), ["p-07a8a3536d3d47fe", "p-53e425ea32d96edc"]);
    assert.ok(all.every((r) => !(r.skip && r.repair)));
  });

  it("keeps the key of an older tool's reason and no sentence", () => {
    const old = repairsData({ skipped: [{ problem_id: "p-53e425ea32d96edc", reason_key: "repair.skip.no_safe_fix" }] });
    assert.deepEqual(rows(old).find((r) => r.id === "p-53e425ea32d96edc")!.skip,
      { reasonKey: "repair.skip.no_safe_fix", reason: null });
  });

  // Owner decision (2026-12-14): "There is no person! The tool has to fix these." Flagged fixes are written with the rest.
  it("writes every fix, flagged ones included, and leaves rows without a fix out", () => {
    const all = rows();
    const got = splitFixes(all);
    assert.ok(all.some((r) => r.repair?.kind === "add_plural_form"), "the fixture has a flagged plural fix");
    assert.ok(all.every((r) => !r.repair?.needsReview));
    assert.equal(got.review.length, 0);
    assert.equal(got.byRule.length, all.filter((r) => r.repair).length);
  });

  it("gives two empty lists and no reasons without repair data", () => {
    const none = buildRows(fixture<ProjectCheck>("project-check.ok.json"), null, () => "ref", false);
    assert.deepEqual(splitFixes(none), { byRule: [], review: [] });
    assert.ok(none.every((r) => !r.skip));
  });
});
