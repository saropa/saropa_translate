/*
 * Setup > Languages: Brand words (`translate.py brands ...`). The controller (src/screens/tabs/brandWords.ts through
 * languages.ts) drives a fake tab context whose runs answer like the tool's brand-change.v1 documents, and the screen
 * (dashboard/js/screens/tabs/brandWords.js, drawn by languages.js) draws the view it builds, in the fake DOM.
 *
 * Isolation (repo rule 2): fixtures only; no process starts, no decision file is written, no model runs.
 */
import * as assert from "node:assert/strict";
import { describe, it } from "node:test";

import { BrandsData } from "../../src/checks/kinds/brands";
import { CheckResult } from "../../src/checks/types";
import { LanguagesState, controller, languagesState } from "../../src/screens/tabs/languages";
import { FakeElement } from "./fakeDom";
import { Rec, fakeCtx, passed, results, screen } from "./languagesHarness";

/** What the check reads: five built-in words (one off), one added word, two suggestions. */
function data(over: Partial<BrandsData["list"]> = {}): BrandsData {
  return {
    list: { schema: "brand-list-view.v1", project: "my_app",
      shipped: [{ term: "GitHub", off: null }, { term: "Flutter", off: "project" }, { term: "Dart", off: null }, { term: "OSV", off: "all" }],
      tool_wide: ["Acme"], project_terms: ["Saropa"], accepted: ["Zed"], rejected: [], effective: ["GitHub", "Dart", "Acme", "Saropa", "Zed"],
      ...over },
    suggestions: { schema: "brand-suggestions.v1", project: "my_app", strings: 120, suggestions: [
      { term: "AcmeKit", count: 4, kind: "identifier", examples: ["Open AcmeKit now", "Run AcmeKit", "Use AcmeKit twice", "Fourth AcmeKit"] },
      { term: "Homebrew", count: 3, kind: "capitalized", examples: ["Install the Homebrew tool"] },
    ] },
  };
}

/** The brand check result at a time (the newest arrives with a later time, like a real recheck). */
function brandsResult(d: BrandsData, at = "2026-12-14T10:00:00Z"): CheckResult {
  return { ...passed("brands", d), at };
}

/**
 * A Languages context whose runs answer `brands <action>` with a brand-change.v1 document (`changed` per call), or fail
 * when `fail` is set. Records every run and every asked recheck.
 */
function rig(over: { checks?: ReturnType<typeof results>; changed?: boolean; fail?: boolean } = {}) {
  const checks = over.checks ?? { ...results(), brands: brandsResult(data()) };
  const { ctx, rec } = fakeCtx(checks);
  const runs: { args: string[]; resultInTab?: boolean }[] = [];
  const requested: string[] = [];
  ctx.requestCheck = (kind) => { requested.push(kind); };
  ctx.run = async (request) => {
    runs.push(request as never);
    const [, action, , , , term] = request.args;
    if (over.fail) {
      return { ok: false, code: 1, reason: "exit", json: null, log: "brands.log", summary: "The run did not finish", message: "The project settings cannot be read." } as never;
    }
    return { ok: true, code: 0, reason: "exit", log: null, summary: "Done.",
      json: { schema: "brand-change.v1", project: "my_app", action, results: [{ term, changed: over.changed !== false }] } } as never;
  };
  return { ctx, rec: rec as Rec, runs, requested, view: () => languagesState(ctx).brands! };
}

describe("languages: Brand words (controller)", () => {
  it("declares every control, reads the brands check on opening, and anchors every op to the fold", () => {
    assert.ok(controller.checks.includes("brands"));
    const fns = controller.controls.filter((c) => c.fn.startsWith("brands.")).map((c) => c.fn);
    for (const fn of ["brands.list", "brands.suggest", "brands.accept", "brands.reject", "brands.switch_off", "brands.switch_on", "brands.forget"]) {
      assert.ok(fns.includes(fn), fn);
    }
    assert.deepEqual(controller.controls.filter((c) => c.fn === "brands.list" || c.fn === "brands.suggest").map((c) => c.gate), ["auto", "auto"]);
    for (const op of ["brandAccept", "brandReject", "brandAdd", "brandRemove", "brandSwitch", "brandUndo", "brandClose", "brandRecheck"]) {
      assert.equal(controller.anchor!(op, null, {} as never), "brands", op);
    }
  });

  it("is checking until the first result arrives, then lists the layers and the suggestions", () => {
    const first = rig({ checks: results() });
    assert.equal(first.view().status, "checking");
    assert.deepEqual(first.view().suggestions, []);
    const v = rig().view();
    assert.equal(v.status, "ready");
    assert.equal(v.effective, 5);
    assert.equal(v.strings, 120);
    assert.deepEqual(v.suggestions.map((s) => [s.term, s.count, s.kind]), [["AcmeKit", 4, "identifier"], ["Homebrew", 3, "capitalized"]]);
    assert.deepEqual(v.shipped.map((s) => [s.term, s.off]), [["GitHub", null], ["Flutter", "project"], ["Dart", null], ["OSV", "all"]]);
    assert.deepEqual(v.added.map((a) => [a.term, a.listed]), [["Zed", true]]);
    assert.deepEqual([v.projectTerms, v.toolWide], [["Saropa"], ["Acme"]]);
  });

  it("Accept runs `brands accept` for the word, keeps the row with an Undo line, and reads the list again", async () => {
    const r = rig();
    await controller.handle("brandAccept", { term: "AcmeKit" }, r.ctx);
    assert.deepEqual(r.runs[0].args.slice(0, 2), ["brands", "accept"]);
    assert.deepEqual(r.runs[0].args.slice(3), ["--json", "--", "AcmeKit"]);
    assert.equal(r.runs[0].resultInTab, true);
    assert.deepEqual(r.requested, ["brands"]);
    const row = r.view().suggestions.find((s) => s.term === "AcmeKit")!;
    // The row stays where it was, decided, with its line and Undo in the same row.
    assert.equal(row.decided, "accept");
    assert.equal(r.view().suggestions[0].term, "AcmeKit");
    assert.equal(row.line?.undo, true);
    assert.match(row.line!.text, /AcmeKit is kept as written in every language/);
    // While the recheck is still the old result, the list says it is being read again.
    assert.equal(r.view().status, "checking");
  });

  it("Not a Brand runs `brands reject`, and Undo runs `brands forget` and returns the word to a plain suggestion", async () => {
    const r = rig();
    await controller.handle("brandReject", { term: "Homebrew" }, r.ctx);
    assert.equal(r.runs[0].args[1], "reject");
    const row = r.view().suggestions.find((s) => s.term === "Homebrew")!;
    assert.equal(row.decided, "reject");
    assert.match(row.line!.text, /not a brand word/);
    await controller.handle("brandUndo", { key: row.key }, r.ctx);
    assert.equal(r.runs[1].args[1], "forget");
    assert.equal(r.runs[1].args[r.runs[1].args.length - 1], "Homebrew");
    const back = r.view().suggestions.find((s) => s.term === "Homebrew")!;
    assert.equal(back.decided, null);
    assert.equal(back.line, null);
    assert.deepEqual(r.requested, ["brands", "brands"]);
  });

  it("Add Word accepts a typed word with Undo; an empty or over-long word runs nothing and says what to do", async () => {
    const r = rig();
    await controller.handle("brandAdd", { term: "   " }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.match(r.view().addLine!.text, /Type a word first/);
    assert.equal(r.view().addLine!.level, "problem");
    await controller.handle("brandAdd", { term: "x".repeat(101) }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.match(r.view().addLine!.text, /longer than 100 characters/);
    await controller.handle("brandAdd", { term: "  Quasar  " }, r.ctx);
    assert.equal(r.runs[0].args[1], "accept");
    assert.equal(r.runs[0].args[r.runs[0].args.length - 1], "Quasar");
    assert.match(r.view().addLine!.text, /Quasar is kept as written/);
    assert.equal(r.view().addLine!.undo, true);
    await controller.handle("brandUndo", { key: "new" }, r.ctx);
    assert.equal(r.runs[1].args[1], "forget");
    assert.equal(r.view().addLine!.undo, false);
    assert.match(r.view().addLine!.text, /not kept as written any more/);
  });

  it("a word already kept is said so and offers no Undo", async () => {
    const r = rig({ changed: false });
    await controller.handle("brandAdd", { term: "Zed" }, r.ctx);
    assert.equal(r.view().addLine!.level, "neutral");
    assert.equal(r.view().addLine!.undo, false);
    assert.match(r.view().addLine!.text, /already kept as written/);
  });

  it("Switch Off and Switch On change a built-in word for this project, each with Undo", async () => {
    const r = rig();
    await controller.handle("brandSwitch", { term: "GitHub", off: true }, r.ctx);
    assert.equal(r.runs[0].args[1], "switch-off");
    const row = r.view().shipped.find((s) => s.term === "GitHub")!;
    assert.match(row.line!.text, /no longer kept as written in this project/);
    await controller.handle("brandUndo", { key: row.key }, r.ctx);
    assert.equal(r.runs[1].args[1], "switch-on");
    await controller.handle("brandSwitch", { term: "Flutter", off: false }, r.ctx);
    assert.equal(r.runs[2].args[1], "switch-on");
  });

  it("removing an added word offers Undo that adds it again", async () => {
    const r = rig();
    await controller.handle("brandRemove", { term: "Zed" }, r.ctx);
    assert.equal(r.runs[0].args[1], "forget");
    const row = r.view().added.find((a) => a.term === "Zed")!;
    assert.equal(row.line?.undo, true);
    await controller.handle("brandUndo", { key: row.key }, r.ctx);
    assert.equal(r.runs[1].args[1], "accept");
  });

  it("a failed change says what failed, why and what to do in the row, with the log", async () => {
    const failing = rig({ fail: true });
    await controller.handle("brandAccept", { term: "AcmeKit" }, failing.ctx);
    const row = failing.view().suggestions.find((s) => s.term === "AcmeKit")!;
    // A failed change leaves the row an ordinary suggestion with its error line; nothing was decided.
    assert.equal(row.decided, null);
    assert.equal(row.line!.level, "problem");
    assert.match(row.line!.text, /AcmeKit was not saved\. The project settings cannot be read\. Try again/);
    assert.equal(row.line!.logRef, "ref:brands.log");
    assert.deepEqual(failing.requested, [], "a failed change reads nothing again");
  });

  it("Switch Off on a word that is already off says so and offers no Undo, so Undo cannot undo an earlier choice", async () => {
    const r = rig({ changed: false });
    await controller.handle("brandSwitch", { term: "Flutter", off: true }, r.ctx);
    const row = r.view().shipped.find((s) => s.term === "Flutter")!;
    assert.equal(row.line!.text, "Already switched off, nothing changed.");
    assert.equal(row.line!.undo, false);
    // The stale Undo click runs nothing.
    await controller.handle("brandUndo", { key: row.key }, r.ctx);
    assert.equal(r.runs.length, 1);
    await controller.handle("brandSwitch", { term: "GitHub", off: false }, r.ctx);
    assert.equal(r.view().shipped.find((s) => s.term === "GitHub")!.line!.text, "Already switched on, nothing changed.");
  });

  it("Accept, Not a Brand and removing a word that did not change offer no Undo either", async () => {
    const r = rig({ changed: false });
    await controller.handle("brandAccept", { term: "AcmeKit" }, r.ctx);
    assert.equal(r.view().suggestions.find((s) => s.term === "AcmeKit")!.line!.undo, false);
    await controller.handle("brandRemove", { term: "Zed" }, r.ctx);
    const added = r.view().added.find((a) => a.term === "Zed")!;
    assert.equal(added.line!.undo, false);
    assert.match(added.line!.text, /Nothing changed/);
  });

  it("a run that rejects clears the busy flag and says what failed, so the next click still works", async () => {
    const r = rig();
    const answer = r.ctx.run;
    r.ctx.run = async () => { throw new Error("The helper crashed."); };
    await controller.handle("brandAccept", { term: "AcmeKit" }, r.ctx);
    assert.equal(r.view().busy, null);
    const row = r.view().suggestions.find((s) => s.term === "AcmeKit")!;
    assert.equal(row.line!.level, "problem");
    assert.match(row.line!.text, /AcmeKit was not saved\. The helper crashed\. Try again/);
    // The next click is not swallowed by a stuck fold.
    r.ctx.run = answer;
    await controller.handle("brandAccept", { term: "AcmeKit" }, r.ctx);
    assert.equal(r.view().suggestions.find((s) => s.term === "AcmeKit")!.decided, "accept");
  });

  it("with no project folder open the clicked row says what to do instead of failing silently", async () => {
    const r = rig();
    (r.ctx as { project: unknown }).project = { name: "my_app", folder: "" };
    await controller.handle("brandAccept", { term: "AcmeKit" }, r.ctx);
    assert.equal(r.runs.length, 0);
    const row = r.view().suggestions.find((s) => s.term === "AcmeKit")!;
    assert.equal(row.line!.level, "problem");
    assert.match(row.line!.text, /no project folder is open\. Open the project folder in VS Code, then try again/);
  });

  it("a stale click on a word that is not listed changes nothing", async () => {
    const r = rig();
    await controller.handle("brandAccept", { term: "Nope" }, r.ctx);
    await controller.handle("brandUndo", { key: "sug:AcmeKit" }, r.ctx);
    assert.equal(r.runs.length, 0);
  });

  it("a failed read keeps the last good list, says why, and Check Again asks for the check", async () => {
    const good = brandsResult(data());
    const failed: CheckResult = { kind: "brands", at: "2026-12-14T10:05:00Z", ok: false, data: null,
      lastGood: { at: good.at, data: data() }, error: { line: "The brand words could not be read.", log: "check.log" } };
    const r = rig({ checks: { ...results(), brands: failed } });
    const v = r.view();
    assert.equal(v.status, "failed");
    assert.equal(v.stale, true);
    assert.equal(v.error!.line, "The brand words could not be read.");
    assert.equal(v.error!.logRef, "ref:check.log");
    assert.equal(v.suggestions.length, 2);
    await controller.handle("brandRecheck", null, r.ctx);
    assert.deepEqual(r.requested, ["brands"]);
  });

  it("Close removes a result line; closing a decided suggestion drops its row", async () => {
    const r = rig();
    await controller.handle("brandAccept", { term: "AcmeKit" }, r.ctx);
    await controller.handle("brandClose", { key: "sug:AcmeKit" }, r.ctx);
    assert.equal(r.view().suggestions.find((s) => s.term === "AcmeKit" && s.decided), undefined);
  });
});

/** The Languages screen for a state whose brands part is the controller's own view. */
const drawn = (state: LanguagesState) => screen({ ...state, confirm: null });

/** The Tone and wording fold, which holds the Brand words section. */
const foldOf = (root: FakeElement): FakeElement => {
  const found = root.findAll((e) => e.tagName === "details" && (e.getAttribute("data-fold") === "languages.wording"));
  assert.equal(found.length, 1);
  return found[0];
};

/** The Brand words section inside it. */
const sectionOf = (root: FakeElement): FakeElement => {
  const found = foldOf(root).findAll((e) => e.getAttribute("data-section") === "brands");
  assert.equal(found.length, 1);
  return found[0];
};

describe("languages screen: Brand words", () => {
  it("is a section of the closed Tone and wording fold with the count of words waiting, the sentence, and the suggestions", () => {
    const r = rig();
    const s = drawn(languagesState(r.ctx));
    const fold = foldOf(s.root);
    assert.ok(!fold.hasAttribute("open"), "closed while nothing needs a click");
    const text = sectionOf(s.root).textContent;
    for (const word of ["Brand words", "These 5 words are kept as written in every language", "AcmeKit", "used in 4 texts", "Open AcmeKit now",
      "Homebrew", "used in 3 texts", "Add Word", "Added here: 1 word", "Zed", "In the project's settings: 1 word", "Saropa",
      "Change these under Names kept in English", "For every project: 1 word", "Acme", "Show Built-In Words (2 in use)"]) {
      assert.ok(text.includes(word), `"${word}" is drawn`);
    }
    // The pill beside the section's title counts the words waiting for a decision.
    assert.ok(sectionOf(s.root).findAll((e) => (e.getAttribute("class") || "").includes("kit-count"))[0].textContent.includes("2"));
  });

  it("each suggestion's buttons send their ops with the word, and the other examples sit behind a toggle", () => {
    const r = rig();
    const s = drawn(languagesState(r.ctx));
    s.buttons("Accept")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "brandAccept", args: { term: "AcmeKit" } });
    s.buttons("Not a Brand")[1].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "brandReject", args: { term: "Homebrew" } });
    const rest = foldOf(s.root).findAll((e) => e.tagName === "ul" && (e.getAttribute("class") || "").includes("brand-examples") && e.textContent.includes("Run AcmeKit"))[0];
    assert.equal(rest.hidden, true, "only the first example is shown until the toggle is pressed");
    s.buttons("Show 2 More Examples")[0].click();
    assert.equal(rest.hidden, false, "the toggle shows every example");
    assert.equal(s.buttons("Show Fewer Examples").length, 1, "and its label names the way back");
  });

  it("built-in words sit behind a toggle; Switch Off is per project, a word off for every project has no button", () => {
    const r = rig();
    const s = drawn(languagesState(r.ctx));
    const list = foldOf(s.root).findAll((e) => e.tagName === "ul" && (e.getAttribute("class") || "").includes("brand-shipped"))[0];
    assert.equal(list.hidden, true);
    s.buttons("Show Built-In Words (2 in use)")[0].click();
    assert.equal(list.hidden, false);
    const text = list.textContent;
    for (const word of ["GitHub", "Flutter", "Switched off for this project", "OSV", "Switched off for every project"]) {
      assert.ok(text.includes(word), word);
    }
    assert.equal(s.buttons("Switch Off").length, 2, "GitHub and Dart");
    assert.equal(s.buttons("Switch On").length, 1, "Flutter only; OSV is off for every project, which this fold cannot change");
    s.buttons("Switch Off")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "brandSwitch", args: { term: "GitHub", off: true } });
  });

  it("a decided row shows its line with Undo in the same row and no Accept; Undo sends the row's key", async () => {
    const r = rig();
    await controller.handle("brandAccept", { term: "AcmeKit" }, r.ctx);
    const s = drawn(languagesState(r.ctx));
    const fold = foldOf(s.root);
    assert.ok(fold.hasAttribute("open"), "a result line must not sit in a closed fold");
    const row = fold.findAll((e) => e.getAttribute("data-brand") === "AcmeKit")[0];
    assert.ok(row.textContent.includes("AcmeKit is kept as written in every language"));
    assert.equal(row.findAll((e) => e.tagName === "button" && e.textContent === "Accept").length, 0);
    row.findAll((e) => e.tagName === "button" && e.textContent === "Undo")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "brandUndo", args: { key: "sug:AcmeKit" } });
  });

  it("Add Word sends the typed word", () => {
    const r = rig();
    const s = drawn(languagesState(r.ctx));
    const field = foldOf(s.root).findAll((e) => e.tagName === "input" && e.getAttribute("aria-label") === "Word to keep as written")[0];
    field.value = "Quasar";
    s.buttons("Add Word")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "brandAdd", args: { term: "Quasar" } });
  });

  it("while the first read runs the header and the part show a spinner status and no suggestion rows", () => {
    const r = rig({ checks: results() });
    const s = drawn(languagesState(r.ctx));
    const text = foldOf(s.root).textContent;
    assert.ok(text.includes("Reading the project's texts"));
    assert.equal(s.buttons("Accept").length, 0);
    // The closed header says so too: a status with a spinner, no button needed.
    const header = foldOf(s.root).findAll((e) => (e.getAttribute("class") || "").includes("kit-status"))[0];
    assert.ok(header.getAttribute("class")!.includes("level-checking"));
  });

  it("a failed read shows its fix, Check Again, on the closed header and in the part, with the log", () => {
    const failed: CheckResult = { kind: "brands", at: "2026-12-14T10:05:00Z", ok: false, data: null, lastGood: null,
      error: { line: "The brand words could not be read.", log: "check.log" } };
    const r = rig({ checks: { ...results(), brands: failed } });
    const s = drawn(languagesState(r.ctx));
    const fold = foldOf(s.root);
    assert.ok(fold.hasAttribute("open"), "a failure opens the fold");
    // The closed header carries the fix too: its own Check Again button beside the reason.
    assert.ok(fold.findAll((e) => (e.getAttribute("class") || "").includes("kit-fold-fix"))[0].textContent.includes("Check Again"));
    assert.ok(fold.textContent.includes("The brand words could not be read. Check Again reads them once more"));
    assert.ok(s.buttons("Check Again").length >= 1);
    s.buttons("Check Again")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "languages", op: "brandRecheck", args: null });
    assert.ok(fold.findAll((e) => e.tagName === "button" && e.textContent === "Open Log").length >= 1);
  });

  it("with no suggestion the part says how many texts were read", () => {
    const d = data();
    d.suggestions.suggestions = [];
    const r = rig({ checks: { ...results(), brands: brandsResult(d) } });
    const s = drawn(languagesState(r.ctx));
    assert.ok(foldOf(s.root).textContent.includes("No word to suggest: nothing passes the checks in 120 English texts."));
  });
});

describe("languages screen: each Brand words warning shows its fix", () => {
  it("a failed read on a section closed by hand shows Check Again on the header, which opens it", () => {
    const failed: CheckResult = { kind: "brands", at: "2026-12-14T10:05:00Z", ok: false, data: null, lastGood: null,
      error: { line: "The brand words could not be read.", log: "check.log" } };
    const s = drawn(languagesState(rig({ checks: { ...results(), brands: failed } }).ctx));
    const fold = foldOf(s.root);
    const header = () => fold.findAll((e) => (e.getAttribute("class") || "").includes("kit-fold-fixes"))[0];
    assert.ok(header().hidden, "open: the fix is inside");
    (fold.children.filter((c) => (c as FakeElement).tagName === "summary")[0] as FakeElement).fire("click");
    assert.ok(!header().hidden);
    header().findAll((e) => e.tagName === "button" && e.textContent === "Check Again")[0].click();
    assert.ok(fold.hasAttribute("open"));
    assert.ok(s.posted.some((m) => m.op === "brandRecheck"));
  });

  it("a failed change keeps the word's buttons in its row, so it can be tried again", async () => {
    const r = rig({ fail: true });
    await controller.handle("brandAccept", { term: "AcmeKit" }, r.ctx);
    const s = drawn(languagesState(r.ctx));
    const row = sectionOf(s.root).findAll((e) => e.getAttribute("data-brand") === "AcmeKit")[0];
    assert.ok(row.textContent.includes("Try again"));
    assert.ok(row.findAll((e) => e.tagName === "button" && /Keep|Accept|Not a Brand/.test(e.textContent)).length >= 1);
  });
});
