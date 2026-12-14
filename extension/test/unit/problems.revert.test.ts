/**
 * Revert to English (bug 29): only a broken script_wrong row whose checks are the foreign-letters check (with the
 * wrong-script check beside it) offers the bulk way back to English; every other row keeps its usual actions. The
 * arguments name the tool's own flag and the select file, so one run takes every chosen text back.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { Problem, problemActions, repeatRevertable, revertEnglishArgs, revertable } from "../../src/screens/tabs/problemsModel";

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

describe("Revert to English for repeated or runaway texts", () => {
  const LOOP = "repair.skip.repeat_incomplete";

  it("is offered for a garbage row with only repeat checks and no rule fix", () => {
    assert.ok(repeatRevertable(row("garbage", "broken", ["loop.run"]), LOOP));
    assert.ok(repeatRevertable(row("garbage", "broken", ["loop.echo", "loop.doubled"]), LOOP));
    assert.ok(repeatRevertable(row("garbage", "broken", ["length.blowup", "length.ratio"]), "repair.skip.still_broken"));
    // A word said twice in a row is a repeat check too (the tool's LOOP_CHECKS holds loop.adjacent).
    assert.ok(repeatRevertable(row("garbage", "broken", ["loop.adjacent"]), LOOP));
  });

  it("is not offered while the tool has not said why it has no fix, or for another reason", () => {
    // A text with a rule fix has no skip reason at all; it keeps its Fix, good words are never thrown away.
    assert.ok(!repeatRevertable(row("garbage", "broken", ["loop.run"]), null));
    assert.ok(!repeatRevertable(row("garbage", "broken", ["loop.run"]), undefined));
    assert.ok(!repeatRevertable(row("garbage", "broken", ["loop.run"]), "repair.skip.no_safe_fix"));
  });

  it("is not offered when anything but a repeat is wrong, for a warning, or for another kind", () => {
    assert.ok(!repeatRevertable(row("garbage", "broken", ["loop.run", "leak.commentary"]), LOOP));
    assert.ok(!repeatRevertable(row("garbage", "warning", ["loop.repeat"]), LOOP));
    assert.ok(!repeatRevertable(row("markup_broken", "broken", ["loop.run"]), LOOP));
    assert.ok(!repeatRevertable(row("garbage", "broken", []), LOOP));
  });

  it("sends the select file to the repeats flag in one run", () => {
    assert.deepEqual(revertEnglishArgs("proj", "sel.json", true),
      ["repair", "--revert-repeats", "--apply", "--select", "sel.json", "--json", "--", "proj"]);
  });
});
