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
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { stepped, unstepped } from "../../src/screens/steps";
import { FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD } from "./helpers";
import { fixture, rig } from "./problemsFixtures";

/** One brief of the combined make. */
const BRIEF = { id: "b1", group: "brand_names", title: "Brand names", locale: "de", language: "German", part: 1, parts: 1,
  items: 5, files: [], json: "/hub/b1/brief.json", md: "/hub/b1/brief.md", backup_run: "run-1", markdown: "# Brief" };

/** The command a run carries, in one word or two. */
const verb = (args: string[]): string => args[0] === "handover" ? `handover ${args[2]}` : args[0] === "redo" ? `redo ${args[1]}`
  : args[0] === "run" && args.includes("--dry-run") ? "count" : args[0];

/** The tool's plan of a translation run: `ready` German texts to translate, `held` held ones. */
const plan = (ready: number, held = 0): Partial<RunOutcome> => ({ json: { schema: "run-dry.v1", held_total: held,
  by_locale: ready ? { de: { missing: ready, changed: 0, broken: 0, model: "m" } } : {} } });

/** The counts the dry runs answer, in order; the last one repeats. */
const plans = (...counts: number[]) => { let i = 0; return () => plan(counts[Math.min(i++, counts.length - 1)]); };

/** A run that names its backup run to the flow, as the run service does while it moves. */
const writes = (part: string) => (req: RunRequest): Partial<RunOutcome> => {
  req.onState?.({ id: part, phase: "running", done: 1, total: 2, parts: [part] } as never);
  return {};
};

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
function allRig(on: Record<string, (req: RunRequest) => Partial<RunOutcome>> = {}) {
  const answers: Record<string, (req: RunRequest) => Partial<RunOutcome>> = {
    // Three texts before and after the second look, none once the translation run is done.
    count: plans(3, 3, 0),
    run: writes("run-t"),
    "redo run": writes("run-r"),
    repair: () => ({ json: fixture("repair-apply.ok.json") }),
    // No step is set to run before a translation run.
    after_run: () => ({ json: { schema: "after-run-result.v1", runs: [], refused: [], skipped: [] } }),
    "handover make": () => ({ json: { schema: "handover-make.v1", briefs: [BRIEF], combined: "/hub/combined.md" } }),
    ...on };
  return rig({ outcome: (req) => answers[verb(req.args)]?.(req) ?? {} });
}

describe("Fix All", () => {
  it("offers one button with the texts and languages, and no flow before the click", () => {
    const view = allRig().state().everything!;
    assert.ok(view.offer && view.offer.problems > 0 && view.offer.missing > 0 && view.offer.model);
    assert.equal(view.flow, null);
  });

  it("fixes and removes, translates the failed and then the missing texts, then makes one combined brief", async () => {
    await withFiles(async () => {
      const r = allRig();
      r.state();
      await r.clickOneClick("everything");
      const verbs = r.runs.map((x) => verb(x.args)).filter((v) => ["repair", "keyscan", "count", "redo run", "run", "handover make"].includes(v));
      assert.equal(verbs[0], "repair");
      assert.ok(verbs.indexOf("keyscan") < verbs.indexOf("redo run"), "unused texts are removed before anything is translated");
      assert.deepEqual(verbs.slice(verbs.indexOf("count")), ["count", "redo run", "count", "run", "count", "handover make"]);
      // The click allows the two model runs and nothing else.
      assert.deepEqual(r.runs.filter((x) => x.ownerGo).map((x) => verb(x.args)), ["redo run", "run"]);
      // The Translate button's run over every language: no language, key or limit narrows it.
      assert.deepEqual(r.runs.find((x) => verb(x.args) === "run")!.args, ["run", "my_app"]);
      const view = r.state().everything!;
      const flow = view.flow!;
      assert.deepEqual([flow.stage, flow.rules, flow.model, flow.translate, flow.brief], ["waiting", "done", "done", "done", "done"]);
      assert.ok(flow.results.some((line) => line === "Translated with the local model: 3 of 3 texts."));
      assert.equal(view.undos.length, 2, "each model step offers its Undo");
      assert.equal(flow.combined!.path, "/hub/combined.md");
    });
  });

  it("runs again while a run lowers the count, and says what is left and why", async () => {
    await withFiles(async () => {
      const counts = plans(5, 5, 2, 2);
      const r = allRig({ count: () => ({ json: { ...(counts().json as object), held_total: 1 } }) });
      r.state();
      await r.clickOneClick("everything");
      assert.equal(r.runs.filter((x) => verb(x.args) === "run").length, 2, "the second run lowered nothing, so no third");
      const notes = r.state().everything!.flow!.notes.map((n) => n.text).join(" ");
      assert.match(notes, /held after failing the checks: 1 texts/);
      assert.match(notes, /not translated by the run: 2 texts/);
    });
  });

  it("takes back a model step with its Undo: the redo journal for the texts translated again", async () => {
    await withFiles(async () => {
      const r = allRig();
      r.state();
      await r.clickOneClick("everything");
      // Drawing the view hands out each Undo button's one-click token.
      r.state();
      const before = r.runs.length;
      await r.clickOneClick("undo:fixAllRedo");
      assert.deepEqual(r.runs[before].args, ["redo", "restore", "my_app", "--run", "run-r", "--reason", "undo this run"]);
      r.state();
      await r.clickOneClick("undo:fixAllTranslate");
      assert.deepEqual(r.runs[before + 1].args, ["restore", "my_app", "--run", "run-t", "--apply", "--json"]);
      assert.ok(r.runs.slice(before).every((x) => !x.ownerGo), "an Undo runs no model");
    });
  });

  it("does nothing without the click: a plain confirm of the op never starts a run", async () => {
    const r = allRig();
    r.state();
    await controller.confirm!("tok:everything", r.ctx);
    assert.equal(r.runs.length, 0);
  });

  it("stops after a canceled model run: no brief is made", async () => {
    await withFiles(async () => {
      const r = allRig({ "redo run": () => ({ ok: false, reason: "cancel" }) });
      r.state();
      await r.clickOneClick("everything");
      assert.ok(!r.runs.some((x) => verb(x.args) === "handover make" || verb(x.args) === "run"));
      const flow = r.state().everything!.flow!;
      assert.deepEqual([flow.stage, flow.model, flow.brief], ["halted", "stopped", "waiting"]);
    });
  });

  it("ends as stopped when Stop is pressed on the run bar, also in step 1", async () => {
    await withFiles(async () => {
      const r = allRig({ repair: () => ({ ok: false, reason: "cancel" }) });
      r.state();
      await r.clickOneClick("everything");
      assert.ok(!r.runs.some((x) => x.ownerGo || verb(x.args) === "handover make"));
      const flow = r.state().everything!.flow!;
      assert.deepEqual([flow.stage, flow.rules, flow.translate], ["halted", "stopped", "waiting"]);
    });
  });

  it("claims no count of translated texts when the count after the run fails", async () => {
    await withFiles(async () => {
      let asked = 0;
      // The two counts before the runs answer; the one after the translation run does not.
      const r = allRig({ count: () => ++asked < 3 ? plan(3) : { ok: false, code: 1, summary: "Busy." } });
      r.state();
      await r.clickOneClick("everything");
      const flow = r.state().everything!.flow!;
      assert.ok(flow.results.includes("The local model ran. How many texts it translated could not be counted."));
      assert.ok(!flow.notes.some((n) => /not translated by the run/.test(n.text)));
    });
  });

  it("keeps the earlier run's Undo when Fix All is pressed again", async () => {
    await withFiles(async () => {
      let n = 0;
      const r = allRig({ "redo run": (req) => writes(`run-r${++n}`)(req), count: () => plan(0) });
      r.state();
      await r.clickOneClick("everything");
      r.state();
      await r.clickOneClick("everything");
      r.state();
      const before = r.runs.length;
      await r.clickOneClick("undo:fixAllRedo");
      assert.deepEqual(r.runs.slice(before).map((x) => x.args[4]), ["run-r2", "run-r1"]);
    });
  });

  it("reaches the plain context through a context derived from a stepped one", () => {
    const plain = allRig().ctx;
    const derived = Object.create(stepped(plain));
    assert.equal(unstepped(derived), plain);
  });

  it("still makes the brief after a failed model run and says what to do", async () => {
    await withFiles(async () => {
      const r = allRig({ "redo run": () => ({ ok: false, code: 1, summary: "Ollama is not running." }) });
      r.state();
      await r.clickOneClick("everything");
      const flow = r.state().everything!.flow!;
      assert.deepEqual([flow.model, flow.translate, flow.brief], ["failed", "failed", "done"]);
      assert.ok(!r.runs.some((x) => verb(x.args) === "run"), "the same model would fail again");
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
    assert.match(card.textContent, /runs the local model/);
    assert.match(card.textContent, /Not translated: 48\. Unused: 1\./);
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
      await r.clickOneClick("everything");
      await asked;
      assert.equal(runsAfterAsk, runsAtAsk, "the refused click started nothing");
    });
  });
});
