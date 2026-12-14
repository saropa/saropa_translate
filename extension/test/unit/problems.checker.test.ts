/*
 * The "checker was updated" note on Problems: the model rule that decides when the card shows it. The versions come
 * from the hub (project-check `checker`), so this tests only the comparison, never a version constant.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { checkerWasUpdated } from "../../src/screens/tabs/problemsModel";

describe("checker updated note", () => {
  it("shows when the last check was judged by another checker version", () => {
    assert.equal(checkerWasUpdated({ checker: { version: "18", last_version: "17" } }), true);
  });

  it("shows when the last check's record predates the version field", () => {
    assert.equal(checkerWasUpdated({ checker: { version: "18", last_version: "" } }), true);
  });

  it("stays off after the re-check, when both checks used the same checker", () => {
    assert.equal(checkerWasUpdated({ checker: { version: "18", last_version: "18" } }), false);
  });

  it("stays off on the first check, with an older tool, and with no result", () => {
    assert.equal(checkerWasUpdated({ checker: { version: "18", last_version: null } }), false);
    assert.equal(checkerWasUpdated({}), false);
    assert.equal(checkerWasUpdated(null), false);
  });
});
