/*
 * Problems' "Fix All" (owner request: one button for every language). These tests pin the order of the runs, that only the
 * click's one model run carries the owner's go-ahead, Stop, the refusal of other run buttons while it works, and the card
 * and the group rows in the fake DOM. Nothing runs: the rig answers every run with the hub's documents, and no model is
 * ever started.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { controller, problemsFiles } from "../../src/screens/tabs/problems";
import { fixAllFiles } from "../../src/screens/tabs/problemsFixAll";
import { RunOutcome } from "../../src/screens/runService";
import { FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";
import { fixture, rig } from "./problemsFixtures";

/** One brief of the combined make. */
const BRIEF = { id: "b1", group: "brand_names", title: "Brand names", locale: "de", language: "German", part: 1, parts: 1,
  items: 5, files: [], json: "/hub/b1/brief.json", md: "/hub/b1/brief.md", backup_run: "run-1", markdown: "# Brief" };

/** The command a run carries, in one word or two. */
const verb = (args: string[]): string => args[0] === "handover" ? `handover ${args[2]}` : args[0] === "redo" ? "redo run" : args[0];

/** Run `body` with the selection files faked, so no test writes to the temporary folder. */
async function withFiles(body: () => Promise<void>): Promise<void> {
  const saved = { ...problemsFiles };
  const savedAll = { ...fixAllFiles };
  problemsFiles.writeTemp = () => "SELECT.json";
  problemsFiles.removeTemp = () => undefined;
  fixAllFiles.writeTemp = () => "ALL.json";
  fixAllFiles.removeTemp = () => undefined;
  try {
    await body();
  } finally {
    Object.assign(problemsFiles, saved);
    Object.assign(fixAllFiles, savedAll);
  }
}

/** A rig whose runs answer by command; `on` may answer a command differently. */
function allRig(on: Record<string, () => Partial<RunOutcome>> = {}) {
  const answers: Record<string, () => Partial<RunOutcome>> = {
    repair: () => ({ json: fixture("repair-apply.ok.json") }),
    // No step is set to run before a translation run.
    after_run: () => ({ json: { schema: "after-run-result.v1", runs: [], refused: [], skipped: [] } }),
    "handover make": () => ({ json: { schema: "handover-make.v1", briefs: [BRIEF], combined: "/hub/combined.md" } }),
    ...on };
  return rig({ outcome: (req) => answers[verb(req.args)]?.() ?? {} });
}

describe("Fix All", () => {
  it("offers one button with the texts and languages, and no flow before the click", () => {
    const view = allRig().state().everything!;
    assert.ok(view.offer && view.offer.texts > 0 && view.offer.languages > 0 && view.offer.model);
    assert.equal(view.flow, null);
  });

  it("repairs, then runs the model once with the go-ahead, then makes one combined brief", async () => {
    await withFiles(async () => {
      const r = allRig();
      r.state();
      await r.clickOneClick("fixEverything");
      const verbs = r.runs.map((x) => verb(x.args)).filter((v) => v !== "catalog_check" && v !== "after_run");
      assert.deepEqual(verbs, ["repair", "redo run", "handover make"]);
      // The click allows the model run and nothing else.
      assert.deepEqual(r.runs.filter((x) => x.ownerGo).map((x) => verb(x.args)), ["redo run"]);
      assert.ok(r.runs.find((x) => verb(x.args) === "handover make")!.args.includes("--combined"));
      const flow = r.state().everything!.flow!;
      assert.deepEqual([flow.stage, flow.rules, flow.model, flow.brief, flow.check], ["waiting", "done", "done", "done", "waiting"]);
      assert.equal(flow.combined!.path, "/hub/combined.md");
      assert.ok(flow.canCheck);
    });
  });

  it("does nothing without the click: a plain confirm of the op never starts a run", async () => {
    const r = allRig();
    r.state();
    await controller.confirm!("tok:fixEverything", r.ctx);
    assert.equal(r.runs.length, 0);
  });

  it("stops after a canceled model run: no brief is made", async () => {
    await withFiles(async () => {
      const r = allRig({ "redo run": () => ({ ok: false, reason: "cancel" }) });
      r.state();
      await r.clickOneClick("fixEverything");
      assert.ok(!r.runs.some((x) => verb(x.args) === "handover make"));
      const flow = r.state().everything!.flow!;
      assert.deepEqual([flow.stage, flow.model, flow.brief], ["halted", "stopped", "waiting"]);
    });
  });

  it("still makes the brief after a failed model run and says what to do", async () => {
    await withFiles(async () => {
      const r = allRig({ "redo run": () => ({ ok: false, code: 1, summary: "Ollama is not running." }) });
      r.state();
      await r.clickOneClick("fixEverything");
      const flow = r.state().everything!.flow!;
      assert.deepEqual([flow.model, flow.brief], ["failed", "done"]);
      assert.match(flow.notes[0].text, /^The model run failed\. Ollama is not running\..*press Fix All\.$/);
    });
  });

  it("draws the card, the grouped briefs and each row's own texts", () => {
    const strings = Object.assign({}, ...fs.readdirSync(path.join(DASHBOARD, "strings")).filter((f) => f.endsWith(".en.json"))
      .map((f) => JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", f), "utf8")))) as Record<string, string>;
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    const scripts = Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1]));
    const win = new FakeWindow();
    win.useFakeTimers();
    const root = win.document.createElement("div");
    root.setAttribute("id", "screen");
    win.document.body.appendChild(root);
    Object.assign(win, { acquireVsCodeApi: () => ({ postMessage() {}, getState: () => undefined, setState() {} }) });
    runScripts(win, scripts);
    win.advance(0);
    const send = (m: unknown) => win.emit("message", JSON.parse(JSON.stringify(m)));
    send({ type: "init", section: "audit", active: "problems", dev: false, features: { translation: true, options: {} }, strings,
      tabs: [{ id: "problems", label: "Problems", count: 9 }],
      frame: { project: { name: "my_app", folder: "D:\\my_app" }, checkedAt: null, rechecking: null, run: null, tabs: [] } });
    send({ type: "tab", tab: "problems", version: 1, state: allRig().state() });
    win.advance(10);
    const card = root.findAll((el) => el.classList.contains("pr-everything"))[0];
    assert.equal(card.findAll((el) => el.tagName === "button" && el.textContent === "Fix All With Model").length, 1);
    assert.match(card.textContent, /local model once/);
    // A cause group's title opens to rows that show English, the translation and what is wrong.
    root.findAll((el) => el.classList.contains("kit-group-toggle") && el.getAttribute("aria-expanded") === "false")
      .forEach((el) => el.click());
    const row = root.findAll((el) => el.classList.contains("pr-compact-texts"))[0];
    for (const word of ["English", "Translation", "Problem:"]) {
      assert.ok(row.textContent.includes(word), word);
    }
  });

  it("refuses another run button while it works, in plain words", async () => {
    await withFiles(async () => {
      let asked: Promise<void> | null = null;
      let runsAtAsk = 0;
      let runsAfterAsk = 0;
      const r = allRig({ repair: () => {
        // A click on Fix This Language arrives while step 1 runs.
        runsAtAsk = r.runs.length;
        asked = controller.handle("guidedStart", { locale: "de" }, r.ctx) as Promise<void>;
        runsAfterAsk = r.runs.length;
        return { json: fixture("repair-apply.ok.json") };
      } });
      r.state();
      await r.clickOneClick("fixEverything");
      await asked;
      assert.equal(runsAfterAsk, runsAtAsk, "the refused click started nothing");
    });
  });
});
