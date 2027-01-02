/*
 * Setup > Settings: the two checks, the controller and the screen (W2-9), all with fakes. No process,
 * model, download or real settings file: the check CLI and the run service are stubs fed with the
 * contract fixtures, and the screen runs in the fake DOM.
 *
 * The fixture folders test/fixtures/screens/settings-states/<state>/ are what screenshots are taken
 * from (SAROPA_SCREEN_FIXTURE); the last test draws every one of them.
 */
import { plainTargets } from "../../src/pathLinks";
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { IdleRunsControl, IdleRunsView } from "../../src/services/idleRuns";
import { HelperControl } from "../../src/services/helper";
import { HelperState, HelperStatus } from "../../src/services/helperMonitor";
import { runPc } from "../../src/checks/kinds/pc";
import { CatalogRow, runSettings } from "../../src/checks/kinds/settings";
import { CheckContext, CheckKind, CheckResult, CliResult } from "../../src/checks/types";
import { INVENTORY } from "../../src/inventory";
import { childEnvFor } from "../../src/pageGate";
import { RunOutcome } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { parseFromScreen } from "../../src/screens/protocol";
import { AGENT_SESSION } from "../../src/screens/tabs/helperClick";
import { cleanValue, controller, ollamaCommand } from "../../src/screens/tabs/settings";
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
const settingsData = () => ({
  view: fixture("settings.ok.json"), history: fixture("settings-history.ok.json"),
  projects: fixture("projects-list.ok.json").projects
});
const pcData = (setup = "setup-check.items.json") => ({
  profile: fixture("pc-profile.ok.json").profile,
  live: fixture("pc-profile.live.json").live, setup: fixture(setup), helper: fixture("daemon-status.running.json"),
  signals: { on_ac: true }
});
const good = (kind: CheckKind, data: unknown): CheckResult => ({ kind, at: "2026-11-30T18:00:00Z", ok: true, data, lastGood: null });

/** A tab context that records runs, confirmations and requested checks. */
function rig(options: {
  dev?: boolean; results?: Partial<Record<CheckKind, CheckResult>>; outcome?: Partial<RunOutcome>;
  /** VS Code's settings as the host reads them (settings UI plan step 6); absent: an older host. */
  vscode?: Record<string, unknown>; vscodeFails?: boolean; picked?: string | null;
  /** The open project (C8-C11 rows); absent: no folder open. */
  project?: { name: string; folder: string };
  /** The helper starter the host provides; absent: no starter. */
  helper?: HelperControl;
  /** What the status poll says about the helper; stopped unless a test says otherwise. */
  helperState?: HelperState;
  /** Idle runs' state and fix (plan 9.2); absent: an older host. */
  idleRuns?: IdleRunsControl
} = {}) {
  const results = { settings: good("settings", settingsData()), pc: good("pc", pcData()), ...options.results };
  // What the tab wrote into VS Code's settings, in order; undefined means "back to the default".
  const written: [string, unknown][] = [];
  const picks: Any[] = [];
  const runs: { args: string[]; script: string; ownerGo?: boolean }[] = [];
  const asked: ConfirmRequest[] = [];
  const requested: CheckKind[] = [];
  let data: unknown = null;
  const oneClicks: Record<string, unknown> = {};
  const staleKeys = new Set<string>();
  const busyKeys = new Set<string>();
  // The monitor as the host provides it; "stopped" calls are counted.
  const live = { stops: 0, polls: 0 };
  const helperStatus: HelperStatus = {
    state: () => options.helperState ?? "stopped", doc: () => null,
    stopped: () => { live.stops += 1; }, poll: () => { live.polls += 1; }
  };
  const ctx = {
    helperStatus,
    t, tab: "settings", helper: options.helper, idleRuns: options.idleRuns, project: options.project ?? null, dev: !!options.dev, translation: true, option: () => false,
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
    // VS Code's settings, read and written like the host does (Global), only when the test gives them.
    setting: options.vscode ? (key: string) => options.vscode![key] : undefined,
    updateSetting: options.vscode ? (key: string, value: unknown) => {
      if (options.vscodeFails) {
        return Promise.reject(new Error("refused"));
      }
      written.push([key, value]);
      options.vscode![key] = value;
      return Promise.resolve();
    } : undefined,
    pickFile: (request: Any) => { picks.push(request); return Promise.resolve(options.picked ?? null); },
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
  return {
    ctx, live, runs, asked, requested, click, clickOneClick, state, staleKeys, busyKeys, written, picks,
    op: (op: string, args?: unknown) => controller.handle(op, args, ctx)
  };
}

describe("settings: the background helper's one line", () => {
  /** A starter that records calls; `mine` says whether this window started the running helper. */
  const fake = (mine = false) => {
    const calls: string[] = [];
    const control: HelperControl = {
      start: () => { calls.push("start"); return Promise.resolve({ ok: true, why: "" }); },
      stop: () => { calls.push("stop"); return Promise.resolve({ ok: true, why: "" }); },
      owned: () => mine,
    };
    return { control, calls };
  };
  const cardOf = (l: ReturnType<typeof screen>) =>
    l.root.findAll((e) => e.tagName === "details" && e.getAttribute("data-section") === "background")[0];
  const buttonsOf = (card: FakeElement) => card.findAll((e) => e.tagName === "button").map((b) => b.textContent);

  it("switch off and stopped: one neutral line, no Start button anywhere, no warning", () => {
    const l = helperScreen(rig({ helper: fake().control }).state());
    const card = cardOf(l);
    // W11: the card is the whole Background Helper screen, so it starts open and there is no app-wide fold around it.
    assert.equal(card.hasAttribute("open"), true);
    assert.ok(card.textContent.includes("Translating while the PC is idle"));
    assert.equal(l.root.findAll((e) => e.getAttribute("data-fold") === "settings.appwide").length, 0);
    assert.ok(card.textContent.includes("Background helper stopped. It starts when Translate when the PC is idle is turned on."));
    assert.equal(card.classList.contains("level-attention") || card.classList.contains("level-problem"), false);
    assert.equal(l.root.findAll((e) => e.tagName === "button" && e.textContent.includes("Start Background Helper")).length, 0);
  });

  it("the stale PC check no longer decides: it says running, the poll says stopped, the card says stopped only", () => {
    // pcData() carries a running helper, as a check made hours ago would.
    const text = cardOf(helperScreen(rig({ helper: fake().control, helperState: "stopped" }).state())).textContent;
    assert.ok(text.includes("Background helper stopped."));
    assert.ok(!text.includes("Background helper running"));
    assert.ok(!text.includes("Started outside this window"));
  });

  it("switch off and running: Stop only for this window's own helper", async () => {
    const mine = fake(true);
    const r = rig({ helper: mine.control, helperState: "running" });
    const l = helperScreen(r.state());
    assert.ok(cardOf(l).textContent.includes("Background helper running."));
    assert.ok(buttonsOf(cardOf(l)).includes("Stop Background Helper"));
    await r.op("helperStop");
    assert.deepEqual(mine.calls, ["stop"]);
    assert.deepEqual([r.live.stops, r.live.polls], [1, 1]);
    assert.equal(controller.anchor!("helperStop", null, r.ctx), "section:background");
    const other = helperScreen(rig({ helper: fake().control, helperState: "running" }).state());
    assert.ok(!buttonsOf(cardOf(other)).includes("Stop Background Helper"));
  });

  it("every state shows exactly one line about the helper", () => {
    for (const helperState of ["checking", "starting", "running", "no_answer", "stopped"] as const) {
      const card = cardOf(helperScreen(rig({ helper: fake().control, helperState }).state()));
      const lines = card.findAll((e) => e.tagName === "p" && e.getAttribute("role") === "status" && /ackground helper/.test(e.textContent));
      assert.equal(lines.length, 1, helperState);
    }
  });
});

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
    const data = await runPc(checkContext({
      "pc_profile --write": fixture("pc-profile.ok.json"),
      "setup check": fixture("setup-check.items.json")
    }, calls));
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

  it("saves every edit at once, keeps the clicked value until a newer check, and says Saved", async () => {
    const r = rig();
    await r.op("edit", { path: "shared.languages", value: ["de"] });
    // One command per edit, written on the first interaction: there is no draft and no Save Changes.
    assert.deepEqual(r.runs.map((x) => x.args), [["settings", "set", "shared", "shared.languages", "[\"de\"]"]]);
    assert.deepEqual(r.requested, ["settings", "pc"]);
    assert.equal(r.state().notice, "Saved.");
    assert.equal(r.state().settings.changes, undefined, "the unsaved-changes list is gone");
    // The clicked value stands while the settings check shown is the one from the click (no jump back).
    assert.deepEqual(r.state().settings.groups.languages.selected, ["de"]);
    // Choosing what is shown already writes nothing.
    await r.op("edit", { path: "shared.languages", value: ["de"] });
    assert.equal(r.runs.length, 1);
    await r.op("edit", { path: "shared.limits.max_strings", value: 100 });
    assert.equal(r.runs.length, 2);
  });

  it("a failed save shows the real reason and the control goes back to the saved value", async () => {
    const r = rig({ outcome: { ok: false, code: 1, message: "disk full" } });
    const before = r.state().settings.groups.words;
    await r.op("edit", { path: "shared.do_not_translate", value: ["Saropa"] });
    assert.match(r.state().notice, /^Not saved. disk full/);
    assert.deepEqual(r.state().settings.groups.words, before, "a refused save is not shown as saved");
  });

  // Bugs: run failure causes, remaining gaps. The notice says the failure, so the run bar steps aside once the save
  // ends (resultInTab) and the notice carries the log the bar named; a later notice never shows that old log.
  it("a failed row-less save says its reason once, in the notice with Open Log", async () => {
    const r = rig({ outcome: { ok: false, code: 1, reason: "exit", message: "disk full", log: "L.log" } });
    await r.op("edit", { path: "shared.do_not_translate", value: ["Saropa"] });
    assert.equal((r.runs[0] as { resultInTab?: boolean }).resultInTab, true);
    assert.equal(r.state().noticeLog, "ref1");
    const ok = rig();
    await ok.op("edit", { path: "shared.languages", value: ["de"] });
    assert.equal(ok.state().notice, "Saved.");
    assert.equal(ok.state().noticeLog, null);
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
    assert.equal(r.runs.length, 0, "a refused value writes nothing");
    // A folder is chosen by its place in the offered list, and saves at once.
    await r.op("folder", { role: "models", index: -1 });
    assert.deepEqual(r.runs.map((x) => x.args.slice(-2)), [["shared.storage.models", "null"]]);
  });

  // Settings UI plan step 3: the screen allows what the tool's catalog allows, by control.
  it("allows every savable catalog row and refuses read-only, confirm, folder and button rows", () => {
    const rows = catalogRows();
    const by = (id: string) => rows.find((r) => r.id === id)!;
    // Read only (benchmark results, engine address), confirm-marked, a folder and a button: never by the generic edit.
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
    // The fixture saved 20 failed tries, which the catalog does not offer; picking it again is still allowed.
    const r = rig();
    await r.op("edit", { path: "shared.limits.max_validation_failures", value: 5 });
    assert.equal(r.runs.length, 1);
    await r.op("edit", { path: "shared.limits.max_validation_failures", value: 20 });
    assert.equal(r.runs.length, 2, "going back to the saved value is a save too");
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
    const r = rig({
      outcome: {
        ok: false, code: 1, log: "L.log", summary: "The run did not finish.",
        message: "Not applied. The click was refused."
      }
    });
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
    const row = drawn.root.findAll((e) => e.classList.contains("set-item") && e.textContent.includes(plainTargets(s.fixResult.line)));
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

  it("a setup list with nothing open, nothing fine and no outcome draws no section at all", async () => {
    // Fix: a setup section with nothing to list was left as a bare heading.
    const r = rig();
    await r.op("fix", { id: "models.missing:qwen3.5:9b" });
    const empty = screen({ ...r.state(), fixResult: null, fixing: null, pc: { ...r.state().pc, setup: { open: [], fine: [] } } });
    const section = empty.root.findAll((e) => e.tagName === "details" && e.getAttribute("data-section") === "setup")[0];
    assert.ok(!section || section.hidden === true, "the empty setup section is hidden");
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
    const drawn = screen(r.state(), {
      run: {
        id: "run1", tab: "settings", label: "x", phase: "running",
        startedAt: "2026-11-30T18:00:00Z"
      }
    });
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
    // First inside the app-wide fold: the open project's section and Background and idle runs always stand above the fold.
    const first = drawn.root.findAll((e) => e.tagName === "details" && e.classList.contains("set-section")
      && !["project", "background"].includes(String(e.getAttribute("data-section"))))[0];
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

  // UI plan 4.3b P9: the developer list is read only; no window approves or revokes another project.
  it("the developer project list carries no approval: no token, and a sent op or click changes nothing", async () => {
    const r = rig({ dev: true });
    // W11: the developer list moved to This PC > Projects (tabs/projects.ts developerProjects); the Settings state keeps
    // only the read-only checked-projects list every user sees.
    assert.equal("projects" in r.state().dev, false);
    const rows = r.state().checkedProjects as Record<string, unknown>[];
    assert.ok(rows.length > 1);
    assert.ok(rows.every((p) => !("token" in p) && !("busy" in p) && !("refusal" in p)));
    await r.op("approve", { name: "old_site" });
    await r.op("revoke", { name: "my_app" });
    assert.equal(r.runs.length + r.asked.length, 0);
    assert.equal(controller.anchor!("approve", { name: "old_site" }, r.ctx), null);
    assert.equal(controller.anchor!("oneClick", "approval:old_site", r.ctx), null);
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

  it("Preview Release asks first, then runs publish.py in dry-run mode only; without the developer option nothing happens", async () => {
    const off = rig();
    await off.op("release");
    assert.equal(off.asked.length + off.runs.length, 0);
    const r = rig({ dev: true });
    await r.op("release");
    // Nothing runs from the op: the install file is written into the tool folder, so the bar comes first.
    assert.equal(r.runs.length, 0);
    assert.equal(r.asked.length, 1);
    await r.click();
    assert.deepEqual([r.runs[0].script, r.runs[0].args], ["publish", ["dry-run"]]);
    // Never the real release: no run of this tab carries the full mode.
    assert.ok(!r.runs.some((run) => run.args.includes("full")));
  });

  it("counts the setup items that need attention, fixable ones are yellow, not red", () => {
    assert.equal(controller.count(rig().ctx), 3);
    assert.equal(controller.level!(rig().ctx), "attention");
    // With every item fine there is no level either: a level without an open item has no fix to offer.
    const fine = rig({ results: { pc: good("pc", pcData("setup-check.ok.json")) } }).ctx;
    assert.equal(controller.count(fine), 0);
    assert.equal(controller.level!(fine), null);
    // Before the PC check has answered, nothing is known to be wrong, so no color is claimed.
    assert.equal(controller.level!(rig({ results: { pc: undefined } }).ctx), null);
  });
});

// ---- the screen --------------------------------------------------------------------

/** Load the real screen scripts, send init and one settings state. */
function screen(state: unknown, frame: Record<string, unknown> = {}, folds: Record<string, boolean> = {}, tab = "settings", extra: string[] = []) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Any[] = [];
  win.acquireVsCodeApi = () => ({
    postMessage: (m: unknown) => posted.push(JSON.parse(JSON.stringify(m))), getState: () => undefined,
    setState: () => undefined
  });
  // The fake document ignores listeners; the host's "which control was clicked" one is kept so press() can run it.
  const clickWatchers: ((event: unknown) => void)[] = [];
  (doc as unknown as { addEventListener(type: string, fn: (event: unknown) => void): void }).addEventListener = (type, fn) => {
    if (type === "click") { clickWatchers.push(fn); }
  };
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const strings = Object.assign({}, ...["kit", "settings"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  const send = (m: unknown) => win.emit("message", JSON.parse(JSON.stringify(m)));
  // folds: the open, closed and ticked choices the extension kept from an earlier visit.
  // W11: PC Settings and Background Helper are on the "pc" screen, Project Settings on "setup".
  send({
    type: "init", section: tab === "projectSettings" ? "setup" : "pc", active: tab, strings, features: {}, dev: true, folds,
    tabs: [{ id: "engines", label: "Engines", count: null }, { id: tab, label: "Settings", count: null },
    ...extra.map((id) => ({ id, label: id, count: null }))],
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [], ...frame }
  });
  if (state) {
    send({ type: "tab", tab, version: 1, state });
  }
  const buttons = (label: string): FakeElement[] => root.findAll((e) => e.tagName === "button" && e.textContent === label);
  /** A click as the page gets it: the document's watchers first (capture), then the control's own handler. */
  const press = (control: FakeElement): void => {
    clickWatchers.forEach((fn) => fn({ target: control }));
    control.click();
  };
  return { win, root, posted, buttons, send, press };
}

/** W11: the Background Helper and Project Settings screens, drawn by the same script as PC Settings. */
const helperScreen = (state: unknown, frame: Record<string, unknown> = {}, folds: Record<string, boolean> = {}) => screen(state, frame, folds, "helper");
const projectScreen = (state: unknown, frame: Record<string, unknown> = {}, folds: Record<string, boolean> = {}) => screen(state, frame, folds, "projectSettings");

describe("settings screen", () => {
  it("PC Settings and Background Helper mounted in the same page each keep their own view", () => {
    // Bug: the three views shared one set of script variables, so mounting the second tab of the This PC page reset the
    // first and drew the wrong view into it.
    const state = rig({ results: { pc: good("pc", pcData("setup-check.ok.json")) } }).state();
    const warned = rig({ results: { pc: good("pc", pcData("setup-check.items.json")) } }).state();
    const l = screen(state, {}, {}, "settings", ["helper"]);
    l.send({ type: "activate", tab: "helper" });
    l.send({ type: "tab", tab: "helper", version: 1, state });
    // A later state for PC Settings (a warning arrives) must still redraw PC Settings in its own panel.
    l.send({ type: "tab", tab: "settings", version: 2, state: warned });
    const panel = (id: string) => l.root.findAll((e) => e.getAttribute("id") === "panel-" + id)[0];
    const sections = (id: string) => panel(id).findAll((e) => e.tagName === "details" && e.getAttribute("data-section") !== null)
      .map((d) => d.getAttribute("data-section"));
    assert.deepEqual(sections("helper"), ["background"], "Background Helper holds only its own card");
    assert.ok(sections("settings").length > 1 && !sections("settings").includes("background"), "PC Settings holds the app-wide sections, not the helper card");
    const setup = panel("settings").findAll((e) => e.tagName === "details" && e.getAttribute("data-section") === "setup")[0];
    assert.ok(setup.classList.contains("level-attention") || setup.classList.contains("level-problem"), "the later PC Settings state reached its own panel");
  });

  it("draws every section, with no Save Changes or Discard Changes at any time", async () => {
    const r = rig({ dev: true });
    const clean = screen(r.state());
    assert.equal(clean.buttons("Save Changes").length, 0);
    await r.op("edit", { path: "shared.languages", value: ["de"] });
    const changed = screen(r.state());
    // Every setting saves on its first use, so no bar of unsaved changes is ever drawn.
    assert.equal(changed.buttons("Save Changes").length, 0);
    assert.equal(changed.buttons("Discard Changes").length, 0);
    assert.ok(changed.root.textContent.includes("Saved."), "the outcome of the save is on screen");
    for (const words of ["This PC", "Setup check", "Change History", "Developer", "Test Drive Speed", "Download Model, 6.6 GB"]) {
      assert.ok(changed.root.textContent.includes(words), words);
    }
  });

  it("a section the person closed opens itself when a warning newly arrives in it, with its fix button", () => {
    // A calm setup list first (nothing to fix), then the same tab with open setup steps.
    const calm = rig({ results: { pc: good("pc", pcData("setup-check.ok.json")) } }).state();
    const warned = rig({ results: { pc: good("pc", pcData("setup-check.items.json")) } }).state();
    const l = screen(calm);
    const setup = () => l.root.findAll((e) => e.tagName === "details" && e.getAttribute("data-section") === "setup")[0];
    const head = () => setup().findAll((e) => e.tagName === "summary")[0];
    // Open the section, then close it again: the person's own close, remembered by the screen.
    l.press(head());
    assert.equal(setup().hasAttribute("open"), true, "the person opened it");
    l.press(head());
    assert.equal(setup().hasAttribute("open"), false, "the person closed it");
    // A warning arrives in the closed section.
    l.send({ type: "tab", tab: "settings", version: 2, state: warned });
    assert.equal(setup().classList.contains("level-attention") || setup().classList.contains("level-problem"), true,
      "the section now carries the warning");
    assert.equal(setup().hasAttribute("open"), true, "the warning opened the closed section");
    const names = setup().findAll((e) => e.tagName === "button").map((b) => b.textContent);
    assert.ok(names.length > 0, "the warning's fix button is on screen in the same card: " + names.join("|"));
    // The same state again is not a new warning: a close the person makes now holds.
    l.press(head());
    l.send({ type: "tab", tab: "settings", version: 3, state: warned });
    assert.equal(setup().hasAttribute("open"), false, "a warning already shown does not reopen what the person closed");
    // Every closed section header still names what is inside it (or its warning).
    const heads = l.root.findAll((e) => e.tagName === "details" && e.getAttribute("data-section") !== null && !e.hasAttribute("open"));
    assert.ok(heads.length > 0);
    heads.forEach((d) => {
      const note = d.findAll((e) => e.classList.contains("kit-fold-note"))[0];
      assert.ok(note && note.textContent.length > 0, "closed section " + d.getAttribute("data-section") + " names what is inside");
    });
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
    const item = {
      item_id: "env.ollama_models", state: "instructions", detail: "setup.env.models_in_project_unused",
      params: { path: "D:\\work\\app", scope: "machine" }, needs_admin: true, preview: [],
      instructions: ["Remove only the variable."]
    };
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [item] }) } });
    const drawn = screen(r.state());
    const words = drawn.root.textContent;
    // The path is filled in, the advice is to remove the setting, and no Fix button is offered.
    assert.ok(words.includes("A leftover model folder setting points at the project D:\\work\\app"), words);
    assert.ok(words.includes("leave the folder alone"));
    assert.equal(drawn.buttons("Apply Fix").length, 0);
    assert.deepEqual(drawn.win.warnings.filter((w) => w.includes("missing-string") || w.includes("failed")), []);
  });

  it("Copy appears only on steps marked as pasteable text, never on instructions to follow", () => {
    // Steps as the tool sends them: the NVIDIA card is all prose (click paths, restart, what to do if the
    // warning stays); the model folder card carries one command and one folder path to paste.
    const steps = [
      { text: "With NVIDIA App: open it and go to Graphics > Global Settings > Driver Settings.", copy: null },
      { text: "Set CUDA Memory Fallback to \"Prefer no fallback\".", copy: null },
      { text: "Without NVIDIA App: right-click the desktop, open NVIDIA Control Panel (administrator rights needed), go to Manage 3D settings > Global Settings, set CUDA - Sysmem Fallback Policy: Prefer No Sysmem Fallback, and click Apply.", copy: null },
      { text: "Quit Ollama from its tray icon, then start it again so it reads the change.", copy: null },
      { text: "If this warning is still here after Re-check, set the same value in NVIDIA Control Panel (the \"Without NVIDIA App\" step) if it is installed, then press Re-check again.", copy: null },
    ];
    const pasteable = [
      { text: "Run: setx OLLAMA_MODELS \"F:\\Ollama\" /M", copy: "setx OLLAMA_MODELS \"F:\\Ollama\" /M" },
      { text: "F:\\Ollama", copy: "F:\\Ollama" },
    ];
    const item = {
      item_id: "gpu.sysmem_fallback", state: "instructions", detail: "setup.gpu.sysmem_fallback",
      params: {}, needs_admin: false, preview: [], instructions: steps.map((x) => x.text), steps
    };
    const folder = {
      item_id: "env.ollama_models", state: "instructions", detail: "setup.gap.other",
      params: { detail: "The model folder variable differs." }, needs_admin: true, preview: [],
      instructions: pasteable.map((x) => x.text), steps: pasteable
    };
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [item, folder] }) } });
    const drawn = screen(r.state());
    // Two pasteable steps add two Copy buttons; the prose steps are still on the screen as plain text.
    const base = screen(rig({ results: { pc: good("pc", { ...pcData(), setup: [] }) } }).state()).buttons("Copy").length;
    assert.equal(drawn.buttons("Copy").length - base, 2);
    for (const step of steps) {
      assert.ok(drawn.root.textContent.includes(step.text), step.text);
    }
  });

  it("the driver memory card shows the value read; an unread setting is a plain note, counted nowhere", () => {
    const fact = "Read from the driver, Global Settings: Prefer system memory fallback.";
    const warning = {
      item_id: "gpu.sysmem_fallback", state: "instructions", detail: "setup.gpu.sysmem_fallback",
      params: {}, needs_admin: false, preview: [], instructions: ["Set the value."], facts: [fact]
    };
    const open = screen(rig({ results: { pc: good("pc", { ...pcData(), setup: [warning] }) } }).state());
    // The read value appears exactly once on the screen.
    assert.equal(open.root.textContent.split(fact).length - 1, 1);
    const unread = {
      item_id: "gpu.sysmem_fallback", state: "ok", detail: "setup.gpu.sysmem_unread", neutral: true,
      params: {}, needs_admin: false, preview: [], instructions: []
    };
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [unread] }) } });
    const state = r.state();
    assert.equal(state.pc!.setup!.open.length, 0);
    assert.equal(state.pc!.setup!.fine.length, 0);
    const note = screen(state);
    assert.ok(note.root.textContent.includes("could not be fully read, so it is not checked"));
    // Information only: no step list, no Re-check row for it.
    assert.equal(note.buttons("Re-check").length, 0);
  });

  it("the model-folder conflict offers Set Model Folder: confirm in the row, one fix run, outcome with the restart", async () => {
    // Backslashes are doubled so the folder keeps its separator (a lone backslash-s in a string is just "s").
    // The merged item as the tool sends it on Windows with a writer: fixable, with the advice and the folder as steps.
    const steps = [
      { text: "Name one folder in both places; never move or delete a model folder.", copy: null },
      { text: "The folder to enter in Ollama Settings > Model location and in OLLAMA_MODELS:", copy: null },
      { text: "S:\\store", copy: "S:\\store" },
    ];
    const preview = ["Set the user variable OLLAMA_MODELS to S:\\store (now: unset).",
      "Quit Ollama from its tray icon, then start it again so it reads the change."];
    const item = {
      item_id: "ollama.store_conflict", state: "fixable", detail: "setup.gap.other",
      params: { detail: "The Ollama app and server use different model folders." }, needs_admin: false, preview,
      instructions: steps.map((x) => x.text), steps, fix_kind: "set_user_env"
    };
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [item] }) } });
    const before = screen(r.state());
    // The act is named on the button, the advice stays beside it, and nothing has run yet.
    assert.equal(before.buttons("Set Model Folder").length, 1);
    assert.ok(before.root.textContent.includes("never move or delete a model folder"));
    assert.equal(r.runs.length, 0);
    await r.op("fix", { id: "ollama.store_conflict" });
    // The question is asked in place of a run, on the clicked row, with the same button name.
    assert.equal(r.runs.length, 0);
    assert.equal(r.asked[0].action, "Set Model Folder");
    assert.equal(r.state().confirmItem, "ollama.store_conflict");
    await r.click();
    assert.deepEqual(r.runs[0].args, ["setup", "fix", "ollama.store_conflict", "--expect", preview.join(" ")]);
    // Not a download or a start: no owner go-ahead is handed on.
    assert.equal(r.runs[0].ownerGo, false);
    const done = r.state().fixResult;
    assert.equal(done.level, "ok");
    assert.ok(done.line.includes("tray icon"), done.line);
  });

  it("the old Ollama settings file is the card's fix: its button names the act, and Show Model Folders opens the list", async () => {
    // Only the old app's settings.json names the other folder: the tool sends the file update as the card's fix.
    const preview = ["In Ollama's old settings file C:\\Users\\u\\AppData\\Roaming\\Ollama\\settings.json, change modelLocation from D:\\Ollama\\models to F:\\Ollama.",
      "A copy of the file is kept first as C:\\Users\\u\\AppData\\Roaming\\Ollama\\settings.json.bak. No model or model folder is moved or deleted."];
    const item = {
      item_id: "ollama.store_conflict", state: "fixable", detail: "setup.gap.other",
      params: { detail: "2 model folders hold models." }, needs_admin: false, preview,
      instructions: [], steps: [], fix_kind: "update_legacy_settings"
    };
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [item] }) } });
    const before = screen(r.state());
    assert.equal(before.buttons("Update Old Ollama Settings").length, 1);
    assert.equal(before.buttons("Set Model Folder").length, 0);
    // The folder list is one click away, in the same card.
    assert.equal(before.buttons("Show Model Folders").length, 1);
    await r.op("fix", { id: "ollama.store_conflict" });
    // Confirmed inline on the row, with the same name; nothing ran before the click.
    assert.equal(r.runs.length, 0);
    assert.equal(r.asked[0].action, "Update Old Ollama Settings");
    await r.click();
    assert.deepEqual(r.runs[0].args, ["setup", "fix", "ollama.store_conflict", "--expect", preview.join(" ")]);
    assert.equal(r.runs[0].ownerGo, false);
  });

  it("a refused Set Model Folder says so in the row, with Open Log", async () => {
    const preview = ["Set the user variable OLLAMA_MODELS to S:\\store (now: unset)."];
    const item = {
      item_id: "ollama.store_conflict", state: "fixable", detail: "setup.gap.other",
      params: { detail: "The Ollama app and server use different model folders." }, needs_admin: false, preview,
      instructions: [], steps: [], fix_kind: "set_user_env"
    };
    const r = rig({
      results: { pc: good("pc", { ...pcData(), setup: [item] }) },
      outcome: { ok: false, code: 1, log: "L.log", summary: "The run did not finish.", message: "Not applied. Registry refused." }
    });
    await r.op("fix", { id: "ollama.store_conflict" });
    await r.click();
    const s = r.state();
    assert.equal(s.fixResult.level, "problem");
    assert.ok(s.fixResult.line.includes("Registry refused."), s.fixResult.line);
    const row = screen(s).root.findAll((e) => e.classList.contains("set-item") && e.textContent.includes(plainTargets(s.fixResult.line)));
    assert.equal(row.length, 1);
    assert.equal(row[0].findAll((e) => e.tagName === "button" && e.textContent === "Open Log").length, 1);
  });

  // The Start Ollama card as the setup check sends it while the server is down.
  const startItem = {
    item_id: "ollama.running", state: "fixable", detail: "setup.ollama.not_running", params: {},
    needs_admin: false, preview: ["Start the Ollama server: \"D:\\Ollama\\ollama app.exe\""], instructions: [], steps: [],
    fix_kind: "start_ollama"
  };
  /** An engine check that began after the PC check (18:00) and found Ollama running or not. */
  const engines = (running: boolean, at = "2026-11-30T19:00:00Z") =>
    ({ kind: "engines" as CheckKind, at, startedAt: at, ok: true, data: { ollama: { running } }, lastGood: null });

  it("Start Ollama is not offered once a newer engine check says Ollama is running", () => {
    const pc = good("pc", { ...pcData(), setup: [startItem] });
    const open = (results: Partial<Record<CheckKind, CheckResult>>) => rig({ results }).state().pc.setup.open.length;
    assert.equal(open({ pc, engines: engines(true) }), 0);
    // Still offered when the engine check says it is down, or is older than the setup list.
    assert.equal(open({ pc, engines: engines(false) }), 1);
    assert.equal(open({ pc, engines: engines(true, "2026-11-30T17:00:00Z") }), 1);
  });

  it("a Start Ollama click after Ollama started shows the tool's sentence as done", async () => {
    const r = rig({
      results: { pc: good("pc", { ...pcData(), setup: [startItem] }) },
      outcome: { json: { follow_up: { state: "already", level: "ok", text: "Nothing to do. The Ollama server is running." } } }
    });
    await r.op("fix", { id: "ollama.running" });
    await r.click();
    const done = r.state().fixResult;
    assert.deepEqual([done.level, done.line], ["ok", "Nothing to do. The Ollama server is running."]);
  });

  // The card the tool sends once the OLLAMA_MODELS write is done and only the restart is left.
  const restartPreview = ["Quit Ollama: ollama app.exe and ollama.exe.",
    "Start the Ollama server: \"C:\\Ollama\\ollama.exe\" serve",
    "Any translation or model download Ollama is doing right now stops."];
  const restartItem = {
    item_id: "ollama.store_conflict", state: "fixable", detail: "setup.gap.other",
    params: { detail: "The Ollama app and server use different model folders." }, needs_admin: false,
    preview: restartPreview, instructions: ["Ollama reads this setting only when it starts."],
    steps: [{ text: "Ollama reads this setting only when it starts.", copy: null }], fix_kind: "restart_ollama"
  };

  it("Restart Ollama: one button in the card, confirm says work stops, the run hands on the go-ahead, Done line follows", async () => {
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [restartItem] }) } });
    const before = screen(r.state());
    // The act is named on the button; the old tray-icon sentence is not drawn beside it.
    assert.equal(before.buttons("Restart Ollama").length, 1);
    assert.ok(!before.root.textContent.includes("tray icon"));
    assert.equal(before.buttons("Set Model Folder").length, 0);
    assert.equal(r.runs.length, 0);
    await r.op("fix", { id: "ollama.store_conflict" });
    // Confirmed inline on the clicked row, in plain words; nothing has run.
    assert.equal(r.runs.length, 0);
    assert.equal(r.asked[0].action, "Restart Ollama");
    assert.ok(r.asked[0].text.includes("translation or model download"), r.asked[0].text);
    assert.equal(r.state().confirmItem, "ollama.store_conflict");
    await r.click();
    assert.deepEqual(r.runs[0].args, ["setup", "fix", "ollama.store_conflict", "--expect", restartPreview.join(" ")]);
    // It starts a server again, so the owner go-ahead is handed on like Start Ollama.
    assert.equal(r.runs[0].ownerGo, true);
    const done = r.state().fixResult;
    assert.equal(done.level, "ok");
    assert.ok(done.line.startsWith("Done: Ollama was quit and started again."), done.line);
  });

  /** The tool's last stdout line after a restart: the proof of the model folder, with its wording, level and values. */
  const proof = (state: string, level: string, text: string, extra: Record<string, unknown> = {}) =>
    ({ follow_up: { state, level, text, folder: "F:\\Ollama", expected: "F:\\Ollama", since: "abc123", ...extra } });

  it("Restart Ollama match: one success line in the card names the folder the new Ollama uses", async () => {
    const r = rig({
      results: { pc: good("pc", { ...pcData(), setup: [restartItem] }) },
      outcome: { json: proof("match", "ok", "Ollama was quit and started again. It now uses F:\\Ollama.") }
    });
    await r.op("fix", { id: "ollama.store_conflict" });
    await r.click();
    const done = r.state().fixResult;
    assert.equal(done.level, "ok");
    // The tool's sentence is the whole line: the old "Done: ..." wording is not repeated beside it.
    assert.equal(done.line, "Ollama was quit and started again. It now uses F:\\Ollama.");
    assert.equal(done.recheck, undefined);
  });

  it("Restart Ollama mismatch: a warning line that names the fix, in the same row as the button", async () => {
    const text = "Ollama was started again, but it uses D:\\Old, not F:\\Ollama. Open Ollama's Settings, set Model location to F:\\Ollama, then restart Ollama again.";
    const r = rig({
      results: { pc: good("pc", { ...pcData(), setup: [restartItem] }) },
      outcome: { json: proof("mismatch", "attention", text, { folder: "D:\\Old" }) }
    });
    await r.op("fix", { id: "ollama.store_conflict" });
    await r.click();
    const s = r.state();
    assert.equal(s.fixResult.level, "attention");
    assert.equal(s.fixResult.line, text);
    // The next check still lists the card (the tool does not settle a mismatch), so the line and the Restart Ollama
    // button sit in one row.
    const row = screen(s).root.findAll((e) => e.classList.contains("set-item") && e.textContent.includes(text));
    assert.equal(row.length, 1);
    assert.equal(row[0].findAll((e) => e.tagName === "button" && e.textContent === "Restart Ollama").length, 1);
  });

  it("Restart Ollama unconfirmed: a neutral line with Re-check, which reads the log again and replaces the line", async () => {
    const outcome: Partial<RunOutcome> = { json: proof("unconfirmed", "neutral", "Ollama was quit and started again. Its log has not shown the model folder yet.", { folder: null }) };
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [restartItem] }) }, outcome });
    await r.op("fix", { id: "ollama.store_conflict" });
    await r.click();
    const first = r.state().fixResult;
    assert.equal(first.level, "neutral");
    assert.deepEqual(first.recheck, { folder: "F:\\Ollama", since: "abc123" });
    const drawn = screen(r.state()).root.findAll((e) => e.classList.contains("set-result"));
    assert.equal(drawn.length, 1);
    assert.equal(drawn[0].findAll((e) => e.tagName === "button" && e.textContent === "Re-check").length, 1);
    // Re-check: a read-only verify run with the values from the first answer; the log now shows the folder.
    outcome.json = proof("match", "ok", "Ollama was quit and started again. It now uses F:\\Ollama.");
    await r.op("recheckFolder", { id: "ollama.store_conflict" });
    assert.deepEqual(r.runs.at(-1)!.args, ["setup", "verify", "--json", "--folder", "F:\\Ollama", "--since", "abc123"]);
    assert.equal(r.runs.at(-1)!.ownerGo, undefined);
    const second = r.state().fixResult;
    assert.equal(second.level, "ok");
    assert.equal(second.line, "Ollama was quit and started again. It now uses F:\\Ollama.");
    assert.equal(second.recheck, undefined);
  });

  it("Restart Ollama unconfirmed: a Re-check that cannot read the log says so and keeps the button", async () => {
    const outcome: Partial<RunOutcome> = { json: proof("unconfirmed", "neutral", "Not shown yet.", { folder: null }) };
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [restartItem] }) }, outcome });
    await r.op("fix", { id: "ollama.store_conflict" });
    await r.click();
    outcome.ok = false;
    outcome.json = null;
    await r.op("recheckFolder", { id: "ollama.store_conflict" });
    const line = r.state().fixResult;
    assert.equal(line.level, "neutral");
    assert.ok(line.line.includes("could not be read"), line.line);
    assert.ok(line.recheck);
  });

  it("Restart Ollama refused while a job runs says why in the card, with Open Log", async () => {
    const r = rig({
      results: { pc: good("pc", { ...pcData(), setup: [restartItem] }) },
      outcome: {
        ok: false, code: 1, log: "L.log", summary: "The run did not finish.",
        message: "Not applied: a translation job is running, and restarting Ollama would stop it. Wait for the job to finish, then try again."
      }
    });
    await r.op("fix", { id: "ollama.store_conflict" });
    await r.click();
    const s = r.state();
    assert.equal(s.fixResult.level, "problem");
    assert.ok(s.fixResult.line.startsWith("Not fixed."), s.fixResult.line);
    assert.ok(s.fixResult.line.includes("translation job is running"), s.fixResult.line);
    const row = screen(s).root.findAll((e) => e.classList.contains("set-item") && e.textContent.includes(plainTargets(s.fixResult.line)));
    assert.equal(row.length, 1);
    assert.equal(row[0].findAll((e) => e.tagName === "button" && e.textContent === "Open Log").length, 1);
  });

  it("without the restart fix the card keeps the tray-icon sentence and draws no Restart Ollama button", () => {
    const item = {
      item_id: "ollama.store_conflict", state: "instructions", detail: "setup.gap.other",
      params: { detail: "The Ollama app and server use different model folders." }, needs_admin: false, preview: [],
      instructions: ["Quit Ollama from its tray icon, then start it again so it reads the change."],
      steps: [{ text: "Quit Ollama from its tray icon, then start it again so it reads the change.", copy: null }]
    };
    const drawn = screen(rig({ results: { pc: good("pc", { ...pcData(), setup: [item] }) } }).state());
    assert.equal(drawn.buttons("Restart Ollama").length, 0);
    assert.ok(drawn.root.textContent.includes("tray icon"));
  });

  it("an item from a tool without step markers shows its lines as prose, with no Copy", () => {
    // Older tool output carries only `instructions`: no Copy is safer than a Copy on a sentence.
    const item = {
      item_id: "ram.low", state: "instructions", detail: "setup.gap.other",
      params: { detail: "8 GiB of RAM." }, needs_admin: false, preview: [], instructions: ["Add memory."]
    };
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [item] }) } });
    const drawn = screen(r.state());
    const base = screen(rig({ results: { pc: good("pc", { ...pcData(), setup: [] }) } }).state()).buttons("Copy").length;
    assert.equal(drawn.buttons("Copy").length, base);
    assert.ok(drawn.root.textContent.includes("Add memory."));
  });

  it("no model selected offers Choose a Model, which opens Engines, and never a scripts/ command", () => {
    // The item the tool sends on a fresh setup; its instructions name a checkout-only path.
    const item = {
      item_id: "models.selected", state: "instructions", detail: "setup.models.none_selected", params: {},
      preview: [], instructions: ["Choose a model: python scripts/translate.py models table, then python scripts/translate.py models choose."]
    };
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [item] }) } });
    const drawn = screen(r.state());
    assert.ok(!drawn.root.textContent.includes("scripts/translate.py"), drawn.root.textContent);
    const choose = drawn.buttons("Choose a Model");
    assert.equal(choose.length, 1);
    choose[0].click();
    assert.deepEqual(drawn.posted.at(-1), { type: "command", command: "saropaTranslate.openScreen", args: "engines" });
  });

  /** The neutral note the tool sends when the model comes from the automatic pick. */
  const automaticNote = {
    item_id: "models.automatic", state: "ok", neutral: true, detail: "setup.models.automatic",
    params: { tag: "qwen3.5:9b" }, preview: [], instructions: [], needs_admin: false, download_bytes: null, fix_kind: "make_default"
  };

  it("the automatic pick is neutral info with Make Default, which stores it with one click and offers Undo", async () => {
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [automaticNote] }) } });
    const s = r.state();
    // Neutral: in the notes, never open (no warning, no count).
    assert.equal(s.pc.setup.open.length, 0);
    assert.equal(s.pc.setup.notes.length, 1);
    assert.equal(s.pc.setup.notes[0].makeDefault, true);
    const drawn = screen(s);
    assert.ok(drawn.root.textContent.includes("Using automatic pick: qwen3.5:9b"), drawn.root.textContent);
    assert.equal(drawn.buttons("Make Default").length, 1);
    drawn.buttons("Make Default")[0].click();
    assert.deepEqual(drawn.posted.at(-1), { type: "op", tab: "settings", op: "makeDefault", args: { id: "models.automatic" } });
    // The click runs at once: no confirmation question, and the command only saves the choice.
    await r.op("makeDefault", { id: "models.automatic" });
    assert.equal(r.asked.length, 0);
    assert.deepEqual(r.runs.map((x) => x.args), [["engines", "make-default", "qwen3.5:9b", "--format", "json"]]);
    assert.equal(r.runs[0].ownerGo, undefined);
    const done = r.state();
    assert.equal(done.fixResult.level, "ok");
    assert.equal(done.fixResult.undo, true);
    assert.deepEqual(r.requested, ["pc", "engines"]);
    // A second click while Undo is offered saves nothing again (it would overwrite the Undo target).
    assert.equal(screen(done).buttons("Make Default").length, 0);
    await r.op("makeDefault", { id: "models.automatic" });
    assert.equal(r.runs.length, 1);
    // Once the check no longer lists the note, the outcome and its Undo stand above the list.
    const after = screen({ ...done, pc: { ...done.pc, setup: { open: [], fine: [], notes: [] } } });
    assert.ok(after.root.textContent.includes(done.fixResult.line));
    assert.equal(after.buttons("Undo").length, 1);
    // Undo restores the replaced choice (the automatic pick again) with go-back.
    await r.op("undoDefault", { id: "models.automatic" });
    // Undo names the tag this click stored, so the tool can refuse when the default changed since.
    assert.deepEqual(r.runs.at(-1)!.args, ["engines", "go-back", "--expect", "qwen3.5:9b", "--format", "json"]);
    assert.equal(r.state().fixResult.undo, undefined);
    assert.equal(r.state().fixResult.level, "ok");
  });

  it("Undo refused because the default changed since says why and what to do, in the note's card, with no log", async () => {
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [automaticNote] }) } });
    await r.op("makeDefault", { id: "models.automatic" });
    const refusal = "Not undone: the default is no longer qwen3.5:9b. It changed after this Make Default, and going back would overwrite the newer choice. Pick the model again on Setup > Models.";
    // The tool's usage refusal (exit code 2) carries the sentence.
    (r.ctx as Any).run = (request: Any) => {
      r.runs.push(request);
      return Promise.resolve({ ok: false, code: 2, reason: "exit", json: null, log: "L.log", summary: "The run did not finish.", message: refusal });
    };
    await r.op("undoDefault", { id: "models.automatic" });
    const s = r.state();
    assert.equal(s.fixResult.level, "problem");
    assert.equal(s.fixResult.line, refusal);
    assert.equal(s.fixResult.undo, undefined);
    // The sentence stands in the note's own card.
    const card = screen(s).root.findAll((e) => e.classList.contains("set-note") && e.textContent.includes(refusal));
    assert.equal(card.length, 1);
  });

  it("the automatic note says why the model was chosen, naming it once", () => {
    const withReason = (detail: string, params: Record<string, unknown>) =>
      screen(rig({ results: { pc: good("pc", { ...pcData(), setup: [{ ...automaticNote, detail, params }] }) } }).state()).root.textContent;
    const text = withReason("setup.models.automatic_card", { tag: "qwen3.5:9b", card: "12", need: "8" });
    assert.ok(text.includes("Chosen because the graphics card has 12 GB and this model needs 8 GB."), text);
    assert.equal(text.split("qwen3.5:9b").length - 1, 1, text);
    assert.ok(withReason("setup.models.automatic_small", { tag: "qwen3.5:9b", card: "2", need: "3.5" })
      .includes("The graphics card has 2 GB, less than the 3.5 GB this model needs."));
    assert.ok(withReason("setup.models.automatic_no_card", { tag: "qwen3.5:9b" })
      .includes("Graphics card not detected; this is the default for machines without one."));
  });

  it("a failed Make Default says why, with the log, in the note's own card", async () => {
    const r = rig({
      results: { pc: good("pc", { ...pcData(), setup: [automaticNote] }) },
      outcome: { ok: false, code: 1, log: "L.log", summary: "The run did not finish.", message: "The model table could not be written." }
    });
    await r.op("makeDefault", { id: "models.automatic" });
    const s = r.state();
    // The failure survives although the note is not an open item.
    assert.equal(s.fixResult.level, "problem");
    assert.ok(s.fixResult.line.includes("The model table could not be written."), s.fixResult.line);
    assert.ok(s.fixResult.line.includes("Open [the log](ref:ref1), then try again."), s.fixResult.line);
    const drawn = screen(s);
    const card = drawn.root.findAll((e) => e.classList.contains("set-note") && e.textContent.includes(plainTargets(s.fixResult.line)));
    assert.equal(card.length, 1);
    // The button stays, so the person can try again from the same card.
    assert.equal(card[0].findAll((e) => e.tagName === "button" && e.textContent === "Make Default").length, 1);
    card[0].findAll((e) => e.tagName === "button" && e.textContent === "Open Log")[0].click();
    assert.deepEqual(drawn.posted.at(-1), { type: "openRef", ref: "ref1" });
    assert.deepEqual(drawn.win.warnings.filter((w) => w.includes("missing-string") || w.includes("failed")), []);
  });

  it("Make Default on a note that is gone says so and reads the list again", async () => {
    const r = rig({ results: { pc: good("pc", { ...pcData(), setup: [] }) } });
    await r.op("makeDefault", { id: "models.automatic" });
    assert.equal(r.runs.length, 0);
    assert.equal(r.state().fixResult.level, "attention");
    assert.deepEqual(r.requested, ["pc"]);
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
  const folder = (name: string) => ({
    item_id: `folders.${name}`, state: "fixable", detail: "setup.folder.missing",
    params: { path: `T:\\hub\\${name}` }, preview: [`Create folder T:\\hub\\${name}.`], instructions: [], needs_admin: false,
    download_bytes: null, fix_kind: "create_folder"
  });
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

// ---- settings UI plan steps 4 and 5: catalog groups, search, (i) and one-click switches ----

/** The settings data with one catalog row changed (a confirm-marked switch, say). */
function withRow(id: string, change: Record<string, unknown>) {
  const data = settingsData();
  data.view.catalog.rows = data.view.catalog.rows.map((r: Any) => (r.id === id ? { ...r, ...change } : r));
  return data;
}
/** One group of the state's catalog view. */
const groupOf = (state: Any, id: string): Any => state.settings.catalog.find((g: Any) => g.id === id);
/** One row of the state's catalog view, from whichever group holds it, or from the open project's section. */
const rowOf = (state: Any, id: string): Any => state.settings.catalog.flatMap((g: Any) => g.rows)
  .concat(state.settings.project ? state.settings.project.rows : [], state.settings.idleSwitch?.rows ?? []).find((r: Any) => r.id === id);

describe("settings catalog groups", () => {
  it("shows the catalog's groups in its order, developer groups only with the developer option", () => {
    const everyone = rig().state().settings.catalog.map((g: Any) => g.id);
    assert.deepEqual(everyone, ["languages", "schedule", "limits", "notifications", "folders", "backups", "ollama", "assistants", "screens", "problems_panel", "updates", "broken_texts", "this_pc"]);
    const dev = rig({ dev: true }).state().settings.catalog.map((g: Any) => g.id);
    // W11 leftover: the read-only checked-projects group is a developer view, listed first among the developer groups.
    assert.deepEqual(dev.slice(everyone.length), ["checked_projects", "engine_tuning", "helper", "tool_location", "engine_address",
      "old_nllb", "reset_prompts"]);
    // Engines and project rows are shown where they are used, never here.
    assert.ok(!dev.includes("engines") && !dev.includes("project_run"));
  });

  it("every row has its label and (i) explanation from the catalog, and a control or a reason", () => {
    for (const group of rig({ dev: true }).state().settings.catalog) {
      for (const row of group.rows) {
        assert.ok(row.label && row.about, row.id);
        // A shown-only row says why: VS Code, per project, the tool's reason, or a PC variable.
        if (row.kind === "value") {
          assert.ok(row.where || row.reason || row.env, row.id);
        }
      }
    }
  });

  it("picks show the value in use with the tool's default marked, and save by position", async () => {
    const r = rig();
    // B12 is not saved: "No limit" is chosen; B10 is saved as 5, which the list gains.
    const hours = rowOf(r.state(), "B12");
    assert.equal(hours.kind, "pick");
    assert.equal(hours.options[hours.chosen], null);
    const night = rowOf(r.state(), "B10");
    assert.equal(night.options[night.chosen], 5);
    assert.equal(night.options[night.defaultIndex], 6);
    await r.op("pick", { id: "B12", index: hours.options.indexOf(4) });
    // A pick saves on its first change: one command, and the outcome stands in the row.
    assert.deepEqual(r.runs.map((x) => x.args), [["settings", "set", "shared", "shared.limits.max_hours", "4"]]);
    const saved = rowOf(r.state(), "B12");
    assert.equal(saved.outcome.phase, "saved");
    assert.equal(saved.outcome.line, "Saved.");
    // The clicked value stays shown until a newer settings check arrives (no jump back to "No limit").
    assert.equal(saved.options[saved.chosen], 4);
    assert.equal(saved.draft, undefined);
    assert.ok(!groupOf(r.state(), "limits").reasons.includes("draft"));
    // A position the list does not have, or a row that is not a list, changes nothing.
    await r.op("pick", { id: "B12", index: 99 });
    await r.op("pick", { id: "B38", index: 0 });
    assert.equal(r.runs.length, 1, "only the real choice was written");
  });

  it("the daily hours kept in two places are one list that writes both", async () => {
    const r = rig();
    assert.equal(rowOf(r.state(), "B17").kind, "pick");
    assert.equal(rowOf(r.state(), "B28").kind, "value");
    const daily = rowOf(r.state(), "B17");
    await r.op("pick", { id: "B17", index: daily.options.indexOf(2) });
    assert.deepEqual(r.runs.map((x) => x.args.slice(3)).sort(),
      [["shared.daemon.auto_pause.daily_cap_hours", "2"], ["shared.daemon.daily_cap_hours", "2"]]);
    // "No limit" is saved as 0 in both places; an empty value would bring the default 4 hours back.
    const off = rig();
    await off.op("pick", { id: "B17", index: rowOf(off.state(), "B17").options.indexOf(0) });
    assert.deepEqual(off.runs.map((x) => x.args.slice(3)).sort(),
      [["shared.daemon.auto_pause.daily_cap_hours", "0"], ["shared.daemon.daily_cap_hours", "0"]]);
  });

  it("a link to the daily hours shows that row, even with a search on, and lists No limit", () => {
    const l = screen(rig().state());
    const row = l.root.findAll((e) => e.getAttribute("data-row") === "B17")[0];
    const list = row.querySelectorAll("select")[0];
    assert.deepEqual(list.querySelectorAll("option").map((o) => o.textContent).slice(-4), ["12 hours", "16 hours", "20 hours", "No limit"]);
    const night = l.root.findAll((e) => e.getAttribute("data-row") === "B10")[0].querySelectorAll("select")[0];
    assert.ok(night.querySelectorAll("option").some((o) => o.textContent === "No limit"), "the nightly limit can be off too");
    const search = l.root.findAll((e) => e.tagName === "input" && e.classList.contains("set-search"))[0] as FakeElement & { value: string };
    search.value = "no such setting";
    l.send({ type: "section", tab: "settings", section: "row-B17" });
    assert.equal(search.value, "", "the search that hid the row is cleared");
    for (let at: FakeElement | null = row; at; at = at.parentNode) {
      assert.ok(!at.hidden, "nothing around the row is hidden");
      if (at.tagName === "details") { assert.notEqual(at.getAttribute("open"), null, "its sections are open"); }
    }
  });

  it("a list whose values are not the setting's kind is shown, never offered (the pause presets)", () => {
    const pause = rowOf(rig().state(), "B19");
    assert.equal(pause.kind, "value");
    assert.equal(pause.value, 0);
  });

  it("Set on this PC lists only the variables that are set, yellow when one replaces a choice", () => {
    const group = groupOf(rig().state(), "this_pc");
    assert.deepEqual(group.rows.map((r: Any) => r.env.name), ["SAROPA_QWEN_MODEL", "OLLAMA_MODELS"]);
    assert.equal(group.rows[0].env.level, "attention");
    assert.match(group.rows[0].env.fix, /Remove SAROPA_QWEN_MODEL/);
    assert.equal(group.level, "attention");
    assert.deepEqual(group.reasons, ["override"]);
  });

  it("a row replaced by a PC variable names it and its fix", () => {
    const data = settingsData();
    data.view.overrides.push({
      id: "G2", name: "SAROPA_TRANSLATE_LOCALE", value: "de", hidden: false, settings: ["B29"],
      beats: true, level: "attention", fix: "Remove it."
    });
    const row = rowOf(rig({ results: { settings: good("settings", data) } }).state(), "B29");
    assert.deepEqual(row.override, { name: "SAROPA_TRANSLATE_LOCALE", fix: "Remove it." });
  });

  it("VS Code values are shown, gear options with their value, and say where they are changed", () => {
    const r = rig();
    const gear = rowOf(r.state(), "A14");
    assert.equal(gear.kind, "value");
    assert.equal(gear.value, false);
    assert.equal(gear.where, "vscode");
    // A VS Code value this tab cannot read yet shows no guess.
    assert.equal(rowOf(r.state(), "A6").value, undefined);
  });
});

describe("settings switches (one click)", () => {
  it("one click saves at once, the row says saving then saved, and the settings are read again", async () => {
    const r = rig();
    assert.equal(rowOf(r.state(), "B29").kind, "toggle");
    assert.equal(rowOf(r.state(), "B29").on, true);
    const seen: Any[] = [];
    (r.ctx as Any).refresh = () => seen.push(rowOf(r.state(), "B29").outcome?.phase || null);
    await r.op("toggle", { id: "B29", on: false });
    assert.deepEqual(r.runs.map((x) => x.args), [["settings", "set", "shared", "shared.daemon.auto_pause.require_ac", "false"]]);
    assert.deepEqual(seen, ["saving", "saved"]);
    assert.equal(rowOf(r.state(), "B29").outcome.line, "Saved.");
    assert.deepEqual(r.requested, ["settings"]);
    assert.equal(r.state().settings.changes, undefined, "no unsaved-changes list exists");
  });

  it("a switch with two named states saves the state's own value", async () => {
    const r = rig();
    await r.op("toggle", { id: "B18", on: false });
    assert.deepEqual(r.runs[0].args.slice(3), ["shared.daemon.keep_awake", "\"never\""]);
  });

  it("a refusal shows the tool's own reason and log in the row, and the group turns red", async () => {
    const r = rig({ outcome: { ok: false, code: 1, reason: "exit", message: "Refused: the value is not allowed.", log: "L1" } });
    await r.op("toggle", { id: "B30", on: false });
    const row = rowOf(r.state(), "B30");
    assert.equal(row.outcome.level, "problem");
    assert.equal(row.outcome.line, "Not saved. Refused: the value is not allowed.");
    assert.equal(row.outcome.logRef, "ref1");
    assert.equal(groupOf(r.state(), "notifications").level, "problem");
    await r.op("dismissToggle", { id: "B30" });
    assert.equal(rowOf(r.state(), "B30").outcome, null);
  });

  it("refuses unknown rows, non-switches, values that are not on or off, and developer rows without the option", async () => {
    const r = rig();
    await r.op("toggle", { id: "B10", on: true });
    await r.op("toggle", { id: "B29", on: "yes" });
    await r.op("toggle", { id: "Z1", on: true });
    await r.op("toggle", { id: "B54", on: false });
    assert.equal(r.runs.length, 0);
    const dev = rig({ dev: true });
    await dev.op("toggle", { id: "B54", on: false });
    assert.deepEqual(dev.runs[0].args.slice(3), ["shared.engine.stream", "false"]);
  });

  it("a switch that widens what the tool may do asks in its row, saves only from the click, and shows the tool's refusal", async () => {
    // Settings UI plan 4.7 item 4: confirm-marked switches open their inline bar first.
    const data = withRow("B29", { confirm: "The PC may then translate on battery." });
    const r = rig({
      results: { settings: good("settings", data) },
      outcome: { ok: false, code: 1, reason: "exit", message: "Refused in an agent session.", log: "L2" }
    });
    // Off is not the default (on), so it widens: a question first.
    await r.op("toggle", { id: "B29", on: false });
    assert.equal(r.asked.length, 1);
    assert.equal(r.asked[0].text, "The PC may then translate on battery.");
    assert.equal(r.runs.length, 0, "nothing is saved before the click");
    assert.equal(r.state().confirmItem, "B29");
    assert.equal(r.state().confirmAt, "schedule");
    await r.click();
    assert.deepEqual(r.runs[0].args, ["settings", "set", "shared", "shared.daemon.auto_pause.require_ac", "false"]);
    assert.equal(rowOf(r.state(), "B29").outcome.line, "Not saved. Refused in an agent session.");
    // Back to the default needs no question.
    await r.op("toggle", { id: "B29", on: true });
    assert.equal(r.asked.length, 1);
    assert.equal(r.runs.length, 2);
  });
});

/** VS Code's settings at their package.json defaults, keyed as the host reads them (no section name). */
function vscodeDefaults(): Record<string, unknown> {
  return Object.fromEntries(catalogRows().filter((r) => r.store === "vscode")
    .map((r) => [r.path.slice("saropaTranslate.".length), JSON.parse(JSON.stringify(r.default))]));
}

describe("VS Code settings on the tab (settings UI plan step 6)", () => {
  it("get real controls when the host can save them; without it they stay values with where they are changed", () => {
    const s = rig({ vscode: vscodeDefaults() }).state();
    assert.equal(rowOf(s, "A14").kind, "toggle");
    assert.equal(rowOf(s, "A14").on, false);
    const level = rowOf(s, "A5");
    assert.equal(level.kind, "pick");
    assert.deepEqual(level.options, ["hard", "soft", "info"]);
    assert.equal(level.defaultIndex, 0);
    // The per-hour limit kept in VS Code and in the tool is one list; the tool's copy names it.
    assert.equal(rowOf(s, "A7").kind, "pick");
    assert.equal(rowOf(s, "B34").where, "joint");
    assert.equal(rowOf(s, "B34").jointWith, "At most this many per hour");
    // Idle runs work now (plan 9.2): a plain switch the person can turn on, off by default.
    assert.equal(rowOf(s, "A20").kind, "toggle");
    assert.ok(!rowOf(s, "A20").disabled);
    assert.equal(rowOf(s, "A20").on, false);
    assert.deepEqual([rowOf(s, "A2").kind, rowOf(s, "A2").folders, rowOf(s, "A2").path], ["path", true, ""]);
    assert.deepEqual(rowOf(s, "A10").flags.map((f: Any) => f.locale), ["de", "es", "fr", "it", "ja", "ko", "pt-BR", "zh"]);
    // Developer rows only with developer functions; then the program row picks a file, not a folder.
    assert.equal(rowOf(s, "A3"), undefined);
    assert.equal(rowOf(rig({ dev: true, vscode: vscodeDefaults() }).state(), "A3").folders, false);
    // An older host: values only, never a control that could not save.
    assert.equal(rowOf(rig().state(), "A6").kind, "value");
    assert.equal(rowOf(rig().state(), "A6").where, "vscode");
  });

  it("a switch saves into VS Code at once with Saved in its row; the default is saved as nothing", async () => {
    const r = rig({ vscode: vscodeDefaults() });
    await r.op("toggle", { id: "A14", on: true });
    assert.deepEqual(r.written, [["setup.onlyAttention", true]]);
    assert.equal(r.runs.length, 0, "the tool is not run for a VS Code setting");
    assert.equal(rowOf(r.state(), "A14").on, true);
    assert.equal(rowOf(r.state(), "A14").outcome.line, "Saved.");
    await r.op("toggle", { id: "A14", on: false });
    assert.deepEqual(r.written[1], ["setup.onlyAttention", undefined]);
    // A value that is not on or off changes nothing.
    await r.op("toggle", { id: "A16", on: "yes" });
    assert.equal(r.written.length, 2);
    // The idle switch saves like any other (plan 9.2); the extension's poll then acts on it.
    await r.op("toggle", { id: "A20", on: true });
    assert.deepEqual(r.written[2], ["run.backgroundWhenIdle", true]);
  });

  it("a save VS Code refuses says so in the row and turns the group red", async () => {
    const r = rig({ vscode: vscodeDefaults(), vscodeFails: true });
    await r.op("toggle", { id: "A16", on: false });
    const row = rowOf(r.state(), "A16");
    assert.equal(row.outcome.level, "problem");
    assert.equal(row.outcome.line, "Not saved. VS Code did not save the setting. Try again.");
    assert.equal(groupOf(r.state(), "screens").level, "problem");
  });

  it("the per-hour list writes VS Code and the tool together, on the first change", async () => {
    const r = rig({ vscode: vscodeDefaults() });
    const perHour = rowOf(r.state(), "A7");
    await r.op("pick", { id: "A7", index: perHour.options.indexOf(5) });
    // Both stores are written from the one change; no Save Changes step.
    assert.deepEqual(r.written, [["toast.maxPerHour", 5]]);
    assert.deepEqual(r.runs.map((x) => x.args), [["settings", "set", "shared", "shared.daemon.alerts.max_per_hour", "5"]]);
    assert.equal(rowOf(r.state(), "A7").outcome.line, "Saved.");
  });

  it("a VS Code list saves at once with Saved in its row; a refused one says so and shows the real value", async () => {
    const r = rig({ vscode: vscodeDefaults() });
    await r.op("pick", { id: "A6", index: rowOf(r.state(), "A6").options.indexOf(30) });
    assert.deepEqual(r.written, [["toast.batchMinutes", 30]]);
    assert.equal(rowOf(r.state(), "A6").outcome.line, "Saved.");
    const bad = rig({ vscode: vscodeDefaults(), vscodeFails: true });
    const before = rowOf(bad.state(), "A6");
    await bad.op("pick", { id: "A6", index: before.options.indexOf(30) });
    const after = rowOf(bad.state(), "A6");
    assert.equal(after.outcome.level, "problem");
    assert.equal(after.outcome.line, "Not saved. VS Code did not save the setting. Try again.");
    // The list goes back to the value that is really saved, not the refused click.
    assert.equal(after.options[after.chosen], before.options[before.chosen]);
  });

  it("a list shows Saving in its row while the write runs", async () => {
    const r = rig();
    const hours = rowOf(r.state(), "B12");
    const seen: Any[] = [];
    (r.ctx as Any).refresh = () => seen.push(rowOf(r.state(), "B12").outcome?.phase || null);
    await r.op("pick", { id: "B12", index: hours.options.indexOf(4) });
    assert.ok(seen.includes("saving") && seen.at(-1) === "saved", seen.join(","));
  });

  it("a refused tool save shows the tool's reason in the row and the list returns to the saved value", async () => {
    const r = rig({ outcome: { ok: false, code: 1, reason: "exit", message: "Refused: not allowed.", log: "L1" } });
    const hours = rowOf(r.state(), "B12");
    await r.op("pick", { id: "B12", index: hours.options.indexOf(4) });
    const row = rowOf(r.state(), "B12");
    assert.equal(row.outcome.level, "problem");
    assert.match(row.outcome.line, /^Not saved. Refused: not allowed./);
    assert.equal(row.options[row.chosen], null, "the refused choice is not shown as saved");
  });

  it("the tool data folder comes from VS Code's picker and asks in its row first; Cancel says nothing changed", async () => {
    const none = rig({ vscode: vscodeDefaults(), picked: null });
    await none.op("choosePath", { id: "A2" });
    assert.equal(none.picks[0].folders, true);
    assert.equal(rowOf(none.state(), "A2").outcome.line, "Nothing was chosen, so nothing changed. Use the button again to choose.");
    const r = rig({ vscode: vscodeDefaults(), picked: "D:\\tool-data" });
    await r.op("choosePath", { id: "A2" });
    assert.equal(r.asked[0].text, "Settings in the old folder stay there and are not copied.");
    assert.equal(r.state().confirmItem, "A2");
    assert.equal(r.written.length, 0, "nothing is saved before the click");
    await r.click();
    assert.deepEqual(r.written, [["dataPath", "D:\\tool-data"]]);
    // A developer row without developer functions opens no picker.
    const plain = rig({ vscode: vscodeDefaults(), picked: "C:\\x" });
    await plain.op("choosePath", { id: "A1" });
    assert.equal(plain.picks.length, 0);
  });

  it("the Python program saves at once; Use Automatic puts the default back", async () => {
    const vscode = { ...vscodeDefaults(), pythonPath: "C:\\Python\\python.exe" };
    const r = rig({ dev: true, vscode, picked: "D:\\Py\\python.exe" });
    await r.op("choosePath", { id: "A3" });
    assert.equal(r.picks[0].folders, false);
    assert.deepEqual(r.written, [["pythonPath", "D:\\Py\\python.exe"]]);
    await r.op("resetPath", { id: "A3" });
    // "" is the package.json default, so nothing is kept in the settings file.
    assert.deepEqual(r.written[1], ["pythonPath", undefined]);
  });

  it("a flag per language saves at once; only offered languages and two-letter countries", async () => {
    const r = rig({ vscode: vscodeDefaults() });
    await r.op("flag", { locale: "pt-BR", country: "pt" });
    await r.op("flag", { locale: "xx", country: "gb" });
    await r.op("flag", { locale: "de", country: "GBR" });
    assert.deepEqual(r.written, [["flags", { "pt-BR": "pt" }]]);
    assert.equal(rowOf(r.state(), "A10").flags.find((f: Any) => f.locale === "pt-BR").country, "pt");
    assert.equal(rowOf(r.state(), "A10").outcome.line, "Saved.");
    // Back to the usual flag saves again (the default object is written as nothing).
    await r.op("flag", { locale: "pt-BR", country: null });
    assert.equal(r.written.length, 2);
  });

  // Fix pinned: the two-letter-only check dropped "es-ct" (Catalonia, Catalan's default flag) silently.
  it("a subdivision flag such as es-ct saves; a malformed one is still refused", async () => {
    const r = rig({ vscode: vscodeDefaults() });
    await r.op("flag", { locale: "de", country: "es-ct" });
    await r.op("flag", { locale: "fr", country: "es-cat" });
    await r.op("flag", { locale: "fr", country: "es-" });
    assert.deepEqual(r.written, [["flags", { de: "es-ct" }]]);
    assert.equal(rowOf(r.state(), "A10").flags.find((f: Any) => f.locale === "de").country, "es-ct");
  });

  // Fix pinned: Intl.DisplayNames throws on "ES-CT", so the option showed the raw code instead of a name.
  it("the flag pick names the es-ct subdivision Catalonia from the strings", () => {
    const l = screen(rig({ vscode: vscodeDefaults() }).state());
    const pick = l.root.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "flag-de")[0];
    const option = pick.findAll((e) => e.tagName === "option" && e.getAttribute("value") === "es-ct")[0];
    // The words come from the screen's strings file, not a literal in the script.
    const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "settings.en.json"), "utf8"));
    assert.equal(strings["settings.flags.region.es_ct"], "Catalonia");
    assert.equal(option.textContent, "Catalonia");
  });

  // Guard for the next subdivision flag: Intl.DisplayNames names only countries, so a code such as
  // "gb-sct" added to flags.js without a SUBDIVISIONS entry in settings.js and a string in
  // settings.en.json would show its raw code ("GB-SCT") in the flag pick. The es-ct test above pins one
  // code; this one walks every shipped code and every mapping value so a new one cannot slip through.
  it("every subdivision flag code has a SUBDIVISIONS entry and an English name", () => {
    const l = screen(rig({ vscode: vscodeDefaults() }).state());
    const flags = l.win.SaropaFlags as { SHIPPED: string[]; LANGUAGES: Record<string, string | null> };
    const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "settings.en.json"), "utf8"));
    // Shipped codes plus mapping values: a null value has no flag, so only strings are checked.
    const codes = new Set([...flags.SHIPPED, ...Object.values(flags.LANGUAGES).filter((c): c is string => !!c)]);
    const subdivisions = [...codes].filter((c) => c.includes("-"));
    // Without this the loop below could pass on an empty list if the mapping stopped shipping es-ct.
    assert.ok(subdivisions.includes("es-ct"), "es-ct (Catalan) is a subdivision flag");
    const pick = l.root.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "flag-de")[0];
    for (const code of subdivisions) {
      // The key follows the es_ct pattern: the "-" of the code becomes "_" in the string key.
      const key = "settings.flags.region." + code.replace(/-/g, "_");
      assert.ok(typeof strings[key] === "string" && strings[key].length > 0, key + " is in settings.en.json");
      const option = pick.findAll((e) => e.tagName === "option" && e.getAttribute("value") === code)[0];
      assert.ok(option, code + " is offered in the flag pick");
      // The rendered name equals the string only when settings.js maps the code in SUBDIVISIONS; a
      // missing entry falls back to the raw code in capitals.
      assert.equal(option.textContent, strings[key], code + " has a SUBDIVISIONS entry in settings.js");
    }
  });

  it("automatic actions show only while paused; Resume asks in its row and saves them on", async () => {
    assert.equal(groupOf(rig({ vscode: vscodeDefaults() }).state(), "automatic"), undefined);
    const r = rig({ vscode: { ...vscodeDefaults(), "corruption.pauseAutomaticActions": true } });
    const group = groupOf(r.state(), "automatic");
    assert.deepEqual([group.level, group.reasons], ["attention", ["paused"]]);
    assert.equal(group.rows[0].kind, "action");
    await r.op("resume", { id: "A9" });
    assert.equal(r.asked[0].text, "Automatic actions on broken text start again at once.");
    assert.equal(r.asked[0].action, "Resume Automatic Actions");
    assert.equal(r.written.length, 0);
    await r.click();
    assert.deepEqual(r.written, [["corruption.pauseAutomaticActions", undefined]]);
  });

  it("the screen draws the folder buttons, the flag picks and the idle switch", () => {
    const l = screen(rig({ vscode: vscodeDefaults() }).state());
    const a2 = l.root.findAll((e) => e.getAttribute("data-row") === "A2")[0];
    a2.findAll((e) => e.tagName === "button" && e.textContent.includes("Choose Folder…"))[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1), { type: "op", tab: "settings", op: "choosePath", args: { id: "A2" } });
    const pick = l.root.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "flag-de")[0];
    pick.value = "gb";
    pick.dispatch("change");
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1), { type: "op", tab: "settings", op: "flag", args: { locale: "de", country: "gb" } });
    // W11: the idle switch is on the Background Helper screen now, not in PC Settings.
    assert.equal(l.root.findAll((e) => e.getAttribute("data-row") === "A20").length, 0);
    const idle = helperScreen(rig({ vscode: vscodeDefaults() }).state()).root.findAll((e) => e.getAttribute("data-row") === "A20")[0];
    assert.equal(idle.findAll((e) => e.getAttribute("role") === "switch")[0].disabled, false);
  });
});

// Plan 9.2: "Translate when the PC is idle" is never green while it cannot run, off is neutral, and every
// blocked state shows its reason with the fix in the same group (UI guide 7.11).
describe("settings: idle runs state and fix (plan 9.2)", () => {
  /** A fake idle-runs service with a fixed view; retry calls are counted. */
  const idleWith = (view: Partial<IdleRunsView>) => {
    const fake = {
      retries: 0, view: (): IdleRunsView => ({
        on: true, phase: "ready", why: "", waiting: 0, skipped: [], problems: [],
        busy: false, ...view
      }), retry: async () => { fake.retries += 1; }
    };
    return fake;
  };
  /** This window's own helper (or not), with an optional log file. */
  const helperOf = (mine: boolean, log: string | null = null): HelperControl => ({
    owned: () => mine, logFile: () => log,
    start: () => Promise.resolve({ ok: true, why: "" }), stop: () => Promise.resolve({ ok: true, why: "" }),
    stopElsewhere: () => Promise.resolve({ ok: true, why: "" }),
    restartRefused: () => Promise.resolve({ result: "restarted" as const, running: 0 })
  });
  const cardOf = (l: ReturnType<typeof screen>) =>
    l.root.findAll((e) => e.tagName === "details" && e.getAttribute("data-section") === "background")[0];
  const buttons = (l: ReturnType<typeof screen>, label: string) =>
    cardOf(l).findAll((e) => e.tagName === "button" && e.textContent.includes(label)).length;
  const draw = (view: Partial<IdleRunsView>, helperState: HelperState, mine = false, log: string | null = null) =>
    helperScreen(rig({ vscode: vscodeDefaults(), idleRuns: idleWith(view), helperState, helper: helperOf(mine, log) }).state());

  it("off and starting are neutral, blocked is yellow with its reason, ready is green", () => {
    const level = (view: Partial<IdleRunsView>, helperState: HelperState) =>
      (rig({ vscode: vscodeDefaults(), idleRuns: idleWith(view), helperState }).state() as Any).settings.idleSwitch;
    assert.equal(level({ on: false, phase: "off" }, "stopped").level, null);
    assert.equal(level({ phase: "starting" }, "starting").level, null);
    const down = level({ phase: "blocked", why: "helper_down" }, "stopped");
    assert.deepEqual([down.level, down.reasons], ["attention", ["idle_blocked"]]);
    assert.equal(level({ phase: "ready" }, "running").level, "ok");
    // An older host cannot say whether idle runs work: neutral, never green.
    assert.equal((rig({ vscode: vscodeDefaults() }).state() as Any).settings.idleSwitch.level, null);
  });

  it("the switch and the helper's line stand on the Background and idle runs card, not in the group (plan 4.3)", () => {
    const state = rig({ vscode: vscodeDefaults(), idleRuns: idleWith({ phase: "blocked", why: "helper_down" }) }).state() as Any;
    assert.ok(!groupOf(state, "schedule").rows.some((r: Any) => r.id === "A20"));
    assert.ok(!groupOf(state, "schedule").reasons.includes("idle_blocked"));
    const l = helperScreen(state);
    assert.equal(cardOf(l).findAll((e) => e.getAttribute("data-row") === "A20").length, 1);
    assert.equal(l.root.findAll((e) => e.getAttribute("data-row") === "A20").length, 1);
  });

  it("a helper that died says so with Try Again, and the header names the problem and the act", async () => {
    const idle = idleWith({ phase: "blocked", why: "helper_down" });
    const r = rig({ vscode: vscodeDefaults(), idleRuns: idle, helperState: "stopped", helper: helperOf(false, "D:\\hub\\helper.log") });
    const l = helperScreen(r.state());
    const text = cardOf(l).textContent;
    assert.ok(text.includes("Background helper stopped unexpectedly. It is started again by itself, or press Try Again to start it now."));
    assert.ok(text.includes("Background helper stopped unexpectedly. Try Again."));
    assert.ok(!text.includes("fix below"));
    assert.deepEqual([buttons(l, "Try Again"), buttons(l, "Start Background Helper"), buttons(l, "Open Log")], [1, 0, 1]);
    cardOf(l).findAll((e) => e.tagName === "button" && e.textContent.includes("Try Again"))[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1), { type: "op", tab: "helper", op: "idleRetry", args: null });
    await r.op("idleRetry", {});
    assert.equal(idle.retries, 1);
  });

  it("missing tool files offer Change Tool Location, which opens the tool folder picker", () => {
    const l = helperScreen(rig({ vscode: vscodeDefaults(), idleRuns: idleWith({ phase: "blocked", why: "no_tool" }) }).state());
    const change = l.buttons("Change Tool Location");
    assert.equal(change.length, 1);
    change[0].click();
    const sent = l.posted.at(-1);
    assert.deepEqual(sent, { type: "command", command: "saropaTranslate.chooseRepoFolder" });
    // The extension accepts it: a command outside its allow-list would be dropped and the click would do nothing.
    assert.ok(parseFromScreen(sent));
  });

  it("a link and a button that open something name the clicked card, so \"nothing opened\" is said there", () => {
    const state = rig({ vscode: vscodeDefaults() }).state() as Any;
    const folder = "D:\\models";
    state.settings.groups.speeds = [{ folder, read: 1, write: 1, share: 50, skipped: null }];
    state.settings.groups.folders = state.settings.groups.folders.map((f: Any) => ({ ...f, chosen: 0, choices: [{ folder, read: null }] }));
    const l = screen(null);
    l.send({ type: "tab", tab: "settings", version: 1, state, links: { [folder]: "t1" } });
    const link = l.root.findAll((e) => e.tagName === "a" && e.textContent === folder)[0];
    assert.ok(link, "the drive speed's folder is a link");
    link.click();
    const byLink = l.posted.at(-1);
    assert.equal(byLink.type, "openRef");
    assert.equal(byLink.ref, "t1");
    assert.ok(byLink.anchor, "the link names its card");
    // A list choice cannot be a link, so the chosen folder has its own button; its card is found the same way.
    const open = l.buttons("Open Folder")[0];
    assert.ok(open, "the chosen folder can be opened");
    l.press(open);
    const byButton = l.posted.at(-1);
    assert.equal(byButton.ref, "t1");
    assert.ok(byButton.anchor, "the button names its card");
    // The card named is one that holds the clicked control.
    const holds = (control: FakeElement, anchor: string): boolean => {
      for (let at: Any = control; at; at = at.parentNode) {
        const slot = at.findAll?.((e: FakeElement) => e.classList.contains("run-slot"))[0];
        if (slot) { return slot.getAttribute("data-anchor") === anchor; }
      }
      return false;
    };
    assert.ok(holds(link, byLink.anchor));
    assert.ok(holds(open, byButton.anchor));
  });

  it("a failed automatic start gives the plain reason and Try Again", () => {
    const l = draw({ phase: "blocked", why: "not_started" }, "stopped");
    assert.ok(cardOf(l).textContent.includes("Background helper did not start. Check that Python is installed, then press Try Again."));
    assert.equal(buttons(l, "Try Again"), 1);
  });

  it("a working helper says running with what waits, and offers no button", () => {
    const l = draw({ phase: "ready", waiting: 2 }, "running", true);
    assert.ok(cardOf(l).textContent.includes("Background helper running. 2 translation jobs wait for the PC to be idle."));
    assert.deepEqual([buttons(l, "Try Again"), buttons(l, "Stop Background Helper"), buttons(l, "Start Background Helper")], [0, 0, 0]);
  });

  it("a refusal shows no raw error, only plain words, Try Again and the log", () => {
    const refused = {
      phase: "blocked" as const, why: "refused" as const, problems: ["body is not JSON"],
      request: "POST http://127.0.0.1:1/api/action (jobs.queue_idle)", logFolder: "D:\\hub\\reports"
    };
    const own = draw(refused, "running", true, "D:\\hub\\helper.log");
    const text = cardOf(own).textContent;
    assert.ok(!text.includes("body is not JSON") && !text.includes("127.0.0.1"), text);
    assert.deepEqual([buttons(own, "Try Again"), buttons(own, "Open Log")], [1, 1]);
    // A helper started elsewhere cannot be restarted here: the line says what to close, with the logs folder.
    const other = helperScreen(rig({ vscode: vscodeDefaults(), idleRuns: idleWith(refused), helperState: "running", helper: helperOf(false) }).state());
    assert.ok(cardOf(other).textContent.includes("Press Stop Background Helper to end it."));
    assert.equal(buttons(other, "Try Again"), 0);
  });

  it("a helper started from an agent session names the one fix and offers no Try Again", () => {
    // The helper's code, read from its source so a renamed code fails here.
    const python = fs.readFileSync(path.join(DASHBOARD, "..", "scripts", ".shared", "daemon", "idle_jobs.py"), "utf8");
    assert.ok(python.includes(`REFUSED_AGENT_SESSION = "${AGENT_SESSION}"`));
    for (const mine of [true, false]) {
      // No words from the helper are needed: the code alone decides.
      const l = draw({ phase: "blocked", why: "refused", problems: [], refusal: AGENT_SESSION }, "running", mine);
      assert.ok(cardOf(l).textContent.includes("Press Restart Background Helper to start it again."), cardOf(l).textContent);
      assert.equal(buttons(l, "Try Again"), 0);
      // Owner bug: the line said "close VS Code" with no button. Restart Background Helper stops this window's own helper,
      // or one started elsewhere, and starts one with the agent markers removed; it replaces Stop for this line.
      assert.equal(buttons(l, "Restart Background Helper"), 1);
      assert.equal(buttons(l, "Stop Background Helper"), 0);
    }
  });

  it("an agent-session refusal shows with the idle switch off: warning level, Stop button, no Ready", () => {
    // Defect: the switch off read plain "running" and "Ready" while the helper refused every job.
    const off = { on: false, phase: "off" as const, why: "" as const, refusal: AGENT_SESSION };
    for (const mine of [true, false]) {
      const state = rig({ vscode: vscodeDefaults(), idleRuns: idleWith(off), helperState: "running", helper: helperOf(mine) }).state() as Any;
      assert.deepEqual([state.settings.idleSwitch.level, state.settings.idleSwitch.reasons], ["attention", ["idle_blocked"]]);
      const l = helperScreen(rig({ vscode: vscodeDefaults(), idleRuns: idleWith(off), helperState: "running", helper: helperOf(mine) }).state());
      assert.ok(cardOf(l).textContent.includes("it was started from an AI coding tool"), cardOf(l).textContent);
      assert.ok(!cardOf(l).textContent.includes("Background helper running."));
      assert.equal(buttons(l, "Restart Background Helper"), 1);
    }
    // Without the refusal the switch off stays the plain, neutral "running".
    const calm = rig({
      vscode: vscodeDefaults(), idleRuns: idleWith({ on: false, phase: "off", why: "" }), helperState: "running",
      helper: helperOf(true)
    }).state() as Any;
    assert.equal(calm.settings.idleSwitch.level, null);
  });

  it("a stuck helper started elsewhere has Stop Background Helper, and a failed stop says so on the card", async () => {
    let stops = 0;
    const helper: HelperControl = { ...helperOf(false), stopElsewhere: () => { stops += 1; return Promise.resolve({ ok: false, why: "not_stopped" }); } };
    const r = rig({ vscode: vscodeDefaults(), idleRuns: idleWith({ phase: "starting" }), helperState: "no_answer", helper });
    const l = helperScreen(r.state());
    cardOf(l).findAll((e) => e.tagName === "button" && e.textContent.includes("Stop Background Helper"))[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1), { type: "op", tab: "helper", op: "helperStop", args: null });
    await r.op("helperStop", {});
    assert.equal(stops, 1);
    assert.ok(cardOf(helperScreen(r.state())).textContent.includes("The background helper could not be stopped. Restart the PC to end it."));
  });

  it("a helper that holds the lock without ever answering can be stopped", () => {
    const helper: HelperControl = { ...helperOf(false), lostLock: () => true };
    const l = helperScreen(rig({ vscode: vscodeDefaults(), idleRuns: idleWith({ phase: "blocked", why: "no_answer" }), helperState: "stopped", helper }).state());
    assert.equal(buttons(l, "Stop Background Helper"), 1);
    assert.ok(!cardOf(l).textContent.includes("Check that Python is installed"));
  });

  it("with the switch off, a running helper started elsewhere can be stopped", () => {
    const l = draw({ on: false, phase: "off" }, "running");
    assert.equal(buttons(l, "Stop Background Helper"), 1);
  });

  it("no project can run: each project's reason names where its fix is, with Open Projects and Check Again", () => {
    const l = draw({ phase: "blocked", why: "no_projects", skipped: [{ project: "app_one", why: "not_included" }] }, "running");
    // The fix of a project that is off is on Setup > Projects (UI plan 4.3b), the one place it is turned on.
    assert.ok(l.root.textContent.includes("app_one: Background is off. Turn it on in This PC > Projects."));
    assert.deepEqual([buttons(l, "Open Projects"), buttons(l, "Check Again")], [1, 1]);
  });
});

describe("settings screen: search, Needs attention, (i) and switches", () => {
  const sectionsOf = (root: FakeElement) => root.findAll((e) => e.tagName === "details" && e.classList.contains("set-section"));
  const visible = (e: FakeElement) => {
    for (let at: FakeElement | null = e; at; at = at.parentNode) {
      if (at.hidden) { return false; }
    }
    return true;
  };
  /** Type into the search box, as a person does. */
  const type = (l: ReturnType<typeof screen>, text: string) => {
    const box = l.root.findAll((e) => e.tagName === "input" && e.classList.contains("set-search"))[0];
    box.value = text;
    box.dispatch("input");
    return box;
  };

  /** Tick or clear the "Needs attention" box, as a person does. */
  const attention = (l: ReturnType<typeof screen>, on: boolean) => {
    const box = l.root.findAll((e) => e.tagName === "input" && e.classList.contains("set-only-box"))[0];
    box.checked = on;
    box.dispatch("change");
  };
  const shownIds = (l: ReturnType<typeof screen>) => sectionsOf(l.root).filter(visible).map((s) => s.getAttribute("data-section"));
  const nothingLine = (l: ReturnType<typeof screen>) => l.root.findAll((e) => e.classList.contains("set-nothing"))[0];

  it("draws no section links and no summary headline; the search row holds the Needs attention box", () => {
    const l = screen(rig().state());
    assert.equal(l.root.findAll((e) => e.tagName === "nav" && e.classList.contains("set-jump")).length, 0);
    const tab = l.root.findAll((e) => e.classList.contains("set-tab"))[0];
    assert.equal(tab.findAll((e) => e.classList.contains("kit-headline")).length, 0);
    const row = tab.findAll((e) => e.classList.contains("set-search-box"))[0];
    assert.ok(row.textContent.includes("Needs attention"));
    // The setup list's header says what to do, so a closed one never warns without its fix.
    const setup = sectionsOf(l.root).find((s) => s.getAttribute("data-section") === "setup")!;
    assert.match(setup.textContent, /Press Download Model, 6\.6 GB\./);
  });

  it("a failed check still shows its card with Open Log at the top", () => {
    const failed = { kind: "pc" as const, at: "a", ok: false, data: null, lastGood: null, error: { line: "No check.", log: "L" } };
    const state = rig({ results: { pc: failed } }).state();
    const l = screen(state);
    const box = l.root.findAll((e) => e.classList.contains("set-failures"))[0];
    assert.ok(box.textContent.includes(state.pc.line));
    assert.equal(box.findAll((e) => e.tagName === "button" && e.textContent === "Open Log").length, 1);
    // The card carries its own fix: Try Again runs the check that failed.
    const again = box.findAll((e) => e.tagName === "button" && e.textContent.includes("Try Again"));
    assert.equal(again.length, 1);
    again[0].click();
    assert.deepEqual(l.posted.at(-1), { type: "op", tab: "settings", op: "recheck", args: { part: "pc" } });
    // The red section header points at that card.
    const facts = sectionsOf(l.root).find((s) => s.getAttribute("data-section") === "pc")!;
    assert.ok(facts.textContent.includes("This check failed. It runs again by itself."));
  });

  it("Needs attention leaves only what needs attention, and clearing it puts the folds back", () => {
    const l = screen(rig().state());
    const before = shownIds(l);
    attention(l, true);
    const ids = shownIds(l);
    assert.ok(ids.includes("setup"), ids.join(","));
    // Sections that are fine or have no status are gone.
    assert.ok(!ids.includes("pc") && !ids.includes("history") && !ids.includes("project"), ids.join(","));
    for (const section of sectionsOf(l.root).filter(visible)) {
      assert.ok(section.hasAttribute("open"));
      if (section.findAll((e) => e.classList.contains("set-wants")).length) {
        const calm = section.findAll((e) => e.classList.contains("set-calm") && visible(e));
        assert.equal(calm.length, 0, section.getAttribute("data-section") || "");
      }
    }
    attention(l, false);
    assert.deepEqual(shownIds(l), before);
    assert.ok(l.root.findAll((e) => e.classList.contains("set-calm")).every((e) => !e.hidden));
    const appwide = l.root.findAll((e) => e.getAttribute("data-fold") === "settings.appwide")[0];
    assert.equal(appwide.hasAttribute("open"), false);
  });

  it("Needs attention combines with the search, and a new state keeps it applied", () => {
    const l = screen(rig().state());
    attention(l, true);
    // A setting that is fine matches the words but not the box.
    type(l, "mains power");
    assert.equal(shownIds(l).length, 0, shownIds(l).join(","));
    assert.ok(nothingLine(l).textContent.includes('No setting matching "mains power" needs attention.'));
    l.buttons("Clear Search")[0].click();
    assert.ok(shownIds(l).includes("setup"));
    // The check comes back clean: the setup list leaves the view without another click.
    const clean = rig({ results: { pc: good("pc", { ...pcData(), setup: [] }) } });
    l.send({ type: "tab", tab: "settings", version: 2, state: clean.state() });
    assert.ok(!shownIds(l).includes("setup"), shownIds(l).join(","));
  });

  it("with nothing needing attention one neutral line says so, with no Clear Search", () => {
    const state = rig({ results: { pc: good("pc", { ...pcData(), setup: [] }) } }).state();
    // Every status fine, whatever the fixture saved.
    for (const group of state.settings.catalog) {
      group.level = "ok";
      group.reasons = [];
      for (const row of group.rows) { delete row.override; delete row.env; delete row.outcome; }
    }
    const l = screen(state);
    attention(l, true);
    assert.equal(shownIds(l).length, 0, shownIds(l).join(","));
    assert.equal(visible(nothingLine(l)), true);
    assert.ok(nothingLine(l).textContent.includes("Nothing needs attention."));
    assert.equal(l.buttons("Clear Search").filter(visible).length, 0);
    attention(l, false);
    assert.equal(visible(nothingLine(l)), false);
  });

  const onlyBoxOf = (l: ReturnType<typeof screen>) =>
    l.root.findAll((e) => e.tagName === "input" && e.classList.contains("set-only-box"))[0];
  /** What the screen asked the extension to keep for the box, in order. */
  const keptTicks = (l: ReturnType<typeof screen>) =>
    l.posted.filter((m) => m.type === "fold" && m.id === "settings:only_attention").map((m) => m.open);
  const KEPT = { "settings:only_attention": true };

  it("the Needs attention tick is handed to the extension to keep, on and off", () => {
    const l = screen(rig().state());
    assert.equal(Boolean(onlyBoxOf(l).checked), false);
    // Drawing alone is not a choice.
    assert.deepEqual(keptTicks(l), []);
    attention(l, true);
    attention(l, false);
    assert.deepEqual(keptTicks(l), [true, false]);
  });

  it("a kept tick comes back ticked and filtering, and clearing it shows everything again", () => {
    const plain = screen(rig().state());
    const l = screen(rig().state(), {}, KEPT);
    assert.equal(onlyBoxOf(l).checked, true);
    const ids = shownIds(l);
    assert.ok(ids.includes("setup") && !ids.includes("pc") && !ids.includes("history"), ids.join(","));
    assert.equal(visible(nothingLine(l)), false);
    attention(l, false);
    assert.deepEqual(shownIds(l), shownIds(plain));
    assert.deepEqual(keptTicks(l), [false]);
  });

  it("a kept tick says it is still checking before statuses arrive, then that nothing needs attention", () => {
    const early = rig({ results: { settings: undefined, pc: undefined } }).state();
    const l = screen(early, {}, KEPT);
    assert.equal(onlyBoxOf(l).checked, true);
    assert.equal(shownIds(l).length, 0, shownIds(l).join(","));
    assert.equal(visible(nothingLine(l)), true);
    assert.ok(nothingLine(l).textContent.includes("Still checking."), nothingLine(l).textContent);
    // The checks come back with every status fine.
    const done = rig({ results: { pc: good("pc", { ...pcData(), setup: [] }) } }).state();
    for (const group of done.settings.catalog) {
      group.level = "ok";
      group.reasons = [];
      for (const row of group.rows) { delete row.override; delete row.env; delete row.outcome; }
    }
    l.send({ type: "tab", tab: "settings", version: 2, state: done });
    assert.equal(shownIds(l).length, 0, shownIds(l).join(","));
    assert.ok(nothingLine(l).textContent.includes("Nothing needs attention."), nothingLine(l).textContent);
  });

  it("search shows only matching rows, opens their group and hides the rest", () => {
    const l = screen(rig().state());
    type(l, "mains power");
    const rows = l.root.findAll((e) => e.classList.contains("set-setting") && visible(e));
    assert.deepEqual(rows.map((r) => r.getAttribute("data-row")), ["B29"]);
    const schedule = sectionsOf(l.root).find((s) => s.getAttribute("data-section") === "schedule")!;
    assert.equal(schedule.hasAttribute("open"), true);
    assert.deepEqual(shownIds(l), ["schedule"]);
  });

  it("search matches the group name (its whole group shows) and the (i) explanation", () => {
    const l = screen(rig().state());
    type(l, "notifications");
    const notifications = sectionsOf(l.root).find((s) => s.getAttribute("data-section") === "notifications")!;
    const all = notifications.findAll((e) => e.classList.contains("set-setting"));
    assert.ok(all.length > 3);
    assert.ok(all.every(visible));
    // A word found only in an explanation (the (i) text) still finds its row.
    const row = rowOf(rig().state(), "B13");
    const tokens = String(row.about || "").replace(/[^A-Za-z0-9]+/g, " ").trim().split(/\s+/);
    const word = tokens.find((w: string) => w.length > 4 && !row.label.toLowerCase().includes(w.toLowerCase())) || tokens[0] || "";
    type(l, word);
    assert.ok(l.root.findAll((e) => e.getAttribute("data-row") === "B13").length > 0, word);
  });

  it("no match names the search text with Clear Search, which shows everything again", () => {
    const l = screen(rig().state());
    const box = type(l, "zzzz nothing");
    const nothing = l.root.findAll((e) => e.classList.contains("set-nothing"))[0];
    assert.equal(visible(nothing), true);
    assert.ok(nothing.textContent.includes("No setting matches \"zzzz nothing\"."), nothing.textContent);
    assert.equal(sectionsOf(l.root).filter(visible).length, 0);
    l.buttons("Clear Search")[0].click();
    assert.equal(box.value, "");
    assert.equal(visible(nothing), false);
    assert.ok(sectionsOf(l.root).filter(visible).length > 5);
    assert.equal(l.win.document.activeElement, box);
  });

  it("every drawn setting row has an (i) that opens its explanation inline, by keyboard-reachable button", async () => {
    const r = rig({ dev: true });
    const l = screen(r.state());
    const rows = l.root.findAll((e) => e.classList.contains("set-setting"));
    assert.ok(rows.length > 40, String(rows.length));
    for (const row of rows) {
      const info = row.findAll((e) => e.tagName === "button" && e.classList.contains("set-info"));
      assert.equal(info.length, 1, row.getAttribute("data-row") || "");
      assert.equal(info[0].getAttribute("aria-expanded"), "false");
    }
    const row = rows.find((r) => r.getAttribute("data-row") === "B13")!;
    const info = row.findAll((e) => e.classList.contains("set-info"))[0];
    const about = row.findAll((e) => e.classList.contains("set-about"))[0];
    assert.equal(about.hidden, true);
    info.focus();
    info.click();
    assert.equal(info.getAttribute("aria-expanded"), "true");
    assert.equal(about.hidden, false);
    assert.equal(info.getAttribute("aria-controls"), about.getAttribute("id"));
    assert.ok(about.textContent.length > 20);
    assert.equal(l.win.document.activeElement, info, "focus stays on the button");
    // A new state that redraws the group (an unsaved pick in it) keeps the explanation open.
    const hours = rowOf(r.state(), "B12");
    await r.op("pick", { id: "B12", index: hours.options.indexOf(4) });
    l.send({ type: "tab", tab: "settings", version: 2, state: r.state() });
    const again = l.root.findAll((e) => e.getAttribute("data-row") === "B13")[0];
    assert.notEqual(again, row, "the group was redrawn");
    assert.equal(again.findAll((e) => e.classList.contains("set-about"))[0].hidden, false);
  });

  it("a switch click flips it and says Saving in its row at once, and sends one toggle", () => {
    const l = screen(rig().state());
    const row = l.root.findAll((e) => e.getAttribute("data-row") === "B29")[0];
    const sw = row.findAll((e) => e.getAttribute("role") === "switch")[0];
    assert.equal(sw.getAttribute("aria-checked"), "true");
    sw.click();
    assert.equal(sw.getAttribute("aria-checked"), "false");
    assert.ok(row.textContent.includes("Saving…"));
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1), { type: "op", tab: "settings", op: "toggle", args: { id: "B29", on: false } });
  });

  // Review fix: a refusal (or a click that changed nothing) sends a state whose section is unchanged, so nothing redrew the
  // switch or list that had flipped and disabled itself; the next state now puts them back.
  it("a switch and a pick the host did not change go back to their saved value on the next state", () => {
    const state = rig().state();
    const l = screen(state);
    const row = l.root.findAll((e) => e.getAttribute("data-row") === "B29")[0];
    const sw = row.findAll((e) => e.getAttribute("role") === "switch")[0];
    sw.click();
    assert.equal(sw.getAttribute("aria-checked"), "false");
    assert.equal(sw.disabled, true);
    l.send({ type: "tab", tab: "settings", version: 2, state });
    const again = l.root.findAll((e) => e.getAttribute("data-row") === "B29")[0].findAll((e) => e.getAttribute("role") === "switch")[0];
    assert.equal(again.getAttribute("aria-checked"), "true", "the switch stayed flipped after a refusal");
    assert.equal(again.disabled, false);
    assert.ok(!l.root.findAll((e) => e.getAttribute("data-row") === "B29")[0].textContent.includes("Saving"));
    const select = l.root.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "pick-B13")[0];
    const before = select.value;
    select.value = "2";
    select.dispatch("change");
    assert.equal(select.disabled, true);
    l.send({ type: "tab", tab: "settings", version: 3, state });
    const pick = l.root.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "pick-B13")[0];
    assert.equal(pick.disabled, false, "the list stayed disabled after a refusal");
    assert.equal(pick.value, before);
  });

  it("a pick sends its position; a refused switch shows its reason with Open Log; a switch question stands in its row", async () => {
    const data = withRow("B29", { confirm: "The PC may then translate on battery." });
    const r = rig({ results: { settings: good("settings", data) }, outcome: { ok: false, code: 1, reason: "exit", message: "Refused.", log: "L" } });
    await r.op("toggle", { id: "B30", on: false });
    await r.op("toggle", { id: "B29", on: false });
    const l = screen({ ...r.state(), confirm: { id: "c1", text: "The PC may then translate on battery.", action: "Turn On" } });
    const b30 = l.root.findAll((e) => e.getAttribute("data-row") === "B30")[0];
    assert.ok(b30.textContent.includes("Not saved. Refused."));
    assert.equal(b30.findAll((e) => e.tagName === "button" && e.textContent === "Open Log").length, 1);
    const b29 = l.root.findAll((e) => e.getAttribute("data-row") === "B29")[0];
    assert.equal(b29.findAll((e) => e.classList.contains("kit-confirm")).length, 1);
    const select = l.root.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "pick-B13")[0];
    select.value = "2";
    select.dispatch("change");
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1), { type: "op", tab: "settings", op: "pick", args: { id: "B13", index: 2 } });
  });
});

// ------------------------------------------------------------ settings UI plan step 9 and step 8 rows C8-C11

/** The settings with some effective values replaced (what the tool reports in use). */
function withEffective(values: Record<string, unknown>, data = settingsData()) {
  for (const [id, value] of Object.entries(values)) {
    data.view.effective[id] = { value, source: "saved" };
  }
  return data;
}
/** The open project my_app (allows changes) or old_site (does not), as the window gives it. */
const MY_APP = { name: "my_app", folder: "D:\\src\\my_app" };
const OLD_SITE = { name: "old_site", folder: "D:\\src\\old_site" };
/** The row ids of one group in drawn order. */
const idsOf = (state: Any, group: string): string[] => groupOf(state, group).rows.map((r: Any) => r.id);

// UI plan 9.7: the nine busy thresholds were "Not changed on this screen yet."; they are now one list of
// preset words that writes all nine through `settings pause-preset`, and the overnight stop time and days
// are drawn inside the window part of its first row.
describe("pause preset and overnight window (UI plan 9.7)", () => {
  /** Settings data from a tool that reports which preset the saved thresholds match. */
  const withPreset = (word: string | null) => {
    const data = settingsData();
    data.view.pause_preset = word;
    return data;
  };

  it("draws one preset list on the first threshold row and saves the word with pause-preset", async () => {
    const r = rig({ results: { settings: good("settings", withPreset("recommended")) } });
    const head = rowOf(r.state(), "B19");
    assert.equal(head.kind, "pick");
    assert.deepEqual(head.options, ["sooner", "recommended", "later"]);
    assert.equal(head.options[head.chosen], "recommended");
    // The other eight thresholds are written by the list, so the normal view does not repeat them.
    for (const id of ["B20", "B21", "B27"]) {
      assert.equal(rowOf(r.state(), id), undefined, id);
    }
    await r.op("pick", { id: "B19", index: 0 });
    assert.deepEqual(r.runs.at(-1)!.args, ["settings", "pause-preset", "sooner"]);
  });

  it("thresholds set one by one show as such, with no preset chosen", () => {
    const head = rowOf(rig({ results: { settings: good("settings", withPreset(null)) } }).state(), "B19");
    assert.equal(head.options[head.chosen], null);
  });

  it("an older tool with no preset field keeps the old rows", () => {
    // Why: without pause_preset the tool has no pause-preset command, so the list must not be drawn.
    assert.notEqual(rowOf(rig().state(), "B19").kind, "pick");
  });

  it("the stop time and days are not separate rows outside the developer view", () => {
    const state = rig().state();
    assert.ok(rowOf(state, "B7"));
    assert.equal(rowOf(state, "B8"), undefined);
    assert.equal(rowOf(state, "B9"), undefined);
    // The developer view lists them with the row that changes them.
    const b8 = rowOf(rig({ dev: true }).state(), "B8");
    assert.equal(b8.where, "joint");
  });

  // Owner complaint (polish open point): the window sat in the closed app-wide "When translation runs" group,
  // away from the helper and idle switch whose overnight jobs it times. It is drawn on the background card now.
  it("the overnight window is on the Background and idle runs card, after the idle switch, and not in its group", () => {
    const state = rig().state() as Any;
    assert.deepEqual(state.settings.idleSwitch.rows.map((r: Any) => r.id), ["A20", "B7"]);
    const inGroups = state.settings.catalog.flatMap((g: Any) => g.rows).map((r: Any) => r.id);
    assert.ok(!inGroups.includes("B7"));
    // The developer view keeps the stop time and days beside the window, on the same card.
    const dev = rig({ dev: true }).state() as Any;
    assert.deepEqual(dev.settings.idleSwitch.rows.map((r: Any) => r.id), ["A20", "B7", "B8", "B9"]);
  });
});

describe("notifications: one set of values (plan 4.6 item 1)", () => {
  it("the job kind switches stand right under the master switch, as its parts", () => {
    const ids = idsOf(rig({ vscode: vscodeDefaults() }).state(), "notifications");
    assert.deepEqual(ids.slice(ids.indexOf("A8"), ids.indexOf("A8") + 4), ["A8", "B30", "B31", "B32"]);
    const b30 = rowOf(rig({ vscode: vscodeDefaults() }).state(), "B30");
    assert.equal(b30.kind, "toggle");
    assert.equal(b30.sub, true);
    assert.ok(!b30.disabled);
  });

  it("with the master switch off the kinds are disabled with a reason, and a click saves nothing", async () => {
    const r = rig({ vscode: { ...vscodeDefaults(), "toast.jobs": false } });
    const b31 = rowOf(r.state(), "B31");
    assert.equal(b31.disabled, true);
    assert.match(b31.reason, /Turn on "Notify about translation jobs" first\./);
    await r.op("toggle", { id: "B31", on: false });
    assert.equal(r.runs.length, 0);
    assert.equal(rowOf(r.state(), "B31").outcome.line, b31.reason);
    const l = screen(r.state());
    const row = l.root.findAll((e) => e.getAttribute("data-row") === "B31")[0];
    assert.ok(row.classList.contains("set-setting-sub"));
    assert.equal(row.findAll((e) => e.getAttribute("role") === "switch")[0].disabled, true);
  });

  it("with the master switch on a kind saves at once into the tool's settings", async () => {
    const r = rig({ vscode: vscodeDefaults() });
    await r.op("toggle", { id: "B30", on: false });
    assert.deepEqual(r.runs.at(-1)!.args, ["settings", "set", "shared", "shared.daemon.alerts.start", "false"]);
    assert.equal(rowOf(r.state(), "B30").outcome.line, "Saved.");
  });

  it("progress every 10, 25, 50 percent or Never, 25 recommended; Never is saved as 0", async () => {
    const r = rig();
    const step = rowOf(r.state(), "B33");
    assert.equal(step.kind, "pick");
    assert.deepEqual(step.options, [10, 25, 50, 0]);
    assert.equal(step.options[step.chosen], 25);
    assert.equal(step.options[step.defaultIndex], 25);
    await r.op("pick", { id: "B33", index: 3 });
    assert.deepEqual(r.runs.at(-1)!.args, ["settings", "set", "shared", "shared.daemon.alerts.progress_pct", "0"]);
    // A saved 0 reads as Never on the screen.
    const l = screen(rig({ results: { settings: good("settings", withEffective({ B33: 0 })) } }).state());
    const select = l.root.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "pick-B33")[0];
    assert.equal(select.findAll((e) => e.tagName === "option").map((o) => o.textContent).at(-1), "Never");
  });
});

describe("message language (plan 4.6 item 2)", () => {
  it("B1 is a pick: Same as VS Code (null, recommended) or English; a choice saves at once", async () => {
    const r = rig();
    const b1 = rowOf(r.state(), "B1");
    assert.equal(b1.kind, "pick");
    assert.deepEqual(b1.options, [null, "en"]);
    assert.equal(b1.chosen, 0);
    assert.equal(b1.defaultIndex, 0);
    const l = screen(r.state());
    const select = l.root.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "pick-B1")[0];
    assert.equal(select.findAll((e) => e.tagName === "option")[0].textContent, "Same as VS Code (recommended)");
    await r.op("pick", { id: "B1", index: 1 });
    assert.deepEqual(r.runs.at(-1)!.args, ["settings", "set", "shared", "ui_locale", "\"en\""]);
  });
});

describe("daily hours and helper defaults (plan 4.6 item 4, gap G4)", () => {
  it("unsaved night hours and failed tries show the values the tool applies, marked recommended", () => {
    const data = settingsData();
    delete data.view.shared.schedule.max_gpu_hours_per_night;
    delete data.view.shared.limits.max_validation_failures;
    data.view.effective.B10 = { value: 6, source: "default" };
    data.view.effective.B13 = { value: 3, source: "default" };
    const s = rig({ results: { settings: good("settings", data) } }).state();
    for (const [id, value] of [["B10", 6], ["B13", 3], ["B17", 4]] as const) {
      const row = rowOf(s, id);
      assert.equal(row.options[row.chosen], value, id);
      assert.equal(row.chosen, row.defaultIndex, id);
    }
    // B28 is written by B17's list and says so.
    assert.equal(rowOf(s, "B28").where, "joint");
  });
});

describe("protected folders (ruling O-S5)", () => {
  it("saropa_lints first and never removable, saved folders with Remove, PC folders read only", () => {
    const data = withEffective({ B60: ["D:\\private", "D:\\src\\saropa_lints\\extra"] });
    // The variable is split on this OS's list separator (";" on Windows, ":" elsewhere), so its folders are this OS's own.
    const pc = process.platform === "win32" ? ["E:\\one", "F:\\two"] : ["/media/one", "/media/two"];
    data.view.overrides.push({
      id: "G4", name: "SAROPA_TRANSLATE_PROTECTED", value: pc.join(path.delimiter),
      hidden: false, settings: [], beats: false, level: "ok", fix: null
    });
    const r = rig({ results: { settings: good("settings", data) } });
    const row = rowOf(r.state(), "B60");
    assert.equal(row.kind, "protected");
    assert.deepEqual(row.protect, {
      builtIn: "saropa_lints", env: pc,
      saved: [{ folder: "D:\\private", removable: true }, { folder: "D:\\src\\saropa_lints\\extra", removable: false }]
    });
    const l = screen(r.state());
    const b60 = l.root.findAll((e) => e.getAttribute("data-row") === "B60")[0];
    assert.ok(b60.textContent.includes("saropa_lints (always protected)"));
    assert.equal(b60.findAll((e) => e.tagName === "button" && e.textContent === "Remove").length, 1);
    assert.ok(b60.textContent.includes(pc[0]) && b60.textContent.includes("Set on this PC"));
    b60.findAll((e) => e.tagName === "button" && e.textContent === "Remove")[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1), { type: "op", tab: "settings", op: "removeProtected", args: { index: 0 } });
    b60.findAll((e) => e.tagName === "button" && e.textContent === "Add Folder…")[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1), { type: "op", tab: "settings", op: "addProtected", args: {} });
  });

  it("Add Folder… uses VS Code's folder picker and saves the list at once; Cancel leaves a line", async () => {
    const r = rig({ picked: "D:\\private" });
    await r.op("addProtected", {});
    assert.equal(r.picks.at(-1).folders, true);
    assert.deepEqual(r.runs.at(-1)!.args, ["settings", "set", "shared", "shared.protected_folders", JSON.stringify(["D:\\private"])]);
    assert.equal(rowOf(r.state(), "B60").outcome.line, "Saved.");
    const cancel = rig();
    await cancel.op("addProtected", {});
    assert.equal(cancel.runs.length, 0);
    assert.equal(rowOf(cancel.state(), "B60").outcome.line, "Nothing was chosen, so nothing changed. Use the button again to choose.");
  });

  it("a folder already protected or inside saropa_lints is not added; a refusal stands in the row", async () => {
    const inside = rig({ picked: "D:\\src\\saropa_lints\\lib" });
    await inside.op("addProtected", {});
    assert.equal(inside.runs.length, 0);
    assert.match(rowOf(inside.state(), "B60").outcome.line, /always protected/);
    const twice = rig({ picked: "d:\\private\\", results: { settings: good("settings", withEffective({ B60: ["D:\\private"] })) } });
    await twice.op("addProtected", {});
    assert.equal(twice.runs.length, 0);
    const refused = rig({ picked: "D:\\x", outcome: { ok: false, code: 1, reason: "exit", message: "Refused.", log: "L" } });
    await refused.op("addProtected", {});
    assert.equal(rowOf(refused.state(), "B60").outcome.line, "Not saved. Refused.");
    assert.equal(groupOf(refused.state(), "folders").level, "problem");
  });

  it("Remove saves the rest by position; a saropa_lints folder is never removed, whatever the click", async () => {
    const r = rig({ results: { settings: good("settings", withEffective({ B60: ["D:\\a", "D:\\src\\saropa_lints\\x"] })) } });
    await r.op("removeProtected", { index: 1 });
    assert.equal(r.runs.length, 0);
    assert.match(rowOf(r.state(), "B60").outcome.line, /cannot be removed/);
    await r.op("removeProtected", { index: 0 });
    assert.deepEqual(r.runs.at(-1)!.args, ["settings", "set", "shared", "shared.protected_folders", JSON.stringify(["D:\\src\\saropa_lints\\x"])]);
    await r.op("removeProtected", { index: 9 });
    await r.op("removeProtected", { index: "0" });
    assert.equal(r.runs.length, 1);
  });
});

describe("Ollama model folder (B61)", () => {
  it("shows Ollama's own choice with no folder, and the folder with its command and Clear once one is saved", () => {
    const none = rowOf(rig({ results: { settings: good("settings", withEffective({ B61: null })) } }).state(), "B61");
    assert.equal(none.kind, "ollama");
    assert.deepEqual(none.ollama, { folder: "", command: "" });
    assert.equal(none.label, "Ollama model folder");
    const r = rig({ results: { settings: good("settings", withEffective({ B61: "D:\\ollama" })) } });
    const row = rowOf(r.state(), "B61");
    assert.equal(row.ollama.folder, "D:\\ollama");
    assert.equal(row.ollama.command, ollamaCommand("D:\\ollama"));
    const l = screen(r.state());
    const b61 = l.root.findAll((e) => e.getAttribute("data-row") === "B61")[0];
    assert.ok(b61.textContent.includes("D:\\ollama") && b61.textContent.includes("OLLAMA_MODELS"));
    const buttons = (label: string) => b61.findAll((e) => e.tagName === "button" && e.textContent === label);
    assert.equal(buttons("Copy").length, 1);
    buttons("Clear")[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1), { type: "op", tab: "settings", op: "clearOllama", args: {} });
    buttons("Choose Folder…")[0].click();
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1), { type: "op", tab: "settings", op: "chooseOllama", args: {} });
  });

  it("with no folder saved there is no Clear and no Copy, only Choose Folder...", () => {
    const l = screen(rig({ results: { settings: good("settings", withEffective({ B61: null })) } }).state());
    const b61 = l.root.findAll((e) => e.getAttribute("data-row") === "B61")[0];
    const labels = b61.findAll((e) => e.tagName === "button").map((e) => e.textContent);
    assert.deepEqual(labels.filter((t) => t === "Clear" || t === "Copy"), []);
    assert.ok(labels.includes("Choose Folder…"));
  });

  it("Choose Folder... uses the folder picker and saves the path only, at once; Cancel leaves a line", async () => {
    const r = rig({ picked: "D:\\ollama" });
    await r.op("chooseOllama", {});
    assert.equal(r.picks.at(-1).folders, true);
    assert.deepEqual(r.runs.at(-1)!.args, ["settings", "set", "shared", "shared.engine.ollama_models", JSON.stringify("D:\\ollama")]);
    assert.equal(rowOf(r.state(), "B61").outcome.line, "Saved.");
    const cancel = rig();
    await cancel.op("chooseOllama", {});
    assert.equal(cancel.runs.length, 0);
    assert.equal(rowOf(cancel.state(), "B61").outcome.line, "Nothing was chosen, so nothing changed. Use the button again to choose.");
  });

  it("choosing the saved folder again says so and saves nothing", async () => {
    const r = rig({ picked: "d:\\ollama\\", results: { settings: good("settings", withEffective({ B61: "D:\\ollama" })) } });
    await r.op("chooseOllama", {});
    assert.equal(r.runs.length, 0);
    assert.match(rowOf(r.state(), "B61").outcome.line, /already the Ollama model folder/);
  });

  it("Clear saves null (Ollama's own choice); with nothing saved it does nothing", async () => {
    const r = rig({ results: { settings: good("settings", withEffective({ B61: "D:\\ollama" })) } });
    await r.op("clearOllama", {});
    assert.deepEqual(r.runs.at(-1)!.args, ["settings", "set", "shared", "shared.engine.ollama_models", "null"]);
    const empty = rig();
    await empty.op("clearOllama", {});
    assert.equal(empty.runs.length, 0);
  });

  it("the command is the one Engines shows: setx on Windows, export elsewhere", () => {
    assert.equal(ollamaCommand("D:\\m", "win32"), 'setx OLLAMA_MODELS "D:\\m"');
    assert.equal(ollamaCommand("/m", "linux"), "export OLLAMA_MODELS='/m'");
  });

  it("quotes folder names so $, a backtick, quotes and spaces are text, never shell code", () => {
    // POSIX: single quotes are literal; a single quote inside is closed, escaped and reopened.
    assert.equal(ollamaCommand("/a b/$(id)", "linux"), "export OLLAMA_MODELS='/a b/$(id)'");
    assert.equal(ollamaCommand("/a`id`", "linux"), "export OLLAMA_MODELS='/a`id`'");
    assert.equal(ollamaCommand('/a"b', "linux"), "export OLLAMA_MODELS='/a\"b'");
    assert.equal(ollamaCommand("/it's", "linux"), "export OLLAMA_MODELS='/it'\\''s'");
    // Windows: a plain name with spaces stays the setx line; $, a backtick, %, ' or a trailing backslash use PowerShell's literal form.
    assert.equal(ollamaCommand("D:\\my models", "win32"), 'setx OLLAMA_MODELS "D:\\my models"');
    assert.equal(ollamaCommand("D:\\a$b", "win32"), "[Environment]::SetEnvironmentVariable('OLLAMA_MODELS', 'D:\\a$b', 'User')");
    assert.equal(ollamaCommand("D:\\a`b", "win32"), "[Environment]::SetEnvironmentVariable('OLLAMA_MODELS', 'D:\\a`b', 'User')");
    assert.equal(ollamaCommand("D:\\it's", "win32"), "[Environment]::SetEnvironmentVariable('OLLAMA_MODELS', 'D:\\it''s', 'User')");
    assert.equal(ollamaCommand("D:\\100%", "win32"), "[Environment]::SetEnvironmentVariable('OLLAMA_MODELS', 'D:\\100%', 'User')");
    assert.equal(ollamaCommand("D:\\m\\", "win32"), "[Environment]::SetEnvironmentVariable('OLLAMA_MODELS', 'D:\\m\\', 'User')");
  });
});

describe("assistants in the open project (step 8, C8-C11)", () => {
  /** The settings with the open project's own assistant choices. */
  const withAgents = (agents: Record<string, unknown>, name = "my_app") => {
    const data = settingsData();
    const entry = data.view.projects.find((p: Any) => p.name === name);
    entry.settings.agents = agents;
    return data;
  };

  it("without an open project the project section is one neutral sentence and no project row is drawn", () => {
    const s = rig().state();
    assert.equal(s.settings.project.name, null);
    assert.deepEqual(s.settings.project.rows, []);
    assert.equal(s.settings.project.level, null);
    // The project's own rows never stand in the app-wide assistants group.
    assert.deepEqual(idsOf(s, "assistants").filter((id) => /^C(8|9|10|11)$/.test(id)), []);
    const l = projectScreen(s);
    assert.equal(l.root.findAll((e) => e.getAttribute("data-row") === "C8").length, 0);
    const section = l.root.findAll((e) => e.tagName === "details" && e.getAttribute("data-section") === "project")[0];
    assert.ok(section.textContent.includes("No project folder is open."));
    // Neutral: no warning or error mark anywhere in the section.
    assert.equal(section.findAll((e) => e.classList.contains("codicon-warning") || e.classList.contains("codicon-error")).length, 0);
  });

  it("C8 picks Same as above or a level and saves at once into the project", async () => {
    const r = rig({ project: MY_APP });
    const c8 = rowOf(r.state(), "C8");
    assert.equal(c8.kind, "pick");
    assert.equal(c8.project, "my_app");
    assert.deepEqual(c8.options, [null, "off", "read", "ask", "user_directed", "unattended"]);
    assert.equal(c8.chosen, 0);
    assert.equal(c8.defaultIndex, 0);
    await r.op("projectPick", { id: "C8", index: 2 });
    assert.deepEqual(r.runs.at(-1)!.args, ["settings", "set", "project:my_app", "settings.agents.access", "\"read\""]);
    assert.equal(rowOf(r.state(), "C8").outcome.line, "Saved.");
    // The screen sends the position and says Saving at once.
    const l = projectScreen(rig({ project: MY_APP }).state());
    const select = l.root.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "pick-C8")[0];
    assert.equal(select.findAll((e) => e.tagName === "option")[0].textContent, "Same as for all projects (recommended)");
    select.value = "2";
    select.dispatch("change");
    assert.deepEqual(l.posted.filter((m) => m.type === "op").at(-1), { type: "op", tab: "projectSettings", op: "projectPick", args: { id: "C8", index: 2 } });
    assert.ok(l.root.findAll((e) => e.getAttribute("data-row") === "C8")[0].textContent.includes("Saving…"));
  });

  it("the caps show only when assistants act on their own there, ask in their row and save from the click", async () => {
    const r = rig({ project: MY_APP, results: { settings: good("settings", withAgents({ access: "unattended" })) } });
    assert.deepEqual(r.state().settings.project.rows.map((x: Any) => x.id), ["C8", "C9", "C10", "C11"]);
    // The warning stands in the project's section, beside the pick that clears it; the app-wide group
    // is not flagged for a choice made only in this project.
    assert.equal(r.state().settings.project.reasons.includes("unattended"), true);
    assert.equal(groupOf(r.state(), "assistants").reasons.includes("unattended"), false);
    const c9 = rowOf(r.state(), "C9");
    assert.deepEqual(c9.options, [null, 100, 500, 1000]);
    await r.op("projectPick", { id: "C9", index: 2 });
    assert.equal(r.runs.length, 0, "a widening cap waits for its confirm click");
    assert.equal(r.asked.at(-1)!.text, "Assistants may then translate this project on their own, within these limits.");
    await r.click();
    assert.deepEqual(r.runs.at(-1)!.args, ["settings", "set", "project:my_app", "settings.agents.unattended.max_strings", "500"]);
    // Going back to Not set only narrows, so it saves at once.
    const back = rig({ project: MY_APP, results: { settings: good("settings", withAgents({ access: "unattended", unattended: { window: "idle" } })) } });
    await back.op("projectPick", { id: "C11", index: 0 });
    assert.deepEqual(back.runs.at(-1)!.args, ["settings", "set", "project:my_app", "settings.agents.unattended.window", "null"]);
    // The shared level counts when the project follows it.
    const shared = settingsData();
    shared.view.effective.B59 = { value: "unattended", source: "saved" };
    shared.view.shared.agents = { access: "unattended" };
    assert.ok(rig({ project: MY_APP, results: { settings: good("settings", shared) } }).state().settings.project.rows
      .some((x: Any) => x.id === "C10"));
  });

  it("a project that does not allow changes draws the picks disabled with the plain reason and runs nothing", async () => {
    const r = rig({ project: OLD_SITE, results: { settings: good("settings", withAgents({ access: "unattended" }, "old_site")) } });
    const c8 = rowOf(r.state(), "C8");
    assert.equal(c8.disabled, true);
    assert.equal(c8.reason, "old_site does not allow changes yet. Press Allow Changes at the top of this section first.");
    assert.equal(rowOf(r.state(), "C9").disabled, true);
    await r.op("projectPick", { id: "C8", index: 1 });
    await r.op("projectPick", { id: "C9", index: 1 });
    assert.equal(r.runs.length, 0);
    assert.equal(r.asked.length, 0);
    assert.equal(rowOf(r.state(), "C8").outcome.line, c8.reason);
    const l = projectScreen(r.state());
    const select = l.root.findAll((e) => e.tagName === "select" && e.getAttribute("data-focus") === "pick-C8")[0];
    assert.equal(select.disabled, true);
    assert.ok(l.root.findAll((e) => e.getAttribute("data-row") === "C8")[0].textContent.includes("does not allow changes yet"));
  });

  it("a refusal from the tool stands in the row with its log", async () => {
    const r = rig({ project: MY_APP, outcome: { ok: false, code: 1, reason: "exit", message: "Refused.", log: "L" } });
    await r.op("projectPick", { id: "C8", index: 1 });
    assert.equal(rowOf(r.state(), "C8").outcome.line, "Not saved. Refused.");
    assert.equal(rowOf(r.state(), "C8").outcome.logRef, "ref1");
  });
});

/*
 * Settings inventory, Setup > Settings part (settings UI plan step 10). Every catalog row of a group
 * this tab owns (places "settings" and "settings_developer") must be drawn as a setting row with
 * exactly one (i) button whose explanation is the catalog's text. Rows that show only in a state
 * (a PC variable that is set, paused automatic actions, an open project whose assistants act on their
 * own) are drawn with that state turned on, so a row hidden by a bug cannot pass as "conditional".
 * Rows of the other places (Engines, Overview, Problems, Translate) are checked in inventory.test.ts.
 */
describe("settings inventory (plan step 10)", () => {
  /**
   * Catalog row ids this tab owns that no screen state shows (plan step 10): none. B2, hidden by UI plan item
   * 6b, is drawn again as "Default languages for new projects" now that plan 9.5 makes it take effect.
   */
  const MISSING: string[] = [];
  /** The places whose groups Setup > Settings draws (hub/settings/catalog.py PLACES). */
  const PLACES = new Set(["settings", "settings_developer"]);

  /**
   * The widest state: developer view, every PC variable of "Set on this PC" set, automatic actions
   * paused (VS Code host present), and the open project's assistants acting on their own.
   */
  function widest() {
    const data = settingsData();
    const groups = new Map<string, string>(data.view.catalog.groups.map((g: Any) => [g.id, g.place]));
    const owned = data.view.catalog.rows.filter((r: Any) => PLACES.has(groups.get(r.group) || ""));
    // One set variable per "Set on this PC" row; the key row's value is hidden, as the tool sends it.
    data.view.overrides = owned.filter((r: Any) => r.group === "this_pc").map((r: Any) => ({
      id: r.id, name: String(r.path).replace("<SERVICE>", "DEEPL"), value: r.id === "G5" ? null : "x",
      hidden: r.id === "G5", settings: [], beats: false, level: "ok", fix: null
    }));
    data.view.projects.find((p: Any) => p.name === "my_app").settings.agents = { access: "unattended" };
    const vscode = { ...vscodeDefaults(), "corruption.pauseAutomaticActions": true };
    const r = rig({ dev: true, project: MY_APP, vscode, results: { settings: good("settings", data) } });
    return { r, owned: owned as CatalogRow[] };
  }

  it("every row of this tab's groups is in the screen state, apart from the pinned missing list", () => {
    const { r, owned } = widest();
    // A cut-down catalog would let the comparison below pass on nothing.
    assert.ok(owned.length > 100, String(owned.length));
    // An environment row's id is "<row id>:<variable>"; the catalog id is the part before the colon.
    // The open project's own rows (C8-C11) are drawn in its section, the idle switch on the Background card,
    // the rest in the app-wide groups.
    const state = r.state();
    const drawn = new Set<string>(state.settings.catalog.flatMap((g: Any) => g.rows).concat(state.settings.project.rows, state.settings.idleSwitch.rows)
      .map((x: Any) => String(x.id).split(":")[0]));
    assert.deepEqual(owned.map((x) => x.id).filter((id) => !drawn.has(id)), MISSING);
  });

  it("every drawn setting row has one (i) with the catalog's explanation, and a control or its reason", () => {
    const { r, owned } = widest();
    const about = new Map(owned.map((x) => [x.id, x.about || ""]));
    // W11: the rows are drawn by three screens (PC Settings, Background Helper, Project Settings) from the one state.
    const rows = [screen(r.state()), helperScreen(r.state()), projectScreen(r.state())]
      .flatMap((l) => l.root.findAll((e) => e.classList.contains("set-setting")));
    const seen = new Set<string>();
    for (const row of rows) {
      const id = String(row.getAttribute("data-row") || "").split(":")[0];
      seen.add(id);
      const info = row.findAll((e) => e.tagName === "button" && e.classList.contains("set-info"));
      assert.equal(info.length, 1, `${id}: one (i) button`);
      const text = row.findAll((e) => e.classList.contains("set-about"));
      assert.equal(text.length, 1, `${id}: one explanation`);
      // The (i) text is the catalog's own, so the screen and the tool never disagree (plan 4.7 item 2).
      assert.ok(about.get(id) && text[0].textContent.includes(plainTargets(about.get(id)!)), `${id}: catalog explanation`);
    }
    // Every row the state holds reaches the page: nothing is dropped between the state and the screen.
    assert.deepEqual(owned.map((x) => x.id).filter((id) => !seen.has(id)), MISSING);
  });
});

// UI style guide 7.11: no warning without its fix. Every group header note that rides on a warning level
// must name the act that clears it, and the PC-override warning must carry a sentence when the tool sent
// no command to copy.
describe("settings tab: every warning names its fix (7.11)", () => {
  const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "settings.en.json"), "utf8")) as Record<string, string>;
  // Reasons that raise a yellow or red group level. "no_language" and "helper_stopped" are gone (item 6b):
  // B2 is not drawn, and the helper's state is the Background and idle runs card's, with its button.
  for (const code of ["paused", "override", "refused", "unattended", "alerts_off", "not_allowed_here"]) {
    it(`reason note "${code}" says what to do`, () => {
      const note = strings[`settings.reason_note.${code}`];
      assert.match(note, /\b(Press|Add|Remove|pick|Change|Turn on)\b/, note);
    });
  }
  // Fix (owner: "use the fix below" never said what the fix was): no note only points at one.
  it("no string points at a fix instead of naming it", () => {
    for (const [key, text] of Object.entries(strings)) {
      assert.doesNotMatch(text, /fix below|use the fix|the fix (on|under|named)|marked below|named below/i, key);
    }
  });
  // The idle card's header names the problem and the act for every warning line.
  for (const code of ["no_tool", "start_failed", "stopped_unexpected", "silent_own", "silent_other", "outdated_own",
    "outdated_other", "refused_own", "refused_other", "agent_session", "no_projects"]) {
    it(`helper warning "${code}" has a line and a header that say what to do`, () => {
      assert.match(strings[`settings.helper.${code}`], /\b(Press|press|Close)\b/);
      assert.match(strings[`settings.helper_head.${code}`], /(Try Again|Change Tool Location|Open Projects|Stop Background Helper|Restart Background Helper|Close)/);
    });
  }
  it("the override warning has a sentence for the case with no command to copy", () => {
    assert.match(strings["settings.override_fix"], /remove \{name\}/);
  });
});

// Owner ruling "Project first, app-wide collapsed": Settings opens on the open project's own section (its
// approval, languages and assistant rows); every app-wide section sits inside one collapsed fold whose
// header carries the worst status inside it, so a warning is never hidden.
describe("settings: the open project first, app-wide settings collapsed", () => {
  /** The settings with the projects list as given (one project marked protected, for instance). */
  const withProjects = (edit: (p: Any[]) => void) => {
    const data = settingsData();
    edit(data.projects);
    return data;
  };
  /** The section node of the drawn screen by its id. */
  const sectionNode = (l: ReturnType<typeof screen>, id: string) =>
    l.root.findAll((e) => e.tagName === "details" && e.getAttribute("data-section") === id)[0];
  /** The app-wide fold of the drawn screen. */
  const appwideNode = (l: ReturnType<typeof screen>) => l.root.findAll((e) => e.getAttribute("data-fold") === "settings.appwide")[0];

  it("W11: Project Settings is the project card alone and open; PC Settings has neither the project nor the helper card", () => {
    const state = rig({ project: MY_APP }).state();
    const l = projectScreen(state);
    const project = sectionNode(l, "project");
    assert.ok(project.textContent.includes("This project: my_app"));
    // The card is the whole screen, so it starts open, with no app-wide fold and no search around it.
    assert.equal(project.hasAttribute("open"), true);
    assert.equal(appwideNode(l), undefined);
    assert.equal(project.findAll((e) => e.getAttribute("data-row") === "C8").length, 1);
    const pc = screen(state);
    assert.equal(sectionNode(pc, "project"), undefined);
    assert.equal(sectionNode(pc, "background"), undefined);
    assert.equal(pc.root.findAll((e) => e.getAttribute("data-row") === "C8").length, 0);
    // Every other section is inside the app-wide fold, closed.
    const appwide = appwideNode(pc);
    assert.equal(appwide.hasAttribute("open"), false, "settings for all projects start closed");
    for (const id of ["languages", "assistants", "folders", "setup", "history"]) {
      assert.equal(appwide.findAll((e) => e.getAttribute("data-section") === id).length, 1, id);
    }
  });

  it("a closed app-wide fold shows the worst status inside it, and the list above it how many things need attention", () => {
    // The default PC data has setup items open: the Setup check section needs attention.
    const l = screen(rig({ project: MY_APP }).state());
    const appwide = appwideNode(l);
    assert.equal(appwide.hasAttribute("open"), false);
    assert.ok(appwide.classList.contains("level-attention") || appwide.classList.contains("level-problem"));
    // Said once: by the list at the top, not again on this header.
    assert.match(l.root.textContent, /\d+ things? needs? attention/);
    assert.doesNotMatch(appwide.textContent, /sections? needs? attention/);
    // What to do is said once, in the list at the top (owner: no wall of text), not repeated on the fold's header.
    assert.doesNotMatch(appwide.textContent.split("This PC")[0], /Press Download Model/);
  });

  it("an allowed project shows no approval control here: the switch is on Setup > Languages (item 6b)", () => {
    const r = rig({ project: MY_APP });
    const a = r.state().settings.project.approval;
    assert.deepEqual([a.known, a.protected, a.allowed], [true, false, true]);
    // No token: nothing on this tab takes the approval back.
    assert.equal(a.token, null);
    assert.equal(r.state().settings.project.level, "ok");
    const section = sectionNode(projectScreen(r.state()), "project");
    assert.equal(section.findAll((e) => e.tagName === "button" && /Allow/.test(e.textContent)).length, 0);
  });

  it("a project that does not allow changes is yellow with Allow Changes beside it; the click unlocks its picks at once", async () => {
    const r = rig({ project: OLD_SITE });
    const p = r.state().settings.project;
    assert.equal(p.level, "attention");
    assert.ok(p.reasons.includes("not_allowed_here"));
    assert.equal(rowOf(r.state(), "C8").disabled, true);
    const l = projectScreen(r.state());
    const section = sectionNode(l, "project");
    assert.equal(section.findAll((e) => e.tagName === "button" && e.textContent === "Allow Changes").length, 1);
    assert.ok(section.textContent.includes("Changes not allowed. Press Allow Changes."));
    await r.clickOneClick("approval");
    assert.deepEqual(r.runs.at(-1)!.args, ["projects", "approve", "old_site", "--yes"]);
    assert.equal(r.state().settings.project.approval.allowed, true);
    assert.equal(rowOf(r.state(), "C8").disabled, false);
  });

  it("a refused click says the tool's reason under the button, with its log, and turns the section red", async () => {
    const r = rig({ project: OLD_SITE, outcome: { ok: false, summary: "Refused.", log: "x.log" } });
    // The screen is drawn first, which hands the button its one-click token.
    r.state();
    await r.clickOneClick("approval");
    const p = r.state().settings.project;
    assert.deepEqual(p.approval.refusal, { line: "Refused.", logRef: "ref1" });
    assert.equal(p.approval.allowed, false);
    assert.equal(p.level, "problem");
    // The refusal is not in the notice at the top: it stands in the project's section.
    assert.equal(r.state().notice, null);
    const section = sectionNode(projectScreen(r.state()), "project");
    assert.ok(section.textContent.includes("Refused."));
    assert.equal(section.findAll((e) => e.tagName === "button" && e.textContent === "Open Log").length, 1);
  });

  it("a protected project gets a plain read-only sentence and no button that can never work", async () => {
    const data = withProjects((list) => { list.find((p) => p.name === "old_site").protected = true; });
    const r = rig({ project: OLD_SITE, results: { settings: good("settings", data) } });
    const p = r.state().settings.project;
    assert.equal(p.approval.protected, true);
    assert.equal(p.approval.token, null);
    assert.ok(!p.reasons.includes("not_allowed_here"), "nothing can clear it, so it is not a warning");
    const section = sectionNode(projectScreen(r.state()), "project");
    assert.ok(section.textContent.includes("permanently read-only"));
    assert.ok(section.textContent.includes("bugs folder"));
    assert.equal(section.findAll((e) => e.tagName === "button" && /Allow/.test(e.textContent)).length, 0);
    // A click that still arrives for it runs nothing.
    await r.op("approve", { name: "old_site", open: true });
    assert.equal(r.runs.length, 0);
  });

  // W9: the project is checked on the Translate home (Overview's place).
  it("a folder the tool has not checked yet says so neutrally and offers Open Translate", () => {
    const r = rig({ project: { name: "new_app", folder: "D:\\src\\new_app" } });
    const p = r.state().settings.project;
    assert.equal(p.approval.known, false);
    assert.deepEqual(p.reasons, []);
    const l = projectScreen(r.state());
    const section = sectionNode(l, "project");
    assert.ok(section.textContent.includes("new_app has not been checked yet."));
    const open = section.findAll((e) => e.tagName === "button" && e.textContent === "Open Translate")[0];
    open.dispatch("click");
    const sent = l.posted.filter((m) => m.type === "command").at(-1);
    assert.deepEqual([sent.command, sent.args], ["saropaTranslate.openScreen", "translate"]);
  });

  it("the project's languages are not listed here: they are on Setup > Languages (item 6b)", () => {
    const data = settingsData();
    data.view.projects.find((p: Any) => p.name === "my_app").settings.locales = ["de", "fr"];
    const r = rig({ project: MY_APP, results: { settings: good("settings", data) } });
    assert.equal("languages" in r.state().settings.project, false);
    const section = sectionNode(projectScreen(r.state()), "project");
    assert.ok(!section.textContent.includes("German, French"));
  });

  it("an op without a token changes nothing and says so beside the button", async () => {
    const r = rig({ project: OLD_SITE });
    await r.op("approve", { name: "old_site", open: true });
    assert.equal(r.runs.length, 0);
    assert.match(String(r.state().settings.project.approval.note), /out of date, so nothing changed/);
  });

  it("the anchor of the project's own button is its slot in the project section", () => {
    assert.equal(controller.anchor!("oneClick", "approval", rig().ctx), "approval");
    assert.equal(controller.anchor!("approve", { name: "old_site", open: true }, rig().ctx), "approval");
    assert.equal(controller.anchor!("oneClick", "approval:old_site", rig().ctx), null);
  });
});

// Review of the "Needs attention" box: nothing the person is acting on may be filtered or folded away.
describe("settings screen: Needs attention keeps results, runs and questions in view", () => {
  type Screen = ReturnType<typeof screen>;
  /** Shown, with no fold above it closed: what a person can actually see. */
  const seen = (e: FakeElement) => {
    for (let at: FakeElement | null = e; at; at = at.parentNode) {
      if (at.hidden || (at !== e && at.tagName === "details" && !at.hasAttribute("open"))) { return false; }
    }
    return true;
  };
  /** Tick or clear the "Needs attention" box, as a person does. */
  const attention = (l: Screen, on: boolean) => {
    const box = l.root.findAll((e) => e.tagName === "input" && e.classList.contains("set-only-box"))[0];
    box.checked = on;
    box.dispatch("change");
  };
  /** Type into the search box. */
  const type = (l: Screen, text: string) => {
    const box = l.root.findAll((e) => e.tagName === "input" && e.classList.contains("set-search"))[0];
    box.value = text;
    box.dispatch("input");
  };
  const section = (l: Screen, id: string) => l.root.findAll((e) => e.tagName === "details" && e.getAttribute("data-section") === id)[0];
  const appwide = (l: Screen) => l.root.findAll((e) => e.getAttribute("data-fold") === "settings.appwide")[0];
  const head = (node: FakeElement) => node.findAll((e) => e.tagName === "summary")[0];
  const row = (l: Screen, id: string) => l.root.findAll((e) => e.getAttribute("data-row") === id)[0];
  /** The state with every catalog group fine, so only what a test sets up wants attention. */
  const calm = (state: Any) => {
    for (const group of state.settings.catalog) {
      group.level = "ok";
      group.reasons = [];
      for (const r of group.rows) { delete r.override; delete r.env; delete r.outcome; }
    }
    return state;
  };
  const noSetup = () => good("pc", { ...pcData(), setup: [] });
  /** A copy of a state, to change as the next check would. */
  const copy = (state: unknown): Any => JSON.parse(JSON.stringify(state));
  /** Send the next tab state. */
  const next = (l: Screen, state: unknown, version: number) => l.send({ type: "tab", tab: "settings", version, state });

  it("a row saved with the box ticked stays, with Saved, until the box is ticked again", () => {
    const state = calm(rig({ results: { pc: noSetup() } }).state());
    const group = state.settings.catalog.find((g: Any) => g.rows.some((r: Any) => r.id === "B29"));
    const target = group.rows.find((r: Any) => r.id === "B29");
    group.level = "attention";
    target.override = { name: "X", fix: null };
    const l = screen(state);
    attention(l, true);
    row(l, "B29").findAll((e) => e.getAttribute("role") === "switch")[0].fire("click");
    const after = copy(state);
    const fixed = after.settings.catalog.find((g: Any) => g.id === group.id);
    fixed.level = "ok";
    const saved = fixed.rows.find((r: Any) => r.id === "B29");
    delete saved.override;
    saved.outcome = { phase: "saved", level: "ok", line: "Saved.", logRef: null };
    next(l, after, 2);
    assert.ok(seen(row(l, "B29")));
    assert.ok(row(l, "B29").textContent.includes("Saved."));
    attention(l, false);
    attention(l, true);
    assert.equal(seen(row(l, "B29")), false);
  });

  it("Allow Changes keeps its part in view while its click is acted on", () => {
    const state = calm(rig({ project: OLD_SITE, results: { pc: noSetup() } }).state());
    // W11: Project Settings has no "Needs attention" box; its one card is always in view.
    const l = projectScreen(state);
    section(l, "project").findAll((e) => e.tagName === "button" && e.textContent === "Allow Changes")[0].fire("click");
    const after = copy(state);
    after.settings.project.approval.busy = true;
    next(l, after, 2);
    assert.ok(section(l, "project").findAll((e) => e.tagName === "button" && e.textContent === "Allowing...").length > 0);
  });
  it("a run bar with Stop is never filtered, searched or folded away", () => {
    const l = screen(calm(rig({ results: { pc: noSetup() } }).state()));
    attention(l, true);
    const slot = () => l.root.findAll((e) => e.classList.contains("run-slot") && e.getAttribute("data-anchor") === "speed")[0];
    assert.equal(seen(slot()), false);
    const run = {
      id: "r1", tab: "settings", anchor: "speed", phase: "running", label: "Testing drive speed",
      startedAt: "2026-11-30T18:00:00Z"
    };
    l.send({ type: "frame", frame: { project: null, checkedAt: null, rechecking: null, run, tabs: [] } });
    const bar = () => l.root.findAll((e) => e.classList.contains("run-bar"))[0];
    assert.ok(slot().contains(bar()));
    assert.ok(seen(bar()));
    type(l, "zzzz nothing");
    assert.ok(seen(bar()));
    // Clearing both puts the folds back, but not over the running bar.
    type(l, "");
    attention(l, false);
    assert.ok(seen(bar()));
  });

  it("clearing the box or the search with a question open leaves the question in view", () => {
    const state = {
      ...rig().state(), confirm: { id: "c1", text: "Sure?", action: "Turn On" }, confirmAt: "notifications",
      confirmItem: null
    };
    const l = screen(state);
    const bar = () => l.root.findAll((e) => e.classList.contains("kit-confirm"))[0];
    attention(l, true);
    attention(l, false);
    assert.ok(seen(bar()));
    type(l, "zzzz nothing");
    type(l, "");
    assert.ok(seen(bar()));
  });

  it("a section the person closes stays closed on a redraw, and opens again when the filter changes", () => {
    const state = rig().state();
    const l = screen(state);
    attention(l, true);
    head(section(l, "setup")).fire("click");
    next(l, state, 2);
    assert.equal(section(l, "setup").hasAttribute("open"), false);
    head(appwide(l)).fire("click");
    next(l, state, 3);
    assert.equal(appwide(l).hasAttribute("open"), false);
    type(l, "e");
    assert.ok(appwide(l).hasAttribute("open"));
    assert.ok(section(l, "setup").hasAttribute("open"));
  });

  // Bug: "App-wide settings needs attention" with nothing marked inside once opened.
  it("the list names the section at fault and the closed fold is marked; opened, its marker moves there and that section opens", () => {
    const state = calm(rig({ project: MY_APP, results: { pc: noSetup() } }).state());
    const group = state.settings.catalog.find((g: Any) => g.id === "languages");
    group.level = "attention";
    group.reasons = ["paused"];
    const l = screen(state);
    assert.match(head(appwide(l)).textContent, /Needs attention/);
    // The list at the top names it with what is wrong.
    assert.ok(l.root.findAll((e) => e.className.split(" ").includes("set-ready-item") && e.textContent.includes(`${group.label}Automatic actions are paused.`)).length === 1);
    head(appwide(l)).fire("click");
    // The open fold has no frame of its own, so the one-marker rule leaves the section's marker drawn.
    assert.equal(appwide(l).classList.contains("kit-framed"), false, appwide(l).className);
    assert.doesNotMatch(head(appwide(l)).textContent, /Open this/);
    const faulty = section(l, "languages");
    assert.ok(faulty.classList.contains("level-attention"), faulty.className);
    assert.ok(faulty.hasAttribute("open"), "the section at fault opens with the fold");
    // Closing the fold puts the marker back on its header.
    head(appwide(l)).fire("click");
    assert.ok(appwide(l).classList.contains("level-attention"), appwide(l).className);
  });

  // Owner ruling: a locked project, usually not the one being worked on, never leaves a standing warning.
  it("another project that does not allow changes is neutral, with a link to This PC > Projects", () => {
    const state = rig({ dev: true, project: MY_APP, results: { pc: noSetup() } }).state();
    const group = state.settings.catalog.find((g: Any) => g.id === "checked_projects");
    assert.deepEqual([group.level, group.reasons], ["ok", []]);
    const l = screen(state);
    const checked = section(l, "checked_projects");
    // UI plan 4.3b P9: no Allow / Stop button for any project; one Open Projects button and where to go.
    assert.equal(checked.findAll((e) => e.tagName === "button" && /Allow/.test(e.textContent)).length, 0);
    assert.equal(checked.findAll((e) => e.tagName === "button" && e.textContent === "Open Projects").length, 1);
    assert.ok(checked.textContent.includes("on its own Languages page"), checked.textContent);
    assert.equal(checked.findAll((e) => e.classList.contains("level-attention")).length, 0);
    assert.doesNotMatch(head(appwide(l)).textContent, /Checked projects/);
    // The "Needs attention" view leaves it out too.
    attention(l, true);
    assert.equal(section(l, "checked_projects").hidden, true);
  });

  // W11 leftover: without developer functions the checked-projects group and its list are not sent at all.
  it("the checked-projects group and list are absent without developer functions", () => {
    const state = rig({ project: MY_APP }).state();
    assert.equal(state.settings.catalog.some((g: Any) => g.id === "checked_projects"), false);
    assert.equal(state.checkedProjects, null);
  });

  it("a protected project is read-only information with no Allow Changes button", () => {
    const data = settingsData();
    data.projects[1].protected = true;
    const state = rig({ dev: true, project: MY_APP, results: { settings: good("settings", data) } }).state();
    assert.equal(state.checkedProjects[1].protected, true);
    const checked = section(screen(state), "checked_projects");
    assert.equal(checked.findAll((e) => e.tagName === "button" && e.textContent === "Allow Changes").length, 0);
    assert.ok(checked.textContent.includes("never changes old_site"), checked.textContent);
  });

  it("a failed settings check is said on the fold, and only a section with a fix is listed at the top", () => {
    const failed = {
      kind: "settings" as const, at: "a", ok: false, data: null,
      lastGood: { at: "b", data: settingsData() }, error: { line: "No check.", log: "L" }
    } as Any;
    const onlyFailed = screen(rig({ results: { settings: failed, pc: noSetup() } }).state());
    const words = head(appwide(onlyFailed)).textContent;
    assert.ok(words.includes("This check failed. It runs again by itself."), words);
    assert.doesNotMatch(words, /needs? attention\./);
    // With setup items open too, only the section that holds a fix is listed.
    const both = screen(rig({ results: { settings: failed } }).state());
    assert.equal(both.root.findAll((e) => e.className.split(" ").includes("set-ready-item")).length, 1);
  });

  it("says a reason several rows share once, and where a whole group's values are kept in its header's (i)", () => {
    const blocked = rig({ project: { name: "old_site", folder: "/p/old_site" } }).state();
    const rows = blocked.settings.catalog.flatMap((g: Any) => g.rows).length;
    assert.ok(rows > 0);
    const l = screen(blocked);
    const notes = l.root.findAll((e) => e.classList.contains("set-note")).map((e) => e.textContent);
    assert.equal(notes.filter((x) => x === "Saved in VS Code's settings.").length, 0);
    const own = projectScreen(blocked).root.findAll((e) => e.classList.contains("set-note")).map((e) => e.textContent);
    assert.deepEqual(own.filter((x, i) => own.indexOf(x) !== i), [], "no sentence stands twice in the section");
  });

  it("a PC check with no setup list says it is unreadable, with Re-check, not Checking for good", () => {
    const l = screen(rig({ results: { pc: good("pc", { ...pcData(), setup: null }) } }).state());
    const setup = section(l, "setup");
    assert.ok(setup.classList.contains("level-attention"), setup.className);
    assert.ok(setup.textContent.includes("Press Re-check."));
    setup.findAll((e) => e.tagName === "button" && e.textContent === "Re-check")[0].dispatch("click");
    assert.equal(l.posted.filter((m) => m.type === "op").at(-1).op, "recheck");
  });
});

// Density limit (UI density audit, Settings): the default state is a search box and a few headers, every
// setting is still reachable behind a labelled expander, jargon is renamed with an info tooltip, and the
// sections are grouped by task under plain headings. Nothing is removed: the tests prove the move, not a loss.
describe("settings: density limit", () => {
  type Dom = ReturnType<typeof screen>;
  /** Controls a person can see or reach with one click: buttons, boxes, lists and fold headers, hidden or inside a closed fold excluded. */
  const visibleControls = (l: Dom): FakeElement[] => {
    const out: FakeElement[] = [];
    const isControl = (e: FakeElement) => ["button", "input", "select", "textarea", "summary"].includes(e.tagName);
    const walk = (node: FakeElement, shown: boolean) => {
      for (const c of node.children) {
        if (!(c instanceof FakeElement) || c.hidden) { continue; }
        // The body of a closed fold is not on screen; its header (the summary) is.
        const childShown = node.tagName === "details" && c.tagName !== "summary" ? shown && node.hasAttribute("open") : shown;
        if (childShown && isControl(c)) { out.push(c); }
        walk(c, childShown);
      }
    };
    // Only the Settings tab's own content: the frame's tab strip and refresh icons belong to every screen.
    walk(l.root.findAll((e) => e.className.split(" ").includes("set-tab"))[0], true);
    return out;
  };
  const healthy = () => rig({ project: MY_APP, results: { pc: good("pc", { ...pcData(), setup: [] }) } }).state();
  const rowNode = (l: Dom, id: string) => l.root.findAll((e) => e.getAttribute("data-row") === id)[0];
  /** True when a node sits inside a fold (a labelled expander). */
  const insideFold = (node: FakeElement): boolean => {
    for (let at = node.parentNode as FakeElement | null; at; at = at.parentNode as FakeElement | null) {
      if (at.tagName === "details") { return true; }
    }
    return false;
  };

  /**
   * The list at the top (owner: show only what is missing, one line each with its fix) carries one Show Fix per thing
   * that needs attention. Those are the way to each fix, so the budget below counts the rest of the screen.
   */
  const budget = (l: Dom): FakeElement[] => visibleControls(l).filter((c) => !(c.tagName === "button" && c.textContent === "Show Fix"));

  it("the healthy default state shows at most 6 controls and no button", () => {
    const l = screen(healthy());
    const controls = budget(l);
    const names = controls.map((c) => `${c.tagName}:${c.textContent.slice(0, 30)}`);
    assert.ok(controls.length <= 6, names.join(" | "));
    assert.equal(controls.filter((c) => c.tagName === "button").length, 0, names.join(" | "));
  });

  it("a state with something to fix still shows at most 6 controls before any fold opens", () => {
    // The default PC data has setup items open; their fix is inside the closed all-projects fold, named on its header.
    const l = screen(rig({ project: MY_APP }).state());
    const controls = budget(l);
    assert.ok(controls.length <= 6, controls.map((c) => c.textContent.slice(0, 30)).join(" | "));
    // Each thing that needs attention is one line with its Show Fix, above the sections.
    const items = l.root.findAll((e) => e.className.split(" ").includes("set-ready-item"));
    assert.ok(items.length >= 1);
    assert.ok(items.every((i) => i.findAll((e) => e.tagName === "button" && e.textContent === "Show Fix").length === 1));
  });

  it("Show Fix opens the section that holds the fix, and the fold around it", () => {
    const l = screen(rig({ project: MY_APP }).state());
    const item = l.root.findAll((e) => e.className.split(" ").includes("set-ready-item") && e.textContent.startsWith("Setup check"))[0];
    assert.ok(item, "the setup check is listed");
    assert.match(item.textContent, /Press Download Model, 6\.6 GB\./);
    item.findAll((e) => e.tagName === "button")[0].click();
    const setup = l.root.findAll((e) => e.tagName === "details" && e.getAttribute("data-section") === "setup")[0];
    assert.ok(setup.hasAttribute("open"));
  });

  it("says Ready on one line when nothing needs attention", () => {
    const state = healthy();
    for (const g of state.settings.catalog) { g.level = "ok"; g.reasons = []; }
    const l = screen(state);
    const ready = l.root.findAll((e) => e.className.split(" ").includes("set-ready"))[0];
    assert.ok(!ready.textContent.includes("Show Fix"));
  });

  it("a project that does not allow changes opens its own section, with Allow Changes beside the warning", () => {
    const l = projectScreen(rig({ project: OLD_SITE }).state());
    const project = l.root.findAll((e) => e.tagName === "details" && e.getAttribute("data-section") === "project")[0];
    assert.ok(project.hasAttribute("open"));
    assert.equal(project.findAll((e) => e.tagName === "button" && e.textContent === "Allow Changes").length, 1);
    // Search box, the attention box, the project header and its fix, its picks, then two more headers: within the 12-control budget.
    assert.ok(visibleControls(l).length <= 12);
  });

  it("every catalog setting is still on the screen, inside a labelled expander, with its explanation", () => {
    const state = rig({ project: MY_APP, dev: true }).state();
    const l = screen(state);
    const rows: Any[] = [];
    for (const g of state.settings.catalog) { rows.push(...g.rows); }
    // W11: the project's own rows are on Project Settings, not inside PC Settings' fold; checked there.
    const mine = projectScreen(state);
    for (const row of state.settings.project.rows) {
      assert.ok(rowNode(mine, row.id), `${row.id}: on Project Settings`);
    }
    assert.ok(rows.length > 40, `the fixture catalog is the whole catalog (${rows.length} rows)`);
    const missing: string[] = [];
    for (const row of rows) {
      const node = rowNode(l, row.id);
      if (!node || !insideFold(node)) { missing.push(row.id); }
      // The explanation stays reachable on the same row (the Explain toggle opens it).
      else if (!node.textContent.includes(plainTargets(row.about))) { missing.push(`${row.id} (explanation)`); }
    }
    assert.deepEqual(missing, []);
  });

  it("every closed section says what is inside it on its header", () => {
    const l = screen(healthy());
    const sections = l.root.findAll((e) => e.tagName === "details" && !!e.getAttribute("data-section"));
    assert.ok(sections.length >= 10);
    const bare: string[] = [];
    for (const section of sections) {
      const note = section.findAll((e) => e.className.includes("kit-fold-note"))[0];
      if (!note || !note.textContent.trim()) { bare.push(section.getAttribute("data-section") as string); }
    }
    assert.deepEqual(bare, []);
  });

  it("jargon is shown in plain words and the tool's own name stays in an info tooltip and in the search", () => {
    const l = screen(rig({ project: MY_APP }).state());
    const row = rowNode(l, "B16");
    const label = row.findAll((e) => e.className.includes("set-setting-label"))[0];
    assert.equal(label.textContent, "Saved translations folder");
    const tip = row.findAll((e) => e.className.includes("set-tip"))[0];
    assert.ok(tip, "an info icon stands beside the renamed label");
    assert.match(tip.getAttribute("title") as string, /Also called "Translation memory folder"\. Translations the tool already made/);
    assert.equal(tip.getAttribute("aria-label"), tip.getAttribute("title"));
    // The old name still finds the row.
    const search = l.root.findAll((e) => e.tagName === "input" && e.getAttribute("type") === "search")[0];
    search.value = "translation memory";
    search.fire("input");
    assert.equal(row.hidden, false);
    // The group that holds it keeps its explanation, with no lost word.
    assert.ok(l.root.textContent.includes("translation memory"));
  });

  it("sections sit under plain task headings, in the headings' order, and none is left without one", () => {
    const l = screen(healthy());
    const appwide = l.root.findAll((e) => e.getAttribute("data-fold") === "settings.appwide")[0];
    const flow = appwide.findAll((e) => e.className.includes("set-bucket") && !e.className.includes("-title") && !e.className.includes("-about")
      || (e.tagName === "details" && !!e.getAttribute("data-section")));
    // Track the heading each section follows.
    let heading = "";
    const under: Record<string, string> = {};
    for (const node of flow) {
      if (node.className.includes("set-bucket")) { heading = node.getAttribute("data-bucket") as string; }
      else { under[node.getAttribute("data-section") as string] = heading; }
    }
    assert.equal(under.languages, "translating");
    assert.equal(under.notifications, "notices");
    assert.equal(under.folders, "files");
    assert.equal(under.assistants, "assistants");
    assert.equal(under.setup, "pc");
    assert.deepEqual(Object.keys(under).filter((id) => !under[id]), []);
    const titles = appwide.findAll((e) => e.className.includes("set-bucket-title")).map((e) => e.textContent);
    assert.ok(titles.includes("Translating") && titles.includes("AI assistants"), titles.join(", "));
  });

  it("the new strings follow the screen's wording rules: short sentences, no first person", () => {
    const strings = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", "settings.en.json"), "utf8"));
    for (const [key, value] of Object.entries(strings as Record<string, string>)) {
      if (!/^settings\.(inside|bucket|plain)\./.test(key)) { continue; }
      assert.ok(value.split(/\s+/).length <= 20, key);
      assert.doesNotMatch(value, /\b(I|we|our|my)\b/i, key);
    }
  });
});

describe("settings screen: backups card", () => {
  it("draws the button, runs the clean-up on a click, and shows the verdict and the file left in place", async () => {
    const doc = {
      schema: "backups.v1", kept: 5, removed: 2, freed_bytes: 3_000_000, skipped: [{ run: "r", path: "D:\\x\\locked.txt", reason: "in use" }],
      projects: []
    };
    const r = rig({ outcome: { json: doc } });
    const before = screen(r.state());
    assert.equal(before.buttons("Clean Up Old Backups").length, 1, "the button sits in the Backups row");
    // The click goes to the extension as the op the controller handles.
    before.press(before.buttons("Clean Up Old Backups")[0]);
    assert.ok(before.posted.some((m: Any) => JSON.stringify(m).includes("cleanBackups")), "the click is sent, never silent");
    await r.op("cleanBackups");
    const after = screen(r.state());
    const text = after.root.textContent;
    assert.ok(text.includes("Kept 5 backups of all types, removed 2, freed 3.0 MB."), "the verdict stays on screen");
    assert.ok(text.includes("Left in place: D:\\x\\locked.txt (in use)"), "a locked file is named with what to do");
  });
});
