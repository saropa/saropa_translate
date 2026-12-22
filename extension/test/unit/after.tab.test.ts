/*
 * Setup > After Translating (src/screens/tabs/after.ts over afterRunSteps.ts, and dashboard/js/screens/tabs/after.js):
 * the steps the project runs after a translation run. Its list with one plain sentence per step, the clicks that
 * allow, run, turn on, add, edit and remove a step (each only on the owner's click), the script's Python list, the
 * steps before a translation run, the ready-made picker with the recognized project already selected, and the app's
 * files. These tests moved here from Languages' test when the steps moved from a closed card there to their own tab.
 *
 * Every run goes to a fake ctx.run, so no process starts, no step runs, no model runs and nothing is written.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult, PrereqData, ProjectCheck, ProjectConfig } from "../../src/checks/types";
import { GEAR_OPTIONS, SECTION_TABS, TabId } from "../../src/screens/protocol";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { AfterState, afterState, controller } from "../../src/screens/tabs/after";
import { patternsForPick, runBeforeSteps } from "../../src/screens/tabs/afterRunSteps";
import { blueButtons, FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";

const FOLDER = "D:\\src\\my_app";
const PRE: PrereqData = { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11" };

/** One fixture file of contract C-D. */
function fixture<T = unknown>(name: string): T {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES, "screens", name), "utf8")) as T;
}

/** A passed check result made at a fixed time. */
function passed<T>(kind: CheckKind, data: T): CheckResult<T> {
  return { kind, at: "2026-11-29T14:03:11Z", ok: true, data, lastGood: null };
}

/** The usual results: prerequisite, the project check (eight languages) and the project settings. */
function results(): Partial<Record<CheckKind, CheckResult>> {
  return {
    prereq: passed("prereq", PRE),
    project: passed("project", fixture<ProjectCheck>("project-check.ok.json")),
    projconf: passed("projconf", { ...fixture<ProjectConfig>("project-config.ok.json"), save_preview: null }),
  };
}

/** What a fake context recorded. */
interface Rec {
  runs: Omit<RunRequest, "tab" | "click">[];
  confirms: ConfirmRequest[];
  opened: TabId[];
  refreshes: number;
}

/** A fake tab context over check results; runs succeed. */
function fakeCtx(checks: Partial<Record<CheckKind, CheckResult>>, opts: {
  memory?: Record<string, unknown>; rec?: Rec; clicked?: boolean; confirmData?: unknown; picked?: string | null;
  tab?: TabId;
} = {}): { ctx: TabContext; rec: Rec } {
  const rec: Rec = opts.rec || { runs: [], confirms: [], opened: [], refreshes: 0 };
  const ctx: TabContext = {
    t, tab: opts.tab || "after", project: { name: "my_app", folder: FOLDER }, dev: false, translation: true,
    option: (key) => !!(GEAR_OPTIONS as Record<string, boolean>)[key],
    check: <T>(kind: CheckKind) => (checks[kind] as CheckResult<T>) || null,
    requestCheck: () => undefined,
    run: async (request) => {
      rec.runs.push(request);
      return { ok: true, code: 0, reason: "exit", json: null, log: "L.log", summary: "Finished." } as RunOutcome;
    },
    askConfirm: (request) => { rec.confirms.push(request); return "c" + rec.confirms.length; },
    confirmData: () => (opts.clicked ? opts.confirmData : null),
    oneClick: (key) => "tok:" + key,
    clicked: !!opts.clicked,
    ref: (file) => "ref:" + file,
    refresh: () => { rec.refreshes += 1; },
    memory: opts.memory || {},
    open: (tab) => { rec.opened.push(tab); },
    focus: () => null,
    pickFile: async () => (opts.picked === undefined ? null : opts.picked),
  };
  return { ctx, rec };
}


/** The after_run check with one reversible and one irreversible step (UI plan 9.6). */
function withSteps(over: Record<string, unknown> = {}): Partial<Record<CheckKind, CheckResult>> {
  const step = (name: string, irreversible: boolean) => ({ name, command: `python ${name}.py`, irreversible,
    note: irreversible ? "Uploads without asking." : null, exit_codes: {}, enabled: true, changed: false, auto: false, last: null });
  return { ...results(), after_run: passed("after_run", { list: { schema: "after-run-steps.v1", project: "my_app", error: null, approved: true,
    log_folder: "D:\\src\\my_app\\reports\\after_run", steps: [step("regen", false), step("publish", true)], applied: false, refused: [], ...over },
  presets: [{ id: "saropa_contacts_upload", name: "Saropa Contacts upload", suggested: true,
    steps: [{ name: "regen", command: ["python", "regen.py"] }, { name: "publish", command: ["python", "publish.py"], irreversible: true }] },
  { id: "other", name: "Other", suggested: false, steps: [{ name: "x", command: "x" }] }] }) };
}

describe("after translating: after translation finishes", () => {
  it("lists the steps with one-click tokens only for a step that can be undone, and marks a preset already added", () => {
    const s = afterState(fakeCtx(withSteps()).ctx).afterRun;
    assert.equal(s.state, "ready");
    assert.deepEqual(s.steps.map((x) => [x.name, x.runToken, x.autoToken]),
      [["regen", "tok:afterRun:run:regen", "tok:afterRun:auto:regen"], ["publish", null, null]]);
    assert.deepEqual(s.presets.map((p) => [p.id, p.added]), [["saropa_contacts_upload", true], ["other", false]]);
  });

  it("Allow Step asks in the step's card and runs enable only on the confirm click", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(withSteps(), { memory });
    await controller.handle("afterAllow", { name: "regen" }, ctx);
    assert.equal(rec.runs.length, 0);
    assert.equal(rec.confirms[0].action, "Allow Step");
    // Owner ruling: allowing is reversible, so the button's click is the go-ahead (the host redeems the question).
    assert.equal(rec.confirms[0].direct, true);
    assert.equal(rec.confirms[0].anchor, "after:regen");
    assert.match(rec.confirms[0].text, /python regen\.py/);
    const click = fakeCtx(withSteps(), { memory, rec, clicked: true, confirmData: rec.confirms[0].data });
    await controller.confirm!("c1", click.ctx);
    assert.deepEqual(rec.runs[0].args, ["after_run", FOLDER, "enable", "regen", "--json"]);
    // The card's own line says the result with its log; the run bar steps aside after the run (no sentence twice).
    assert.equal(rec.runs[0].resultInTab, true);
    // Not a click: nothing runs.
    const noClick = fakeCtx(withSteps(), { memory, rec: { runs: [], confirms: [], opened: [], refreshes: 0 }, clicked: false });
    await controller.confirm!("c1", noClick.ctx);
    assert.equal(noClick.rec.runs.length, 0);
  });

  it("an irreversible step asks with its note and runs with --confirm-irreversible; a changed command is not run", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(withSteps(), { memory });
    await controller.handle("afterRun", { name: "publish" }, ctx);
    assert.match(rec.confirms[0].text, /^Uploads without asking\./);
    // An irreversible step keeps its question: the click only asks.
    assert.notEqual(rec.confirms[0].direct, true);
    const click = fakeCtx(withSteps(), { memory, rec, clicked: true, confirmData: rec.confirms[0].data });
    await controller.confirm!("c1", click.ctx);
    assert.deepEqual(rec.runs[0].args, ["after_run", FOLDER, "run", "publish", "--confirm-irreversible", "--json"]);
    assert.equal(rec.runs[0].writesProject, true);
    assert.ok(!rec.runs[0].ownerGo);
    const stale = fakeCtx(withSteps(), { memory, clicked: true,
      confirmData: { kind: "afterRun", action: "run", name: "publish", command: "python other.py" } });
    await controller.confirm!("c2", stale.ctx);
    assert.equal(stale.rec.runs.length, 0);
    assert.match(afterState(stale.ctx).afterRun.steps[1].result?.line || "", /changed since it was shown/);
  });

  it("turning the automatic run off needs no question; on for an irreversible step asks first", async () => {
    const { ctx, rec } = fakeCtx(withSteps());
    await controller.handle("afterAuto", { name: "regen", on: false }, ctx);
    assert.deepEqual(rec.runs[0].args, ["after_run", FOLDER, "auto", "regen", "off", "--json"]);
    await controller.handle("afterAuto", { name: "publish", on: true }, ctx);
    assert.equal(rec.runs.length, 1);
    assert.equal(rec.confirms[0].action, "Turn On");
  });

  it("adds a preset's steps and a typed step through projconf, and says what is missing", async () => {
    const { ctx, rec } = fakeCtx(withSteps());
    await controller.handle("afterAddPreset", { id: "other" }, ctx);
    assert.deepEqual(rec.runs[0].args, ["projconf", FOLDER, "change", "--op", "add-after-step", "--value", "{\"name\":\"x\",\"command\":\"x\"}", "--json"]);
    // The card's own line says the result with its log; the run bar steps aside after the run (no sentence twice).
    assert.equal(rec.runs[0].resultInTab, true);
    await controller.handle("afterAdd", { name: "", command: "x" }, ctx);
    assert.equal(rec.runs.length, 1);
    assert.match(afterState(ctx).afterRun.result?.line || "", /Type a name and a command/);
    await controller.handle("afterAdd", { name: "Zip", command: "zip -r out.zip l10n", irreversible: true }, ctx);
    assert.equal(JSON.parse(rec.runs[1].args[6]).irreversible, true);
  });

  it("an unknown step name runs nothing and reads the list again", async () => {
    const { ctx, rec } = fakeCtx(withSteps());
    await controller.handle("afterRun", { name: "rm -rf" }, ctx);
    await controller.handle("afterRemove", { name: "nope" }, ctx);
    assert.equal(rec.runs.length + rec.confirms.length, 0);
  });
});

/** The after_run check with one project script (18b): its Python, the installs found and a before step. */
function withScript(python: Record<string, unknown> = {}, when = "check"): Partial<Record<CheckKind, CheckResult>> {
  const py = { path: "D:\\Tools\\Python\\Python314\\python.exe", chosen: false, version: "3.14.0", free_threaded: false, ok: true,
    problem: null, problem_text: null, requires: ">=3.10", ...python };
  const script = { name: "Check keys", command: "python tools/check.py --strict", irreversible: false, note: null, exit_codes: {},
    enabled: true, changed: false, auto: true, last: null, when, kind: "script", script: "tools/check.py", args: ["--strict"],
    cwd: "tools", requires_python: ">=3.10", python: py };
  return { ...results(), after_run: passed("after_run", { list: { schema: "after-run-steps.v1", project: "my_app", error: null,
    approved: true, log_folder: "L", steps: [script], applied: false, refused: [] }, presets: [],
  interpreters: [{ path: "D:\\Tools\\Python\\Python314\\python.exe", version: "3.14.0", free_threaded: false, problem: null },
    { path: "C:\\Python312\\python.exe", version: "3.12.4", free_threaded: false, problem: null }] }) };
}

describe("after translating: project scripts (18b)", () => {
  it("lists the default, each install with its version and path, and Browse; shows when and the folder", () => {
    const s = afterState(fakeCtx(withScript()).ctx).afterRun.steps[0];
    assert.equal(s.kind, "script");
    assert.equal(s.when, "check");
    assert.equal(s.cwd, "tools");
    assert.deepEqual(s.pythons.map((o) => [o.value, o.selected]), [["default", true],
      ["D:\\Tools\\Python\\Python314\\python.exe", false], ["C:\\Python312\\python.exe", false], ["browse", false]]);
    assert.match(s.pythons[2].label, /^Python 3\.12\.4 · C:\\Python312\\python\.exe$/);
  });

  it("a browsed Python not in the scan is still listed and selected", () => {
    const s = afterState(fakeCtx(withScript({ chosen: true, path: "E:\\py\\python.exe", version: "3.11.2" })).ctx).afterRun.steps[0];
    assert.deepEqual(s.pythons.filter((o) => o.selected).map((o) => o.value), ["E:\\py\\python.exe"]);
  });

  it("a path asks in the step's card and is kept only on the confirm click; default needs no question", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(withScript(), { memory });
    await controller.handle("afterPython", { name: "Check keys", choice: "C:\\Python312\\python.exe" }, ctx);
    assert.equal(rec.runs.length, 0);
    assert.equal(rec.confirms[0].action, "Use This Python");
    assert.equal(rec.confirms[0].anchor, "after:Check keys");
    const click = fakeCtx(withScript(), { memory, rec, clicked: true, confirmData: rec.confirms[0].data });
    await controller.confirm!("c1", click.ctx);
    assert.deepEqual(rec.runs[0].args, ["after_run", FOLDER, "python", "Check keys", "C:\\Python312\\python.exe", "--json"]);
    await controller.handle("afterPython", { name: "Check keys", choice: "default" }, ctx);
    assert.deepEqual(rec.runs[1].args, ["after_run", FOLDER, "python", "Check keys", "default", "--json"]);
  });

  it("Browse opens the file picker; a cancel changes nothing, a pick asks first", async () => {
    const none = fakeCtx(withScript(), { picked: null });
    await controller.handle("afterPython", { name: "Check keys", choice: "browse" }, none.ctx);
    assert.equal(none.rec.runs.length + none.rec.confirms.length, 0);
    const some = fakeCtx(withScript(), { picked: "E:\\py\\python.exe" });
    await controller.handle("afterPython", { name: "Check keys", choice: "browse" }, some.ctx);
    assert.equal(some.rec.runs.length, 0);
    assert.match(some.rec.confirms[0].text, /E:\\py\\python\.exe/);
  });

  it("adds a script step with its inputs one per line, version, folder and when", async () => {
    const { ctx, rec } = fakeCtx(withScript());
    await controller.handle("afterAdd", { kind: "script", name: "Lint", script: "", args: "", cwd: "", requires: "", when: "after" }, ctx);
    assert.equal(rec.runs.length, 0);
    assert.match(afterState(ctx).afterRun.result?.line || "", /Choose the script's file/);
    // What was typed is kept for the form.
    assert.equal(afterState(ctx).afterRun.draft?.name, "Lint");
    await controller.handle("afterAdd", { kind: "script", name: "Lint", script: "tools/lint.py", args: "--all\n\nmy file.txt\n",
      cwd: "tools", requires: ">=3.12", when: "before" }, ctx);
    assert.deepEqual(JSON.parse(rec.runs[0].args[6]), { name: "Lint", script: "tools/lint.py", args: ["--all", "my file.txt"],
      requires_python: ">=3.12", cwd: "tools", when: "before" });
    assert.equal(afterState(ctx).afterRun.draft, null);
  });

  it("Choose File keeps a script inside the project, relative, and refuses one outside", async () => {
    const inside = fakeCtx(withScript(), { picked: FOLDER + "\\tools\\gen.py" });
    await controller.handle("afterPickScript", { draft: { kind: "script", name: "Gen" } }, inside.ctx);
    assert.equal(afterState(inside.ctx).afterRun.draft?.script, "tools/gen.py");
    assert.equal(afterState(inside.ctx).afterRun.draft?.name, "Gen");
    const outside = fakeCtx(withScript(), { picked: "D:\\elsewhere\\gen.py" });
    await controller.handle("afterPickScript", { draft: { kind: "script", name: "Gen" } }, outside.ctx);
    assert.equal(afterState(outside.ctx).afterRun.draft?.script, "");
    assert.match(afterState(outside.ctx).afterRun.result?.line || "", /inside this project's folder/);
  });

  it("Edit fills the form from a step; a renamed step is added and the old name removed", async () => {
    const { ctx, rec } = fakeCtx(withScript());
    await controller.handle("afterEdit", { name: "Check keys" }, ctx);
    const draft = afterState(ctx).afterRun.draft!;
    assert.deepEqual([draft.kind, draft.script, draft.args, draft.cwd, draft.requires, draft.when, draft.editing],
      ["script", "tools/check.py", "--strict", "tools", ">=3.10", "check", "Check keys"]);
    await controller.handle("afterAdd", { ...draft, name: "Check all keys" }, ctx);
    assert.deepEqual(rec.runs.map((r) => r.args[4]), ["add-after-step", "remove-after-step"]);
    assert.equal(rec.runs[1].args[6], "Check keys");
  });

  it("the tool is asked for the steps before every translation run, and a failure says why", async () => {
    // Fix: a list showing no step before a run on (read, or never read) skipped the
    // run; the switch can be turned on from a console, so the tool is asked whatever the list says.
    for (const known of [withScript({}, "after"), results()]) {
      const asked = fakeCtx(known);
      await runBeforeSteps(asked.ctx);
      assert.deepEqual(asked.rec.runs[0].args, ["after_run", FOLDER, "run-auto", "--when", "before", "--json"]);
      assert.equal(asked.rec.runs[0].liveOutput, true, "the steps' output shows in the bar while they run");
      // Marked, so the automatic commit and the steps after translation do not follow it.
      assert.equal((asked.rec.runs[0] as { beforeTranslation?: boolean }).beforeTranslation, true);
    }
    // Nothing on: the tool's empty answer lets the translation run start.
    const empty = fakeCtx(results());
    empty.ctx.run = async () => ({ ok: true, code: 0, reason: "exit", log: "L.log", summary: "Finished.",
      json: { schema: "after-run-result.v1", project: "my_app", runs: [], refused: [], skipped: [] } }) as RunOutcome;
    assert.deepEqual(await runBeforeSteps(empty.ctx), { ok: true });
    const on = fakeCtx(withScript({}, "before"));
    assert.deepEqual(await runBeforeSteps(on.ctx), { ok: false, log: "L.log",
      line: "Not translated: a step before translation did not finish (Finished.). Fix it on [Setup > After Translating](tab:after), then translate again." });
    assert.deepEqual(on.rec.runs[0].args, ["after_run", FOLDER, "run-auto", "--when", "before", "--json"]);
    assert.ok(!on.rec.runs[0].ownerGo);
    // Asked before every run: an answer with nothing set to run leaves no trace (no log, no bar).
    const quietWhen = (on.rec.runs[0] as { quietWhen?: (json: unknown) => boolean }).quietWhen;
    assert.ok(quietWhen?.({ schema: "after-run-result.v1", project: "my_app", runs: [], refused: [], skipped: [] }));
    // Stop on the steps: the run bar says so; no "did not finish" problem line, and no translation follows.
    const stopped = fakeCtx(results());
    stopped.ctx.run = async () => ({ ok: false, code: null, reason: "cancel", log: null, summary: "Stopped.", json: null }) as RunOutcome;
    assert.deepEqual(await runBeforeSteps(stopped.ctx), { ok: false, stopped: true, line: "", log: null });
  });

  it("the screen draws the Python list, the version need and the when line; a pick sends afterPython", () => {
    const s = screen({ ...afterState(fakeCtx(withScript({ ok: false, problem: "wrong_version",
      problem_text: "This script needs Python >=3.10; X is 3.9.0. Choose another Python in the script's Python list." })).ctx), confirm: null });
    assert.deepEqual(s.errors, []);
    const text = s.root.textContent;
    assert.ok(text.includes("Needs Python >=3.10."));
    assert.ok(text.includes("A check: runs after the other steps"));
    assert.ok(text.includes("Working folder: tools."));
    assert.ok(text.includes("Choose another Python in the script's Python list."));
    const picks = s.root.findAll((e) => e.tagName === "select" && (e.getAttribute("aria-label") || "").startsWith("The Python that runs"));
    assert.equal(picks.length, 1);
  });
});


/** Draw the After Translating screen for a state in a fake window. */
function screen(state: unknown) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => posted.push(JSON.parse(JSON.stringify(m))), getState: () => undefined,
    setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const strings = Object.assign({}, ...["kit", "after", "overview"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  const send = (m: unknown) => win.emit("message", JSON.parse(JSON.stringify(m)));
  send({ type: "init", section: "setup", active: "after", strings, features: {}, dev: false, folds: {},
    tabs: [{ id: "engines", label: "Engines", count: null }, { id: "after", label: "After Translating", count: null }],
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] } });
  send({ type: "tab", tab: "after", version: 1, state });
  const buttons = (label: string): FakeElement[] => root.findAll((e) => e.tagName === "button" && e.textContent === label);
  const primaries = (): FakeElement[] => blueButtons(root);
  // The host's warnings (a failed update, two primaries) land in the fake window's console.
  // A later state for the same mounted tab (the host's answer to a click), with its deferred work run.
  const update = (next: unknown) => { send({ type: "tab", tab: "after", version: 2, state: next }); win.advance(1); };
  return { root, posted, buttons, primaries, update, errors: win.warnings };
}

describe("after translating screen", () => {
  const stateFor = (over: Partial<AfterState> = {}) => ({ ...afterState(fakeCtx(withSteps()).ctx), ...over, confirm: null });

  // W11 leftover: the allow controls carry the "This PC" scope label (allowing is remembered per PC).
  it("each step's allow controls are labeled This PC, once per step", () => {
    const base = afterState(fakeCtx(withSteps()).ctx);
    const s = screen(stateFor({ afterRun: { ...base.afterRun } }));
    const tags = s.root.findAll((e) => e.className.split(" ").includes("after-scope"));
    assert.equal(tags.length, base.afterRun.steps.length);
    assert.ok(tags.every((e) => e.textContent === "This PC"));
  });

  it("After Translating: Allow Step, Run Now by token, the switch and the ready-made picker send their own messages", () => {
    const base = afterState(fakeCtx(withSteps()).ctx);
    const steps = base.afterRun.steps.map((x, i) => (i === 0 ? x : { ...x, enabled: false, changed: true }));
    const s = screen(stateFor({ afterRun: { ...base.afterRun, steps } }));
    assert.deepEqual(s.errors, []);
    assert.ok(s.root.textContent.includes("my_app: after translating"));
    assert.ok(s.root.textContent.includes("Changed since it was allowed."));
    s.buttons("Run Now")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "confirm", tab: "after", confirmId: "tok:afterRun:run:regen" });
    s.buttons("Allow Step")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "after", op: "afterAllow", args: { name: "publish" } });
    const sw = s.root.findAll((e) => e.getAttribute("aria-label") === "Run regen by itself after translating")[0];
    sw.click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "confirm", tab: "after", confirmId: "tok:afterRun:auto:regen" });
    // Nothing is recognized here, so the picker starts empty and Add Steps waits for a choice.
    const pick = s.root.findAll((e) => e.tagName === "select" && e.getAttribute("aria-label") === "Ready-made steps")[0];
    assert.equal(pick.value, "");
    assert.equal(s.buttons("Add Steps")[0].disabled, true);
    pick.value = "other";
    pick.dispatch("change");
    s.buttons("Add Steps")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "after", op: "afterAddPreset", args: { id: "other" } });
    assert.ok(!/\bafter\.[a-z_]{3,}/.test(s.root.textContent), "no raw string key is shown");
  });

  // Fix: the "Run by itself" switch disabled itself on click and stayed disabled when the host refused or changed nothing.
  it("a switch the tool left unchanged is enabled again and the card says nothing changed", () => {
    const base = afterState(fakeCtx(withSteps()).ctx);
    const st = stateFor({ afterRun: base.afterRun });
    const s = screen(st);
    const sw = s.root.findAll((e) => e.getAttribute("aria-label") === "Run regen by itself after translating")[0];
    sw.click();
    assert.equal(sw.disabled, true);
    s.update(st);
    assert.equal(sw.disabled, false, "enabled for a retry");
    assert.ok(s.root.textContent.includes("Nothing was changed"));
  });

  /**
   * Controls a person sees on the tab before opening anything: buttons, lists, switches and fields that are not inside a
   * closed <details> fold (its summary is the toggle, which counts as one control itself).
   */
  function visibleControls(root: FakeElement): string[] {
    const tab = root.findAll((e) => (e.getAttribute("class") || "").includes("after-tab"))[0];
    const closed = (e: FakeElement): boolean => {
      for (let at = e.parentNode as FakeElement | null; at && at !== tab; at = at.parentNode as FakeElement | null) {
        // A summary is its own fold's toggle: only a closed fold ABOVE its own hides it.
        const own = e.tagName === "summary" && at === e.parentNode;
        if (at.tagName === "details" && !at.hasAttribute("open") && !own) {
          // The element sits in the fold's body, not its summary, when no summary is between them.
          let inSummary = false;
          for (let x: FakeElement | null = e; x && x !== at; x = x.parentNode as FakeElement | null) { if (x.tagName === "summary" && x.parentNode === at) { inSummary = true; } }
          if (!inSummary) { return true; }
        }
      }
      return false;
    };
    const controls = tab.findAll((e) => ["button", "select", "input", "textarea", "summary"].includes(e.tagName) && !closed(e));
    return controls.map((e) => e.getAttribute("aria-label") || e.textContent || e.tagName);
  }

  // Owner: no more than six visible controls on the whole screen before any toggle is opened; three lines per step.
  it("shows at most six controls before any toggle is opened, in every state", () => {
    const base = afterState(fakeCtx(withSteps()).ctx);
    const two = visibleControls(screen(stateFor()).root);
    assert.ok(two.length <= 6, two.join(" | "));
    const none = visibleControls(screen(stateFor({ afterRun: { ...base.afterRun, steps: [] } })).root);
    assert.ok(none.length <= 6, none.join(" | "));
    const four = visibleControls(screen(stateFor({ afterRun: { ...base.afterRun, steps: [0, 1, 2, 3].map((i) => ({ ...base.afterRun.steps[0], name: "s" + i })) } })).root);
    assert.ok(four.length <= 6, four.join(" | "));
    console.log("visible controls: two steps " + two.length + ", no steps " + none.length + ", four steps " + four.length);
  });

  // Rule 7.11: a warning shows its fix in the same card in plain view. A step that is off and whose last run failed
  // used to show the marker with Allow Step only inside the closed Details fold.
  it("a not-allowed step with a failed last run shows Allow Step in plain view, once, within the control limit", () => {
    const base = afterState(fakeCtx(withSteps()).ctx);
    // A complete AfterRunRun (name, exit_code and started are required by the type) plus the screen's logRef.
    const failed = { name: "regen", status: "failed" as const, exit_code: 1, result: "exit 1", started: "2026-12-04T14:59:59Z", seconds: 1.2, finished: "2026-12-04T15:00:00Z", log: "L", logRef: "ref" };
    const steps = base.afterRun.steps.map((x, i) => (i === 0 ? { ...x, enabled: false, last: failed } : x));
    const s = screen(stateFor({ afterRun: { ...base.afterRun, steps } }));
    assert.deepEqual(s.errors, []);
    const seen = visibleControls(s.root);
    assert.equal(seen.filter((c) => c === "Allow Step").length, 1, seen.join(" | "));
    assert.ok(seen.length <= 6, seen.join(" | "));
    // The visible button is the one beside the marker, and it sends the allow message.
    s.buttons("Allow Step")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "after", op: "afterAllow", args: { name: "regen" } });
    console.log("visible controls with a failed, not-allowed step: " + seen.length);
  });

  it("a step with a bad Python says where its fix is, and the Python list is open", () => {
    const s = screen({ ...afterState(fakeCtx(withScript({ ok: false, problem: "wrong_version", problem_text: "Wrong version." })).ctx), confirm: null });
    assert.ok(s.root.textContent.includes("choose another in the Python list below"));
    const seen = visibleControls(s.root);
    assert.ok(seen.some((c) => c.startsWith("The Python that runs")), seen.join(" | "));
  });

  it("the last automatic run's failed Git step says so with Open Commit; waiting is nothing is drawn while it waits", () => {
    const base = afterState(fakeCtx(withSteps()).ctx);
    const failed = screen(stateFor({ afterRun: { ...base.afterRun, auto: { waiting: false,
      last: { at: "2026-12-04T15:00:00Z", outcome: "git_failed", lines: ["hook said no"], runs: [], log: null, logRef: null } } } }));
    assert.ok(failed.root.textContent.includes("the automatic commit failed"));
    failed.buttons("Open Commit")[0].click();
    assert.deepEqual(failed.posted[failed.posted.length - 1], { type: "switchTab", tab: "finish" });
    // Waiting asks nothing of the owner, so nothing is drawn for it (owner: nothing visible that needs no action).
    const waiting = screen(stateFor({ afterRun: { ...base.afterRun, auto: { waiting: true, last: null } } }));
    assert.ok(!waiting.root.textContent.includes("wait for the automatic commit"));
    assert.equal(waiting.buttons("Open Commit").length, 0);
  });
});

/** The app_files check with two sets whose files are named alike, the first with several folders to choose from. */
function twoSets(): Partial<Record<CheckKind, CheckResult>> {
  const set = (resource: string, folder: string) => ({ resource, translation: `${folder}/app_{file_tag}.arb` });
  return { ...withSteps(), app_files: passed("app_files", { schema: "app-files.v1", folder: FOLDER, error: null, pending: 0,
    sets: [set("app", "lib/l10n"), set("ext", "ext/l10n")],
    links: [{ ...set("app", "lib/l10n"), app: "assets/l10n/app_{file_tag}.arb", how: "default",
      options: ["assets/l10n/app_{file_tag}.arb", "web/l10n/app_{file_tag}.arb"], pending: 0, languages: [] }] }) };
}

describe("after translating: the app's files", () => {
  const sets = [{ resource: "app", translation: "lib/l10n/app_{file_tag}.arb" }, { resource: "ext", translation: "ext/l10n/app_{file_tag}.arb" }];
  const of = (file: string, links: Parameters<typeof patternsForPick>[2] = []) => patternsForPick(sets, file, links).map((p) => p.resource);

  it("gives a picked file to the set that corresponds, and leaves only a real tie open", () => {
    // The set's own folder, the folder the comparison of texts tied to a set, then the closer path.
    assert.deepEqual(of("ext/l10n/app_de.arb"), ["ext"]);
    assert.deepEqual(of("public/app_de.arb", [{ resource: "ext", app: null, options: ["public/app_{file_tag}.arb"] }]), ["ext"]);
    assert.deepEqual(of("ext/build/app_de.arb"), ["ext"]);
    assert.deepEqual(of("assets/l10n/app_de.arb"), ["app", "ext"]);
    assert.deepEqual(of("assets/l10n/other_de.arb"), []);
  });

  it("asks in the section which set a tied pick is for, and keeps only the answer", async () => {
    const memory: Record<string, unknown> = {};
    const { ctx, rec } = fakeCtx(twoSets(), { memory, picked: path.join(FOLDER, "public", "l10n", "app_de.arb") });
    await controller.handle("afterAppFilesPick", null, ctx);
    assert.equal(rec.runs.length, 0, "nothing is kept before the answer");
    const state = afterState(ctx);
    assert.deepEqual(state.afterRun.appFiles!.ask, { folder: "public/l10n",
      sets: [{ resource: "app", translation: "lib/l10n" }, { resource: "ext", translation: "ext/l10n" }] });
    const s = screen({ ...state, confirm: null });
    s.buttons("Copy of ext/l10n")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "after", op: "afterAppFilesSet", args: { resource: "ext" } });
    await controller.handle("afterAppFilesSet", { resource: "ext" }, ctx);
    assert.deepEqual(rec.runs[0].args, ["after_run", FOLDER, "app-files-link", "ext", "public/l10n/app_{file_tag}.arb", "--json"]);
    // The card's own line says the result with its log; the run bar steps aside after the run (no sentence twice).
    assert.equal(rec.runs[0].resultInTab, true);
    assert.equal(afterState(ctx).afterRun.appFiles!.ask, null);
  });

  it("shows the tool's refusal of the translation folder in the section", async () => {
    const { ctx } = fakeCtx(twoSets(), { picked: path.join(FOLDER, "lib", "l10n", "app_de.arb") });
    const reason = "lib/l10n holds the translation files. Choose the folder that holds the app's own copy.";
    ctx.run = async () => ({ ok: false, code: 1, reason: "exit", log: null, summary: "",
      json: { schema: "app-files.v1", refused: [{ reason_key: "after_run.refused.own_folder", reason }] } }) as RunOutcome;
    await controller.handle("afterAppFilesPick", null, ctx);
    assert.equal(afterState(ctx).afterRun.result?.line, reason);
  });

  // With the default already selected, picking it again sends no change event: the button is how it is confirmed.
  it("keeps the shown folder of several with one button, only while it is a default", () => {
    const s = screen({ ...afterState(fakeCtx(twoSets()).ctx), confirm: null });
    s.buttons("Keep This Folder")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "after", op: "afterAppFiles",
      args: { resource: "app", value: "assets/l10n/app_{file_tag}.arb" } });
    const chosen = twoSets();
    (chosen.app_files!.data as { links: { how: string }[] }).links[0].how = "chosen";
    assert.equal(screen({ ...afterState(fakeCtx(chosen).ctx), confirm: null }).buttons("Keep This Folder").length, 0);
  });
});

describe("after translating: the tab", () => {
  it("is the third Setup step, right after Languages, and owns the after_run function", () => {
    // W11: Setup is the open project only, so After Translating is its second step.
    assert.deepEqual(SECTION_TABS.setup, ["languages", "after", "projectSettings"]);
    assert.equal(controller.section, "setup");
    assert.deepEqual(controller.controls.map((c) => c.fn), ["after_run"]);
  });

  it("each step's sentence is the tool's own for a ready-made step, else the note's first sentence, else one from when it runs", () => {
    const known = withSteps();
    const data = known.after_run!.data as { presets: { about?: Record<string, string> }[]; list: { steps: { note: string | null; name: string }[] } };
    data.presets[0].about = { regen: "Updates the app's language files." };
    const steps = afterState(fakeCtx(known).ctx).afterRun.steps;
    assert.equal(steps[0].about, "Updates the app's language files.");
    // publish has a note and no sentence of the tool's: its first sentence, not the whole note.
    assert.equal(steps[1].about, "Uploads without asking.");
    data.list.steps[1].note = null;
    assert.equal(afterState(fakeCtx(known).ctx).afterRun.steps[1].about, "Runs after translations are written.");
  });

  it("the steps are off by default and nothing runs while the tab is only read", () => {
    const { ctx, rec } = fakeCtx(withSteps());
    const view = afterState(ctx).afterRun;
    assert.ok(view.steps.every((s) => !s.auto));
    assert.equal(rec.runs.length + rec.confirms.length, 0);
  });

  it("a missing Python shows the unavailable view, not a step list", () => {
    const missing = { ...withSteps(), prereq: passed("prereq", { ...PRE, state: "no_python" }) };
    assert.equal(afterState(fakeCtx(missing).ctx).view, "unavailable");
  });

  it("openLanguages opens Languages, where Save to Project is", async () => {
    const { ctx, rec } = fakeCtx(withSteps());
    await controller.handle("openLanguages", null, ctx);
    assert.deepEqual(rec.opened, ["languages"]);
  });

  it("the ready-made picker selects the recognized project's set and Add Steps lists it only on that click", () => {
    const known = withSteps();
    const data = known.after_run!.data as { presets: { suggested: boolean }[] };
    data.presets[1].suggested = true;
    const s = screen({ ...afterState(fakeCtx(known).ctx), confirm: null });
    const pick = s.root.findAll((e) => e.tagName === "select" && e.getAttribute("aria-label") === "Ready-made steps")[0];
    assert.equal(pick.value, "other");
    assert.equal(s.posted.filter((m) => m.op === "afterAddPreset").length, 0);
    s.buttons("Add Steps")[0].click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "op", tab: "after", op: "afterAddPreset", args: { id: "other" } });
  });
});
