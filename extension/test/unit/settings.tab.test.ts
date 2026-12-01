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
import { CatalogRow, runSettings } from "../../src/checks/kinds/settings";
import { CheckContext, CheckKind, CheckResult, CliResult } from "../../src/checks/types";
import { INVENTORY } from "../../src/inventory";
import { childEnvFor } from "../../src/pageGate";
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

/** The catalog rows `settings set` reaches, as the tool sends them (pinned to the catalog by a Python test). */
const catalogRows = (): CatalogRow[] => fixture("settings.ok.json").catalog.rows;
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
    const rows = catalogRows();
    assert.equal(cleanValue("shared.engine", {}, rows), undefined);
    assert.equal(cleanValue("shared.limits.max_strings", -1, rows), undefined);
    assert.equal(cleanValue("shared.languages", ["--yes"], rows), undefined);
    assert.equal(cleanValue("shared.schedule.overnight", { start: "23:30", stop_by: "06:30", days: [] }, rows), undefined);
    const r = rig();
    await r.op("folder", { role: "models", index: 99 });
    await r.op("edit", { path: "shared.storage.models", value: "C:\\anywhere" });
    assert.equal(r.state().settings.changes.length, 0);
    // A folder is chosen by its place in the offered list.
    await r.op("folder", { role: "models", index: -1 });
    assert.equal(r.state().settings.changes[0].to, null);
  });

  // Settings UI plan step 3: the screen allows what the tool's catalog allows, by control.
  it("allows every savable catalog row and refuses read-only, confirm, folder and button rows", () => {
    const rows = catalogRows();
    const by = (id: string) => rows.find((r) => r.id === id)!;
    // Read only (benchmark results, engine address), confirm-marked, a folder and a button: never by Save Changes.
    for (const id of ["B38", "B49", "B58", "B14", "B37"]) {
      assert.equal(cleanValue(by(id).set_path!, by(id).default ?? true, rows), undefined, id);
    }
    // Project rows are not written by this tab (it saves the shared scope only).
    assert.equal(cleanValue(by("C6").set_path!, "off", rows), undefined);
    // A fixed list allows its own values only; null always means "back to the default".
    assert.equal(cleanValue("shared.engine.num_ctx", 4096, rows), 4096);
    assert.equal(cleanValue("shared.engine.num_ctx", 3000, rows), undefined);
    assert.equal(cleanValue("shared.limits.max_validation_failures", 20, rows), undefined);
    assert.equal(cleanValue("shared.limits.max_validation_failures", null, rows), null);
    assert.equal(cleanValue("shared.daemon.keep_awake", "never", rows), "never");
    assert.equal(cleanValue("shared.daemon.auto_pause.require_ac", "yes", rows), undefined);
    assert.equal(cleanValue("shared.daemon.auto_pause.require_ac", false, rows), false);
    // Free shapes: the message language, the glossary and the step-down models.
    assert.equal(cleanValue("ui_locale", "fr", rows), "fr");
    assert.equal(cleanValue("ui_locale", "not a tag", rows), undefined);
    assert.ok(cleanValue("shared.glossary", [{ term: "contact", translations: { de: "Kontakt" } }], rows));
    assert.equal(cleanValue("shared.glossary", [{ term: "x", extra: 1 }], rows), undefined);
    assert.ok(cleanValue("shared.engine.step_down", { "qwen3:14b": ["qwen3:8b"] }, rows));
    assert.equal(cleanValue("shared.engine.step_down", { "qwen3:8b": ["qwen3:8b"] }, rows), undefined);
    // The overnight window is one control: all three parts, or null for no window.
    assert.deepEqual(cleanValue("shared.schedule.overnight", { start: "23:00", stop_by: "06:30", days: ["tue", "mon"] }, rows),
      { start: "23:00", stop_by: "06:30", days: ["mon", "tue"] });
    assert.equal(cleanValue("shared.schedule.overnight", { start: "23:00" }, rows), undefined);
    assert.equal(cleanValue("shared.schedule.overnight", null, rows), null);
    // A parent of unrelated settings is never written whole.
    assert.equal(cleanValue("shared.daemon.auto_pause", {}, rows), undefined);
    // Without the catalog (an older tool) nothing is allowed.
    assert.equal(cleanValue("shared.languages", ["de"]), undefined);
  });

  it("allows going back to a saved value that is not one of the offered choices", async () => {
    // The fixture saved 20 failed tries, which the catalog does not offer; picking it again drops the draft.
    const r = rig();
    await r.op("edit", { path: "shared.limits.max_validation_failures", value: 5 });
    assert.equal(r.state().settings.changes.length, 1);
    await r.op("edit", { path: "shared.limits.max_validation_failures", value: 20 });
    assert.equal(r.state().settings.changes.length, 0);
    // The pick list is the catalog's, plus the saved value.
    assert.deepEqual(r.state().settings.groups.limits.failureChoices, [1, 3, 5, 10, 20]);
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
    assert.deepEqual(r.runs[0].args.slice(0, 4), ["setup", "fix", "models.missing:qwen3.5:9b", "--expect"]);
    assert.equal(r.runs[0].ownerGo, true);
    // Instructions-only items offer no run.
    await r.op("fix", { id: "ollama.network_exposed" });
    assert.equal(r.asked.length, 1);
  });

  it("a failed fix says why in its row, with the log, and is written to the extension log", async () => {
    // What the owner got: the click was refused, and only a run bar off screen said anything.
    const r = rig({ outcome: { ok: false, code: 1, log: "L.log", summary: "The run did not finish.",
      message: "Not applied. The click was refused." } });
    const lines: string[] = [];
    (r.ctx as Any).log = (line: string) => lines.push(line);
    const id = "models.missing:qwen3.5:9b";
    await r.op("fix", { id });
    assert.equal(r.state().confirmItem, id);
    await r.click();
    const s = r.state();
    assert.equal(s.fixing, null);
    assert.equal(s.fixResult.id, id);
    assert.equal(s.fixResult.level, "problem");
    assert.ok(s.fixResult.line.includes("The click was refused."), s.fixResult.line);
    assert.equal(s.fixResult.logRef, "ref1");
    assert.equal(lines.length, 1);
    assert.deepEqual(r.requested, ["pc"]);
    const drawn = screen(s);
    const row = drawn.root.findAll((e) => e.classList.contains("set-item") && e.textContent.includes(s.fixResult.line));
    assert.equal(row.length, 1);
    row[0].findAll((e) => e.tagName === "button" && e.textContent === "Open Log")[0].click();
    assert.deepEqual(drawn.posted.at(-1), { type: "openRef", ref: "ref1" });
    await r.op("dismissFix", { id });
    assert.equal(r.state().fixResult, null);
  });

  it("a fix asks and runs in its row, and a done fix stays visible once the item is gone", async () => {
    const r = rig();
    const id = "models.missing:qwen3.5:9b";
    await r.op("fix", { id });
    const asking = screen({ ...r.state(), confirm: { id: "c1", text: "Apply this fix?", action: "Download" } });
    const slot = asking.root.findAll((e) => e.classList.contains("set-item-confirm") && e.textContent.includes("Apply this fix?"));
    assert.equal(slot.length, 1);
    assert.ok(screen({ ...r.state(), fixing: id }).root.textContent.includes("Applying the fix"));
    await r.click();
    const done = r.state();
    assert.equal(done.fixResult.level, "ok");
    const after = screen({ ...done, pc: { ...done.pc, setup: { open: [], fine: [] } } });
    assert.ok(after.root.textContent.includes(done.fixResult.line));
    assert.deepEqual(after.win.warnings.filter((w) => w.includes("missing-string") || w.includes("failed")), []);
  });

  it("only one fix runs at a time, and the running row has its own Stop", async () => {
    const r = rig();
    let end: (value: unknown) => void = () => undefined;
    (r.ctx as Any).run = (request: Any) => { r.runs.push(request); return new Promise((resolve) => { end = resolve; }); };
    const id = "models.missing:qwen3.5:9b";
    await r.op("fix", { id });
    const first = r.click();
    // A second click while the first runs asks nothing and keeps the first one's progress.
    await r.op("fix", { id });
    assert.equal(r.asked.length, 1);
    assert.equal(r.state().fixing, id);
    assert.match(r.state().fixResult.line, /^A fix is already running/);
    const drawn = screen(r.state(), { run: { id: "run1", tab: "settings", label: "x", phase: "running",
      startedAt: "2026-11-30T18:00:00Z" } });
    assert.ok(drawn.buttons("Download Model, 6.6 GB").every((b) => b.disabled));
    const running = drawn.root.findAll((e) => e.classList.contains("set-running"));
    running[0].findAll((e) => e.tagName === "button")[0].click();
    assert.deepEqual(drawn.posted.at(-1), { type: "stop", runId: "run1" });
    end({ ok: false, code: null, reason: "cancel", json: null, log: null, summary: "Stopped." });
    await first;
    assert.equal(r.state().fixing, null);
    assert.deepEqual([r.state().fixResult.level, r.state().fixResult.line], ["attention", "Stopped."]);
  });

  it("a run that never starts or throws still ends in the row", async () => {
    const id = "models.missing:qwen3.5:9b";
    const busy = rig({ outcome: { ok: false, code: null, reason: "busy", log: null, summary: "Another run is under way." } });
    await busy.op("fix", { id });
    await busy.click();
    assert.deepEqual([busy.state().fixResult.level, busy.state().fixResult.line], ["attention", "Another run is under way."]);
    const thrown = rig();
    (thrown.ctx as Any).run = () => Promise.reject(new Error("boom"));
    await thrown.op("fix", { id });
    await thrown.click();
    assert.equal(thrown.state().fixing, null);
    assert.equal(thrown.state().fixResult.level, "problem");
  });

  it("an outcome line goes once a newer check makes it untrue", async () => {
    const results: Partial<Record<CheckKind, CheckResult>> = {};
    const stale = rig({ results });
    await stale.op("fix", { id: "folders.gone" });
    assert.ok(stale.state().fixResult);
    // The rig keeps its own copy of the results, so the newer check is set through the context.
    const newer = { ...good("pc", pcData()), at: "2026-11-30T19:00:00Z" };
    (stale.ctx as Any).check = (kind: CheckKind) => (kind === "pc" ? newer : good("settings", settingsData()));
    assert.equal(stale.state().fixResult, null);
    const failed = rig({ outcome: { ok: false, code: 1, log: null, summary: "The run did not finish." } });
    await failed.op("fix", { id: "models.missing:qwen3.5:9b" });
    await failed.click();
    assert.ok(failed.state().fixResult);
    // Done by hand since: the item left the open list.
    (failed.ctx as Any).check = (kind: CheckKind) => (kind === "pc" ? good("pc", { ...pcData(), setup: [] })
      : good("settings", settingsData()));
    assert.equal(failed.state().fixResult, null);
  });

  it("the setup list stays open and first while the last item's Done line shows", async () => {
    const r = rig();
    await r.op("fix", { id: "models.missing:qwen3.5:9b" });
    await r.click();
    const done = r.state();
    const drawn = screen({ ...done, pc: { ...done.pc, setup: { open: [], fine: [] } } });
    const first = drawn.root.findAll((e) => e.tagName === "details" && e.classList.contains("set-section"))[0];
    assert.ok(first.textContent.includes(done.fixResult.line));
    assert.ok(first.hasAttribute("open"));
  });

  it("a click on a step that is gone says so instead of doing nothing", async () => {
    const r = rig();
    await r.op("fix", { id: "folders.gone" });
    assert.equal(r.asked.length, 0);
    assert.match(r.state().fixResult.line, /^This step changed/);
    assert.deepEqual(r.requested, ["pc"]);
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

describe("create all missing folders", () => {
  const folder = (name: string) => ({ item_id: `folders.${name}`, state: "fixable", detail: "setup.folder.missing",
    params: { path: `T:\\hub\\${name}` }, preview: [`Create folder T:\\hub\\${name}.`], instructions: [], needs_admin: false,
    download_bytes: null, fix_kind: "create_folder" });
  const three = () => [folder("settings"), folder("logs"), folder("cache")];
  const folderRig = (items: Any[] = three()) => rig({ results: { pc: good("pc", { ...pcData(), setup: items }) } });

  it("shows only with two or more missing folders", () => {
    assert.equal(screen(folderRig([folder("logs")]).state()).buttons("Create All Missing Folders").length, 0);
    const drawn = screen(folderRig().state());
    drawn.buttons("Create All Missing Folders")[0].click();
    assert.deepEqual(drawn.posted.at(-1), { type: "op", tab: "settings", op: "fixFolders", args: null });
  });

  it("asks once with every path, then runs the CLI fix for each from that click", async () => {
    const r = folderRig();
    await r.op("fixFolders");
    assert.equal(r.runs.length, 0);
    assert.equal(r.asked.length, 1);
    assert.equal(r.asked[0].action, "Create 3 Folders");
    for (const item of three()) {
      assert.ok(r.asked[0].text.includes(item.preview[0]), item.preview[0]);
    }
    const asking = screen({ ...r.state(), confirm: { id: "c1", text: r.asked[0].text, action: r.asked[0].action } });
    assert.equal(asking.root.findAll((e) => e.classList.contains("set-item-confirm") && e.textContent.includes("Create 3 Folders")).length, 1);
    const progress: string[] = [];
    (r.ctx as Any).run = (request: Any) => {
      r.runs.push(request);
      const s = r.state();
      progress.push(`${s.folderRun.done}/${s.folderRun.total} ${s.fixing}`);
      assert.ok(screen(s).root.textContent.includes(`Creating folder ${s.folderRun.done} of 3`));
      // The second folder fails; the third must still be tried.
      const ok = r.runs.length !== 2;
      return Promise.resolve({ ok, code: ok ? 0 : 1, reason: "exit", json: null, log: ok ? null : "L.log", summary: "The run did not finish." });
    };
    await r.click();
    assert.deepEqual(r.runs.map((x) => x.args), three().map((i) => ["setup", "fix", i.item_id, "--expect", i.preview[0]]));
    assert.ok(r.runs.every((x) => !x.ownerGo && x.script === "translate"));
    assert.deepEqual(progress, ["1/3 folders.settings", "2/3 folders.logs", "3/3 folders.cache"]);
    const done = r.state();
    assert.equal(done.fixing, null);
    assert.equal(done.folderRun, null);
    assert.deepEqual(done.folderResults.map((x: Any) => x.level), ["ok", "problem", "ok"]);
    assert.ok(done.folderResults[1].line.startsWith("Create folder T:\\hub\\logs."), done.folderResults[1].line);
    assert.deepEqual(r.requested, ["pc"]);
    const drawn = screen(done);
    assert.equal(drawn.root.findAll((e) => e.classList.contains("set-result")).length, 3);
    assert.deepEqual(drawn.win.warnings.filter((w) => w.includes("missing-string") || w.includes("failed")), []);
  });

  it("Stop ends the batch, and one fix at a time still holds", async () => {
    const r = folderRig();
    await r.op("fixFolders");
    let end: (value: unknown) => void = () => undefined;
    (r.ctx as Any).run = (request: Any) => { r.runs.push(request); return new Promise((resolve) => { end = resolve; }); };
    const running = r.click();
    await r.op("fix", { id: "folders.cache" });
    await r.op("fixFolders");
    assert.equal(r.asked.length, 1);
    end({ ok: false, code: null, reason: "cancel", json: null, log: null, summary: "Stopped." });
    await running;
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.state().folderResults.map((x: Any) => x.line.replace(/^.*\. /, "")), ["Stopped.", "Not run.", "Not run."]);
  });

  it("Stop between two runs starts no further folder, and Dismiss closes one line only", async () => {
    const r = folderRig();
    await r.op("fixFolders");
    // The click lands after the first run ended and before the next: only the flag can stop it.
    (r.ctx as Any).run = async (request: Any) => {
      r.runs.push(request);
      const drawn = screen(r.state());
      drawn.root.findAll((e) => e.classList.contains("set-running"))[0].findAll((e) => e.tagName === "button")[0].click();
      assert.deepEqual(drawn.posted.at(-1), { type: "op", tab: "settings", op: "stopFolders", args: null });
      await r.op("stopFolders");
      // Closing a line while the batch runs must not break it.
      await r.op("dismissFix", { id: "folders.settings" });
      return { ok: true, code: 0, reason: "exit", json: null, log: null, summary: "Finished." };
    };
    await r.click();
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.state().folderResults.map((x: Any) => x.id), ["folders.settings", "folders.logs", "folders.cache"]);
    await r.op("dismissFix", { id: "folders.logs" });
    assert.deepEqual(r.state().folderResults.map((x: Any) => x.id), ["folders.settings", "folders.cache"]);
  });

  it("creates parents first and does not run the same folder twice", async () => {
    const nested = { ...folder("cache"), params: { path: "T:\\hub\\logs\\cache" }, preview: ["Create folder T:\\hub\\logs\\cache."] };
    const twin = { ...folder("logs"), item_id: "folders.tm" };
    const r = folderRig([nested, folder("logs"), twin]);
    await r.op("fixFolders");
    await r.click();
    assert.deepEqual(r.runs.map((x) => x.args[2]), ["folders.logs", "folders.cache"]);
    assert.deepEqual(r.state().folderResults.map((x: Any) => x.level), ["ok", "ok", "ok"]);
  });

  it("a folder whose change differs from the question is not created", async () => {
    const r = folderRig();
    await r.op("fixFolders");
    const moved = { ...folder("logs"), preview: ["Create folder T:\\elsewhere."] };
    (r.ctx as Any).check = (kind: CheckKind) => (kind === "pc"
      ? good("pc", { ...pcData(), setup: [folder("settings"), moved] }) : good("settings", settingsData()));
    await r.click();
    assert.deepEqual(r.runs.map((x) => x.args[2]), ["folders.settings"]);
    assert.equal(r.state().folderResults.length, 3);
  });
});

describe("setup fix click environment", () => {
  // Root cause of "Type yes ... Not applied": another extension's variable reached the clicked child.
  it("a clicked fix carries the click and not the leaked agent variable", () => {
    const env = childEnvFor({ CLAUDE_AGENT_SDK_VERSION: "1" }, false, true, ["setup", "fix", "folders.logs"]);
    assert.equal(env.CLAUDE_AGENT_SDK_VERSION, undefined);
    assert.equal(env.SAROPA_TRANSLATE_CLICK, "confirmed");
  });
});
