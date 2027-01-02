/*
 * Setup > Languages: Bring In Old Project Data (legacy-import.v1). The controller (src/screens/tabs/legacyImport.ts
 * through languages.ts) drives a fake tab context whose runs answer from the contract fixtures, and the screen
 * (dashboard/js/screens/tabs/languages.js) draws the view it builds, in the fake DOM.
 *
 * Isolation (repo rule 2): fixtures only; nothing is read from an old project, no process starts, nothing is written.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { LanguagesState, controller, languagesState } from "../../src/screens/tabs/languages";
import { importArgs } from "../../src/screens/tabs/reviewModel";
import { FakeElement } from "./fakeDom";
import { FOLDER, Rec, fakeCtx, fixture, results, screen } from "./languagesHarness";

const SOURCE = "C:/old_app";
const CONVERTED = "C:/data/legacy_import/my_app/manual_overrides.import.json";

/** A recorded run. */
interface Ran { args: string[]; writesProject?: boolean; writesLocales?: unknown; resultInTab?: boolean }

/**
 * A Languages context whose runs answer by command: `legacy_import ... list|preview|apply` from the answers (a name or
 * null for a run that gives no document), anything else (an approval, an import) from `others`.
 */
function rig(answers: Record<string, string | null>, others: Record<string, unknown> = {}, picked: string | null = SOURCE) {
  const { ctx, rec } = fakeCtx(results(), { picked });
  const runs: Ran[] = [];
  const requested: string[] = [];
  let data: unknown = null;
  let clicked = false;
  ctx.requestCheck = (kind) => { requested.push(kind); };
  ctx.run = async (request) => {
    runs.push(request as Ran);
    const first = request.args[0];
    const doc = first === "legacy_import" ? (answers[request.args[3]] ? fixture(answers[request.args[3]]! + ".json") : null) : others[first] ?? null;
    return { ok: doc !== null, code: doc ? 0 : 2, reason: "exit", json: doc, log: doc ? null : "bad.log", summary: "The run did not finish",
      message: doc ? "" : "The folder is not there." } as never;
  };
  ctx.confirmData = () => data;
  Object.defineProperty(ctx, "clicked", { get: () => clicked });
  return { ctx, rec: rec as Rec, runs, requested, view: () => languagesState(ctx).legacy,
    /** The last question's confirm button, clicked. */
    answer: async () => { data = rec.confirms[rec.confirms.length - 1].data; clicked = true; await controller.confirm!("c", ctx); clicked = false; data = null; },
    /** A one-click token's data (Allow Changes), clicked. */
    redeem: async (token: unknown) => { data = token; clicked = true; await controller.confirm!("t", ctx); clicked = false; data = null; } };
}

describe("languages: Bring In Old Project Data (controller)", () => {
  it("declares its three controls, and every op of the fold is anchored to it", () => {
    assert.deepEqual(controller.controls.filter((c) => c.fn.startsWith("legacy_import.")).map((c) => [c.fn, c.gate]),
      [["legacy_import.list", "read"], ["legacy_import.preview", "read"], ["legacy_import.apply", "write"]]);
    for (const op of ["legacyPick", "legacyList", "legacyPreview", "legacyApply", "legacyCorrections", "legacyApprove"]) {
      assert.equal(controller.anchor!(op, null, {} as never), "legacy", op);
    }
    assert.equal(controller.anchor!("oneClick", "approval:legacy", {} as never), "legacy");
    assert.equal(controller.anchor!("oneClick", "undo:legacy:run:r1", {} as never), "legacy");
    // The page's own approval switch keeps its card.
    assert.equal(controller.anchor!("oneClick", "approval", {} as never), "approval");
  });

  it("Choose Old Project Folder opens the folder picker, remembers the folder, and reads its files (list, read only)", async () => {
    const r = rig({ list: "legacy-import.list" });
    assert.equal(r.view().source, null);
    await controller.handle("legacyPick", null, r.ctx);
    assert.equal(r.runs.length, 1);
    assert.equal(r.runs[0].args[0], "legacy_import");
    assert.equal(r.runs[0].args[2], SOURCE);
    assert.deepEqual(r.runs[0].args.slice(3), ["list", "--json"]);
    assert.ok(!r.runs[0].writesProject, "a read");
    const v = r.view();
    assert.equal(v.source, SOURCE);
    assert.deepEqual(v.kinds.map((k) => k.id), ["known_bad", "manual_overrides", "identical_values", "cognate_patterns"]);
    assert.equal(v.kinds[0].files[0].path, "C:/old_app/scripts/l10n/l10n_known_bad_translations.jsonl");
    // A missing file carries the tool's three sentences, so the row says what, why and what to do.
    assert.match(v.kinds[3].files[0].words!.do, /Choose the old project's own folder/);
    assert.equal(v.canPreviewAll, true);
    assert.equal(v.canApplyAll, false, "nothing was previewed, so nothing can be brought in yet");
  });

  it("a cancelled picker changes nothing and says so", async () => {
    const r = rig({}, {}, null);
    await controller.handle("legacyPick", null, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.view().source, null);
    assert.equal(r.view().note?.tone, "neutral");
  });

  it("a read that gives no document says what failed, with its log, and Read Again is the op that tries once more", async () => {
    const r = rig({ list: null });
    await controller.handle("legacyPick", null, r.ctx);
    const note = r.view().note;
    assert.equal(note?.tone, "problem");
    assert.match(note!.line, /The folder is not there/);
    assert.equal(note?.logRef, "ref:bad.log");
    assert.equal(r.view().source, SOURCE, "the folder stays, so Read Again needs no new pick");
    await controller.handle("legacyList", null, r.ctx);
    assert.equal(r.runs.length, 2);
  });

  it("Preview reads every kind, or one with --kind; a kind not listed is ignored", async () => {
    const r = rig({ list: "legacy-import.list", preview: "legacy-import.preview" });
    await controller.handle("legacyPick", null, r.ctx);
    await controller.handle("legacyPreview", null, r.ctx);
    assert.deepEqual(r.runs[1].args.slice(3), ["preview", "--json"]);
    assert.ok(!r.runs[1].writesProject);
    await controller.handle("legacyPreview", { kind: "known_bad" }, r.ctx);
    assert.deepEqual(r.runs[2].args.slice(3), ["preview", "--kind", "known_bad", "--json"]);
    await controller.handle("legacyPreview", { kind: "not_a_kind" }, r.ctx);
    assert.deepEqual(r.runs[3].args.slice(3), ["preview", "--json"]);
    const v = r.view();
    assert.equal(v.kinds[0].counts?.add, 50990);
    assert.equal(v.kinds[0].groups[0].examples.length, 3);
    assert.match(v.summary!, /51,042 entries can be brought in/);
    assert.equal(v.canApplyAll, true);
    // A kind with nothing to add (or no file) offers no write.
    assert.deepEqual(v.kinds.map((k) => k.canApply), [true, true, true, false]);
  });

  it("Bring In Data asks first in the fold, writes after the confirm click only, and offers one Undo per backup run", async () => {
    const r = rig({ list: "legacy-import.list", preview: "legacy-import.preview", apply: "legacy-import.apply" });
    await controller.handle("legacyPick", null, r.ctx);
    await controller.handle("legacyPreview", null, r.ctx);
    await controller.handle("legacyApply", null, r.ctx);
    assert.equal(r.runs.length, 2, "no write before the confirm click");
    assert.equal(r.rec.confirms[0].action, "Bring In Data");
    assert.equal(r.rec.confirms[0].anchor, "legacy");
    assert.match(r.rec.confirms[0].text, /C:\/old_app/);
    assert.equal(r.view().pending, "apply");
    await r.answer();
    const apply = r.runs[2];
    assert.deepEqual(apply.args.slice(3), ["apply", "--kind", "known_bad", "manual_overrides", "identical_values", "--json"]);
    assert.equal(apply.writesProject, true);
    const v = r.view();
    assert.equal(v.pending, null);
    assert.deepEqual(v.undos.map((u) => u.card), ["legacy:run:legacy-r1", "legacy:run:legacy-r2"]);
    assert.ok(v.undos.every((u) => u.line.token), "each run has its own Undo button");
    assert.match(v.undos[0].line.text, /brought into this project's settings copy/);
    assert.equal(v.needsSave, true);
    assert.ok(r.requested.includes("projconf"));
  });

  it("one kind can be asked for alone", async () => {
    const r = rig({ list: "legacy-import.list", preview: "legacy-import.preview", apply: "legacy-import.apply" });
    await controller.handle("legacyPick", null, r.ctx);
    await controller.handle("legacyPreview", null, r.ctx);
    await controller.handle("legacyApply", { kind: "identical_values" }, r.ctx);
    await r.answer();
    assert.deepEqual(r.runs[2].args.slice(3), ["apply", "--kind", "identical_values", "--json"]);
    // A kind that cannot be brought in (nothing to add) asks nothing.
    await controller.handle("legacyApply", { kind: "cognate_patterns" }, r.ctx);
    assert.equal(r.rec.confirms.length, 1);
  });

  it("apply_blocked write_not_approved: Allow Changes is the fix in the same fold, and approving previews again", async () => {
    const r = rig({ list: "legacy-import.list", preview: "legacy-import.preview.blocked" }, { projects: { ok: true } });
    await controller.handle("legacyPick", null, r.ctx);
    await controller.handle("legacyPreview", null, r.ctx);
    const v = r.view();
    assert.equal(v.needsApproval, true);
    assert.equal(v.kinds[0].applyBlocked?.approval, true);
    assert.equal(v.kinds[0].canApply, false, "the held-back kind is not offered a write");
    assert.equal(v.kinds[1].canApply, true);
    assert.ok(r.requested.includes("review"), "the approval is read again so the button is one click");
    // The one-click token carries its own key, apart from the page's own approval switch.
    assert.equal(v.approvalSwitch === null || v.approvalSwitch.token === "tok:approval:legacy", true);
    await r.redeem({ kind: "legacy_approve", name: "my_app", allow: true });
    assert.equal(r.runs[2].args[0], "projects");
    assert.equal(r.runs[2].args[1], "approve");
    assert.deepEqual(r.runs[3].args.slice(3), ["preview", "--json"]);
  });

  it("Import Corrections runs the existing import with the document's next_step, asks first, and offers its Undo", async () => {
    const r = rig({ list: "legacy-import.list", preview: "legacy-import.preview", apply: "legacy-import.apply" },
      { import_overrides: { schema: "import.v1", run_id: "import-run-1", changes: [{}, {}] } });
    await controller.handle("legacyPick", null, r.ctx);
    await controller.handle("legacyPreview", null, r.ctx);
    await controller.handle("legacyApply", null, r.ctx);
    await r.answer();
    assert.equal(r.view().kinds[1].corrections?.file, CONVERTED);
    const before = r.runs.length;
    await controller.handle("legacyCorrections", null, r.ctx);
    assert.equal(r.runs.length, before, "asked first");
    assert.equal(r.rec.confirms[r.rec.confirms.length - 1].action, "Import Corrections");
    await r.answer();
    const run = r.runs[before];
    assert.deepEqual(run.args.slice(0, 3), ["import_overrides", "my_app", CONVERTED]);
    assert.ok(run.args.includes("--json") && !run.args.includes("--dry-run"));
    assert.ok(run.args.includes("--run-id"));
    // The same builder Review's import uses (reviewModel.importArgs), up to the run id.
    assert.deepEqual(run.args.filter((a, i) => run.args[i - 1] !== "--run-id" && a !== "--run-id"), importArgs("my_app", CONVERTED, false));
    assert.equal(run.writesProject, true);
    assert.ok(r.view().undos.some((u) => u.card === "legacy:corrections" && u.line.token));
  });

  it("a next_step that is not the import of the converted file is never run", async () => {
    const r = rig({ list: "legacy-import.list", preview: "legacy-import.preview", apply: "legacy-import.apply" });
    await controller.handle("legacyPick", null, r.ctx);
    await controller.handle("legacyPreview", null, r.ctx);
    await controller.handle("legacyApply", null, r.ctx);
    await r.answer();
    const doc = (r.ctx.memory.legacy as { rows: Record<string, { next_step: { command: string } }> });
    doc.rows.manual_overrides.next_step.command = "set";
    const before = r.runs.length;
    await controller.handle("legacyCorrections", null, r.ctx);
    assert.equal(r.view().kinds[1].corrections, null);
    assert.equal(r.runs.length, before);
  });
});

/** The Languages screen for a state whose legacy part is the controller's own view. */
const drawn = (state: LanguagesState) => screen({ ...state, confirm: null });

/** The fold's element. */
const foldOf = (root: FakeElement): FakeElement => {
  const found = root.findAll((e) => e.getAttribute("data-fold") === "languages.files" && e.textContent.includes("Bring In Old Project Data"));
  assert.equal(found.length, 1);
  return found[0];
};

describe("languages screen: Bring In Old Project Data", () => {
  it("sits in the closed Files fold with Choose Old Project Folder, and the pick sends its op", () => {
    const r = rig({});
    const s = drawn(languagesState(r.ctx));
    const fold = foldOf(s.root);
    assert.ok(!fold.hasAttribute("open"));
    s.buttons("Choose Old Project Folder")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "legacyPick", args: null });
  });

  it("lists each kind with what it brings in, where it goes, its files and the words of a missing one", async () => {
    const r = rig({ list: "legacy-import.list" });
    await controller.handle("legacyPick", null, r.ctx);
    const s = drawn(languagesState(r.ctx));
    const text = foldOf(s.root).textContent;
    for (const word of ["Known problems", "Brings in: the list of translations already marked wrong", "Goes to: the project's known problems",
      "C:/old_app/scripts/l10n/l10n_known_bad_translations.jsonl", "Found (lines): 51,000.", "Not found",
      "The cognate patterns file was not found in the old project.", "The old project has no file at assets/l10n/cognate_patterns.json.",
      "Choose the old project's own folder, or skip this kind."]) {
      assert.ok(text.includes(word), `"${word}" is drawn`);
    }
    // The three sentences of the missing file are in the row of its kind, not apart from it.
    const row = s.root.findAll((e) => (e.getAttribute("class") || "").includes("lang-legacy-row") && e.textContent.includes("Cognate patterns"))[0];
    assert.ok(row.textContent.includes("Choose the old project's own folder"));
    s.buttons("Preview")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "legacyPreview", args: { kind: "known_bad" } });
    s.buttons("Preview All")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "legacyPreview", args: null });
  });

  it("a preview shows counts and the groups with their examples behind a toggle; Bring In Data sends its op", async () => {
    const r = rig({ list: "legacy-import.list", preview: "legacy-import.preview" });
    await controller.handle("legacyPick", null, r.ctx);
    await controller.handle("legacyPreview", null, r.ctx);
    const s = drawn(languagesState(r.ctx));
    const text = foldOf(s.root).textContent;
    assert.match(text, /To add: 50,990\. Already there: 0\. Skipped: 10\. Unreadable: 0\./);
    assert.match(text, /3 entries: 3 entries were skipped because their language is not in this project\. This project does not translate into those languages\. Add the language to the project first, then preview again\./);
    const list = s.root.findAll((e) => (e.getAttribute("class") || "").includes("lang-legacy-examples"))[0];
    assert.equal(list.hidden, true, "examples wait behind the toggle");
    s.buttons("Show examples")[0].click();
    assert.equal(list.hidden, false);
    assert.ok(s.buttons("Hide examples").length === 1);
    s.buttons("Bring In All Data")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "legacyApply", args: null });
  });

  it("not approved: the sentences of the held-back kind and Allow Changes are in the same fold", async () => {
    const r = rig({ list: "legacy-import.list", preview: "legacy-import.preview.blocked" });
    await controller.handle("legacyPick", null, r.ctx);
    await controller.handle("legacyPreview", null, r.ctx);
    const state = languagesState(r.ctx);
    // The extension gives the switch its token once the approval is read (the harness has no Review answer).
    const withSwitch = { ...state, legacy: { ...state.legacy, approvalSwitch: { allowed: false, token: "tok:approval:legacy" } } } as LanguagesState; // secret-guard: allow
    const s = drawn(withSwitch);
    const fold = foldOf(s.root);
    assert.match(fold.textContent, /The known problems cannot be written yet\. Changes to this project are not approved\. Press Allow Changes, then preview again\./);
    const allow = s.buttons("Allow Changes").filter((b) => foldOf(s.root).findAll((e) => e === b).length === 1);
    assert.equal(allow.length, 1);
    allow[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "confirm", tab: "languages", confirmId: "tok:approval:legacy" });
  });

  it("a read-only project's held-back kind is neutral and Import Corrections is not offered", async () => {
    const r = rig({ list: "legacy-import.list", preview: "legacy-import.preview.blocked", apply: "legacy-import.apply" });
    await controller.handle("legacyPick", null, r.ctx);
    await controller.handle("legacyPreview", null, r.ctx);
    await controller.handle("legacyApply", null, r.ctx);
    await r.answer();
    assert.ok(r.view().kinds.some((k) => k.corrections), "the writable twin offers it");
    const before = r.ctx.check;
    const data = { attention: null, levels: null, approval: { approved: true, name: "my_app", protected: true } };
    r.ctx.check = <T>(kind: Parameters<typeof before>[0]) => (kind === "review"
      ? { kind, at: "2026-12-04T10:00:00Z", ok: true, data: data as T, lastGood: null } : before<T>(kind));
    assert.ok(r.view().kinds.every((k) => !k.corrections));
    assert.equal(r.view().needsApproval, false);
    const blocked = { what: "The known problems cannot be written.", why: "Protected.", do: "Nothing.", approval: false, readOnly: true as const };
    const state = languagesState(r.ctx);
    const s = drawn({ ...state, legacy: { ...state.legacy!, kinds: state.legacy!.kinds.map((k, i) => (i ? k : { ...k, applyBlocked: blocked })) } });
    const note = foldOf(s.root).findAll((e) => e.classList.contains("lang-note") && e.textContent.includes("cannot be written."));
    assert.equal(note.length, 1);
    assert.equal(note[0].findAll((e) => e.classList.contains("kit-status")).length, 0);
  });

  it("after Bring In Data: an Undo per backup run, the Save to Project sentence, and the Import Corrections button", async () => {
    const r = rig({ list: "legacy-import.list", preview: "legacy-import.preview", apply: "legacy-import.apply" });
    await controller.handle("legacyPick", null, r.ctx);
    await controller.handle("legacyPreview", null, r.ctx);
    await controller.handle("legacyApply", null, r.ctx);
    await r.answer();
    const s = drawn(languagesState(r.ctx));
    const fold = foldOf(s.root);
    assert.equal(s.buttons("Undo").length, 2);
    assert.match(fold.textContent, /Press Save to Project, under Add New Languages/);
    assert.match(fold.textContent, /Brought in 40 entries\./);
    assert.match(fold.textContent, /They are not imported until Import Corrections runs\./);
    s.buttons("Import Corrections")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "legacyCorrections", args: null });
    s.buttons("Undo")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "confirm", tab: "languages", confirmId: "tok:undo:legacy:run:legacy-r1" });
  });

  it("a failed read: what failed, what to do, Open Log and Read Again in the same fold", async () => {
    const r = rig({ list: null });
    await controller.handle("legacyPick", null, r.ctx);
    const s = drawn(languagesState(r.ctx));
    const fold = foldOf(s.root);
    assert.ok(fold.hasAttribute("open"), "a failure is not left in a closed fold");
    assert.match(fold.textContent, /The folder is not there\. Open the log for the cause, then read the folder again\./);
    assert.equal(s.buttons("Read Again").length, 1);
    s.buttons("Read Again")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "legacyList", args: null });
  });

  it("draws no first-person words and none of the banned words of the style guide", async () => {
    const r = rig({ list: "legacy-import.list", preview: "legacy-import.preview.blocked" });
    await controller.handle("legacyPick", null, r.ctx);
    await controller.handle("legacyPreview", null, r.ctx);
    const text = foldOf(drawn(languagesState(r.ctx)).root).textContent;
    // The tool's own fixture sentences are not ours; the screen's words around them are checked in style.guards.test.ts.
    assert.ok(!/\b(I|we|our|my)\b/.test(text.replace(/my_app/g, "")), "no first person");
    assert.ok(!/\b(hub|baseline|audit|catalog)\b/i.test(text), "no banned words");
  });

  it("the folder to open is the one kept in tab memory", async () => {
    const r = rig({ list: "legacy-import.list" });
    await controller.handle("legacyPick", null, r.ctx);
    assert.equal((r.ctx.memory.legacy as { source: string }).source, SOURCE);
    assert.equal(FOLDER.length > 0, true);
  });
});

describe("languages screen: each old-project-data warning shows its fix", () => {
  const rows = (root: FakeElement) => root.findAll((e) => (e.getAttribute("class") || "").includes("lang-legacy-row"));
  const marked = (e: FakeElement) => e.findAll((x) => /level-(problem|attention)/.test(x.getAttribute("class") || "")).length > 0;

  it("a marked kind with no sentence from the tool still says what to do", async () => {
    const r = rig({ list: "legacy-import.list" });
    await controller.handle("legacyPick", null, r.ctx);
    const state = languagesState(r.ctx);
    const kind = state.legacy!.kinds[0];
    const bare = { ...kind, state: "unreadable", blocked: null, files: kind.files.map((f) => ({ ...f, words: null })) };
    const s = drawn({ ...state, legacy: { ...state.legacy!, kinds: [{ ...bare, state: "unreadable" as const }] } });
    assert.ok(marked(rows(s.root)[0]));
    assert.ok(rows(s.root)[0].textContent.includes("Repair this data's files in the old project"));
  });

  it("the closed section's header carries Choose Old Project Folder, and pressing it opens the section", async () => {
    const r = rig({ list: "legacy-import.list" });
    await controller.handle("legacyPick", null, r.ctx);
    const state = languagesState(r.ctx);
    const s = screen({ ...state, confirm: null, legacy: { ...state.legacy!, attention: true } }, { "languages.files": false });
    const fold = foldOf(s.root);
    const fix = fold.findAll((e) => (e.getAttribute("class") || "").includes("kit-fold-fixes") && !e.hidden)[0];
    const button = fix.findAll((e) => e.tagName === "button" && e.textContent === "Choose Old Project Folder")[0];
    button.click();
    assert.ok(fold.hasAttribute("open"));
    assert.ok(s.posted.some((m) => m.op === "legacyPick"));
  });
});
