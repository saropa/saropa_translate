/*
 * Setup > Engine, the settings beside the models (settings UI plan section 4.4, step 7): the fixed
 * model banner, the pinned model banner, the key source switch with its inline question, Thinking off
 * and the main-memory switch for developers only, and the per-model fallbacks. Controller and screen,
 * with fakes: the engine fixtures plus the settings fixture (the tool's catalog and effective values).
 * No process, model, download or real settings file.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult } from "../../src/checks/types";
import { INVENTORY } from "../../src/inventory";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { EnginesView, controller } from "../../src/screens/tabs/engines";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Any = any;
const AT = "2026-11-30T19:14:00.000Z";
const SCREENS = path.join(FIXTURES, "screens");

/** The settings check of the settings fixture, with changes to its effective values. */
function settingsCheck(effective: Record<string, unknown> = {}, overrides?: unknown[]): CheckResult {
  const view = JSON.parse(fs.readFileSync(path.join(SCREENS, "settings.ok.json"), "utf8"));
  for (const [id, value] of Object.entries(effective)) {
    view.effective[id] = { value, source: "saved" };
  }
  if (overrides) {
    view.overrides = overrides;
  }
  return { kind: "settings", at: AT, ok: true, data: { view, history: null, projects: null }, lastGood: null };
}

/** A tab context over the "current" engine fixture (two installed models) and a settings check. */
function rig(options: { dev?: boolean; settings?: CheckResult | null; outcome?: Partial<RunOutcome> } = {}) {
  const checks = new Map<CheckKind, CheckResult>();
  const dir = path.join(SCREENS, "engines", "current", "checks");
  for (const file of fs.readdirSync(dir)) {
    const kind = file.replace(/\.json$/, "") as CheckKind;
    checks.set(kind, { kind, at: AT, ok: true, data: JSON.parse(fs.readFileSync(path.join(dir, file), "utf8")), lastGood: null });
  }
  if (options.settings !== null) {
    checks.set("settings", options.settings || settingsCheck());
  }
  const runs: Omit<RunRequest, "tab" | "click">[] = [];
  const asked: ConfirmRequest[] = [];
  const requested: string[] = [];
  let data: unknown = null;
  const ctx = {
    t, tab: "engines", project: { name: "my_app", folder: "D:\\src\\my_app" }, dev: !!options.dev, translation: true,
    option: () => false,
    check: (kind: CheckKind) => checks.get(kind) || null,
    requestCheck: (kind: string) => { requested.push(kind); },
    run: async (request: Omit<RunRequest, "tab" | "click">) => {
      runs.push(request);
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "done", ...options.outcome };
    },
    askConfirm: (request: ConfirmRequest) => { asked.push(request); return "c1"; },
    confirmData: () => data, clicked: false, ref: (file: string) => `ref:${file}`, refresh: () => undefined, memory: {},
  } as unknown as TabContext;
  const state = () => controller.state(ctx) as EnginesView;
  /** The user's click on the newest confirmation. */
  const click = async () => {
    data = asked.at(-1)!.data;
    await controller.confirm!("c1", ctx);
    data = null;
  };
  return { ctx, runs, asked, requested, state, click, op: (op: string, args?: unknown) => controller.handle(op, args, ctx) };
}

describe("engines settings (settings UI plan step 7)", () => {
  it("every control is an inventory function, and the tab reads the settings check", () => {
    const ids = new Set(INVENTORY.map((e) => e.id));
    assert.deepEqual(controller.controls.filter((c) => !ids.has(c.fn)).map((c) => c.fn), []);
    assert.ok(controller.checks.includes("settings"));
    assert.equal(controller.checks[0], "prereq");
  });

  it("nothing is drawn before the tool sent its settings; labels and (i) come from the catalog", () => {
    assert.equal(rig({ settings: null }).state().settings, null);
    const s = rig().state().settings!;
    assert.equal(s.keysFromEnv!.label, "Also read service access codes from environment variables");
    assert.ok(s.keysFromEnv!.about.length > 20);
    assert.equal(s.stepDown!.label, "If this model will not load, try");
    // Developer rows only with developer functions.
    assert.equal(s.thinkOff, null);
    assert.equal(s.offload, null);
    assert.equal(rig({ dev: true }).state().settings!.thinkOff!.on, true);
  });

  it("a fixed model shows a banner with Use the Table Instead, which saves null", async () => {
    assert.equal(rig().state().settings!.fixed, null);
    const r = rig({ settings: settingsCheck({ B37: "qwen3:8b" }) });
    const fixed = r.state().settings!.fixed!;
    assert.deepEqual(fixed.model, { tag: "qwen3:8b", version: r.state().models.find((m) => m.tag === "qwen3:8b")!.version });
    await r.op("useTable");
    assert.deepEqual(r.runs.map((x) => x.args), [["settings", "set", "shared", "shared.engine.model", "null"]]);
    assert.deepEqual(r.requested, ["settings", "engines"]);
    assert.equal(r.state().settings!.fixed!.outcome!.line, "Saved.");
    // Without a fixed model the click changes nothing.
    const none = rig();
    await none.op("useTable");
    assert.equal(none.runs.length, 0);
  });

  it("a pinned model on this PC is a banner with the variable, the model and the fix", () => {
    const pinned = rig().state().settings!.pinned!;
    assert.deepEqual([pinned.name, pinned.model], ["SAROPA_QWEN_MODEL", "qwen3:4b"]);
    assert.match(pinned.fix!, /Remove SAROPA_QWEN_MODEL/);
    assert.equal(rig({ settings: settingsCheck({}, []) }).state().settings!.pinned, null);
  });

  it("turning on codes from environment variables asks first and saves only from the click; off saves at once", async () => {
    const r = rig();
    await r.op("setting", { id: "B58", on: true });
    assert.equal(r.asked[0].text, "Any program that can set environment variables can then supply an access code.");
    assert.equal(r.runs.length, 0);
    // Owner ruling: the switch's click is the go-ahead (reversible), so the question is direct; the host redeems it
    // at once and the sentence is shown in the switch's own row. Without the mark a second card would be needed.
    assert.equal(r.asked[0].direct, true);
    await r.click();
    assert.deepEqual(r.runs[0].args, ["settings", "set", "shared", "shared.keys_from_env", "true"]);
    await r.op("setting", { id: "B58", on: false });
    assert.equal(r.asked.length, 1);
    assert.deepEqual(r.runs[1].args.slice(3), ["shared.keys_from_env", "false"]);
  });

  it("the question of the switch that asks first is anchored to the settings card, never to the top", () => {
    const r = rig();
    // The confirm-marked switch names the settings card; another setting id names none.
    assert.equal(controller.anchor!("setting", { id: "B58", on: true }, r.ctx), "settings");
    assert.equal(controller.anchor!("setting", { id: "other", on: true }, r.ctx), null);
  });

  it("a saved switch keeps the clicked value until the settings are read again (one click, not two)", async () => {
    // Bug: after the save ended, the switch fell back to the old value (the check had not re-read the
    // file), so the click looked lost and people clicked again. The clicked value must stand.
    const settings = settingsCheck();
    const r = rig({ settings });
    assert.equal(r.state().settings!.keysFromEnv!.on, false);
    await r.op("setting", { id: "B58", on: true });
    await r.click();
    const row = r.state().settings!.keysFromEnv!;
    assert.equal(row.outcome!.phase, "saved");
    assert.equal(row.on, true);
    // A newer settings check replaces the clicked value with what the tool reports.
    settings.at = "2026-11-30T19:15:00.000Z";
    assert.equal(r.state().settings!.keysFromEnv!.on, false);
  });

  it("a refusal shows the tool's reason and log in the row", async () => {
    const r = rig({ outcome: { ok: false, code: 1, reason: "exit", message: "Refused in an agent session.", log: "L" } });
    await r.op("setting", { id: "B58", on: true });
    await r.click();
    const o = r.state().settings!.keysFromEnv!.outcome!;
    assert.deepEqual([o.level, o.line, o.logRef], ["problem", "Not saved. Refused in an agent session.", "ref:L"]);
  });

  it("Thinking off and main memory are refused without developer functions", async () => {
    const r = rig();
    await r.op("setting", { id: "B50", on: false });
    await r.op("offload", { tag: "qwen3.5:9b", on: true });
    await r.op("setting", { id: "B10", on: true });
    assert.equal(r.runs.length, 0);
    const dev = rig({ dev: true });
    await dev.op("offload", { tag: "qwen3.5:9b", on: true });
    assert.deepEqual(dev.runs[0].args.slice(3), ["shared.engine.offload_models", "[\"qwen3.5:9b\"]"]);
  });

  it("fallbacks offer only smaller installed models, add and remove in order", async () => {
    const s = rig().state().settings!;
    assert.deepEqual(s.models["qwen3.5:9b"].offered.map((m) => m.tag), ["qwen3:8b"]);
    assert.deepEqual(s.models["qwen3:8b"].offered, [], "nothing smaller is installed");
    const r = rig();
    await r.op("fallback", { tag: "qwen3.5:9b", add: "qwen3:8b" });
    assert.deepEqual(r.runs[0].args.slice(3), ["shared.engine.step_down", "{\"qwen3.5:9b\":[\"qwen3:8b\"]}"]);
    // A bigger model, a model not on this PC, or an unknown row changes nothing.
    await r.op("fallback", { tag: "qwen3:8b", add: "qwen3.5:9b" });
    await r.op("fallback", { tag: "qwen3.6:27b", add: "qwen3:8b" });
    assert.equal(r.runs.length, 1);
    const saved = rig({ settings: settingsCheck({ B52: { "qwen3.5:9b": ["qwen3:8b"] } }) });
    assert.deepEqual(saved.state().settings!.models["qwen3.5:9b"].fallbacks.map((m) => m.tag), ["qwen3:8b"]);
    await saved.op("fallback", { tag: "qwen3.5:9b", remove: "qwen3:8b" });
    // The emptied list is dropped from the table.
    assert.deepEqual(saved.runs[0].args.slice(3), ["shared.engine.step_down", "{}"]);
  });
});

describe("engines settings screen", () => {
  /** screens.html's scripts in a fake window showing one Engines state. */
  function show(state: unknown) {
    const win = new FakeWindow();
    win.useFakeTimers();
    win.document.documentElement.setAttribute("lang", "en");
    const node = win.document.createElement("div");
    node.setAttribute("id", "screen");
    win.document.body.appendChild(node);
    const posted: Any[] = [];
    win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => posted.push(JSON.parse(JSON.stringify(m))), getState: () => undefined,
      setState: () => undefined });
    const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
    runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
    win.advance(0);
    const read = (name: string) => JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", name), "utf8"));
    const send = (msg: unknown) => { win.emit("message", JSON.parse(JSON.stringify(msg))); win.advance(20); };
    send({ type: "init", section: "setup", tabs: [{ id: "engines", label: "Engines", count: null }], active: "engines",
      frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {},
      strings: { ...read("kit.en.json"), ...read("engines.en.json"), ...read("benchmark.en.json") } });
    send({ type: "tab", tab: "engines", state: { ...(state as object), confirm: null }, version: 1 });
    assert.deepEqual(win.warnings, []);
    return { win, root: node as unknown as FakeElement, posted };
  }
  const ops = (posted: Any[]) => posted.filter((m) => m.type === "op");

  it("draws the banners, the switch with its (i), and the fallback list; clicks send their ops", () => {
    const l = show(rig({ settings: settingsCheck({ B37: "qwen3:8b" }) }).state());
    const text = l.root.textContent;
    assert.ok(text.includes("This fixed model replaces the table below"), "fixed banner");
    assert.ok(text.includes("SAROPA_QWEN_MODEL is set on this PC"), "pinned banner");
    l.root.findAll((e) => e.tagName === "button" && e.textContent.includes("Use the Table Instead"))[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "engines", op: "useTable", args: null });
    const sw = l.root.findAll((e) => e.getAttribute("data-row") === "B58")[0];
    const info = sw.findAll((e) => e.classList.contains("set-info"))[0];
    const about = sw.findAll((e) => e.classList.contains("set-about"))[0];
    assert.equal(about.hidden, true);
    // A disclosure with a plain word, never a sentence built around the setting's name.
    assert.equal(info.textContent, "Explain");
    assert.equal(info.getAttribute("title"), null);
    info.click();
    assert.equal(info.getAttribute("aria-expanded"), "true");
    assert.equal(about.hidden, false);
    // With nothing smaller to choose, the model gets one sentence: no title, no picker, no second line.
    const none = l.root.findAll((e) => e.getAttribute("data-row") === "B52:qwen3:8b")[0];
    assert.match(none.textContent, /^If this model will not load, the run stops\./);
    assert.equal(none.findAll((e) => e.tagName === "select" || e.tagName === "button").length, 0);
    assert.ok(!text.includes("No smaller model is on this PC"));
    sw.findAll((e) => e.getAttribute("role") === "switch")[0].click();
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "engines", op: "setting", args: { id: "B58", on: true } });
    const add = l.root.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "fallback-qwen3.5:9b")[0];
    add.value = "qwen3:8b";
    add.dispatch("change");
    assert.deepEqual(ops(l.posted).at(-1), { type: "op", tab: "engines", op: "fallback", args: { tag: "qwen3.5:9b", add: "qwen3:8b" } });
  });
});
