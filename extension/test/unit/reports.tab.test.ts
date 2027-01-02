/*
 * Audit > Reports: the controller (release readiness, export, commit check, README table) with a fake
 * context, and the screen script in the fake DOM with the screenshot fixtures of every state.
 *
 * Isolation (repo rule 2): no process or browser is started and no project is read; the runs and the
 * opener are fakes, and only repository fixtures are read.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind, CheckResult, ProjectCheck, ReportsData } from "../../src/checks/types";
import { inventoryEntry } from "../../src/inventory";
import { RunOutcome, RunRequest } from "../../src/screens/runService";
import { ConfirmRequest, TabContext } from "../../src/screens/tab";
import { CONTROLS, ReportsView, browserCommand, makeController } from "../../src/screens/tabs/reports";
import { gateOptionsOf, setGateOptions } from "../../src/screens/tabs/gateOptions";
import { INCLUDE_FLAGS, IncludeFiles, JOBS_NOTE, includeDocument, stamp } from "../../src/screens/tabs/reportsInclude";
import { blueButtons, FakeElement, FakeWindow, runScripts, openMore } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";

const SCREENS = path.join(FIXTURES, "screens");
const PROJECT = path.resolve("my_app");
const TOOL_REPORTS = path.resolve("tool", "reports");
const AT = "2026-11-29T14:03:11.000Z";

/** A contract fixture, fresh each call. */
const fixture = <T>(name: string): T => JSON.parse(fs.readFileSync(path.join(SCREENS, `${name}.json`), "utf8")) as T;

/** A passed check result. */
const ok = <T>(kind: CheckKind, data: T): CheckResult<T> => ({ kind, at: AT, ok: true, data, lastGood: null });

/** The project check of a fixture, with the audit file a real check names. */
const projectCheck = (name = "ok"): ProjectCheck =>
  ({ ...fixture<ProjectCheck>(`project-check.${name}`), audit_file: path.resolve("data", "audit.json") });

/** Reports data with one web report and one run log, the commit check off and the table out of date. */
function reportsData(over: Partial<ReportsData> = {}): ReportsData {
  return {
    folder: path.join(PROJECT, "reports"), toolReports: TOOL_REPORTS, total: 2,
    files: [
      { name: "report.html", path: path.join(PROJECT, "reports", "report.html"), type: "web", at: AT, outcome: null, label: null },
      { name: "20261129_140311_saropa_translate.log", path: path.join(PROJECT, "reports", "20261129_140311_saropa_translate.log"),
        type: "log", at: AT, outcome: "done", label: "Writing the report" },
    ],
    guard: fixture("guard.absent"), guardChange: fixture("guard.preview"), readme: fixture("coverage-readme.preview"),
    gate: { schema: "catalog-check.v1", ok: true, checked: 3, counts: { failing: 0, missing: 0, orphans: 0, repeated: 0, settings: 0 } },
    gateOptions: { everyProblem: false, missing: false, orphans: false }, ...over,
  };
}

/** A fake context that records runs, confirmations and rechecks. */
function rig(checks: Partial<Record<CheckKind, CheckResult>> = {}, outcomes: Partial<RunOutcome>[] = []) {
  const results: Partial<Record<CheckKind, CheckResult>> = {
    project: ok("project", projectCheck()), reports: ok("reports", reportsData()), ...checks,
  };
  const runs: Omit<RunRequest, "tab" | "click">[] = [];
  const asked: ConfirmRequest[] = [];
  const rechecks: CheckKind[] = [];
  const opened: string[] = [];
  let data: unknown = null;
  const ctx = {
    t, tab: "reports" as const, project: { name: "my_app", folder: PROJECT }, dev: false, translation: true,
    option: () => false,
    check: <T>(kind: CheckKind) => (results[kind] as CheckResult<T> | undefined) || null,
    requestCheck: (kind: CheckKind) => { rechecks.push(kind); },
    run: (request: Omit<RunRequest, "tab" | "click">) => {
      runs.push(request);
      return Promise.resolve({ ok: true, code: 0, reason: "exit", json: null, log: null, summary: "Finished.", ...outcomes.shift() } as RunOutcome);
    },
    askConfirm: (request: ConfirmRequest) => { asked.push(request); return `c${asked.length}`; },
    confirmData: () => data,
    clicked: false,
    ref: (file: string) => `ref:${path.basename(file)}`,
    refresh: () => undefined,
    memory: {} as Record<string, unknown>,
    // One-click tokens as the host issues them: the newest data per key, redeemed by clickOneClick.
    oneClick: (key: string, value: unknown) => { oneClicks[key] = value; return `tok:${key}`; },
  };
  const oneClicks: Record<string, unknown> = {};
  // The optional pages are written through this fake, so no test touches the disk.
  const written: { kind: string; doc: unknown }[] = [];
  let cleaned = 0;
  const files: IncludeFiles = { write: (kind, doc) => { written.push({ kind, doc }); return `tmp/${kind}.json`; },
    clean: () => { cleaned++; } };
  const controller = makeController(async (file) => { opened.push(file); }, files);
  return {
    ctx: ctx as unknown as TabContext, runs, asked, rechecks, opened, controller, results, written, cleaned: () => cleaned,
    view: () => controller.state(ctx as unknown as TabContext) as ReportsView,
    op: (op: string, args: unknown = null) => controller.handle(op, args, ctx as unknown as TabContext),
    /** The click on the bar of the newest question. */
    click: async () => {
      data = asked[asked.length - 1].data;
      await controller.confirm!(`c${asked.length}`, ctx as unknown as TabContext);
      data = null;
    },
    /** The click on a one-click button (Undo): its token's data comes back as a clicked confirm, as the host does. */
    clickOneClick: async (key: string) => {
      data = oneClicks[key];
      ctx.clicked = true;
      try {
        await controller.confirm!(`tok:${key}`, ctx as unknown as TabContext);
      } finally {
        data = null;
        ctx.clicked = false;
      }
    },
  };
}

describe("reports: view model", () => {
  // Two failure cards on one tab: each Start Ollama needs its own run slot and token, or both report in one card.
  it("gives each failure card its own Start Ollama slot", () => {
    const down = (kind: CheckKind): CheckResult => ({ kind, at: AT, ok: false, data: null, lastGood: null,
      error: { line: "The check stopped.", cause: { code: "ollama_not_running", facts: {} } } });
    const r = rig({ project: down("project"), reports: down("reports") });
    (r.ctx as { oneClick?: (key: string) => string }).oneClick = (key) => `tok:${key}`;
    const view = r.view();
    assert.deepEqual([view.release.cause?.action?.slot, view.files.cause?.action?.slot], ["cause:release", "cause:files"]);
    assert.notEqual(view.release.cause?.action?.token, view.files.cause?.action?.token);
  });

  it("lists the blockers of a release, and says ready when there are none", () => {
    const blocked = rig().view();
    assert.equal(blocked.release.state, "blocked");
    assert.ok(blocked.release.blockers.length > 0);
    assert.equal(blocked.export.ready, true);
    assert.equal(blocked.export.format, "html");
    const clean = rig({ project: ok("project", projectCheck("clean")) }).view();
    assert.equal(clean.release.state, "ready");
    assert.deepEqual(clean.release.blockers, []);
  });

  it("never reads a failed project check as clean, and keeps the last good readiness", () => {
    const good = projectCheck("clean");
    const view = rig({ project: { kind: "project", at: AT, ok: false, data: null, lastGood: { at: AT, data: good },
      error: { line: "The check stopped.", log: path.resolve("x.log") } } }).view();
    assert.equal(view.release.state, "failed");
    assert.equal(view.release.logRef, "ref:x.log");
    assert.equal(view.release.lastGood?.state, "ready");
    const failed = rig({ project: ok("project", projectCheck("failed")) }).view();
    assert.equal(failed.release.state, "failed");
    assert.equal(failed.export.ready, false);
  });

  it("keeps each part's own answer when another part has none", () => {
    const view = rig({ reports: ok("reports", reportsData({ readme: null })) }).view();
    assert.equal(view.readme.state, "unknown");
    assert.equal(view.gate.state, "ok");
    assert.equal(view.release.state, "blocked");
    assert.equal(view.files.rows.length, 2);
    // Only editor-opened files get a token; the web report opens by name.
    assert.equal(view.files.rows[0].ref, null);
    assert.ok(view.files.rows[1].ref);
  });

  it("is loading before the first check and unavailable without a folder", () => {
    const none = rig({ project: undefined, reports: undefined }).view();
    assert.equal(none.release.state, "loading");
    assert.equal(none.files.state, "loading");
    const r = rig();
    (r.ctx as { project: unknown }).project = null;
    assert.equal(r.view().status, "unavailable");
    assert.equal(r.view().prereq, "no_folder");
  });

  it("every control names an inventory row", () => {
    for (const control of CONTROLS) {
      assert.ok(inventoryEntry(control.fn), control.fn);
    }
  });
});

describe("reports: export and browser", () => {
  it("writes this project's check into its reports folder in the chosen format", async () => {
    const r = rig();
    await r.op("export", { format: "csv" });
    assert.deepEqual(r.runs[0].args, ["report", "--audit", path.resolve("data", "audit.json"), "--projects", "my_app",
      "--format", "csv", "--out", path.join(PROJECT, "reports")]);
    assert.ok(!r.runs[0].ownerGo);
    assert.equal(r.view().export.note?.code, "saved");
    assert.equal(r.view().export.format, "csv");
    assert.deepEqual(r.rechecks, ["reports"]);
  });

  // R-P12: a report that shows fewer warnings than the Problems chip says how many it leaves out.
  it("names the warnings the written report leaves out, and says nothing when none are", async () => {
    const left = rig({ project: ok("project", { ...projectCheck(), report_left_out: [{ kind: "old_check_warnings", texts: 70 }] }) });
    await left.op("export");
    assert.equal(left.view().export.note?.leftOut, 70);
    const none = rig();
    await none.op("export");
    assert.equal(none.view().export.note?.leftOut, undefined);
  });

  it("shows a refused start and a failed run, and ignores an unknown format", async () => {
    const r = rig({}, [{ ok: false, reason: "busy", summary: "Another run is under way." }, { ok: false, code: 1 }]);
    await r.op("export", { format: "exe" });
    assert.equal(r.runs[0].args[6], "html");
    assert.deepEqual(r.view().export.note, { code: "refused", text: "Another run is under way." });
    await r.op("export");
    assert.equal(r.view().export.note?.code, "failed");
  });

  it("keeps a failed run's log reachable on its note, so the card can offer Open Log", async () => {
    const r = rig({}, [{ ok: false, code: 1, log: path.join(PROJECT, "run.log") }]);
    await r.op("export");
    assert.deepEqual(r.view().export.note, { code: "failed", logRef: "ref:run.log" });
  });

  it("opens only a listed report, never a path from the screen", async () => {
    const r = rig();
    await r.op("browse", { id: "report.html" });
    assert.deepEqual(r.opened, [path.join(PROJECT, "reports", "report.html")]);
    await r.op("browse", { id: path.resolve("secret.html") });
    // The all-projects report is for everyone now (gap 18): it opens from the tool's folder, never from a path sent.
    await r.op("browse", { id: "all" });
    assert.deepEqual(r.opened.at(-1), path.join(TOOL_REPORTS, "report.html"));
    assert.equal(r.opened.length, 2);
  });

  it("uses an opener without a shell on every system", () => {
    assert.deepEqual(browserCommand("a b.html", "win32"), ["rundll32", ["url.dll,FileProtocolHandler", "a b.html"]]);
    assert.deepEqual(browserCommand("a.html", "darwin"), ["open", ["a.html"]]);
    assert.deepEqual(browserCommand("a.html", "linux"), ["xdg-open", ["a.html"]]);
  });

  it("writes no all-projects report from an older check when the check chose no project", async () => {
    // Exit 0 with the tool's notice: no check file was written, so a report would read the one before it.
    const cause = { code: "none_included", line: "Nothing was checked.", fix: "Set one to On." };
    const r = rig({}, [{ ok: true, code: 0, cause }]);
    await r.op("exportAll");
    assert.deepEqual(r.runs.map((x) => x.args[0]), ["scan"]);
    assert.equal(r.view().export.allNote, null);
  });

  it("writes the all-projects report for everyone, into the tool's folder", async () => {
    const r = rig();
    assert.equal(r.view().export.dev, true);
    await r.op("exportAll");
    assert.deepEqual(r.runs[0].args, ["scan"]);
    assert.deepEqual(r.runs[1].args, ["report", "--projects", "all", "--format", "html", "--out", TOOL_REPORTS]);
    await r.op("browse", { id: "all" });
    assert.deepEqual(r.opened, [path.join(TOOL_REPORTS, "report.html")]);
  });
});

describe("reports: writes into the project ask first", () => {
  // The commit check moved to Translate > Finish (UI plan 9.1): its ops do nothing here (finish.controller.test.ts).
  it("no longer offers the commit check", async () => {
    const r = rig();
    await r.op("guardInstall");
    assert.equal(r.asked.length, 0);
    assert.equal(r.runs.length, 0);
    assert.ok(!CONTROLS.some((c) => c.fn.startsWith("guard.") || c.fn === "catalog_check.staged"));
  });

  it("asks nothing when the tool would refuse, and shows the reasons before any click", async () => {
    const r = rig({ reports: ok("reports", reportsData({ readme: fixture("coverage-readme.refused") })) });
    await r.op("readme");
    assert.equal(r.asked.length, 0);
    assert.equal(r.view().readme.state, "refused");
  });

  // Plan 6b: the README write keeps a backup and offers Undo, so it runs on its click with no question.
  it("writes the README table on its click and reports a refusal in the card", async () => {
    const r = rig({}, [{ ok: false, code: 1, json: fixture("coverage-readme.refused") }]);
    await r.op("readme");
    assert.equal(r.asked.length, 0);
    assert.deepEqual(r.runs[0].args, ["coverage_report", "--readme", "--project", PROJECT, "--json"]);
    assert.equal(r.view().readme.note?.code, "refused");
    // A refused write kept nothing, so there is nothing to undo.
    assert.equal(r.view().readme.undo, null);
  });

  it("offers Undo of the README write in its card; Undo restores that run by the project's name", async () => {
    const written = { ...(fixture("coverage-readme.preview") as object), written: true, refused: [], backup_run: "readme-r1" };
    const r = rig({}, [{ json: written }, { json: { schema: "restore.v1", kind: "files", restored: 1, refused_reason: null, summary: "Undone." } }]);
    await r.op("readme");
    assert.equal(r.view().readme.note?.code, "written");
    const undo = r.view().readme.undo!;
    assert.deepEqual([undo.text, undo.token], ["The old README is kept as a backup.", "tok:undo:readme"]);
    assert.equal(r.controller.anchor!("oneClick", "undo:readme", r.ctx), "readme");
    await r.clickOneClick("undo:readme");
    assert.deepEqual(r.runs[1].args, ["restore", "my_app", "--run", "readme-r1", "--apply", "--json"]);
    // Undone: the "written" line no longer holds; the Undo result says what happened.
    assert.equal(r.view().readme.note, null);
    assert.deepEqual(r.view().readme.undo, { text: "Undone: the README is back as it was before the table was written.", tone: "ok", token: null });
  });
});

// ---- the screen script ---------------------------------------------------------------

/** Load screens.html's scripts, open Audit at Reports and send one view model. */
function screen(state: unknown) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const root = doc.createElement("div");
  root.setAttribute("id", "screen");
  doc.body.appendChild(root);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  win.advance(0);
  const strings = Object.assign({}, ...["kit", "reports"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  const send = (m: Record<string, unknown>) => win.emit("message", JSON.parse(JSON.stringify(m)));
  send({ type: "init", section: "audit", active: "reports", dev: false, features: {}, strings,
    tabs: [{ id: "issues", label: "Issues", count: null }, { id: "reports", label: "Reports", count: null }],
    frame: { project: { name: "my_app", folder: PROJECT }, checkedAt: AT, rechecking: null, run: null, tabs: [] } });
  send({ type: "tab", tab: "reports", state, version: 1 });
  win.advance(0);
  /** Buttons under no hidden element. */
  const buttons = () => root.findAll((n) => n.tagName === "button").filter((n) => {
    for (let at: FakeElement | null = n; at; at = at.parentNode) {
      if (at.hidden) { return false; }
    }
    return true;
  });
  return { win, root, posted, buttons, send, primaries: () => blueButtons(root),
    button: (label: string) => buttons().find((b) => b.textContent === label)
      // Not on the page: it can be in a part the screen's menu opens.
      || (openMore(root) ? buttons().find((b) => b.textContent === label) : undefined) };
}

const STATES = ["not-checked", "rechecking", "running", "ready", "blocked", "failed", "unavailable", "empty",
  "refused"];

// W9: Check Every Project moved here from Overview's developer part (UX redesign section 8).
describe("reports: Check Every Project (card for everyone)", () => {
  it("runs the scan without developer functions and keeps its outcome line in its own memory part", async () => {
    const r = rig();
    assert.equal(r.view().checkAll.dev, true);
    await r.op("checkAll");
    assert.deepEqual(r.runs.at(-1)!.args, ["scan"]);
    assert.equal(r.view().checkAll.result?.line, "Every project was checked.");
    // The line's close icon (target "dev") clears it; this tab's own notes are left alone.
    await r.op("dismiss", { target: "dev" });
    assert.equal(r.view().checkAll.result, null);
    assert.equal(r.ctx.memory.exportNote, undefined);
  });

  it("draws the card for everyone; its button sends checkAll and its line shows the outcome", () => {
    const base = rig().view();
    const user = screen({ ...base, confirm: null });
    assert.ok(user.button("Check Every Project"));
    const dev = screen({ ...base, confirm: null, checkAll: { dev: true, result: { level: "attention", line: "Nothing was checked." } } });
    dev.button("Check Every Project")!.click();
    assert.deepEqual(dev.posted.at(-1), { type: "op", tab: "reports", op: "checkAll", args: null });
    assert.ok(dev.root.textContent.includes("Nothing was checked."));
  });
});

describe("reports: screen", () => {
  it("draws every screenshot state with at most one primary button and no missing string", () => {
    for (const state of STATES) {
      const doc = JSON.parse(fs.readFileSync(path.join(SCREENS, "reports-tab", state, "tabs", "reports.json"), "utf8"));
      const s = screen(doc);
      assert.ok(s.primaries().length <= 1, `${state}: ${s.primaries().length} primary buttons`);
      assert.ok(!/reports\.[a-z_]+\./.test(s.root.textContent), `${state}: a string key is shown`);
      assert.deepEqual(s.win.warnings, [], state);
      // The fixture has the shape the controller makes today.
      const live = rig().view() as unknown as Record<string, unknown>;
      assert.deepEqual(Object.keys(doc).filter((k) => k !== "confirm").sort(), Object.keys(live).sort(), state);
    }
  });

  // W10 (UX redesign 7.5): a step that only opens another tab is a text link; Export Report keeps the blue button.
  it("draws the blocked release's fix as a link to Problems, with Export Report the primary", () => {
    const s = screen({ ...rig().view(), confirm: null });
    assert.deepEqual(s.primaries().map((x) => x.textContent), ["Export Report"]);
    const fix = s.buttons().find((b) => /^Fix \d+ Texts? in Problems$/.test(b.textContent))!;
    assert.ok(fix.classList.contains("btn-link"));
    fix.click();
    s.button("Export Report")!.click();
    assert.equal(s.button("Check Before Every Commit"), undefined, "the commit check is on Finish now");
    s.button("Update README Progress Table")!.click();
    const sent = s.posted.filter((m) => m.type === "op").map((m) => m.op);
    assert.deepEqual(sent, ["fix", "export", "readme"]);
    const clean = screen({ ...rig({ project: ok("project", projectCheck("clean")) }).view(), confirm: null });
    assert.deepEqual(clean.primaries().map((x) => x.textContent), ["Export Report"]);
  });

  it("opens Problems for broken texts and checks again after a failure", async () => {
    const r = rig();
    const went: unknown[] = [];
    (r.ctx as { open?: (tab: string, focus?: unknown) => void }).open = (tab, focus) => { went.push([tab, focus]); };
    await r.op("fix");
    assert.deepEqual(went, [["problems", { severity: "broken" }]]);
    await r.op("recheck");
    assert.deepEqual(r.rechecks, ["project"]);
  });

  // Style guide 7.11: no warning without its fix in the same card.
  it("recheckReports asks for a new reports check", async () => {
    const r = rig();
    await r.op("recheckReports");
    assert.deepEqual(r.rechecks, ["reports"]);
  });

  it("every unreadable part carries Check Again, and the blocked rule check carries Open Problems", () => {
    const base = { ...rig().view(), confirm: null } as unknown as Record<string, unknown> & ReportsView;
    const unreadable = screen({ ...base,
      readme: { ...base.readme, state: "unknown" }, gate: { ...base.gate, state: "unknown", result: null },
      files: { ...base.files, state: "failed", error: "x", log: null, logRef: null } });
    // Three parts (README table, release rules, past reports) each draw their own button.
    openMore(unreadable.root);
    assert.equal(unreadable.buttons().filter((b) => b.textContent === "Check Again").length, 3);
    unreadable.button("Check Again")!.click();
    assert.ok(unreadable.posted.some((m) => m.op === "recheckReports"));
    const blocked = screen({ ...base, gate: { ...base.gate, state: "blocked" } });
    blocked.button("Open Problems")!.click();
    assert.deepEqual(blocked.posted.find((m) => m.type === "switchTab"), { type: "switchTab", tab: "problems" });
  });

  it("a blocked release with no rows offers Check Again, and a failed note without a log says to try again", () => {
    const base = { ...rig().view(), confirm: null } as unknown as Record<string, unknown> & ReportsView;
    const empty = screen({ ...base, release: { ...base.release, state: "blocked", blockers: [] } });
    assert.deepEqual(empty.primaries().map((b) => b.textContent), ["Check Again"]);
    const failed = screen({ ...base, readme: { ...base.readme, note: { code: "failed" } },
      export: { ...base.export, note: { code: "gone" } } });
    assert.ok(failed.root.textContent.includes("Click the button above to try again."));
    // A vanished report is neutral info with a plain next step, not a warning.
    assert.ok(failed.root.textContent.includes("Export a new one."));
  });

  // Plan 6b: Update README Progress Table writes on its click (backup and Undo), so its button sends the op
  // itself and no confirm bar stands between; the Undo line is drawn in the same card.
  it("Update README Progress Table sends its op at once; the card draws the Undo line", () => {
    const base = rig().view();
    const s = screen({ ...base, confirm: null });
    s.button("Update README Progress Table")!.click();
    assert.deepEqual(s.posted.find((m) => m.type === "op" && m.op === "readme"), { type: "op", tab: "reports", op: "readme", args: null });
    const undone = screen({ ...base, confirm: null, readme: { ...base.readme, undo: { text: "The old README is kept as a backup.", tone: "neutral", token: "tok:undo:readme" } } });
    assert.ok(undone.root.textContent.includes("The old README is kept as a backup."));
    assert.ok(undone.button("Undo"));
  });

  // Owner UI rules: the log and the fix are inside the card that owns them, never "the bar above".
  it("a failed note carries Open Log inside its card and no sentence about a bar above", () => {
    const base = rig().view();
    const s = screen({ ...base, confirm: null, export: { ...base.export, note: { code: "failed", logRef: "ref-log" } } });
    assert.doesNotMatch(s.root.textContent, /bar above/);
    assert.match(s.root.textContent, /The report was not written\./);
    s.button("Open Log")!.click();
    assert.deepEqual(s.posted[s.posted.length - 1], { type: "openRef", ref: "ref-log" });
  });

  it("a refusal for missing approval offers Allow Changes inline, with the click as a one-click token", () => {
    const doc = JSON.parse(fs.readFileSync(path.join(SCREENS, "reports-tab", "refused", "tabs", "reports.json"), "utf8"));
    // The README part is a closed fold, so the lookup ignores hidden ancestors.
    const find = (s: ReturnType<typeof screen>) => s.root.findAll((n) => n.tagName === "button" && n.textContent === "Allow Changes")[0];
    const none = screen(doc);
    assert.doesNotMatch(none.root.textContent, /Open Review/);
    // One warning per fact: the approval line says it, so the tool's own "not approved" reason is left out.
    assert.doesNotMatch(none.root.textContent, /Writing into this project is not approved yet/);
    assert.ok(none.root.textContent.includes("Add a README.md to the project, then check again."));
    find(none).click();
    assert.equal(none.posted[none.posted.length - 1].op, "approveProject");
    const token = screen({ ...doc, approvalSwitch: { allowed: false, token: "t1" } });
    find(token).click();
    assert.deepEqual(token.posted[token.posted.length - 1], { type: "confirm", tab: "reports", confirmId: "t1" });
  });
});

describe("reports: handover walk fixes", () => {
  const base = () => ({ ...rig().view(), confirm: null }) as unknown as Record<string, unknown> & ReportsView;

  it("shows the new README table in a closed part beside Update while it is out of date", () => {
    const s = screen(base());
    assert.ok(s.root.textContent.includes("New table"));
    assert.deepEqual(s.root.findAll((n) => n.classList.contains("reports-preview")).map((n) => n.textContent), [base().readme.after]);
  });

  it("says a protected folder neutrally, with no Check Again and no approval button", () => {
    const v = base();
    const s = screen({ ...v, readme: { ...v.readme, state: "refused",
      refused: [{ reason_key: "coverage.refused.protected", reason: "This folder is protected from changes." }] } });
    assert.ok(s.root.textContent.includes("This folder is protected from changes."));
    assert.equal(s.buttons().filter((b) => b.textContent === "Check Again").length, 0);
    assert.equal(s.root.findAll((n) => n.tagName === "button" && n.textContent === "Allow Changes").length, 0);
  });

  it("counts the blockers in the headline, and a block with no rows says how to list them", () => {
    const v = base();
    const total = v.release.blockers.reduce((n, b) => n + b.count, 0);
    assert.ok(screen(v).root.textContent.includes(`${total} texts block a release`));
    const none = screen({ ...v, release: { ...v.release, blockers: [] } });
    assert.ok(none.root.textContent.includes("Check again to list what blocks it."));
  });

  it("each blocker opens exactly the texts it counts on Problems", () => {
    const v = base();
    const s = screen(v);
    const rows = [...projectCheck().problems, ...(projectCheck().unused || [])] as { kind: string; severity: string }[];
    const list = s.root.findAll((e) => e.classList.contains("reports-list"))[0];
    const links = list.findAll((e) => e.tagName === "button");
    assert.equal(links.length, v.release.blockers.length);
    links.forEach((link, i) => {
      link.click();
      const [tab, filter] = s.posted.at(-1)!.args as [string, { kind: string; severity: string }];
      assert.deepEqual([tab, filter.kind], ["problems", v.release.blockers[i].kind]);
      // A warning of the same kind never blocks a release, so the filter names the severity as well.
      assert.ok(["broken", "missing", "unused"].includes(filter.severity));
      const shown = rows.filter((r) => r.kind === filter.kind && r.severity === filter.severity).length;
      if (filter.severity === "broken") { assert.equal(shown, v.release.blockers[i].count, filter.kind); }
    });
  });

  it("only English offers Choose Languages, which opens Setup > Languages", () => {
    const v = base();
    const s = screen({ ...v, release: { ...v.release, state: "only_english", blockers: [] } });
    s.button("Choose Languages")!.click();
    assert.deepEqual(s.posted.find((m) => m.type === "command"),
      { type: "command", command: "saropaTranslate.openScreen", args: ["languages", { section: "languages" }] });
  });

  it("says why Export is off with no files, and that a failed check exports the last good one", () => {
    const v = base();
    const none = screen({ ...v, release: { ...v.release, state: "no_files", blockers: [] }, export: { ...v.export, ready: false } });
    assert.ok(none.root.textContent.includes("There are no translation files to report on."));
    const failed = screen({ ...v, release: { ...v.release, state: "failed", blockers: [], logRef: null } });
    assert.ok(failed.root.textContent.includes("Exports the last good check."));
    assert.ok(failed.root.textContent.includes("Fix the cause, then check again."));
  });

  it("lists old runs neutrally and never says a failed check twice", () => {
    const v = base();
    const row = (outcome: "failed" | "check_failed") => ({ id: outcome, name: outcome, type: "log" as const, at: AT, outcome, label: null, ref: "r" });
    const s = screen({ ...v, files: { ...v.files, rows: [row("failed"), row("check_failed")], total: 2 } });
    const rows = s.root.findAll((n) => n.tagName === "li" && n.textContent.includes("A check that did not finish"));
    assert.equal(rows.length, 1);
    assert.ok(!rows[0].textContent.includes("Failed"));
    assert.equal(s.root.findAll((n) => n.classList.contains("level-problem") && n.tagName === "details").length, 0);
  });

  it("names report languages and gives the developer buttons their own labels", () => {
    const v = base();
    const s = screen({ ...v, export: { ...v.export, pageLanguages: ["de"], dev: true, allNote: { code: "saved", browse: true } } });
    assert.ok(s.root.findAll((n) => n.tagName === "option" && n.textContent === "German").length === 1);
    assert.ok(s.button("Export All Projects Report"));
    assert.ok(s.button("Open All Projects Report"));
  });

  it("an Allow Changes op without a token asks for the check that brings the button", async () => {
    const r = rig();
    await r.op("approveProject");
    assert.deepEqual(r.rechecks, ["review"]);
  });

  it("waits for a gate result made under the ticked rules", async () => {
    setGateOptions(PROJECT, { everyProblem: false, missing: false, orphans: false });
    const r = rig();
    await r.op("gate", { option: "missing", on: true });
    assert.deepEqual([r.view().gate.state, r.view().gate.options.missing], ["loading", true]);
    r.results.reports = { kind: "reports", at: AT, ok: false, data: null, lastGood: { at: AT, data: reportsData() } };
    assert.equal(r.view().gate.state, "unknown");
    setGateOptions(PROJECT, { everyProblem: false, missing: false, orphans: false });
  });
});

/** The tool's settings with the languages it lists for its messages. */
const settingsWith = (choices: string[]): CheckResult => ok("settings", { view: { catalog: { rows: [
  { path: "ui_locale", choices }] } } });

describe("reports: what goes in the report (report --levels, --profile, --setup, --page-locale)", () => {
  /** What `levels list --format json` prints for one project. */
  const LEVELS = { counts: {}, strings: [{ resource: "lib/app_de.arb", key: "title", locale: "de", level: "translated",
    english: "Hello", value: "Hallo", source_changed: false }] };

  it("pins every optional flag and its control, and records --jobs as blocked", () => {
    assert.deepEqual(INCLUDE_FLAGS, { levels: "--levels", profile: "--profile", setup: "--setup" });
    assert.equal(JOBS_NOTE.flag, "--jobs");
    for (const fn of ["report.levels", "report.profile", "report.setup", "report.page_locale"]) {
      assert.ok(CONTROLS.some((c) => c.fn === fn), fn);
      assert.equal(inventoryEntry(fn)?.reach, "control", fn);
    }
    assert.equal(inventoryEntry("report.jobs")?.reach, "blocked");
  });

  it("exports with no extra flag when nothing is ticked", async () => {
    const r = rig();
    await r.op("export", { format: "html" });
    assert.equal(r.runs.length, 1);
    assert.ok(!r.runs[0].args.some((a) => a.startsWith("--levels") || a === "--page-locale"));
    assert.equal(r.cleaned(), 1);
  });

  it("makes each ticked page first, passes its file to report, and cleans the files afterwards", async () => {
    const r = rig({ settings: settingsWith(["en", "de"]) }, [
      { json: LEVELS }, { json: { schema: "profile.v1" } }, { json: [{ id: "python" }] }]);
    for (const part of ["levels", "profile", "setup"]) {
      await r.op("include", { part, on: true });
    }
    await r.op("pageLanguage", { language: "de" });
    assert.deepEqual(r.view().export.include, { levels: true, profile: true, setup: true });
    assert.equal(r.view().export.pageLanguage, "de");
    await r.op("export", { format: "html" });
    // Three read-only runs, then the report.
    assert.deepEqual(r.runs.map((x) => x.args[0]), ["levels", "pc_profile", "setup", "report"]);
    assert.deepEqual(r.runs[0].args, ["levels", "list", PROJECT, "--format", "json"]);
    assert.deepEqual(r.runs[1].args, ["pc_profile", "--show"]);
    assert.deepEqual(r.runs[2].args, ["setup", "check", "--json"]);
    const report = r.runs[3].args;
    assert.deepEqual(report.slice(report.indexOf("--levels")), ["--levels", "tmp/levels.json", "--profile", "tmp/profile.json",
      "--setup", "tmp/setup.json", "--page-locale", "de"]);
    // The levels file is levels.v1 with the project on each row and no text copied.
    const doc = r.written[0].doc as { schema: string; strings: Record<string, string>[] };
    assert.equal(doc.schema, "levels.v1");
    assert.deepEqual(Object.keys(doc.strings[0]).sort(), ["key", "level", "locale", "project", "resource"]);
    assert.equal(doc.strings[0].project, "my_app");
    assert.equal(r.cleaned(), 1);
  });

  // Adversarial review: Stop on a page's run ends the export quietly (not as a failed page).
  it("Stop on a page's run ends the export without a failure note", async () => {
    const r = rig({}, [{ ok: false, code: null, reason: "cancel", json: null }]);
    await r.op("include", { part: "profile", on: true });
    await r.op("export", { format: "html" });
    assert.deepEqual(r.runs.map((x) => x.args[0]), ["pc_profile"]);
    assert.equal(r.view().export.note, null);
    assert.equal(r.cleaned(), 1);
  });

  it("stops and names the page when one cannot be read, and writes no report", async () => {
    const r = rig({}, [{ ok: false, code: 2, json: null }]);
    await r.op("include", { part: "profile", on: true });
    await r.op("export", { format: "html" });
    assert.deepEqual(r.runs.map((x) => x.args[0]), ["pc_profile"]);
    assert.deepEqual(r.view().export.note, { code: "part_failed", part: "profile" });
    assert.equal(r.cleaned(), 1);
  });

  it("drops a page language the tool does not list, and an unknown page", async () => {
    const r = rig({ settings: settingsWith(["en"]) });
    await r.op("pageLanguage", { language: "xx; rm" });
    assert.equal(r.view().export.pageLanguage, null);
    await r.op("include", { part: "jobs", on: true });
    assert.deepEqual(r.view().export.include, { levels: false, profile: false, setup: false });
    assert.deepEqual(r.view().export.pageLanguages, ["en"]);
  });

  it("builds levels.v1 only from rows that have their identity, and the setup list only from a list", () => {
    const now = new Date("2026-12-01T10:00:00.123Z");
    assert.equal(stamp(now), "2026-12-01T10:00:00Z");
    assert.equal(includeDocument("levels", { strings: [{ resource: "a", key: "k", locale: "de" }] }, "p", now), null);
    assert.equal(includeDocument("levels", null, "p", now), null);
    assert.equal(includeDocument("setup", { not: "a list" }, "p", now), null);
    assert.deepEqual(includeDocument("setup", [1], "p", now), [1]);
    assert.equal(includeDocument("profile", [], "p", now), null);
  });
});

describe("reports: release check rules (catalog_check --fail-on any, --fail-on-missing, --fail-on-orphans)", () => {
  it("pins the three rule controls", () => {
    for (const fn of ["catalog_check.fail_on", "catalog_check.fail_on_missing", "catalog_check.fail_on_orphans"]) {
      assert.ok(CONTROLS.some((c) => c.fn === fn), fn);
      assert.equal(inventoryEntry(fn)?.reach, "control", fn);
    }
  });

  it("remembers a tick per project and asks the check again under the new rules", async () => {
    setGateOptions(PROJECT, { everyProblem: false, missing: false, orphans: false });
    const r = rig();
    await r.op("gate", { option: "missing", on: true });
    await r.op("gate", { option: "orphans", on: true });
    await r.op("gate", { option: "every", on: true });
    assert.deepEqual(gateOptionsOf(PROJECT), { everyProblem: true, missing: true, orphans: true });
    assert.deepEqual(r.rechecks, ["reports", "reports", "reports"]);
    // An unknown option changes nothing.
    await r.op("gate", { option: "force", on: true });
    assert.equal(r.rechecks.length, 3);
    setGateOptions(PROJECT, { everyProblem: false, missing: false, orphans: false });
  });

  it("says blocked with the counts, and unknown (not clean) when the check could not be read", () => {
    const blocked = rig({ reports: ok("reports", reportsData({ gate: { schema: "catalog-check.v1", ok: false, checked: 5,
      counts: { failing: 2, missing: 0, orphans: 1, repeated: 0, settings: 0 } } })) }).view().gate;
    assert.equal(blocked.state, "blocked");
    assert.equal(blocked.result?.counts.failing, 2);
    assert.equal(rig({ reports: ok("reports", reportsData({ gate: null })) }).view().gate.state, "unknown");
    assert.equal(rig().view().gate.state, "ok");
  });

  it("says how many serious project setting notes stop the release check, only when there are some", () => {
    // Findings surfacing item 5: a release stopped by settings notes alone must not read "0 translated wrongly" only.
    const view = (settings: number) => rig({ reports: ok("reports", reportsData({ gate: { schema: "catalog-check.v1", ok: false, checked: 5,
      counts: { failing: 0, missing: 0, orphans: 0, repeated: 0, settings } } })) }).view();
    assert.ok(screen({ ...view(2), confirm: null }).root.textContent.includes("2 serious project setting notes also stop it."));
    assert.ok(!screen({ ...view(0), confirm: null }).root.textContent.includes("project setting notes also stop it"));
  });

  it("draws the page ticks and the rule ticks", () => {
    const s = screen({ ...rig().view(), confirm: null });
    const boxes = s.root.findAll((n) => n.tagName === "input" && n.getAttribute("type") === "checkbox");
    // Three pages, then three rules.
    assert.equal(boxes.length, 6);
    assert.ok(s.root.textContent.includes("Release check rules"));
    assert.ok(s.root.textContent.includes("Passes the ticked rules"));
  });
});

describe("reports: README preview", () => {
  it("passes --preview with --readme in the check, so the table is shown before it is written (coverage_report --preview)", () => {
    assert.equal(inventoryEntry("coverage_report.preview")?.reach, "auto");
    const source = fs.readFileSync(path.join(__dirname, "..", "..", "..", "src", "checks", "kinds", "reports.ts"), "utf8");
    assert.match(source, /"coverage_report", "--readme", "--project", project, "--preview"/);
  });
});
