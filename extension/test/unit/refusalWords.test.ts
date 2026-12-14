/*
 * The helper's validator strings must never reach a person: each becomes a plain sentence, and a line the helper
 * already worded in plain words passes through unchanged.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { plainProblems } from "../../src/services/refusalWords";
import { t } from "./helpers";

describe("plainProblems", () => {
  it("turns the scope.project validator line into a plain sentence", () => {
    const out = plainProblems(["scope.project: must be null or a registry project name"], t);
    assert.deepEqual(out, ["the job did not name its project in a form the helper accepts"]);
    assert.ok(!out.join(" ").includes("scope."));
  });

  it("maps every other validator line to a sentence, drops repeats and keeps plain lines", () => {
    const out = plainProblems(["scope.locales: must list one or more locales", "scope.locales: a locale is listed twice",
      "limits.max_attempts: must be a whole number of 1 or more", "A job for this project is already in the line."], t);
    assert.deepEqual(out, ["the job did not name its languages in a form the helper accepts",
      "the helper could not accept the job as sent", "A job for this project is already in the line."]);
  });

  it("answers an empty list with an empty list", () => {
    assert.deepEqual(plainProblems(undefined, t), []);
  });
});
