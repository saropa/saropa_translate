/*
 * Run bars, failures, result lines and questions belong to the card of the control that was clicked
 * (owner rule): every tab names that card through TabController.anchor, and the host carries it to the
 * run and the confirmation. This file checks the anchor of each control of Settings, Overview, Problems,
 * Issues, Reports, Review, Translate and Benchmark, and that a tab's own result line keeps the anchor of its click.
 *
 * Isolation (repo rule 2): nothing runs; the controllers' anchor functions are pure and read only the
 * op, its args and the tab's memory.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { TabContext, TabController } from "../../src/screens/tab";
import { controller as benchmark } from "../../src/screens/tabs/benchmark";
import { controller as finish } from "../../src/screens/tabs/finish";
import { controller as issues } from "../../src/screens/tabs/issues";
import { controller as overview } from "../../src/screens/tabs/overview";
import { controller as problems } from "../../src/screens/tabs/problems";
import { controller as reports } from "../../src/screens/tabs/reports";
import { controller as review } from "../../src/screens/tabs/review";
import { controller as settings } from "../../src/screens/tabs/settings";
import { controller as translate } from "../../src/screens/tabs/translate";

/** The one thing the anchor functions read from a context: the tab's memory. */
function ctxWith(memory: Record<string, unknown> = {}): TabContext {
  return { memory } as unknown as TabContext;
}

/** The anchor a controller gives one op. */
function at(c: TabController, op: string, args: unknown = null, memory: Record<string, unknown> = {}): string | null {
  assert.ok(c.anchor, `${c.id} names no anchors`);
  return c.anchor!(op, args, ctxWith(memory));
}

describe("every tab anchors its controls to their own card", () => {
  it("Benchmark: Compare, each model's row, the request count and the result tools name their own card", () => {
    assert.equal(at(benchmark, "compare"), "setup");
    assert.equal(at(benchmark, "download", { id: "B" }), "model-B");
    // Two Count Requests buttons: beside Compare Models, and the full-size test's.
    assert.equal(at(benchmark, "preview", { size: "small" }), "setup");
    assert.equal(at(benchmark, "preview", { size: "full" }), "count");
    assert.equal(at(benchmark, "rate"), "count");
    assert.equal(at(benchmark, "ratings"), "ratings");
    for (const op of ["sheets", "report", "rescore"]) {
      assert.equal(at(benchmark, op), "tools", op);
    }
    assert.equal(at(benchmark, "useDefault", { at: "trial-A" }), "trial-A");
    assert.equal(at(benchmark, "useDefault", { at: "elsewhere" }), "results");
    // Choosing the size or a model starts nothing, so it names no card.
    assert.equal(at(benchmark, "full", { on: true }), null);
  });

  it("Translate: translate, regional, text list and approval each name their card", () => {
    assert.equal(at(translate, "translate"), "translate");
    assert.equal(at(translate, "allLanguages"), "translate");
    assert.equal(at(translate, "regional"), "regional");
    assert.equal(at(translate, "manifest"), "list");
    assert.equal(at(translate, "approveProject"), "approval");
    // The project choices moved to Setup > Languages (item 8): this tab has no card for them.
    assert.equal(at(translate, "projectSetting", { id: "tone" }), null);
    // The approval button's one-click token names its card too (the host asks with op "oneClick").
    assert.equal(at(translate, "oneClick", "approval"), "approval");
    assert.equal(at(translate, "oneClick", "something else"), null);
    assert.equal(at(translate, "tick", { locale: "de", on: true }), null);
  });

  // The commit check moved to Translate > Finish (UI plan 9.1); its card there is "guard".
  it("Reports: export and the README table each name their card; Finish's commit check names its own", () => {
    for (const op of ["export", "exportAll", "recheck"]) {
      assert.equal(at(reports, op), "export", op);
    }
    assert.equal(at(reports, "guardInstall"), null);
    assert.equal(at(finish, "guardInstall"), "guard");
    assert.equal(at(finish, "guardRemove"), "guard");
    assert.equal(at(reports, "readme"), "readme");
    assert.equal(at(reports, "browse", { id: "x" }), null);
  });

  it("Overview: a language row, a suggestion card, the general line, Save and the approval name their place", () => {
    assert.equal(at(overview, "menu", { locale: "de", item: "repair" }), "lang:de");
    assert.equal(at(overview, "card", { id: "repairs" }), "card:repairs");
    for (const op of ["addLanguage", "useSource", "addResource", "pickSource"]) {
      assert.equal(at(overview, op, {}), "general", op);
    }
    assert.equal(at(overview, "save"), "save");
    // Add All lives in the notes card, so its question, run bar and result open there.
    assert.equal(at(overview, "addAllResources"), "notes");
    // The literal-text fix lives in its own note card: preview, write, diff and result open there.
    assert.equal(at(overview, "previewManifestText"), "manifestText");
    assert.equal(at(overview, "writeManifestText"), "manifestText");
    assert.equal(at(overview, "approveProject"), "approval");
    assert.equal(at(overview, "projectSetting", { id: "x" }), "settings");
    assert.equal(at(overview, "oneClick", "approval"), "approval");
    // A menu choice with no language names nothing rather than a card that is not drawn.
    assert.equal(at(overview, "menu", {}), null);
    assert.equal(at(overview, "sort", { by: "name" }), null);
  });

  it("Problems: one row names that row, many rows name the action bar, cards name themselves", () => {
    assert.equal(at(problems, "fix", { ids: ["a"] }), "row:a");
    assert.equal(at(problems, "edit", { id: "a", value: "x" }), "row:a");
    assert.equal(at(problems, "fix", { ids: ["a", "b"] }), "actions");
    assert.equal(at(problems, "removeUnused", { ids: [] }), "actions");
    assert.equal(at(problems, "hideKnown"), "actions");
    assert.equal(at(problems, "dismissLabels"), "actions");
    assert.equal(at(problems, "forgetBad"), "bad");
    assert.equal(at(problems, "openIssue", { id: "a" }), "row:a");
    assert.equal(at(problems, "dismiss"), null);
  });

  it("Issues: an issue's actions name its own card, then the form, the summary and the developer card", () => {
    for (const op of ["select", "note", "close", "ignore", "unignore", "fix", "applyFix", "manifest", "translate", "approveProject"]) {
      assert.equal(at(issues, op, { number: 1 }), "issue-1", op);
    }
    // Allow Changes is one click for the project: it reports in the card it was pressed in.
    assert.equal(at(issues, "oneClick", "approval", { approvalAt: 2 }), "issue-2");
    assert.equal(at(issues, "oneClick", "approval"), null);
    assert.equal(at(issues, "add"), "form");
    assert.equal(at(issues, "sync"), "summary");
    assert.equal(at(issues, "qaClose"), "dev");
    assert.equal(at(issues, "dismiss"), null);
  });

  it("Problems: Undo and Allow Changes stay where the notice they belong to is drawn", () => {
    const memory = { notice: { tone: "ok", text: "Done", anchor: "row:a" }, undos: [{ id: "undo-1", anchor: "row:a" }], gone: [] };
    assert.equal(at(problems, "undo", { id: "undo-1" }, memory), "row:a");
    // A row that left the list has no card: its Undo runs in the action bar, where its line is.
    assert.equal(at(problems, "undo", { id: "undo-1" }, { ...memory, gone: ["a"] }), "actions");
    assert.equal(at(problems, "oneClick", "approval", memory), "row:a");
    // No notice yet: the action bar.
    assert.equal(at(problems, "undo"), "actions");
  });

  it("Review: one row names that row, several the action bar, and the sections name themselves", () => {
    assert.equal(at(review, "keep", { chip: "held_back", ids: ["r1"] }), "row:r1");
    assert.equal(at(review, "edit", { id: "r1", value: "x" }), "row:r1");
    assert.equal(at(review, "approve", { chip: "held_back", ids: ["r1", "r2"] }), "actions");
    assert.equal(at(review, "redo", { chip: "held_back", ids: [] }), "actions");
    // The links under the list (a whole group at once) live in the more-actions section.
    assert.equal(at(review, "useEnglish", { chip: "held_back", ids: [], from: "more" }), "more");
    // Plan 4.5: the headline's primary answers in the headline; a group's own fix, even for one text,
    // answers on the group's own line, which shows while the group is closed.
    assert.equal(at(review, "redo", { chip: "held_back", ids: [], from: "head" }), "head");
    assert.equal(at(review, "approve", { chip: "english_changed", ids: [], from: "group", locale: "de", project: "", reason: "" }),
      'group:["de","",""]');
    for (const op of ["markChanged", "import", "export"]) {
      assert.equal(at(review, op, { chip: "held_back", ids: [] }), "more", op);
    }
    assert.equal(at(review, "restoreOpen", { run: "x" }), "restore");
    assert.equal(at(review, "restoreBackup", { ids: [] }), "restore");
    assert.equal(at(review, "approveProject"), "approval");
    assert.equal(at(review, "oneClick", "approval"), "approval");
    assert.equal(at(review, "scope", { scope: "every" }), null);
  });

  it("Review: dismissing a notice names the card the notice is in", () => {
    assert.equal(at(review, "dismissNotice", null, { notice: { tone: "ok", text: "x", anchor: "row:r1" } }), "row:r1");
    assert.equal(at(review, "dismissNotice", null, { notice: null }), null);
  });

  it("Settings: setup fixes, catalog rows, lists, edits, the drive test, build steps and the project approval name their place", () => {
    assert.equal(at(settings, "fix", { id: "model" }), "fix:model");
    assert.equal(at(settings, "fixFolders"), "fix:all folders");
    assert.equal(at(settings, "recheck"), "section:setup");
    for (const op of ["toggle", "projectPick", "pick", "choosePath", "resetPath", "resume"]) {
      assert.equal(at(settings, op, { id: "B12" }), "row:B12", op);
    }
    assert.equal(at(settings, "addProtected"), "row:B60");
    assert.equal(at(settings, "removeProtected", { index: 0 }), "row:B60");
    assert.equal(at(settings, "chooseOllama"), "row:B61");
    assert.equal(at(settings, "clearOllama"), "row:B61");
    assert.equal(at(settings, "testSpeed"), "speed");
    assert.equal(at(settings, "build", { mode: "full" }), "section:dev");
    // UI plan 4.3b P9: no other project can be approved here, so a project row names no place.
    assert.equal(at(settings, "approve", { name: "demo" }), null);
    assert.equal(at(settings, "oneClick", "approval:demo"), null);
    // A chip, a time or a folder list saves on its first use and has no row: its run bar shows at the top.
    for (const op of ["edit", "folder", "flag"]) {
      assert.equal(at(settings, op, { path: "a", value: 1 }), "save", op);
    }
  });
});
