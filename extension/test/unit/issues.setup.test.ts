/*
 * Audit > Issues, the setup cards: a resource that points into an example folder, languages on disk the project's
 * list lacks, and a language with no file. The first two have a button named by the tool ("Point Resource at
 * lib/l10n", "Add Swedish to This Project") that runs one settings change with a backup and Undo; the third is a plain
 * sentence (a translation run creates the file).
 *
 * Isolation (repo rule 2): no process starts and no file is written; the run service and the checks are fakes.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { IssuesDoc } from "../../src/checks/kinds/issues";
import { inventoryEntry } from "../../src/inventory";
import { CONTROLS, controller } from "../../src/screens/tabs/issues";
import { issueRow, nextStep, setupChangeArgs } from "../../src/screens/tabs/issuesModel";
import { FOLDER, fixture, issuesRig as rig, passed } from "./issuesFixtures";

const VENDORED = "setup.resource_in_vendored_folder";
const UNLISTED = "setup.languages_not_listed";
const NO_FILE = "setup.language_file_missing";
const POINT = { op: "point-resource", value: "app=lib/l10n/app_en.arb", label: "Point Resource at lib/l10n" };
const ADD = { op: "add-locales", value: "nb\nsv", label: "Add Norwegian Bokmal, Swedish to This Project" };

/** The fixture list with issue 1 rewritten as a setup issue, as the check result of the rig. */
const listWith = (over: Record<string, unknown>) => {
  const doc = fixture("issues.ok.json") as IssuesDoc;
  return passed("issues", { ...doc, issues: doc.issues.map((i) => (i.number === 1
    ? { ...i, source: "settings", samples: [{ evidence: "lib/l10n/app_nb.arb" }], ...over } : i)) });
};

describe("Issues: setup cards", () => {
  it("the change runs `projconf change` with the op and value the tool named, nothing else", () => {
    assert.deepEqual(setupChangeArgs(FOLDER, "add-locales", "nb\nsv"),
      ["projconf", FOLDER, "change", "--op", "add-locales", "--value", "nb\nsv", "--json"]);
  });

  it("an issue with a whole fix has the setup next step with the tool's button words", () => {
    const r = rig({ checks: { issues: listWith({ rule: VENDORED, setup_fix: POINT }) } });
    r.ctx.memory.open = [1];
    const next = r.state().details[0].next;
    assert.deepEqual(next, { kind: "setup", ...POINT });
  });

  it("a fix with an unknown op, or a missing part, is no fix: the card keeps its sentence", () => {
    for (const bad of [{ ...POINT, op: "remove-locale" }, { ...POINT, value: "" }, { ...POINT, label: "" }, null]) {
      const r = rig({ checks: { issues: listWith({ rule: VENDORED, setup_fix: bad }) } });
      r.ctx.memory.open = [1];
      assert.equal(r.state().details[0].next.kind, "settings", JSON.stringify(bad));
    }
  });

  it("an older tool that sends no setup_fix leaves the issue as a settings sentence", () => {
    const doc = (fixture("issues.ok.json") as IssuesDoc).issues[0];
    assert.equal(issueRow(doc, new Map()).setupFix, null);
    assert.equal(nextStep(issueRow({ ...doc, source: "settings", rule: UNLISTED }, new Map()), []).kind, "settings");
  });

  it("the language with no file has no button: its card is the sentence, whatever else is sent", () => {
    const r = rig({ checks: { issues: listWith({ rule: NO_FILE, setup_fix: null }) } });
    r.ctx.memory.open = [1];
    assert.equal(r.state().details[0].next.kind, "settings");
  });

  it("the click runs the named change in one step with no question, keeps Undo, and rechecks", async () => {
    const r = rig({ checks: { issues: listWith({ rule: UNLISTED, setup_fix: ADD }) },
      outcome: () => ({ json: { ...(fixture("project-config-change.ok.json") as object), backup_run: "projconf-change-9", needs_save: false } }) });
    r.ctx.memory.open = [1];
    await controller.handle("setup", { number: 1 }, r.ctx);
    assert.equal(r.confirms.length, 0, "one click, then Undo: no question");
    assert.deepEqual(r.runs[0].args, setupChangeArgs(FOLDER, "add-locales", "nb\nsv"));
    assert.equal(r.state().notes.detail!.code, "fixed");
    assert.equal(r.state().undo!.line.text, "The settings before this change are kept as a backup.");
    assert.deepEqual(r.requested, ["projconf", "project"]);
  });

  it("Undo restores exactly the change's backup run", async () => {
    const r = rig({ checks: { issues: listWith({ rule: VENDORED, setup_fix: POINT }) },
      outcome: (run) => (run.args[0] === "restore" ? { json: { schema: "restore.v1", refused_reason: null, summary: "Undone." } }
        : { json: { ...(fixture("project-config-change.ok.json") as object), backup_run: "projconf-change-3" } }) });
    r.ctx.memory.open = [1];
    await controller.handle("setup", { number: 1 }, r.ctx);
    // The state draw issues the Undo button's one-click token, as the host does before the person clicks.
    assert.ok(r.state().undo);
    await r.clickOneClick("undo:issue-1");
    assert.deepEqual(r.runs[1].args.slice(0, 4), ["restore", "my_app", "--run", "projconf-change-3"]);
  });

  it("a project with its own settings file says Save to Project is still needed", async () => {
    const r = rig({ checks: { issues: listWith({ rule: UNLISTED, setup_fix: ADD }) },
      outcome: () => ({ json: { ...(fixture("project-config-change.ok.json") as object), needs_save: true } }) });
    r.ctx.memory.open = [1];
    await controller.handle("setup", { number: 1 }, r.ctx);
    assert.equal(r.state().notes.detail!.code, "unsaved");
  });

  it("the tool's refusal is said in the card with its reason", async () => {
    const r = rig({ checks: { issues: listWith({ rule: VENDORED, setup_fix: POINT }) },
      outcome: () => ({ ok: false, json: { schema: "project-config-change.v1", applied: false,
        refused: [{ reason_key: "projconf.refused.invalid_value", reason: "That change is not possible." }] } }) });
    r.ctx.memory.open = [1];
    await controller.handle("setup", { number: 1 }, r.ctx);
    assert.deepEqual([r.state().notes.detail!.code, r.state().notes.detail!.text], ["refused", "That change is not possible."]);
  });

  it("the top block's button runs the same change as the card's", async () => {
    const r = rig({ checks: { issues: listWith({ rule: VENDORED, setup_fix: POINT }) },
      outcome: () => ({ json: { ...(fixture("project-config-change.ok.json") as object), backup_run: "projconf-change-2" } }) });
    await controller.handle("lead", { number: 1 }, r.ctx);
    assert.deepEqual(r.runs[0].args, setupChangeArgs(FOLDER, "point-resource", "app=lib/l10n/app_en.arb"));
    assert.equal(r.confirms.length, 0);
  });

  it("a click for an issue that is not a setup card is answered in the card, never silent", async () => {
    const r = rig();
    await controller.handle("setup", { number: 999 }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.state().notes.detail!.code, "gone");
  });

  it("the button's outcome is shown in the issue's own card", () => {
    const r = rig({ checks: { issues: listWith({ rule: VENDORED, setup_fix: POINT }) } });
    assert.equal(controller.anchor!("setup", { number: 1 }, r.ctx), "issue-1");
  });

  it("the inventory names this tab for the settings change the buttons run", () => {
    assert.ok(inventoryEntry("projconf.change")!.also!.includes("issues"));
    assert.ok(CONTROLS.some((c) => c.fn === "projconf.change"));
  });
});
