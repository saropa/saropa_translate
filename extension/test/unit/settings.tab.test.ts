/*
 * Setup > Settings: the two checks, the controller and the screen (W2-9), all with fakes. No process,
 * model, download or real settings file: the check CLI and the run service are stubs fed with the
 * contract fixtures, and the screen runs in the fake DOM.
 *
 * The fixture folders test/fixtures/screens/settings-states/<state>/ are what screenshots are taken
 * from (SAROPA_SCREEN_FIXTURE); the last test draws every one of them.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { runPc } from "../../src/checks/kinds/pc";
import { runSettings } from "../../src/checks/kinds/settings";
import { CheckContext, CheckKind, CheckResult, CliResult } from "../../src/checks/types";
import { INVENTORY } from "../../src/inventory";
import { RunOutcome } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { cleanValue, controller } from "../../src/screens/tabs/settings";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";

const SCREENS = path.join(FIXTURES, "screens");
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Any = any;
const fixture = (name: string): Any => JSON.parse(fs.readFileSync(path.join(SCREENS, name), "utf8"));

/** A check context whose CLI answers from a table keyed by the first two arguments. */
function checkContext(answers: Record<string, unknown>, calls: string[][] = []): CheckContext {
  const cli = (args: string[]): Promise<CliResult> => {
    calls.push(args);
    const json = answers[args.slice(0, 2).join(" ")] ?? null;
    return Promise.resolve({ code: json ? 0 : 2, stdout: "", stderr: "", json, reason: "exit" });
  };
  return { cli } as unknown as CheckContext;
}

const settingsData = () => ({ view: fixture("settings.ok.json"), history: fixture("settings-history.ok.json"),
  projects: fixture("projects-list.ok.json").projects });
const pcData = (setup = "setup-check.items.json") => ({ profile: fixture("pc-profile.ok.json").profile,
  live: fixture("pc-profile.live.json").live, setup: fixture(setup), helper: fixture("daemon-status.running.json"),
  signals: { on_ac: true } });
const good = (kind: CheckKind, data: unknown): CheckResult => ({ kind, at: "2026-11-30T18:00:00Z", ok: true, data, lastGood: null });

/** A tab context that records runs, confirmations and requested checks. */
function rig(options: { dev?: boolean; results?: Partial<Record<CheckKind, CheckResult>>; outcome?: Partial<RunOutcome> } = {}) {
  const results = { settings: good("settings", settingsData()), pc: good("pc", pcData()), ...options.results };
  const runs: { args: string[]; script: string; ownerGo?: boolean }[] = [];
  const asked: ConfirmRequest[] = [];
  const requested: CheckKind[] = [];
  let data: unknown = null;
  const oneClicks: Record<string, unknown> = {};
  const staleKeys = new Set<string>();
  const busyKeys = new Set<string>();
  const ctx = {
    t, tab: "settings", project: null, dev: !!options.dev, translation: true, option: () => false,
    check: (kind: CheckKind) => results[kind] || null,
    requestCheck: (kind: CheckKind) => { requested.push(kind); },
    run: (r: { args: string[]; script: string; ownerGo?: boolean }) => {
      runs.push(r);
      return Promise.resolve({ ok: true, code: 0, reason: "exit", json: null, log: null, summary: "Finished.", ...options.outcome });
    },
    askConfirm: (r: ConfirmRequest) => { asked.push(r); return `c${asked.length}`; },
    confirmData: () => data, clicked: false, ref: () => "ref1", refresh: () => undefined, memory: {} as Record<string, unknown>,
    // One-click tokens: the newest data per key is kept, so clickOneClick can redeem it like the host.
    oneClick: (key: string, value: unknown) => { oneClicks[key] = value; return `tok:${key}`; },
    // Keys whose last click came with an outdated token, as the host's OneClickStore reports them.
    oneClickStatus: (key: string) => ({ busy: busyKeys.has(key), stale: staleKeys.has(key) }),
  } as unknown as TabContext;
  /** The user's click on a one-click button: its data comes back as the confirm's data. */
  const clickOneClick = async (key: string) => {
    data = oneClicks[key];
    await controller.confirm!(`tok:${key}`, ctx);
    data = null;
  };
  /** The user's click on the newest confirmation. */
  const click = async () => {
    data = asked.at(-1)!.data;
    await controller.confirm!("c", ctx);
    data = null;
  };
  const state = () => controller.state(ctx) as Any;
  return { ctx, runs, asked, requested, click, clickOneClick, state, staleKeys, busyKeys,
    op: (op: string, args?: unknown) => controller.handle(op, args, ctx) };
}

describe("settings checks", () => {
  it("reads the settings, history and projects; only the settings are required", async () => {
    const calls: string[][] = [];
    const data = await runSettings(checkContext({ "settings show": fixture("settings.ok.json") }, calls));
    assert.equal(data.history, null);
    assert.equal(data.projects, null);
    assert.deepEqual(calls.map((c) => c.join(" ")), ["settings show --json", "settings history --json", "projects list --json"]);
    await assert.rejects(runSettings(checkContext({})), /could not be read/);
  });

  it("saves the PC description before the setup check reads it", async () => {
    const calls: string[][] = [];
    const data = await runPc(checkContext({ "pc_profile --write": fixture("pc-profile.ok.json"),
      "setup check": fixture("setup-check.items.json") }, calls));
    assert.equal(data.setup?.length, 3);
    assert.equal(data.helper, null);
    assert.deepEqual(calls[0], ["pc_profile", "--write", "--json"]);
    await assert.rejects(runPc(checkContext({})), /could not be checked/);
  });
});

describe("settings controller", () => {
  it("every control is an inventory function", () => {
    const ids = new Set(INVENTORY.map((e) => e.id));
    assert.deepEqual(controller.controls.filter((c) => !ids.has(c.fn)).map((c) => c.fn), []);
  });

  it("the settings and the PC parts never replace each other", () => {
    const r = rig({ results: { pc: { kind: "pc", at: "a", ok: false, data: null, lastGood: null, error: { line: "x", log: "L" } } } });
    const s = r.state();
    assert.equal(s.settings.phase, "ready");
    assert.ok(s.settings.groups);
    assert.equal(s.pc.phase, "failed");
    assert.equal(s.pc.logRef, "ref1");
    assert.equal(rig({ results: { settings: undefined } }).state().settings.phase, "loading");
  });

  it("needs no project folder, but needs Python", () => {
    const pre = (state: string) => rig({ results: { prereq: good("prereq", { state, minimum: "3.11" }) } }).state();
    assert.equal(pre("no_folder").status, "ready");
    assert.equal(pre("no_python").status, "unavailable");
    assert.equal(pre("no_tool").unavailable.settings, true);
  });

  it("holds changes as a draft, drops one that matches again, and saves each", async () => {
    const r = rig();
    await r.op("edit", { path: "shared.languages", value: ["de"] });
    await r.op("edit", { path: "shared.limits.max_strings", value: 100 });
    await r.op("edit", { path: "shared.limits.max_strings", value: 500 });
    assert.equal(r.state().settings.changes.length, 1);
    assert.equal(r.runs.length, 0, "editing writes nothing");
    await r.op("save");
    assert.deepEqual(r.runs.map((x) => x.args), [["settings", "set", "shared", "shared.languages", "[\"de\"]"]]);
    assert.equal(r.state().settings.changes.length, 0);
    assert.deepEqual(r.requested, ["settings", "pc"]);
  });

  it("keeps the changes and says so when a save fails", async () => {
    const r = rig({ outcome: { ok: false, code: 1 } });
    await r.op("edit", { path: "shared.do_not_translate", value: ["Saropa"] });
    await r.op("save");
    assert.equal(r.state().settings.changes.length, 1);
    assert.match(r.state().notice, /not saved/);
  });

  it("refuses bad values and paths from the screen", async () => {
    assert.equal(cleanValue("shared.engine", {}), undefined);
    assert.equal(cleanValue("shared.limits.max_strings", -1), undefined);
    assert.equal(cleanValue("shared.languages", ["--yes"]), undefined);
    assert.equal(cleanValue("shared.schedule.overnight", { start: "23:30", stop_by: "06:30", days: [] }), undefined);
    const r = rig();
    await r.op("folder", { role: "models", index: 99 });
    await r.op("edit", { path: "shared.storage.models", value: "C:\\anywhere" });
    assert.equal(r.state().settings.changes.length, 0);
    // A folder is chosen by its place in the offered list.
    await r.op("folder", { role: "models", index: -1 });
    assert.equal(r.state().settings.changes[0].to, null);
  });

  it("previews the drive test, then measures only the folders the question named", async () => {
    const answer = { json: fixture("profile-storage.preview.json") as unknown };
    const r = rig({ outcome: answer });
    await r.op("testSpeed");
    assert.deepEqual(r.runs[0].args.slice(-2), ["--dry-run", "--json"]);
    assert.ok(r.runs[0].args.includes("D:\\models"));
    assert.equal(r.runs.length, 1, "nothing is written before the click");
    assert.equal(r.asked[0].text,
      "Write a 64 MB test file in 1 folder? It is deleted afterwards. Skipped: \\\\nas\\share (network folder)");
    assert.equal(r.state().confirmAt, "folders");
    await r.click();
    assert.deepEqual(r.runs[1].args, ["profile_storage", "D:\\models", "--json"]);
  });

  it("shows the speeds of a confirmed test, and names a test folder left behind", async () => {
    const report = fixture("profile-storage.ok.json");
    report.candidates[0].measure.cleanup_ok = false;
    // One answer serves both runs: it has the preview's size and the report's measurements.
    const r = rig({ outcome: { json: report } });
    await r.op("testSpeed");
    await r.click();
    assert.equal(r.state().settings.groups.speeds[0].share, 100);
    assert.ok(r.state().notice.includes(report.candidates[0].measure.probe_folder));
  });

  it("asks nothing when the preview fails or every folder is skipped", async () => {
    const failed = rig({ outcome: { ok: false, code: 1 } });
    await failed.op("testSpeed");
    assert.equal(failed.asked.length, 0);
    const preview = fixture("profile-storage.preview.json");
    const none = rig({ outcome: { json: { ...preview, candidates: [preview.candidates[1]] } } });
    await none.op("testSpeed");
    assert.equal(none.asked.length, 0);
    assert.match(none.state().notice, /^No folder can be tested/);
  });

  it("a fix runs only from the confirm click; a download hands on the go-ahead", async () => {
    const r = rig();
    await r.op("fix", { id: "models.missing:qwen3.5:9b" });
    assert.equal(r.runs.length, 0);
    assert.equal(r.asked[0].action, "Download Model, 6.6 GB");
    await r.click();
    assert.deepEqual(r.runs[0].args, ["setup", "fix", "models.missing:qwen3.5:9b"]);
    assert.equal(r.runs[0].ownerGo, true);
    // Instructions-only items offer no run.
    await r.op("fix", { id: "ollama.network_exposed" });
    assert.equal(r.asked.length, 1);
  });

  it("developer functions are refused without the developer option", async () => {
    const r = rig();
    assert.equal(r.state().dev, null);
    await r.op("approve", { name: "old_site" });
    await r.op("build", { mode: "full" });
    assert.equal(r.asked.length + r.runs.length, 0);
  });

  it("approve and revoke are one click each; approve passes the click as --yes; an op alone does nothing", async () => {
    const r = rig({ dev: true });
    await r.op("approve", { name: "old_site" });
    assert.equal(r.runs.length + r.asked.length, 0);
    // The op still answers: the notice says nothing changed (no dead button).
    assert.match(String(r.state().notice), /out of date, so nothing changed/);
    // Each project row carries the token for the other state.
    r.state();
    await r.clickOneClick("approval:old_site");
    assert.deepEqual(r.runs[0].args, ["projects", "approve", "old_site", "--yes"]);
    await r.clickOneClick("approval:my_app");
    assert.deepEqual(r.runs[1].args, ["projects", "revoke", "my_app"]);
    assert.equal(r.asked.length, 0);
  });

  it("a refused developer approval says why and keeps its log reachable", async () => {
    const r = rig({ dev: true, outcome: { ok: false, summary: "Refused.", log: "x.log" } });
    r.state();
    await r.clickOneClick("approval:old_site");
    assert.equal(r.state().notice, "Refused.");
    assert.equal(r.state().noticeLogRef, "ref1");
  });

  // The developer list: a stale row click names that row's button as it is now; a busy row waits.
  it("a stale row click names the row's current button; a row whose click runs is busy", () => {
    const r = rig({ dev: true });
    r.staleKeys.add("approval:my_app");
    assert.equal(r.state().notice, "The screen was out of date, so nothing changed. The button now says Stop Allowing Changes.");
    r.staleKeys.clear();
    r.staleKeys.add("approval:old_site");
    assert.equal(r.state().notice, "The screen was out of date, so nothing changed. The button now says Allow Changes.");
    r.busyKeys.add("approval:old_site");
    const rows = r.state().dev.projects as { name: string; busy: boolean }[];
    assert.equal(rows.find((p) => p.name === "old_site")!.busy, true);
    assert.equal(rows.find((p) => p.name === "my_app")!.busy, false);
  });

  it("build steps run build.py; the install file asks first", async () => {
    const r = rig({ dev: true });
    await r.op("build", { mode: "test" });
    assert.deepEqual([r.runs[0].script, r.runs[0].args], ["build", ["test"]]);
    await r.op("build", { mode: "package" });
    assert.equal(r.runs.length, 1);
    await r.click();
    assert.deepEqual(r.runs[1].args, ["package"]);
  });

  it("counts the setup items that need attention, fixable ones are yellow, not red", () => {
    assert.equal(controller.count(rig().ctx), 3);
    assert.equal(controller.level!(rig().ctx), "attention");
    assert.equal(controller.count(rig({ results: { pc: good("pc", pcData("setup-check.ok.json")) } }).ctx), 0);
  });
});

// ---- the screen --------------------------------------------------------------------

/** Load the real screen scripts, send init and one settings state. */
function screen(state: unknown, frame: Record<string, unknown> = {}) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Any[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => posted.push(JSON.parse(JSON.stringify(m))), getState: () => undefined,
    setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const strings = Object.assign({}, ...["kit", "settings"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  const send = (m: unknown) => win.emit("message", JSON.parse(JSON.stringify(m)));
  send({ type: "init", section: "setup", active: "settings", strings, features: {}, dev: true,
    tabs: [{ id: "engines", label: "Engines", count: null }, { id: "settings", label: "Settings", count: null }],
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [], ...frame } });
  if (state) {
    send({ type: "tab", tab: "settings", version: 1, state });
  }
  const buttons = (label: string): FakeElement[] => root.findAll((e) => e.tagName === "button" && e.textContent === label);
  return { win, root, posted, buttons, send };
}

describe("settings screen", () => {
  it("draws every section, with Save Changes as the one primary only after a change", async () => {
    const r = rig({ dev: true });
    const clean = screen(r.state());
    assert.equal(clean.buttons("Save Changes").length, 0);
    await r.op("edit", { path: "shared.languages", value: ["de"] });
    const changed = screen(r.state());
    assert.equal(changed.root.findAll((e) => e.classList.contains("btn-primary")).length, 1);
    changed.buttons("Save Changes")[0].click();
    assert.deepEqual(changed.posted.at(-1), { type: "op", tab: "settings", op: "save", args: null });
    for (const words of ["This PC", "Setup check", "Change History", "Developer", "Test Drive Speed", "Download Model, 6.6 GB"]) {
      assert.ok(changed.root.textContent.includes(words), words);
    }
  });

  it("uses only strings that exist", () => {
    const l = screen(rig({ dev: true }).state());
    assert.deepEqual(l.win.warnings.filter((w) => w.includes("missing-string") || w.includes("failed")), []);
  });

  it("every setup message of the tool has plain words", () => {
    const tool = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "..", "scripts", ".shared", "hub", "l10n", "locales", "en",
      "setup.json"), "utf8"));
    const own = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "settings.en.json"), "utf8"));
    const details = Object.keys(tool).filter((k) => /^setup\.(folder|store|ollama|python|nvidia_smi|models|env|gpu|keys|storage|update|gap)\./.test(k));
    assert.deepEqual(details.filter((k) => !own[`settings.item.${k}`]), []);
  });

  it("a leftover model folder naming a project says to remove the setting, never to move the folder", () => {
    // The item the tool sends for a stale Machine variable (build/bugfix): administrator-only instructions.
    const item = { item_id: "env.ollama_models", state: "instructions", detail: "setup.env.models_in_project_unused",
      params: { path: "D:\\work\\app", scope: "machine" }, needs_admin: true, preview: [],
      instructions: ["Remove only the variable."] };
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [item] }) } });
    const drawn = screen(r.state());
    const words = drawn.root.textContent;
    // The path is filled in, the advice is to remove the setting, and no Fix button is offered.
    assert.ok(words.includes("A leftover model folder setting points at the project D:\\work\\app"), words);
    assert.ok(words.includes("leave the folder alone"));
    assert.equal(drawn.buttons("Apply Fix").length, 0);
    assert.deepEqual(drawn.win.warnings.filter((w) => w.includes("missing-string") || w.includes("failed")), []);
  });

  it("no model selected offers Choose a Model, which opens Engines, and never a scripts/ command", () => {
    // The item the tool sends on a fresh setup; its instructions name a checkout-only path.
    const item = { item_id: "models.selected", state: "instructions", detail: "setup.models.none_selected", params: {},
      preview: [], instructions: ["Choose a model: python scripts/translate.py models table, then python scripts/translate.py models choose."] };
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [item] }) } });
    const drawn = screen(r.state());
    assert.ok(!drawn.root.textContent.includes("scripts/translate.py"), drawn.root.textContent);
    const choose = drawn.buttons("Choose a Model");
    assert.equal(choose.length, 1);
    choose[0].click();
    assert.deepEqual(drawn.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: "engines" });
  });

  it("draws every screenshot fixture", () => {
    const base = path.join(SCREENS, "settings-states");
    for (const name of fs.readdirSync(base)) {
      const read = (file: string) => (fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, "utf8")) : null);
      const l = screen(read(path.join(base, name, "tabs", "settings.json")), read(path.join(base, name, "frame.json")) || {});
      assert.deepEqual(l.win.warnings.filter((w) => w.includes("missing-string") || w.includes("failed")), [], name);
      assert.ok(l.root.textContent.length > 40, name);
    }
  });
});
