/**
 * Revert to English (bug 29): only a broken script_wrong row whose checks are the foreign-letters check (with the
 * wrong-script check beside it) offers the bulk way back to English; every other row keeps its usual actions. The
 * arguments name the tool's own flag and the select file, so one run takes every chosen text back.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { Problem, problemActions, revertEnglishArgs, revertable } from "../../src/screens/tabs/problemsModel";

/** A problem row with only the fields the action rules read. */
function row(kind: string, severity: string, checks: string[]): Problem {
  return { id: "p-1", kind, severity, key: "k", locale: "he", resource: "tm/he.json", english: "Save", value: "x", checks } as unknown as Problem;
}

describe("Revert to English", () => {
  it("is offered for a broken text holding letters of another script", () => {
    assert.ok(revertable(row("script_wrong", "broken", ["script.foreign_letters"])));
    assert.ok(revertable(row("script_wrong", "broken", ["script.foreign_letters", "script.wrong"])));
    assert.ok(problemActions(row("script_wrong", "broken", ["script.foreign_letters"]), null, false).includes("revertEnglish"));
  });

  it("is not offered for a script variety problem, a warning, another kind or a row without check ids", () => {
    assert.ok(!revertable(row("script_wrong", "broken", ["script.variant"])));
    assert.ok(!revertable(row("script_wrong", "broken", ["script.foreign_letters", "script.variant"])));
    assert.ok(!revertable(row("script_wrong", "warning", ["script.wrong"])));
    assert.ok(!revertable(row("markup_broken", "broken", ["script.foreign_letters"])));
    assert.ok(!revertable(row("script_wrong", "broken", [])));
  });

  it("sends the select file to the tool's revert flag in one run", () => {
    assert.deepEqual(revertEnglishArgs("proj", "sel.json"),
      ["repair", "--revert-script", "--apply", "--select", "sel.json", "--json", "--", "proj"]);
  });
});
