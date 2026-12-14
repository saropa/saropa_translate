/*
 * The "checker was updated" note on Problems: the model rule that decides when the card shows it. The versions come
 * from the hub (project-check `checker`), so this tests only the comparison, never a version constant.
 */
import * as assert from "node:assert/strict";
import * as fs from "node:fs";
import { describe, it } from "node:test";
import * as path from "node:path";

import { REPO } from "./helpers";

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

  // The note's words must hold in every state it shows in: they say the checker was updated, that the list may
  // differ with no file changed, and that this check judged every text again. It is neutral info: no button, so
  // the strings hold no button label and no "Re-check" instruction.
  it("the note says what changed and that every text was judged again, and offers no button", () => {
    const strings = JSON.parse(fs.readFileSync(path.join(REPO, "dashboard", "strings", "problems.en.json"), "utf8"));
    const note: string = strings["problems.checker.note"];
    assert.match(note, /checker was updated/);
    assert.match(note, /may differ/);
    assert.match(note, /no file changed/);
    assert.match(note, /judged every text again/);
    assert.doesNotMatch(note, /Re-check/);
    assert.equal(strings["problems.checker.button"], undefined);
  });
});
