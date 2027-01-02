/*
 * The screen host, protocol, confirmations, run service, registry and fixture mode (contract C-B and
 * C-C), with fake panels, fake timers and a fake spawn. The core rule under test: the owner go-ahead
 * reaches a child only from a confirm click whose id the host issued, and only when the run asks for it.
 */
import * as assert from "node:assert/strict";
import * as path from "node:path";
import { describe, it } from "node:test";

import { Scheduler } from "../../src/checks/scheduler";
import { CheckContext, CheckDefinition, CheckKind, PrereqData } from "../../src/checks/types";
import { CLICK_ENV, CLICK_VALUE, OWNER_GO_ENV, OWNER_GO_VALUE } from "../../src/pageGate";
import { ConfirmStore, OneClickStore, RefStore } from "../../src/screens/confirm";
import { FIXTURE_ENV, loadFixtures } from "../../src/screens/fixtures";
import { SECTION_TABS, TAB_IDS, TabId, ToScreen, parseFromScreen, sectionOf } from "../../src/screens/protocol";
import { TABS, controllerOf, registryProblems } from "../../src/screens/registry";
import { RunOutcome, RunService, RunServiceDeps, parseJson } from "../../src/screens/runService";
import { PanelFactory, ScreenHost } from "../../src/screens/screenPanel";
import { ServiceRouter } from "../../src/screens/services";
import { ServiceNotBuilt } from "../../src/services/render";
import { TabController, TabContext, TabRunRequest, stubTab } from "../../src/screens/tab";
import { FakeSpawn, FakeTimers, flush } from "./fakeChild";
import { configureErrorReporting, resetErrorReporting } from "../../src/errorReport";

/** Collect the entries the central error facility writes (script errors of a screen go there, not to deps.log). */
function captureErrors(): string[] {
  const entries: string[] = [];
  resetErrorReporting();
  configureErrorReporting({ t: (m) => m, channel: (e) => entries.push(e), toast: () => new Promise(() => undefined),
    showOutput: () => undefined, openLog: () => undefined });
  return entries;
}
import { t } from "./helpers";

const FOLDER = path.resolve("proj");
const PRE: PrereqData = { state: "ok", python: { found: true, version: "3.14.0", path: "py", ok: true, command: ["py"] },
  tool: { found: true, folder: "T" }, folder: { open: true, path: FOLDER }, minimum: "3.11" };

/** Fake webview panels that record what the host posts. */
class FakePanels implements PanelFactory {
  readonly made: { section: string; title: string; posted: ToScreen[]; send(raw: unknown): Promise<void>; revealed: number;
    visible: boolean; disposed: boolean; close(): void; focusKept: boolean[] }[] = [];

  create(section: string, title: string, events: { message(raw: unknown): void; disposed(): void; visibility(v: boolean): void },
    preserveFocus?: boolean) {
    // focusKept records the preserveFocus of the creation, then of every reveal (style guide 7.16).
    const rec = { section, title, posted: [] as ToScreen[], revealed: 0, visible: true, disposed: false, focusKept: [preserveFocus === true],
      send: async (raw: unknown) => { events.message(raw); await flush(); }, close: () => events.disposed() };
    this.made.push(rec);
    return {
      post: (m: ToScreen) => { rec.posted.push(JSON.parse(JSON.stringify(m))); },
      reveal: (keep?: boolean) => { rec.revealed += 1; rec.focusKept.push(keep === true); },
      get visible() { return rec.visible; },
      dispose: () => { rec.disposed = true; },
    };
  }

  of(section: string) {
    return this.made.find((p) => p.section === section)!;
  }
}

/** A controller that writes after a confirm and can ask for the owner go-ahead. */
function writer(id: TabId, ownerGo: boolean, outcomes: RunOutcome[]): TabController {
  return {
    id, section: sectionOf(id), checks: ["prereq", "project"], controls: [{ fn: "test.write", label: "Write", gate: "write" }],
    state: (ctx) => ({ hello: ctx.tab }),
    count: () => 4,
    // Every op belongs to one card, so its bars render there (the host reads this on each click).
    anchor: (op) => (op === "write" || op === "boom" || op === "direct" ? `card-${op}` : null),
    handle: async (op, _args, ctx) => {
      if (op === "write") {
        ctx.askConfirm({ text: "Write 2 fixes?", action: "Write 2 Fixes", data: { n: 2 } });
      } else if (op === "direct") {
        // A controller that tries to run without a click: the host must not add the go-ahead.
        outcomes.push(await ctx.run({ label: "Direct", script: "translate", args: ["x"], ownerGo: true, repeat: "never", log: "onFailure" }));
      } else if (op === "boom") {
        throw new Error("exploded\nstack");
      }
    },
    confirm: async (_id, ctx) => {
      assert.deepEqual(ctx.confirmData(), { n: 2 });
      outcomes.push(await ctx.run({ label: "Writing", script: "translate", args: ["repair", "--apply"], ownerGo: !!ownerGo, repeat: "confirm", writesProject: true, writesLocales: "args", log: "always" }));
    },
  };
}

/** A full host over fakes. */
function rig(opts: { ownerGo?: boolean; fixtures?: ReturnType<typeof loadFixtures>; kinds?: CheckDefinition[]; log?: (line: string) => void;
  outdated?: () => { running: string; installed: string } | null; writesEnded?: () => void;
  /** What the prerequisite and project checks answer, when a test needs other than a ready project. */
  prereq?: PrereqData; project?: object } = {}) {
  const timers = new FakeTimers();
  const spawn = new FakeSpawn();
  const panels = new FakePanels();
  const opened: string[] = [];
  // What Copy Path put on the clipboard.
  const copied: string[] = [];
  const commands: string[] = [];
  const logs: { root: string; text: string }[] = [];
  const outcomes: RunOutcome[] = [];
  const checkRuns: CheckKind[] = [];
  let n = 0;
  const newId = () => `id${++n}`;
  const projectKind: CheckDefinition = { kind: "project", triggers: {}, run: () => { checkRuns.push("project"); return Promise.resolve(opts.project || { ok: 1 }); } };
  const scheduler = new Scheduler({
    definitions: [{ kind: "prereq", triggers: {}, needsFolder: false, run: () => { checkRuns.push("prereq"); return Promise.resolve(opts.prereq || PRE); } },
      projectKind, ...(opts.kinds || [])],
    context: () => ({}) as CheckContext, cache: null, timers, now: () => new Date(1_800_000_000_000 + timers.now), folder: () => FOLDER,
    frozen: opts.fixtures ? opts.fixtures.checks : null,
  });
  let host: ScreenHost;
  const runDeps: RunServiceDeps = {
    t, repo: () => "T", python: () => ["py", "-3"], logRoot: () => FOLDER, env: () => ({ PATH: "p", [OWNER_GO_ENV]: "leaked" }),
    now: () => new Date(1_800_000_000_000 + timers.now), suspendWatch: () => scheduler.suspendWatch(),
    requestCheck: (kind, reason) => scheduler.request(kind, reason), onChange: (section) => host.runChanged(section),
    spawn: spawn.spawn, newId, disabled: () => !!opts.fixtures,
    writeLog: (root, text) => { logs.push({ root, text }); return path.join(root, "reports", `log${logs.length}.log`); },
  };
  const runs = new RunService(runDeps);
  const custom = writer("problems", !!opts.ownerGo, outcomes);
  host = new ScreenHost({
    t, factory: panels, scheduler, runs,
    services: new ServiceRouter({ render: { request: (r) => Promise.resolve({ echo: r }), dispose: () => undefined },
      lookup: { request: () => Promise.reject(new ServiceNotBuilt("lookup")), dispose: () => undefined } }),
    project: () => ({ name: "proj", folder: FOLDER }), dev: () => false, translation: false,
    options: () => ({ "run.confirmWrites": false }), strings: () => ({ "kit.title": "Saropa Translate" }), lang: "en",
    openFile: (file, line) => { opened.push(`${file}:${line ?? ""}`); }, copyText: (text) => { copied.push(text); }, executeCommand: (c, ...args) => { commands.push([c, ...args.map((x) => String(x))].join(" ")); },
    newId, fixtures: opts.fixtures || null, log: opts.log || (() => undefined), outdated: opts.outdated, writesEnded: opts.writesEnded,
    controllers: (tab) => (tab === "problems" ? custom : controllerOf(tab)),
  });
  return { host, panels, spawn, timers, scheduler, runs, opened, copied, commands, logs, outcomes, checkRuns, custom };
}

/** Messages of one type a panel got. */
function of<T extends ToScreen["type"]>(posted: ToScreen[], type: T): Extract<ToScreen, { type: T }>[] {
  return posted.filter((m) => m.type === type) as Extract<ToScreen, { type: T }>[];
}

describe("Save Diagnostics on the screens", () => {
  it("runs the command with the tab it was pressed on", async () => {
    const r = rig();
    r.host.open("problems");
    await r.panels.of("audit").send({ type: "ready" });
    await r.panels.of("audit").send({ type: "command", command: "saropaTranslate.saveDiagnostics" });
    assert.deepEqual(r.commands, ["saropaTranslate.saveDiagnostics problems"]);
  });

  it("says on the screen where the file is, with Copy Path, and leaves a running run's bar alone", async () => {
    const r = rig();
    r.host.open("problems");
    await r.panels.of("audit").send({ type: "ready" });
    const fix = { label: "Copy Path", copy: "/d/x.md", isPath: true as const };
    assert.equal(r.runs.reportDone("problems", "Save Diagnostics", "Diagnostics saved: /d/x.md.", fix), true);
    const run = of(r.panels.of("audit").posted, "frame").at(-1)!.frame.run!;
    assert.deepEqual([run.phase, run.reported, run.fix], ["done", true, fix]);
    void r.runs.start({ label: "Check", script: "translate", args: ["x"], tab: "problems", repeat: "never", log: "onFailure" } as never);
    assert.equal(r.runs.reportDone("problems", "Save Diagnostics", "again", fix), false);
    assert.equal(r.runs.state("audit")?.label, "Check");
  });

  it("reads every tab's state without opening it, starting a check or posting to the open screen", async () => {
    const r = rig();
    r.host.open("problems");
    await r.panels.of("audit").send({ type: "ready" });
    await flush();
    const [checksBefore, postedBefore] = [r.checkRuns.length, r.panels.of("audit").posted.length];
    const parts = r.host.diagnostics();
    for (const part of parts) {
      // The rig's project check answers nothing real, so some tabs cannot build a state: each is its own part, and the
      // dump writes that part's error.
      await Promise.resolve().then(() => part.read()).catch(() => undefined);
    }
    assert.deepEqual(parts.find((p) => p.id === "screen_problems")!.read(), { hello: "problems" });
    assert.ok(parts.length >= 10 && parts[0].id === "screens");
    assert.deepEqual([r.checkRuns.length, r.panels.of("audit").posted.length], [checksBefore, postedBefore]);
  });
});

describe("out-of-date window (R-P16)", () => {
  it("the frame carries the sentence with Reload Window, and only while it holds", () => {
    let old: { running: string; installed: string } | null = null;
    const r = rig({ outdated: () => old });
    assert.equal(r.host.frame("audit").outdated, undefined);
    old = { running: "0.4.2", installed: "0.4.3" };
    assert.deepEqual(r.host.frame("audit").outdated, { text: "This window runs Saropa Translate 0.4.2; 0.4.3 is installed.",
      fix: { label: "Reload Window", command: "workbench.action.reloadWindow" } });
    // The screen may run that command, with no arguments.
    assert.deepEqual(parseFromScreen({ type: "command", command: "workbench.action.reloadWindow" }),
      { type: "command", command: "workbench.action.reloadWindow", args: [] });
  });

  it("a repair write never starts, and the outcome names the fix", async () => {
    const r = rig({ outdated: () => ({ running: "0.4.2", installed: "0.4.3" }) });
    r.host.open("problems");
    const panel = r.panels.of("audit");
    await panel.send({ type: "ready" });
    await panel.send({ type: "op", tab: "problems", op: "write", args: null });
    const confirm = (of(panel.posted, "tab").pop()!.state as { confirm: { id: string } }).confirm;
    await panel.send({ type: "confirm", tab: "problems", confirmId: confirm.id });
    await flush();
    assert.equal(r.spawn.calls.length, 0, "nothing ran");
    assert.equal(r.outcomes[0].reason, "disabled");
    assert.match(r.outcomes[0].summary, /Nothing was written\. Press Reload Window/);
  });
});

describe("nothing moves by itself (style guide 7.16)", () => {
  it("a screen opened by a click takes focus; one opened without a click shows but keeps the focus", () => {
    const r = rig();
    r.host.open("problems", undefined, { byClick: false });
    r.host.open("problems");
    r.host.open("problems", undefined, { byClick: false });
    assert.deepEqual(r.panels.of("audit").focusKept, [true, false, true]);
  });
});

describe("protocol (contract C-B)", () => {
  it("accepts the listed messages and refuses malformed ones", () => {
    assert.deepEqual(parseFromScreen({ type: "ready" }), { type: "ready" });
    assert.deepEqual(parseFromScreen({ type: "op", tab: "problems", op: "levels.approve", args: { a: 1 } }),
      { type: "op", tab: "problems", op: "levels.approve", args: { a: 1 } });
    for (const bad of [null, [], "ready", { type: "nope" }, { type: "switchTab", tab: "jobs" }, { type: "op", tab: "problems", op: "a b" },
      { type: "op", tab: "problems", op: "x".repeat(65) }, { type: "confirm", tab: "problems" }, { type: "service", id: 1, name: "exec" },
      { type: "command", command: "workbench.action.terminal.new" }, { type: "openRef", ref: "" }, { type: "stop" }]) {
      assert.equal(parseFromScreen(bad), null, JSON.stringify(bad));
    }
    assert.deepEqual(parseFromScreen({ type: "command", command: "vscode.openFolder" }), { type: "command", command: "vscode.openFolder", args: [] });
    // Pause After This Language: only the one known word is passed on; anything else is the plain Pause.
    assert.deepEqual(parseFromScreen({ type: "pause", runId: "r1", at: "language" }), { type: "pause", runId: "r1", at: "language" });
    assert.deepEqual(parseFromScreen({ type: "pause", runId: "r1", at: "soon" }), { type: "pause", runId: "r1" });
    assert.deepEqual(parseFromScreen({ type: "pause", runId: "r1" }), { type: "pause", runId: "r1" });
    // Keep Going carries only the run id; one without it is dropped.
    assert.deepEqual(parseFromScreen({ type: "keepGoing", runId: "r1" }), { type: "keepGoing", runId: "r1" });
    assert.equal(parseFromScreen({ type: "keepGoing" }), null);
    assert.equal(parseFromScreen({ type: "pause", at: "language" }), null);
  });

  // Integrator fix: openScreen's arguments used to be dropped (Open Engine landed on Overview).
  it("openScreen keeps its target and focus; no other command takes arguments", () => {
    assert.deepEqual(parseFromScreen({ type: "command", command: "saropaTranslate.openScreen", args: "engines" }),
      { type: "command", command: "saropaTranslate.openScreen", args: ["engines"] });
    assert.deepEqual(parseFromScreen({ type: "command", command: "saropaTranslate.openScreen", args: ["problems", { key: "k", locale: "de" }] }),
      { type: "command", command: "saropaTranslate.openScreen", args: ["problems", { key: "k", locale: "de" }] });
    for (const bad of [{ type: "command", command: "vscode.openFolder", args: ["C:/x"] },
      { type: "command", command: "saropaTranslate.openScreen", args: [1] },
      { type: "command", command: "saropaTranslate.openScreen", args: ["problems", "x"] },
      { type: "command", command: "saropaTranslate.openScreen", args: ["problems", {}, 3] },
      { type: "command", command: "saropaTranslate.openScreen", args: ["problems", { big: "x".repeat(3000) }] }]) {
      assert.equal(parseFromScreen(bad), null, JSON.stringify(bad).slice(0, 80));
    }
  });

  it("three screens of three tabs; every tab in exactly one", () => {
    assert.deepEqual(Object.values(SECTION_TABS).flat().sort(), [...TAB_IDS].sort());
    assert.equal(sectionOf("review"), "run");
  });
});

describe("registry", () => {
  it("one controller per tab, each in its own screen, prerequisite first", () => {
    assert.deepEqual(registryProblems(), []);
    // W11: 18 tabs: Setup 3 (Languages, After Translating, Project Settings), This PC 5 (Engine, Models, Projects, Background Helper, PC Settings), Translate 5 (Status, Translate, Activity, Review, Finish, Website), Check 3
    // (Problems, Issues, Reports: W9 merged Overview into the Translate home), plus Check > Logs (the dated run logs) and Setup > After Translating.
    assert.equal(TABS.length, 19);
    for (const c of TABS) {
      assert.equal(c.checks[0], "prereq", c.id);
      assert.ok(Array.isArray(c.controls));
    }
  });
});

describe("confirmations and refs", () => {
  it("an id counts once, only for its tab; a new one replaces the old", () => {
    let n = 0;
    const store = new ConfirmStore(() => `c${++n}`);
    const a = store.issue("problems", { text: "x", action: "Do" });
    assert.equal(store.take("issues", a), null);
    const b = store.issue("problems", { text: "y", action: "Do" });
    assert.equal(store.take("problems", a), null, "replaced");
    assert.equal(store.take("problems", b)?.text, "y");
    assert.equal(store.take("problems", b), null, "used once");
  });

  // One-click tokens (Allow Changes / Disallow Changes): acted on once, busy while acted on, and a
  // stale click is told apart from a forged one so the tab can say nothing changed.
  it("a one-click token acts once; busy while its action runs; stale after; forged and other tabs get nothing", () => {
    let n = 0;
    const store = new OneClickStore(() => `o${++n}`);
    const a = store.standing("issues", "approval", { allow: true });
    // A redraw with the same action keeps the token the screen already holds.
    assert.equal(store.standing("issues", "approval", { allow: true }), a);
    assert.equal(store.take("translate", a), null, "another tab's token");
    assert.equal(store.take("issues", "forged"), null);
    assert.deepEqual(store.take("issues", a), { kind: "act", key: "approval", data: { allow: true } });
    // While the action runs the button keeps its token and shows busy; a second click acts on nothing.
    assert.equal(store.standing("issues", "approval", { allow: true }), a);
    assert.deepEqual(store.status("issues", "approval"), { busy: true, stale: false });
    assert.deepEqual(store.take("issues", a), { kind: "busy", key: "approval" });
    store.settle("issues", "approval", a);
    // Settled: a fresh token for the next click; the used one is stale and the tab is flagged.
    const b = store.standing("issues", "approval", { allow: false });
    assert.notEqual(b, a);
    assert.deepEqual(store.status("issues", "approval"), { busy: false, stale: false });
    assert.deepEqual(store.take("issues", a), { kind: "stale", key: "approval" });
    assert.deepEqual(store.status("issues", "approval"), { busy: false, stale: true });
    // The next real click clears the stale line.
    assert.equal(store.take("issues", b)?.kind, "act");
    assert.equal(store.status("issues", "approval").stale, false);
  });

  it("a one-click token replaced by another action is stale; a project change forgets every token", () => {
    let n = 0;
    const store = new OneClickStore(() => `o${++n}`);
    const allow = store.standing("review", "approval", { name: "a", allow: true });
    const revoke = store.standing("review", "approval", { name: "a", allow: false });
    assert.notEqual(allow, revoke);
    // The old button's click must never run the new action.
    assert.equal(store.take("review", allow)?.kind, "stale");
    // A changed action drops the stale line again: it was about a button no longer shown.
    store.standing("review", "approval", { name: "b", allow: true });
    assert.equal(store.status("review", "approval").stale, false);
    store.clear();
    assert.equal(store.take("review", revoke), null, "after a project change an old token is unknown");
  });

  it("refs resolve only tokens that were issued", () => {
    let n = 0;
    const refs = new RefStore(() => `r${++n}`);
    const token = refs.issue("C:\\a.arb", 3);
    assert.equal(refs.issue("C:\\a.arb", 3), token);
    assert.deepEqual(refs.resolve(token), { file: "C:\\a.arb", line: 3 });
    assert.equal(refs.resolve("C:\\a.arb"), null);
  });
});

describe("screen host", () => {
  it("one panel per screen, reused; a tab of an open screen switches it", async () => {
    const r = rig();
    r.host.open("issues");
    r.host.open("audit");
    r.host.open("problems");
    assert.equal(r.panels.made.length, 1);
    assert.equal(r.panels.made[0].title, "Saropa Translate: Check");
    assert.equal(r.host.activeTab("audit"), "problems");
    r.host.open("engines");
    assert.equal(r.panels.made.length, 2);
    r.panels.of("audit").close();
    // W11: Engine is on the "This PC" screen.
    assert.deepEqual(r.host.openSections(), ["pc"]);
  });

  it("ready sends init (Saropa frame, tabs with labels and counts) and the tab state, then checks by itself", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    const init = of(p.posted, "init")[0];
    assert.equal(init.section, "audit");
    assert.equal(init.active, "problems");
    // W9: Overview left the Check screen; Problems is its first tab.
    assert.deepEqual(init.tabs.map((x) => x.label), ["Problems", "Reports", "Logs", "For Translators"]);
    assert.equal(init.tabs[0].count, 4);
    assert.deepEqual(init.frame.project, { name: "proj", folder: FOLDER });
    assert.equal(init.strings?.["kit.title"], "Saropa Translate");
    assert.deepEqual(init.features, { translation: false, options: { "run.confirmWrites": false } });
    const tab = of(p.posted, "tab")[0];
    assert.deepEqual(tab.state, { hello: "problems", confirm: null });
    assert.deepEqual(r.checkRuns, ["prereq", "project"], "no Check button: opening the tab checked");
  });

  // Review fix: an op that refused or changed nothing sent no state, so the control the page had already flipped stayed
  // flipped and disabled. A click's answer always arrives.
  it("an op that changes nothing still answers with the tab's state", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    const before = of(p.posted, "tab").length;
    await p.send({ type: "op", tab: "problems", op: "nothing_changes", args: null });
    assert.equal(of(p.posted, "tab").length, before + 1, "no state followed the click");
  });

  it("a switchTab to another screen's tab opens that screen", async () => {
    // Bug: Activity's gear and Open Project buttons sent this and it was dropped, so the click did nothing.
    const r = rig();
    r.host.open("activity");
    await r.panels.of("run").send({ type: "ready" });
    await r.panels.of("run").send({ type: "switchTab", tab: "projects" });
    const pc = r.panels.of("pc");
    await pc.send({ type: "ready" });
    assert.equal(of(pc.posted, "init").pop()!.active, "projects");
  });

  it("drops messages for another screen's tab and commands off the allow-list", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    const before = p.posted.length;
    await p.send({ type: "op", tab: "engines", op: "x", args: null });
    await p.send({ type: "command", command: "workbench.action.terminal.new" });
    assert.equal(p.posted.length, before);
    await p.send({ type: "command", command: "vscode.openFolder" });
    assert.deepEqual(r.commands, ["vscode.openFolder"]);
  });

  it("owner go-ahead: only on the confirm click, only with ownerGo, never on a direct run", async () => {
    for (const ownerGo of [true, false]) {
      const r = rig({ ownerGo });
      r.host.open("problems");
      const p = r.panels.of("audit");
      await p.send({ type: "ready" });
      await p.send({ type: "op", tab: "problems", op: "write", args: null });
      const bar = (of(p.posted, "tab").pop()!.state as { confirm: { id: string; action: string } }).confirm;
      assert.equal(bar.action, "Write 2 Fixes");
      // A forged id runs nothing.
      await p.send({ type: "confirm", tab: "problems", confirmId: "forged" });
      assert.equal(r.spawn.calls.length, 0);
      await p.send({ type: "confirm", tab: "problems", confirmId: bar.id });
      assert.equal(r.spawn.calls.length, 1);
      const env = r.spawn.last.options.env as Record<string, string>;
      assert.equal(env[OWNER_GO_ENV], ownerGo ? OWNER_GO_VALUE : undefined, "inherited value is always removed");
      assert.equal(env.SAROPA_PROGRESS, "json");
      r.spawn.last.child.out('{"written":2}').close(0);
      await flush();
      // A replayed confirm does nothing.
      await p.send({ type: "confirm", tab: "problems", confirmId: bar.id });
      assert.equal(r.spawn.calls.length, 1);
    }
    const r = rig({ ownerGo: true });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    void p.send({ type: "op", tab: "problems", op: "direct", args: null });
    await flush();
    assert.equal((r.spawn.last.options.env as Record<string, string>)[OWNER_GO_ENV], undefined);
    r.spawn.last.child.close(0);
    await flush();
  });

  // Owner bug report: a run blocked by a stopped Ollama offers Start Ollama in its own card; the click starts it
  // there with the go-ahead (a person's click), and nothing but that token starts it.
  it("Start Ollama on a failed run's bar starts Ollama in place, only from its token", async () => {
    const r = rig({ ownerGo: true });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    const bar = (of(p.posted, "tab").pop()!.state as { confirm: { id: string } }).confirm;
    await p.send({ type: "confirm", tab: "problems", confirmId: bar.id });
    r.spawn.last.child.err('saropa-cause: {"v":1,"code":"ollama_not_running"}\n').close(1);
    await flush();
    const failed = of(p.posted, "frame").pop()!.frame.run!;
    assert.equal(failed.anchor, "card-write");
    assert.equal(failed.fix?.label, "Start Ollama");
    const token = failed.fix!.token!;
    assert.ok(token, "an in-place fix is a token, never a link to another tab");
    assert.equal(failed.fix!.tab, undefined);
    // A forged token starts nothing.
    await p.send({ type: "confirm", tab: "problems", confirmId: "forged" });
    assert.equal(r.spawn.calls.length, 1);
    await p.send({ type: "confirm", tab: "problems", confirmId: token });
    assert.equal(r.spawn.calls.length, 2);
    assert.deepEqual(r.spawn.last.args.slice(-5), ["engines", "ollama", "start", "--format", "jsonl"]);
    assert.equal((r.spawn.last.options.env as Record<string, string>)[OWNER_GO_ENV], OWNER_GO_VALUE);
    // The start's progress shows in the card that failed, replacing the failure.
    const starting = of(p.posted, "frame").pop()!.frame.run!;
    assert.equal(starting.phase, "running");
    assert.equal(starting.label, "Starting Ollama");
    assert.equal(starting.anchor, "card-write");
    r.spawn.last.child.out('{"summary":"Ollama was started."}').close(0);
    await flush();
    assert.equal(of(p.posted, "frame").pop()!.frame.run!.summary, "Ollama was started.");
    // The token is spent: a second click starts nothing.
    await p.send({ type: "confirm", tab: "problems", confirmId: token });
    assert.equal(r.spawn.calls.length, 2);
  });

  // A tab with no result of its own: the run bar is the blocked surface, also after the start replaced the run.
  it("after Ollama comes up the run bar offers Run Again, which only asks the same question", async () => {
    let up = false;
    const engines: CheckDefinition = { kind: "engines", triggers: {}, run: () => Promise.resolve({ ollama: { installed: true, running: up } }) };
    const r = rig({ ownerGo: true, kinds: [engines] });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    const question = () => (of(p.posted, "tab").pop()!.state as { confirm: { id: string; text: string } | null }).confirm;
    const text = question()!.text;
    await p.send({ type: "confirm", tab: "problems", confirmId: question()!.id });
    r.timers.advance(10);
    r.spawn.last.child.err('saropa-cause: {"v":1,"code":"ollama_not_running"}\n').close(1);
    await flush(30);
    const bar = () => of(p.posted, "frame").pop()!.frame.run!;
    const start = bar().fix!;
    assert.equal(start.label, "Start Ollama");
    up = true;
    r.timers.advance(10);
    await p.send({ type: "confirm", tab: "problems", confirmId: start.token! });
    r.spawn.last.child.out('{"summary":"Ollama was started."}').close(0);
    await flush(30);
    r.scheduler.request("engines", "test");
    await flush(30);
    assert.equal(bar().fix!.label, "Run Again");
    assert.equal(bar().anchor, "card-write");
    const calls = r.spawn.calls.length;
    await p.send({ type: "confirm", tab: "problems", confirmId: bar().fix!.token! });
    assert.equal(r.spawn.calls.length, calls, "Run Again starts nothing");
    assert.equal(question()!.text, text);
    assert.equal(bar().fix, undefined, "the question is the one button while open");
    await p.send({ type: "confirm", tab: "problems", confirmId: question()!.id });
    assert.equal(r.spawn.calls.length, calls + 1);
    r.spawn.last.child.close(0);
    await flush(30);
    assert.notEqual(bar().fix?.label, "Run Again", "a run that worked ends the offer");
  });

  // A tab that previews before it asks again (redo): the preview leaves the offer, and "spent" ends it.
  it("a read-only run made while asking again keeps Run Again; a spent offer goes", async () => {
    let up = true;
    const engines: CheckDefinition = { kind: "engines", triggers: {}, run: () => Promise.resolve({ ollama: { installed: true, running: up } }) };
    const r = rig({ ownerGo: true, kinds: [engines] });
    let spent = false;
    r.custom.confirm = async (_id, ctx) => {
      await ctx.run({ label: "Redo", script: "translate", args: ["redo"], ownerGo: true, repeat: "confirm", log: "always" });
    };
    r.custom.repeat = async (_request, ctx) => {
      if (spent) {
        return "spent";
      }
      await ctx.run({ label: "Preview", script: "translate", args: ["preview"], log: "always", keepOffer: true });
      return undefined;
    };
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    r.timers.advance(10);
    await p.send({ type: "confirm", tab: "problems", confirmId: (of(p.posted, "tab").pop()!.state as { confirm: { id: string } }).confirm.id });
    r.spawn.last.child.err('saropa-cause: {"v":1,"code":"ollama_not_running"}\n').close(1);
    await flush(30);
    r.timers.advance(10);
    r.scheduler.request("engines", "test");
    await flush(30);
    const bar = () => of(p.posted, "frame").pop()!.frame.run!;
    assert.equal(bar().fix!.label, "Run Again");
    const asking = p.send({ type: "confirm", tab: "problems", confirmId: bar().fix!.token! });
    await flush(30);
    r.spawn.last.child.close(0);
    await asking;
    await flush(30);
    assert.equal(bar().fix!.label, "Run Again", "the preview did not replace the offer");
    spent = true;
    await p.send({ type: "confirm", tab: "problems", confirmId: bar().fix!.token! });
    await flush(30);
    assert.notEqual(bar().fix?.label, "Run Again");
  });

  // An out-of-date click's line goes once something newer happens, instead of staying under every redraw.
  it("a stale Start Ollama line does not linger past the next check", async () => {
    const store = new OneClickStore(() => "t" + Math.random());
    const first = store.standing("translate", "startOllama:engine", 1);
    store.standing("translate", "startOllama:engine", 2);
    store.take("translate", first);
    assert.equal(store.status("translate", "startOllama:engine").stale, true);
    store.clearStale(["startOllama:"]);
    assert.equal(store.status("translate", "startOllama:engine").stale, false);
  });

  // Review fix: the bar of a failed start was drawn with the spent token, so its Start Ollama was dead.
  it("the run bar of a failed start carries a fresh token that starts again", async () => {
    const r = rig({ ownerGo: true });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    const bar = (of(p.posted, "tab").pop()!.state as { confirm: { id: string } }).confirm;
    await p.send({ type: "confirm", tab: "problems", confirmId: bar.id });
    r.spawn.last.child.err('saropa-cause: {"v":1,"code":"ollama_not_running"}\n').close(1);
    await flush();
    const first = of(p.posted, "frame").pop()!.frame.run!.fix!.token!;
    await p.send({ type: "confirm", tab: "problems", confirmId: first });
    r.spawn.last.child.err('saropa-cause: {"v":1,"code":"ollama_not_running"}\n').close(1);
    await flush();
    const again = of(p.posted, "frame").pop()!.frame.run!.fix!.token!;
    assert.notEqual(again, first);
    await p.send({ type: "confirm", tab: "problems", confirmId: again });
    assert.equal(r.spawn.calls.length, 3);
    r.spawn.last.child.close(0);
    await flush();
  });

  it("a confirmed write pauses the watch, logs, ends with a summary on the run bar and one project check", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    const checksBefore = r.checkRuns.length;
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    const bar = (of(p.posted, "tab").pop()!.state as { confirm: { id: string } }).confirm;
    await p.send({ type: "confirm", tab: "problems", confirmId: bar.id });
    assert.ok(r.scheduler.watch.isSuspended);
    const child = r.spawn.last.child;
    child.err('saropa-progress: {"v":1,"label":"Writing German","done":1,"total":4,"item":"de"}\n');
    await flush();
    const running = of(p.posted, "frame").pop()!.frame.run!;
    assert.equal(running.phase, "running");
    assert.equal(running.step, "Writing German: de");
    assert.equal(running.percent, 25);
    child.out('{"summary":"2 fixes written to German."}').close(0);
    await flush();
    assert.ok(!r.scheduler.watch.isSuspended);
    const done = of(p.posted, "frame").pop()!.frame.run!;
    assert.equal(done.phase, "done");
    assert.equal(done.summary, "2 fixes written to German.");
    assert.equal(done.log, path.join(FOLDER, "reports", "log1.log"));
    assert.equal(r.outcomes[0].ok, true);
    assert.deepEqual(r.outcomes[0].json, { summary: "2 fixes written to German." });
    assert.equal(r.checkRuns.length, checksBefore + 1, "one project check after the run");
    // Open Log goes by run id; the screen never sends the path.
    await p.send({ type: "openLog", runId: done.id });
    assert.deepEqual(r.opened, [`${done.log}:`]);
  });

  it("a controller that throws leaves a failure line on the run bar, never nothing", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await p.send({ type: "op", tab: "problems", op: "boom", args: null });
    const run = of(p.posted, "frame").pop()!.frame.run!;
    assert.equal(run.phase, "failed");
    // The thrown error's own line is the reason shown, closed as a sentence, then what to do.
    assert.equal(run.summary, "The action did not finish: exploded. Press the button again.");
  });

  it("the clicked control's card is carried by its confirmation, its run and its failure report", async () => {
    const r = rig({ ownerGo: true });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    // A confirmation: the question names the card of the control that asked.
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    const bar = (of(p.posted, "tab").pop()!.state as { confirm: { id: string; anchor?: string } }).confirm;
    assert.equal(bar.anchor, "card-write");
    // The run the confirm click starts keeps the same card.
    void p.send({ type: "confirm", tab: "problems", confirmId: bar.id });
    await flush();
    assert.equal(of(p.posted, "frame").pop()!.frame.run!.anchor, "card-write");
    r.spawn.last.child.close(0);
    await flush();
    // A click that throws is reported in its card, not in the header.
    await p.send({ type: "op", tab: "problems", op: "boom", args: null });
    assert.equal(of(p.posted, "frame").pop()!.frame.run!.anchor, "card-boom");
  });

  // No helper line in this rig: the failed automatic run has no Activity row, so its card must offer the way out.
  it("a failed automatic run with no helper offers Try Again, which starts it again", async () => {
    const r = rig({ ownerGo: true });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    void r.runs.start({ tab: "problems", label: "Writing", script: "translate", args: ["repair", "--apply"], auto: true,
      writesProject: true, writesLocales: "all", log: "always" });
    await flush();
    r.spawn.last.child.close(1);
    await flush();
    const fix = of(p.posted, "frame").pop()!.frame.run!.fix!;
    assert.equal(fix.label, "Try Again");
    const before = r.spawn.calls.length;
    await p.send({ type: "confirm", tab: "problems", confirmId: fix.token! });
    await flush();
    assert.equal(r.spawn.calls.length, before + 1);
    r.spawn.last.child.close(0);
  });

  it("a click that fails while a run holds the bar keeps the running line and adds the error to its card", async () => {
    const r = rig({ ownerGo: true });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    const bar = (of(p.posted, "tab").pop()!.state as { confirm: { id: string } }).confirm;
    // Not awaited: the run stays under way while the second click fails.
    const writing = p.send({ type: "confirm", tab: "problems", confirmId: bar.id });
    await flush();
    await p.send({ type: "op", tab: "problems", op: "boom", args: null });
    const frame = of(p.posted, "frame").pop()!.frame;
    assert.equal(frame.run!.phase, "running");
    assert.equal(frame.clickLine!.anchor, "card-boom");
    assert.match(frame.clickLine!.summary!, /did not finish: exploded/);
    r.spawn.last.child.close(0);
    await writing;
  });

  it("Copy Path: an openRef with copy puts the file's path on the clipboard and opens nothing; an unknown token says so", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    const token = r.host.refs.issue("C:\\x.arb", 7);
    // A forged copy flag (anything but true) is the plain open.
    await p.send({ type: "openRef", ref: token, copy: "yes" });
    assert.deepEqual(r.opened, ["C:\\x.arb:7"]);
    assert.deepEqual(r.copied, []);
    await p.send({ type: "openRef", ref: token, copy: true });
    // The path alone: no line number, and no second open.
    assert.deepEqual(r.copied, ["C:\\x.arb"]);
    assert.deepEqual(r.opened, ["C:\\x.arb:7"]);
    // A token that is not issued copies nothing and is said in the screen, never silent.
    await p.send({ type: "openRef", ref: "unknown", copy: true });
    assert.deepEqual(r.copied, ["C:\\x.arb"]);
  });

  it("cancel closes the bar; openRef opens only issued tokens; services answer by id", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    const bar = (of(p.posted, "tab").pop()!.state as { confirm: { id: string } }).confirm;
    await p.send({ type: "cancelConfirm", tab: "problems", confirmId: bar.id });
    assert.equal((of(p.posted, "tab").pop()!.state as { confirm: unknown }).confirm, null);
    const token = r.host.refs.issue("C:\\x.arb", 7);
    await p.send({ type: "openRef", ref: "unknown" });
    await p.send({ type: "openRef", ref: token });
    assert.deepEqual(r.opened, ["C:\\x.arb:7"]);
    await p.send({ type: "service", id: 5, name: "render", request: { q: 1 } });
    await p.send({ type: "service", id: "6", name: "lookup", request: {} });
    const replies = of(p.posted, "serviceReply");
    assert.deepEqual(replies[0], { type: "serviceReply", id: 5, ok: true, result: { echo: { q: 1 } } });
    assert.deepEqual(replies[1], { type: "serviceReply", id: "6", ok: false, error: "lookup is not available yet" });
  });

  // Owner: "there's practically no logging happening". Dropped messages, dead links and screen script errors each
  // leave a log line, and a click that found nothing to open says so on the run bar with its fix.
  it("logs dropped messages and script errors; Open Log of a gone run and a stale link say so on the run bar", async () => {
    const lines: string[] = [];
    const errors = captureErrors();
    const r = rig({ log: (line) => lines.push(line) });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await p.send({ type: "nonsense" });
    assert.ok(lines.some((l) => l === "screen audit: malformed message dropped (type nonsense)"), lines.join("\n"));
    await p.send({ type: "op", tab: "translate", op: "x", args: null });
    assert.ok(lines.some((l) => l.includes("op for tab translate of another screen dropped")));
    await p.send({ type: "clientError", message: "x is not defined", source: "logs.js", line: 4 });
    assert.ok(errors.some((e) => e.includes("screen audit script") && e.includes("x is not defined (logs.js:4)")), errors.join("\n"));
    await p.send({ type: "openLog", runId: "gone" });
    const bar = of(p.posted, "frame").pop()!.frame.run!;
    // The line is said in place: no "Open the Logs tab" pointer, no fix that switches screen, and not a job.
    assert.match(bar.summary!, /This log was just removed or moved/);
    assert.doesNotMatch(bar.summary!, /Logs tab/);
    assert.equal(bar.fix, undefined);
    assert.equal(bar.reported, true);
    assert.ok(lines.some((l) => l.includes("Open Log for run gone")));
    await p.send({ type: "openRef", ref: "stale" });
    assert.match(of(p.posted, "frame").pop()!.frame.run!.summary!, /This link is out of date/);
    assert.deepEqual(r.opened, []);
  });

  it("a \"nothing opened\" line is drawn in the card that was clicked", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    // A link whose token is no longer known.
    await p.send({ type: "openRef", ref: "stale", anchor: "card-write" });
    assert.equal(of(p.posted, "frame").pop()!.frame.run!.anchor, "card-write");
    // Open Log of a run whose log is gone.
    await p.send({ type: "openLog", runId: "gone", anchor: "card-boom" });
    const bar = of(p.posted, "frame").pop()!.frame.run!;
    assert.match(bar.summary!, /This log was just removed or moved/);
    assert.equal(bar.anchor, "card-boom");
  });

  it("caps script error lines per page load and says once that it stopped", async () => {
    const lines: string[] = [];
    const errors = captureErrors();
    const r = rig({ log: (line) => lines.push(line) });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    for (let i = 0; i < 60; i += 1) {
      // Distinct letters, not digits: the throttle key drops digits, so e1 and e2 would count as one failure.
      await p.send({ type: "clientError", message: `e${String.fromCharCode(97 + (i % 26))}${String.fromCharCode(97 + Math.floor(i / 26))}`, source: "", line: null });
    }
    assert.equal(errors.filter((e) => e.includes("screen audit script")).length, 50);
    assert.equal(lines.filter((l) => l.includes("more script errors")).length, 1);
    // A new page load starts a new allowance.
    await p.send({ type: "ready" });
    await p.send({ type: "clientError", message: "again", source: "", line: null });
    assert.ok(errors.some((e) => e.includes("screen audit script") && e.includes("again")));
  });

  it("a script error that differs only by a number is throttled as one failure", async () => {
    const errors = captureErrors();
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    for (let i = 0; i < 6; i += 1) {
      await p.send({ type: "clientError", message: `row ${i} is undefined`, source: "page.js", line: 100 + i });
    }
    assert.equal(errors.filter((e) => e.includes("screen audit script")).length, 1);
  });

  it("refresh forces the tab's checks; a check result redraws the frame", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    const n = r.checkRuns.length;
    await p.send({ type: "refresh" });
    await flush();
    assert.equal(r.checkRuns.length, n + 2, "prereq and project, though both were fresh");
    assert.ok(of(p.posted, "frame").pop()!.frame.checkedAt);
  });

  it("Translate's header time is that of the check behind its counts, not of the first check listed", async () => {
    const r = rig({ kinds: [{ kind: "flutter", triggers: {}, run: () => Promise.resolve({}) }] });
    r.scheduler.request("project", "test");
    await flush();
    assert.ok(r.scheduler.get("project"), "the project check ran");
    // The counts were never taken, but the languages on screen come from the project check: its time shows,
    // not "Not checked yet".
    assert.equal(r.host.frame("run").checkedAt, r.scheduler.get("project")!.at);
    r.timers.advance(60_000);
    r.scheduler.request("flutter", "test");
    await flush();
    assert.equal(r.host.frame("run").checkedAt, r.scheduler.get("flutter")!.at);
  });

  it("Translate's header never waits on a count that cannot run: no open folder", async () => {
    const noFolder: PrereqData = { ...PRE, state: "no_folder", folder: { open: false, path: null } };
    const r = rig({ prereq: noFolder, kinds: [{ kind: "flutter", triggers: {}, needsFolder: true, run: () => Promise.resolve({}) }] });
    r.scheduler.request("prereq", "test");
    await flush();
    assert.equal(r.host.frame("run").checkedAt, r.scheduler.get("prereq")!.at);
  });

  it("Translate's header speaks for the project check when the project has nothing to translate", async () => {
    const r = rig({ project: { state: "only_english" },
      kinds: [{ kind: "flutter", triggers: {}, run: () => Promise.resolve({}) }] });
    r.scheduler.request("flutter", "test");
    await flush();
    r.timers.advance(60_000);
    r.scheduler.request("project", "test");
    await flush();
    assert.equal(r.host.frame("run").checkedAt, r.scheduler.get("project")!.at);
  });

  it("another check's failure keeps the headline check's time beside it", async () => {
    const r = rig({ kinds: [{ kind: "flutter", triggers: {}, run: () => Promise.resolve({}) },
      { kind: "git", triggers: {}, run: () => Promise.reject(new Error("no git")) }] });
    r.scheduler.request("flutter", "test");
    r.scheduler.request("git", "test");
    await flush();
    const frame = r.host.frame("run");
    assert.equal(frame.checkedAt, r.scheduler.get("flutter")!.at);
    assert.equal(frame.failed?.keepTime, true);
  });

  it("an unchanged frame or check-driven tab state is not posted again (no repaint flicker)", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await flush();
    // Settle: the checks that start by themselves have posted what they will.
    const frames = of(p.posted, "frame").length;
    // Nothing in the frame changed, so repeated run notices post nothing (exact, not a loose bound).
    r.host.runChanged("audit");
    r.host.runChanged("audit");
    assert.equal(of(p.posted, "frame").length, frames, "an identical frame is never posted again");
    // The tab's answer: a controllable state, so "identical" and "different" are both exact.
    let answer = "first";
    r.custom.state = () => ({ answer });
    const tabs = of(p.posted, "tab").length;
    // The first send of a new state posts once; the same state again, check-driven, is dropped.
    r.host.sendTab("problems", true);
    r.host.sendTab("problems", true);
    assert.equal(of(p.posted, "tab").length, tabs + 1, "identical check result sent twice posts exactly once");
    // A differing result posts again.
    answer = "second";
    r.host.sendTab("problems", true);
    assert.equal(of(p.posted, "tab").length, tabs + 2, "a differing result posts again");
    // A click's answer is never dropped, even identical: delivering it ends the button's busy look.
    r.host.sendTab("problems");
    assert.equal(of(p.posted, "tab").length, tabs + 3, "click answer with identical state still posts");
    // After a click answer the cache holds that state, so a later identical check result is dropped.
    r.host.sendTab("problems", true);
    assert.equal(of(p.posted, "tab").length, tabs + 3, "identical check result after a click answer is dropped");
  });

  // Review fix: a language row's running state reads the live runs, which another screen's run changes. The
  // open tab gets its state again when the written languages change, and only then.
  it("a run that starts or ends writing a language re-sends the open tabs; progress alone does not", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await flush();
    let seen: unknown = null;
    r.custom.state = (ctx) => ({ writing: (seen = ctx.writing?.() ?? null) });
    const tabs = of(p.posted, "tab").length;
    // A translation run on the Run screen (Translate tab) starts writing German.
    const ended = r.runs.start({ tab: "translate", label: "T", script: "translate", args: ["run", "proj", "--locale", "de"], log: "onFailure" });
    assert.equal(of(p.posted, "tab").length, tabs + 1, "the Audit screen's tab hears of the run");
    assert.deepEqual(seen, { all: false, locales: ["de"] });
    // A progress line changes nothing written: no new tab state.
    r.spawn.last.child.err('saropa-progress: {"v":1,"step":"t","label":"T","done":1,"total":3}' + String.fromCharCode(10));
    assert.equal(of(p.posted, "tab").length, tabs + 1);
    r.spawn.last.child.close(0);
    await ended;
    assert.deepEqual(seen, { all: false, locales: [] });
    assert.equal(of(p.posted, "tab").length, tabs + 2, "the end re-sends it");
  });

  it("closing the panel and an init forget what was posted, so a fresh screen gets its frame and tab again", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await flush();
    r.host.sendTab("problems", true);
    // Re-init (the screen restarts): the identical state must be posted again, not dropped as "already shown".
    const before = of(p.posted, "tab").length;
    await p.send({ type: "ready" });
    await flush();
    assert.ok(of(p.posted, "tab").length > before, "init re-posts the active tab");
    // Close and reopen: a new empty panel gets the tab even with skipSame.
    p.close();
    r.host.open("problems");
    const q = r.panels.made.filter((x) => x.section === "audit").pop()!;
    await q.send({ type: "ready" });
    await flush();
    assert.ok(of(q.posted, "tab").length >= 1, "the reopened panel is not starved by the old cache");
    assert.ok(of(q.posted, "init")[0].frame, "init carries the frame");
  });

  it("open with a focus hands it to the tab's controller and passes command args on", async () => {
    const r = rig();
    const focused: unknown[] = [];
    // The test controller has no focus(); give it one for this test only.
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    // The test controller has no focus(); give it one for this test only.
    const custom = r.custom;
    custom.focus = (f) => { focused.push(f); };
    r.host.open("problems", { problemId: "p1", key: "k", locale: "de" });
    assert.deepEqual(focused, [{ problemId: "p1", key: "k", locale: "de" }]);
    // A screen id with a focus opens the screen and drops the focus.
    r.host.open("audit", { problemId: "p2" });
    assert.equal(focused.length, 1);
    delete custom.focus;
    await p.send({ type: "command", command: "saropaTranslate.openScreen", args: ["engines"] });
    assert.deepEqual(r.commands, ["saropaTranslate.openScreen engines"]);
  });

  it("a project change drops open confirmations", async () => {
    const r = rig();
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    const bar = (of(p.posted, "tab").pop()!.state as { confirm: { id: string } }).confirm;
    r.host.projectChanged();
    await p.send({ type: "confirm", tab: "problems", confirmId: bar.id });
    assert.equal(r.spawn.calls.length, 0);
  });
});

describe("a click that writes", () => {
  it("holds what follows writes until the click ends, then says so once; a click that only reads says nothing", async () => {
    let ended = 0;
    const r = rig({ writesEnded: () => { ended += 1; } });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    void p.send({ type: "op", tab: "problems", op: "direct", args: null });
    await flush();
    assert.equal(r.host.writingAction(), false);
    r.spawn.last.child.close(0);
    await flush();
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    const bar = (of(p.posted, "tab").pop()!.state as { confirm: { id: string } }).confirm;
    await p.send({ type: "confirm", tab: "problems", confirmId: bar.id });
    assert.equal(r.host.writingAction(), true);
    assert.equal(ended, 0);
    r.spawn.last.child.out('{"written":2}').close(0);
    await flush();
    assert.equal(r.host.writingAction(), false);
    assert.equal(ended, 1);
  });

  // Finish reads Git again after this time, so it must be kept though Finish was never drawn.
  it("remembers when writing last ended, for the open project only", async () => {
    const r = rig();
    let seen: TabContext | null = null;
    r.custom.state = (ctx) => { seen = ctx; return { hello: ctx.tab }; };
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    assert.equal(seen!.writeEndedAt!(), null);
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    const bar = (of(p.posted, "tab").pop()!.state as { confirm: { id: string } }).confirm;
    const before = Date.now();
    await p.send({ type: "confirm", tab: "problems", confirmId: bar.id });
    r.spawn.last.child.out('{"written":2}').close(0);
    await flush();
    assert.ok(seen!.writeEndedAt!()! >= before);
    assert.equal(seen!.writingAction!(), false);
    r.host.projectChanged();
    assert.equal(seen!.writeEndedAt!(), null);
  });
});

describe("run service (contract C-C)", () => {
  function service(over: Partial<RunServiceDeps> = {}) {
    const spawn = new FakeSpawn();
    const changes: string[] = [];
    const checks: string[] = [];
    let n = 0;
    const logs: string[] = [];
    const s = new RunService({
      t, repo: () => "T", python: () => ["py", "-3"], logRoot: () => FOLDER, env: () => ({}), now: () => new Date(0),
      suspendWatch: () => ({ dispose: () => undefined }), requestCheck: (k) => checks.push(k),
      onChange: (_s, run) => changes.push(run.phase), spawn: spawn.spawn, newId: () => `r${++n}`,
      writeLog: (_root, text) => { logs.push(text); return "L"; }, ...over,
    });
    return { s, spawn, changes, checks, logs };
  }

  it("a run with nothing to do puts the earlier run bar back and leaves no log or project check", async () => {
    // W11: both runs belong to Setup, so the second puts the first back (Engine is on This PC now).
    const { s, spawn, checks, logs } = service();
    const first = s.start({ tab: "projectSettings", label: "A", script: "translate", args: [], log: "onFailure" });
    spawn.last.child.close(0);
    await first;
    const asked = s.start({ tab: "languages", label: "Steps", script: "translate", args: ["after_run"], log: "always",
      writesProject: true, writesLocales: "all", quietWhen: (json) => !!json });
    spawn.last.child.out('{"runs":[]}').close(0);
    assert.equal((await asked).ok, true);
    assert.equal(s.state("setup")!.label, "A");
    // Only the first run's log (a run a person started is always logged); the quiet run leaves none.
    assert.deepEqual([logs.length, checks.length], [1, 0]);
  });

  it("marks a write whose own answer says no translation file changed", async () => {
    const answers: [string[], string, boolean][] = [
      [["repair", "--apply"], '{"schema":"repair-apply.v1","written":[]}', true],
      [["repair", "--apply"], '{"schema":"repair-apply.v1","written":["r-1"]}', false],
      [["restore"], '{"schema":"restore.v1","restored":0,"skipped":2}', true],
      [["restore"], '{"schema":"restore.v1","restored":0,"removed_files":["a"]}', false],
      [["import"], '{"schema":"import.v1","counts":{"record":2}}', true],
      [["import"], '{"schema":"import.v1","counts":{"apply":1}}', false],
      [["set"], '{"schema":"set.v1","changed":false}', true],
      [["set", "--accept-finding", "x", "--json"], "Accepted.", true],
      [["plural_forms"], '{"schema":"plural-forms-apply.v1","files":[]}', true],
      [["keyscan", "remove"], "Removed.", false],
    ];
    for (const [args, out, nothing] of answers) {
      const marks: (boolean | undefined)[] = [];
      const { s, spawn } = service({ onChange: (_s, run) => marks.push(run.wroteNothing) });
      const run = s.start({ tab: "problems", label: "W", script: "translate", args, log: "onFailure", writesProject: true, writesLocales: "all" });
      spawn.last.child.out(out).close(0);
      await run;
      assert.equal(!!marks[marks.length - 1], nothing, `${args.join(" ")} ${out}`);
    }
    // A translation run whose own step counted no text wrote nothing.
    const marks: (boolean | undefined)[] = [];
    const { s, spawn } = service({ onChange: (_s, run) => marks.push(run.wroteNothing) });
    const run = s.start({ tab: "problems", label: "T", script: "translate", args: ["run", "p"], log: "onFailure" });
    spawn.last.child.err('saropa-progress: {"v":1,"step":"translate","label":"Translating","done":0,"total":0}\n').close(0);
    // The tab that started it gets the same answer on its outcome (a repair's retranslation records no write then).
    assert.equal((await run).wroteNothing, true);
    assert.equal(marks[marks.length - 1], true);
  });

  it("a second run of a screen starts beside the first: no screen has a run lane of its own", async () => {
    // Writes and model runs are ordered by the Activity queue; reads like these run at once, never refused as busy.
    const { s, spawn } = service();
    const first = s.start({ tab: "problems", label: "A", script: "translate", args: [], log: "onFailure" });
    const second = s.start({ tab: "issues", label: "B", script: "translate", args: [], log: "onFailure" });
    const third = s.start({ tab: "review", label: "C", script: "build", args: ["test"], log: "onFailure" });
    assert.equal(spawn.calls.length, 3);
    assert.ok(spawn.calls[2].args.includes(path.join("T", "scripts", "build.py")));
    spawn.calls.forEach((call) => call.child.close(0));
    assert.deepEqual((await Promise.all([first, second, third])).map((o) => o.ok), [true, true, true]);
  });

  it("a run marked as the screen's own says so on every state; any other run does not", async () => {
    const states: (boolean | undefined)[] = [];
    const { s, spawn } = service({ onChange: (_s, run) => states.push(run.auto) });
    const own = s.start({ tab: "review", label: "A", script: "translate", args: [], log: "onFailure", auto: true });
    spawn.last.child.close(0);
    await own;
    assert.deepEqual(states.splice(0), [true, true]);
    const asked = s.start({ tab: "review", label: "B", script: "translate", args: [], log: "onFailure" });
    spawn.last.child.close(0);
    await asked;
    assert.deepEqual(states, [undefined, undefined]);
  });

  it("an automatic read logs only on failure; a started run always; never writes stdin into the log", async () => {
    const { s, spawn, logs } = service();
    const ok = s.start({ tab: "engines", label: "K", script: "translate", args: ["keys"], stdin: "sk-secret-value", log: "onFailure", auto: true });
    assert.equal(spawn.last.child.stdinText, "sk-secret-value");
    spawn.last.child.close(0);
    assert.equal((await ok).log, null);
    assert.equal(logs.length, 0);
    // Owner ruling "log everything": a run a person started is kept even when it ended well.
    const clicked = s.start({ tab: "engines", label: "K", script: "translate", args: ["keys"], log: "onFailure" });
    spawn.last.child.close(0);
    assert.ok((await clicked).log);
    logs.splice(0);
    const bad = s.start({ tab: "engines", label: "K", script: "translate", args: ["keys"], stdin: "sk-secret-value", log: "onFailure" });
    spawn.last.child.err("Traceback (most recent call last):\n  File \"x\"\nValueError: no key store\n").close(2);
    const out = await bad;
    assert.equal(out.ok, false);
    // The error line itself is the reason shown (no traceback); the log is the backup.
    assert.equal(out.summary, "The run did not finish: no key store. Press the button again. If it fails again, open [the log](log:last).");
    assert.ok(logs[0].includes("ValueError: no key store"));
    assert.equal(logs.length, 1);
    assert.ok(!logs[0].includes("sk-secret-value"));
  });

  it("without an injected writer the log is opened at the start, written live, and ends with its cause", async () => {
    const fs = await import("node:fs");
    const os = await import("node:os");
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "st-runlog-"));
    const channel: string[] = [];
    const { s, spawn } = service({ writeLog: undefined, logRoot: () => dir, now: () => new Date(),
      output: (line) => channel.push(line) });
    const run = s.start({ tab: "translate", label: "Translating", script: "translate", args: ["run", "p"], stdin: "plain-secret", log: "onFailure" });
    // Open Log works while the run goes: the path is on the state and the file exists before the child ends.
    const file = s.state("run")!.log!;
    assert.ok(file && fs.existsSync(file), file);
    spawn.last.child.err("Loading the model\nplain-secret echoed\n");
    const during = fs.readFileSync(file, "utf8");
    assert.ok(during.includes("Loading the model") && during.includes("command: py -3") && !during.includes("plain-secret"), during);
    spawn.last.child.err("ValueError: the model needs 9.1 GB, 4.2 GB free\n").close(2);
    const out = await run;
    assert.equal(out.log, file);
    const body = fs.readFileSync(file, "utf8");
    assert.ok(body.includes("ended: exit 2") && body.includes("9.1 GB"), body);
    // The channel got the lines and the end, never the machine lines or stdin.
    assert.ok(channel.some((l) => l.includes("Loading the model")) && channel.some((l) => l.includes("ended: exit 2")));
    assert.ok(!channel.join("\n").includes("plain-secret"));
    fs.rmSync(dir, { recursive: true, force: true });
  });

  it("input sent to the tool is never quoted back on a screen", async () => {
    const { s, spawn } = service();
    const bad = s.start({ tab: "engines", label: "K", script: "translate", args: ["keys"], stdin: "plain-secret", log: "onFailure" });
    spawn.last.child.err("ValueError: bad value plain-secret\n").close(2);
    const out = await bad;
    assert.ok(!out.summary.includes("plain-secret"));
    assert.ok(!JSON.stringify(out.cause).includes("plain-secret"));
  });

  it("a failure quotes one clean line, and offers the log only when one was written", async () => {
    // A log that cannot be written: nothing to open, so the line must not offer it.
    const unwritten = service({ writeLog: () => { throw new Error("disk full"); } });
    const failed = unwritten.s.start({ tab: "engines", label: "K", script: "translate", args: [], log: "onFailure" });
    unwritten.spawn.last.child.err("ValueError: no key store\n").close(2);
    assert.equal((await failed).summary,
      "The run did not finish: no key store. Press the button again. If it fails again, open [the log](log:last). The log file could not be written.");
    // Python itself cannot be started: Setup is named, the system error goes to the log.
    const broken = service({ spawn: () => { throw new Error("spawn py ENOENT"); } });
    const out = await broken.s.start({ tab: "engines", label: "K", script: "translate", args: [], log: "onFailure" });
    assert.equal(out.reason, "spawn");
    // The summary carries link markup ([words](tab:id)) on purpose: the screen draws it as a clickable link to the page
    // (owner rule: every pointer in a message is a link, causes.ts). The older assertion expected the markup stripped and
    // went stale when the messages-link-their-target change added the link; the code is right, the assertion was not.
    assert.equal(out.summary, "Python could not be started. Check Python on [This PC > PC Settings](tab:settings). Then try again.");
    assert.ok(broken.logs[0].includes("spawn py ENOENT"));
  });

  it("hands the click signal only to a typed-yes command started by the confirm click", async () => {
    // The inherited signal must be removed: only the click may set it.
    const { s, spawn } = service({ env: () => ({ [CLICK_ENV]: CLICK_VALUE }) });
    const cases: { args: string[]; click?: boolean; script?: "build"; want: string | undefined }[] = [
      { args: ["keys", "set", "deepl", "--stdin"], click: true, want: CLICK_VALUE },
      { args: ["setup", "fix", "folders.backups"], click: true, want: CLICK_VALUE },
      // After "--" a value that looks like an option is a text id, not a preview.
      { args: ["keyscan", "remove", "--resource", "app", "--", "p", "--preview"], click: true, want: CLICK_VALUE },
      { args: ["projects", "approve", "my_app", "--yes"], click: true, want: CLICK_VALUE },
      // Settings UI plan step 3: a confirm-marked setting is saved from its confirm click only.
      { args: ["settings", "set", "shared", "shared.keys_from_env", "true"], click: true, want: CLICK_VALUE },
      { args: ["settings", "set", "shared", "shared.keys_from_env", "true"], want: undefined },
      { args: ["settings", "show", "--json"], click: true, want: undefined },
      { args: ["setup", "fix", "folders.backups"], want: undefined },
      { args: ["setup", "fix", "folders.backups", "--preview"], click: true, want: undefined },
      { args: ["keys", "delete", "deepl"], click: true, want: undefined },
      { args: ["repair", "--apply"], click: true, want: undefined },
      { args: ["setup", "fix", "x"], click: true, script: "build", want: undefined },
    ];
    for (const c of cases) {
      const run = s.start({ tab: "engines", label: "K", script: c.script || "translate", args: c.args, click: c.click, log: "onFailure" });
      assert.equal((spawn.last.options.env as Record<string, string>)[CLICK_ENV], c.want, c.args.join(" "));
      spawn.last.child.close(0);
      await run;
    }
  });

  // Fix (review): Problems and Translate are on different screens, so each could start an approval
  // change at once (two processes writing the tool's project list). One runs; the other is refused
  // with a line its tab shows, and other runs on other screens are not held up.
  it("one approval change at a time across screens; the second is refused with a visible reason", async () => {
    const { s, spawn } = service();
    const first = s.start({ tab: "problems", label: "A", script: "translate", args: ["projects", "approve", "my_app", "--yes"],
      click: true, log: "onFailure" });
    const second = await s.start({ tab: "translate", label: "B", script: "translate", args: ["projects", "revoke", "my_app"],
      click: true, log: "onFailure" });
    assert.equal(spawn.calls.length, 1, "the second approval change did not start");
    assert.equal(second.reason, "busy");
    assert.match(second.summary, /already under way on another screen/);
    // Any other run on another screen still starts.
    const other = s.start({ tab: "engines", label: "C", script: "translate", args: ["engines", "list"], log: "onFailure" });
    assert.equal(spawn.calls.length, 2);
    spawn.calls[1].child.close(0);
    await other;
    spawn.calls[0].child.close(0);
    await first;
    // Once the first has ended, the next approval change runs.
    const third = s.start({ tab: "translate", label: "D", script: "translate", args: ["projects", "revoke", "my_app"],
      click: true, log: "onFailure" });
    assert.equal(spawn.calls.length, 3);
    spawn.last.child.close(0);
    assert.equal((await third).ok, true);
  });

  it("stop ends the run as stopped", async () => {
    const { s, spawn, changes } = service();
    const run = s.start({ tab: "translate", label: "T", script: "translate", args: [], log: "always" });
    assert.ok(s.stop(s.state("run")!.id));
    assert.ok(spawn.last.child.killed || process.platform === "win32");
    spawn.last.child.close(1);
    const out = await run;
    assert.equal(out.reason, "cancel");
    assert.equal(changes.pop(), "stopped");
  });

  // Integrator BLOCKER fix: a fixed one-hour default killed model runs (translate, redo,
  // benchmark, pull) that take hours. With no limit passed, no timer may be set at all.
  it("no time limit by default: only Stop or the child's own end finishes a run", async () => {
    const { s, spawn } = service();
    const delays: number[] = [];
    const real = globalThis.setTimeout;
    // Record every timer the start sets; none is expected.
    globalThis.setTimeout = ((fn: () => void, ms?: number) => { delays.push(ms ?? 0); return real(fn, ms); }) as typeof setTimeout;
    let run: Promise<RunOutcome>;
    try {
      run = s.start({ tab: "translate", label: "T", script: "translate", args: ["run"], ownerGo: true, log: "always" });
    } finally {
      globalThis.setTimeout = real;
    }
    assert.deepEqual(delays, []);
    spawn.last.child.close(0);
    assert.equal((await run).reason, "exit");
  });

  it("a limit passed by the extension still stops the run", async () => {
    const { s, spawn } = service({ timeoutMs: 1 });
    const run = s.start({ tab: "translate", label: "T", script: "translate", args: [], log: "always" });
    await new Promise((done) => setTimeout(done, 10));
    // The fake child reports its end after the kill, as a real one would.
    spawn.calls[0].child.close(1);
    const out = await run;
    assert.equal(out.reason, "timeout");
  });

  it("fixture mode refuses every run; a missing tool is said", async () => {
    assert.equal((await service({ disabled: () => true }).s.start({ tab: "review", label: "x", script: "translate", args: [], log: "always" })).reason, "disabled");
    const missing = await service({ repo: () => null }).s.start({ tab: "review", label: "x", script: "translate", args: [], log: "always" });
    assert.equal(missing.reason, "no_tool");
    // Style guide 7.11: the missing-tool line carries its fix, the folder picker (it only locates; nothing installs).
    assert.deepEqual(missing.fix, { label: "Choose Tool Folder…", command: "saropaTranslate.chooseRepoFolder" });
    // No other refusal gets that button.
    assert.equal((await service({ disabled: () => true }).s.start({ tab: "review", label: "x", script: "translate", args: [], log: "always" })).fix, undefined);
  });

  it("JSON on stdout, with a note line before it", () => {
    assert.deepEqual(parseJson('{"a":1}'), { a: 1 });
    assert.deepEqual(parseJson('note\n{"a":2}'), { a: 2 });
    assert.equal(parseJson("plain"), null);
  });
});

describe("fixture mode (screenshots)", () => {
  it("files feed the tab state and checks; nothing runs", async () => {
    const dir = path.resolve("fx");
    const files: Record<string, string> = {
      [path.join(dir, "frame.json")]: JSON.stringify({ checkedAt: "2026-11-29T12:00:00Z" }),
      [path.join(dir, "tabs", "problems.json")]: JSON.stringify({ status: "attention", broken: 162 }),
      [path.join(dir, "checks", "project.json")]: JSON.stringify({ schema: "project-check.v1" }),
      [path.join(dir, "checks", "review.json")]: "{damaged",
    };
    const fixtures = loadFixtures({ [FIXTURE_ENV]: dir }, (f) => files[f] ?? null, new Date(0));
    assert.ok(fixtures);
    assert.equal(fixtures!.checks.get("project")?.ok, true);
    assert.equal(fixtures!.checks.has("review"), false);
    assert.equal(loadFixtures({ [FIXTURE_ENV]: "relative" }, () => null, new Date(0)), null);
    const r = rig({ fixtures });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    assert.deepEqual(of(p.posted, "tab")[0].state, { status: "attention", broken: 162, confirm: null });
    assert.equal(of(p.posted, "init")[0].frame.checkedAt, "2026-11-29T12:00:00Z");
    assert.deepEqual(r.checkRuns, [], "the scheduler is frozen");
  });

  it("keeps a fixture's own confirm bar and restarts a running sample run's clock", async () => {
    const dir = path.resolve("fx2");
    const bar = { id: "fx", text: "Write?", action: "Write" };
    const run = { id: "fx", tab: "problems", label: "x", phase: "running", startedAt: "2020-01-01T00:00:00Z" };
    const files: Record<string, string> = {
      [path.join(dir, "frame.json")]: JSON.stringify({ run }),
      [path.join(dir, "tabs", "problems.json")]: JSON.stringify({ confirm: bar }),
    };
    const now = new Date("2026-11-30T12:00:00Z");
    const fixtures = loadFixtures({ [FIXTURE_ENV]: dir }, (f) => files[f] ?? null, now);
    // The elapsed time is measured from now, not from the date written in the file.
    assert.equal(fixtures!.frame.run?.startedAt, "2026-11-30T11:59:18.000Z");
    const r = rig({ fixtures });
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    assert.deepEqual(of(p.posted, "tab")[0].state, { confirm: bar });
  });
});

describe("stub tabs", () => {
  it("say not checked, checked, failed or not available from their checks", () => {
    const results: Record<string, unknown> = {};
    const ctx = { check: (k: string) => results[k] || null, refresh: () => undefined } as unknown as TabContext;
    // Any tab id will do: the stub controller itself is what this test covers.
    const c = stubTab("issues", "audit", ["prereq", "project"]);
    assert.equal((c.state(ctx) as { status: string }).status, "not_checked");
    results.prereq = { kind: "prereq", at: "a", ok: true, data: PRE, lastGood: null };
    results.project = { kind: "project", at: "b", ok: true, data: {}, lastGood: null };
    assert.deepEqual(c.state(ctx), { status: "checked", checkedAt: "b", prereq: "ok", error: null });
    results.project = { kind: "project", at: "c", ok: false, data: null, lastGood: { at: "b", data: {} }, error: { line: "bad" } };
    assert.deepEqual(c.state(ctx), { status: "failed", checkedAt: "b", prereq: "ok", error: "bad" });
    results.prereq = { kind: "prereq", at: "d", ok: true, data: { ...PRE, state: "no_python" }, lastGood: null };
    assert.equal((c.state(ctx) as { status: string }).status, "not_available");
    assert.equal(c.count(ctx), null);
  });
});

// A new model run, or a new step of a multi-step one, cannot leave Run Again out or point it at the wrong step.
describe("Run Again declarations", () => {
  it("a model run without a repeat declaration does not compile", () => {
    // If `repeat` ever becomes optional for a model run, this directive turns unused and the build fails.
    // @ts-expect-error a run that can carry the go-ahead must declare repeat
    const missing: TabRunRequest = { label: "x", script: "translate", args: [], log: "always", ownerGo: true };
    const declared: TabRunRequest = { label: "x", script: "translate", args: [], log: "always", ownerGo: true, repeat: "never" };
    assert.ok(missing && declared);
  });

  it("a later step declared as the click's own run gets no offer, and the log says why", async () => {
    let up = true;
    const engines: CheckDefinition = { kind: "engines", triggers: {}, run: () => Promise.resolve({ ollama: { installed: true, running: up } }) };
    const logged: string[] = [];
    const r = rig({ ownerGo: true, kinds: [engines], log: (line) => logged.push(line) });
    r.custom.confirm = async (_id, ctx) => {
      await ctx.run({ label: "First", script: "translate", args: ["a"], log: "always" });
      await ctx.run({ label: "Second", script: "translate", args: ["b"], ownerGo: true, repeat: "confirm", log: "always" });
    };
    r.host.open("problems");
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    await p.send({ type: "op", tab: "problems", op: "write", args: null });
    await p.send({ type: "confirm", tab: "problems", confirmId: (of(p.posted, "tab").pop()!.state as { confirm: { id: string } }).confirm.id });
    r.spawn.last.child.close(0);
    await flush(30);
    r.timers.advance(10);
    r.spawn.last.child.err('saropa-cause: {"v":1,"code":"ollama_not_running"}\n').close(1);
    await flush(30);
    up = true;
    r.timers.advance(10);
    r.scheduler.request("engines", "test");
    await flush(30);
    assert.notEqual(of(p.posted, "frame").pop()!.frame.run!.fix?.label, "Run Again");
    assert.ok(logged.some((l) => l.includes("needs its own question")));
  });
});

describe("Stop a running check from the header", () => {
  /** A kind that never answers, so it stays running until stopped. */
  const hang = (): CheckDefinition => ({ kind: "flutter", triggers: {}, run: () => new Promise(() => undefined) });

  it("stopCheck ends the shown tab's running checks; the frame then says stopped, not failed", async () => {
    const r = rig({ kinds: [hang()] });
    r.host.open("run");
    const p = r.panels.of("run");
    await p.send({ type: "ready" });
    r.scheduler.request("flutter", "test");
    await flush();
    assert.ok(r.host.frame("run").rechecking, "running: the header shows the activity line");
    await p.send({ type: "stopCheck" });
    await flush();
    const frame = r.host.frame("run");
    assert.equal(frame.rechecking, null);
    assert.equal(frame.failed, null, "a stop is not a failure");
    assert.ok(frame.stopped && frame.stopped.name, "the header can say which check was stopped");
    assert.equal(r.scheduler.get("flutter"), null, "no result was written");
    // The redraw reached the page without another click.
    assert.ok(of(p.posted, "frame").pop()!.frame.stopped);
  });

  it("running the check again clears the stopped note", async () => {
    const r = rig({ kinds: [hang()] });
    r.host.open("run");
    const p = r.panels.of("run");
    await p.send({ type: "ready" });
    r.scheduler.request("flutter", "test");
    await flush();
    await p.send({ type: "stopCheck" });
    await flush();
    await p.send({ type: "refresh" });
    await flush();
    assert.equal(r.host.frame("run").stopped, undefined);
    assert.ok(r.host.frame("run").rechecking);
  });
});

describe("screen host: a named section", () => {
  it("is posted once, after the tab's state, and not again on a later redraw or a reopened panel", async () => {
    const r = rig();
    r.host.open("problems", { section: "files" });
    const p = r.panels.of("audit");
    await p.send({ type: "ready" });
    const types = p.posted.map((m) => m.type);
    assert.deepEqual(of(p.posted, "section"), [{ type: "section", tab: "problems", section: "files" }]);
    assert.ok(types.indexOf("section") > types.indexOf("tab"));
    r.host.sendTab("problems");
    assert.equal(of(p.posted, "section").length, 1);
    p.close();
    r.host.open("problems");
    const q = r.panels.made.filter((x) => x.section === "audit").pop()!;
    await q.send({ type: "ready" });
    assert.equal(of(q.posted, "section").length, 0);
  });
});
