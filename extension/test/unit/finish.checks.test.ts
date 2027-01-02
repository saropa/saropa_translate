/*
 * Translate > Finish: Check Before Every Merge (guard.v1 --target merge, a control of the commit check's card) and
 * Project Checks (gates.v1, a closed fold). Controller (src/screens/tabs/mergeCheck.ts, gatesCheck.ts through
 * finish.ts) and screen (dashboard/js/screens/tabs/finish.js) in the fake DOM.
 *
 * Isolation (repo rule 2): fixtures only; runs are fakes that answer from the contract fixtures; no process starts
 * and nothing is written.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckKind } from "../../src/checks/types";
import { TabContext } from "../../src/screens/tab";
import { FinishView, controller } from "../../src/screens/tabs/finish";
import { mergeArgs } from "../../src/screens/tabs/mergeCheck";
import { FakeElement, FakeWindow, runScripts } from "./fakeDom";
import { DASHBOARD, FIXTURES, t } from "./helpers";

const FIX = path.join(FIXTURES, "screens");
const fixture = <T = Record<string, unknown>>(name: string): T => JSON.parse(fs.readFileSync(path.join(FIX, `${name}.json`), "utf8")) as T;
const FOLDER = path.resolve("merge_proj");

/** What a fake run is asked and what it answers (by the command's words). */
interface Ran { args: string[]; writesProject?: boolean; resultInTab?: boolean }

/** A Finish context over a reports result and a Review answer; runs answer from `answers` by their first words. */
function rig(opts: { reports?: Record<string, unknown>; approved?: boolean; answers?: Record<string, unknown>; ok?: boolean } = {}) {
  const asked: { text: string; action: string; data?: unknown; anchor?: string }[] = [];
  const runs: Ran[] = [];
  const requested: string[] = [];
  let data: unknown = null;
  const reports = { folder: "r", toolReports: null, files: [], total: 0, guard: fixture("guard.installed"), guardChange: null,
    publish: null, publishChange: null, merge: fixture("guard.merge.absent"), mergeChange: fixture("guard.merge.absent"),
    readme: null, gate: null, gateOptions: { everyProblem: false, missing: false, orphans: false }, ...(opts.reports || {}) };
  // The Review answer carries the write approval (allowed unless a test says otherwise).
  const review = { approval: { approved: opts.approved ?? true, name: "p" }, exportFolder: null, attention: { total: 0, items: [] } };
  const ctx = {
    t, tab: "finish", project: { name: "p", folder: FOLDER }, dev: false, translation: true, option: () => false,
    check: <T>(kind: CheckKind) => kind === "reports" ? { kind, at: "x", ok: true, data: reports as T, lastGood: null }
      : kind === "review" ? { kind, at: "x", ok: true, data: review as T, lastGood: null } : null,
    requestCheck: (kind: CheckKind) => { requested.push(kind); },
    run: async (request: Ran) => {
      runs.push(request);
      const word = request.args[0] === "gates" ? `gates ${request.args[2]}` : request.args[0];
      const json = opts.answers?.[word] ?? null;
      return { ok: opts.ok ?? true, code: 0, reason: "exit", json, log: json ? null : "bad.log", summary: "The run did not finish", message: "" };
    },
    askConfirm: (request: { text: string; action: string; data?: unknown }) => { asked.push(request); return "c" + asked.length; },
    confirmData: () => data, clicked: true, ref: (f: string) => "ref:" + f, refresh: () => undefined, memory: {},
    oneClick: (key: string) => "tok:" + key,
  } as unknown as TabContext;
  return { ctx, asked, runs, requested, state: () => controller.state(ctx) as FinishView,
    click: async () => { data = asked[asked.length - 1].data; await controller.confirm!("c1", ctx); data = null; } };
}

describe("finish: Check Before Every Merge (controller)", () => {
  it("reads off, asks in the commit check's card naming the hook file, then writes only after the confirm click", async () => {
    const r = rig();
    assert.equal(r.state().guard.merge.state, "absent");
    await controller.handle("mergeInstall", null, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.asked[0].action, "Add Merge Check");
    assert.equal(r.asked[0].anchor, "guard");
    assert.match(r.asked[0].text, /\.git\/hooks\/pre-merge-commit/);
    assert.equal(r.state().guard.merge.pending, "merge_install");
    await r.click();
    assert.deepEqual(r.runs[0].args, ["guard", FOLDER, "install", "--target", "merge", "--json"]);
    assert.deepEqual(r.runs[0].args, mergeArgs(FOLDER, "install"));
    assert.equal(r.runs[0].writesProject, true);
    assert.equal(r.state().guard.merge.note?.code, "installed");
    assert.equal(r.state().guard.merge.pending, null);
    assert.ok(r.requested.includes("reports"));
  });

  it("removes with its own question, and says the hook is the repository's", async () => {
    const r = rig({ reports: { merge: fixture("guard.merge.installed"), mergeChange: fixture("guard.merge.installed") } });
    assert.equal(r.state().guard.merge.state, "installed");
    await controller.handle("mergeRemove", null, r.ctx);
    assert.equal(r.asked[0].action, "Remove Merge Check");
    assert.match(r.asked[0].text, /every project in this repository/);
    await r.click();
    assert.deepEqual(r.runs[0].args, ["guard", FOLDER, "remove", "--target", "merge", "--json"]);
    assert.equal(r.state().guard.merge.note?.code, "removed");
  });

  it("no_commit_check is shown on the merge control and asks nothing (the screen carries Add Commit Check)", async () => {
    const r = rig({ reports: { merge: fixture("guard.merge.no-commit-check"), mergeChange: fixture("guard.merge.no-commit-check") } });
    const view = r.state().guard.merge;
    assert.equal(view.refused[0].reason_key, "guard.refused.no_commit_check");
    assert.equal(view.preview, null);
    await controller.handle("mergeInstall", null, r.ctx);
    assert.equal(r.asked.length, 0);
    assert.ok(r.requested.includes("reports"));
  });

  it("merge_uses_it refuses the commit check's removal in the commit check's view, and Remove Merge Check clears it", async () => {
    const r = rig({ reports: { guardChange: fixture("guard.merge-uses-it"), merge: fixture("guard.merge.installed"),
      mergeChange: fixture("guard.merge.installed") } });
    assert.equal(r.state().guard.refused[0].reason_key, "guard.refused.merge_uses_it");
    await controller.handle("mergeRemove", null, r.ctx);
    assert.equal(r.asked[0].action, "Remove Merge Check");
  });

  it("an older tool without the merge target reads as unknown, never as off, and its clicks are anchored to the commit card", () => {
    const r = rig({ reports: { merge: null, mergeChange: null } });
    assert.equal(r.state().guard.merge.state, "unknown");
    assert.equal(controller.anchor!("mergeInstall", null, {} as TabContext), "guard");
    assert.equal(controller.anchor!("mergeRemove", null, {} as TabContext), "guard");
  });

  it("one bar at a time: asking for the commit check closes the merge question", async () => {
    const r = rig({ reports: { guard: fixture("guard.absent"), guardChange: fixture("guard.preview") } });
    await controller.handle("mergeInstall", null, r.ctx);
    assert.equal(r.state().guard.merge.pending, "merge_install");
    await controller.handle("guardInstall", null, r.ctx);
    assert.equal(r.state().guard.merge.pending, null);
  });
});

describe("finish: Project Checks (controller)", () => {
  const failed = fixture("gates.run.failed");

  it("starts idle, runs read only with exactly the run arguments, and keeps the rows", async () => {
    const r = rig({ answers: { "gates run": failed }, ok: false });
    assert.equal(r.state().gates.state, "idle");
    assert.equal(r.state().gates.worst, null);
    await controller.handle("gatesRun", null, r.ctx);
    assert.deepEqual(r.runs[0].args, ["gates", FOLDER, "run", "--json"]);
    // A read: it declares no project write.
    assert.ok(!r.runs[0].writesProject);
    const view = r.state().gates;
    // A failed gate exits 1 but still prints the document: the rows are the answer.
    assert.equal(view.state, "done");
    assert.equal(view.worst, "failed");
    assert.deepEqual(view.gates.map((g) => [g.id, g.ok, g.fix?.kind]), [["literals", false, "action"], ["cdn_drift", false, "text"]]);
    assert.equal(view.gates[0].fix && view.gates[0].fix.kind === "action" ? view.gates[0].fix.label : "", "Accept Current Counts");
    assert.deepEqual(view.summary, { total: 2, ok: 0, failed: 2 });
    assert.equal(controller.anchor!("gatesRun", null, {} as TabContext), "gates");
  });

  it("a run with no document says what failed and offers its log", async () => {
    const r = rig({ answers: {}, ok: false });
    await controller.handle("gatesRun", null, r.ctx);
    const view = r.state().gates;
    assert.equal(view.state, "failed");
    assert.equal(view.note?.code, "failed");
    assert.equal(view.note?.logRef, "ref:bad.log");
  });

  it("accepting asks first naming the gate, writes by the gate id, then reads again", async () => {
    const r = rig({ answers: { "gates run": fixture("gates.run.ok"), "gates accept": fixture("gates.accept.ok") } });
    // The rows come from an earlier run.
    r.ctx.memory["gates.doc"] = failed;
    await controller.handle("gatesAccept", { gate: "literals" }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.asked[0].action, "Accept Current Counts");
    assert.equal(r.asked[0].anchor, "gates");
    await r.click();
    assert.deepEqual(r.runs[0].args, ["gates", FOLDER, "accept", "--gate", "literals", "--json"]);
    assert.equal(r.runs[0].writesProject, true);
    // The checks are read again so the verdict stands under the confirmation.
    assert.deepEqual(r.runs[1].args, ["gates", FOLDER, "run", "--json"]);
    const view = r.state().gates;
    assert.equal(view.worst, "ok");
    assert.equal(view.note?.code, "accepted");
    assert.equal(view.note?.file, ".saropa/translate/literal_baseline.json");
  });

  it("a gate with no fix action, or an unknown id, asks nothing", async () => {
    const r = rig({});
    r.ctx.memory["gates.doc"] = failed;
    await controller.handle("gatesAccept", { gate: "cdn_drift" }, r.ctx);
    await controller.handle("gatesAccept", { gate: "nope" }, r.ctx);
    assert.equal(r.asked.length, 0);
  });

  it("a refusal for the missing approval keeps Allow Changes as its fix; a read-only project's refusal is plain information", async () => {
    const r = rig({ answers: { "gates accept": fixture("gates.accept.refused") }, ok: false, approved: true });
    r.ctx.memory["gates.doc"] = failed;
    await controller.handle("gatesAccept", { gate: "literals" }, r.ctx);
    await r.click();
    assert.equal(r.state().gates.note?.code, "refused");
    assert.equal(r.state().gates.note?.notApproved, true);
    const p = rig({ answers: { "gates accept": fixture("gates.accept.protected") }, ok: false });
    p.ctx.memory["gates.doc"] = failed;
    await controller.handle("gatesAccept", { gate: "literals" }, p.ctx);
    await p.click();
    assert.equal(p.state().gates.note?.readOnly, true);
  });

  it("not approved: the fix button waits and the view carries the one-click Allow Changes under its own key", () => {
    const r = rig({ approved: false });
    r.ctx.memory["gates.doc"] = failed;
    const view = r.state().gates;
    assert.equal(view.needsApproval, true);
    assert.equal(view.approvalSwitch?.token, "tok:approval:gates");
    assert.equal(controller.anchor!("oneClick", "approval:gates", {} as TabContext), "gates");
    // The commit check keeps its own key, so the two tokens never share data.
    assert.equal(controller.anchor!("oneClick", "approval", {} as TabContext), "guard");
  });

  it("declares its two controls, so the inventory finds them on Finish", () => {
    assert.deepEqual(controller.controls.filter((c) => c.fn.startsWith("gates.")).map((c) => [c.fn, c.gate]),
      [["gates.run", "read"], ["gates.accept", "write"]]);
  });
});

/** The Finish screen booted with one state. */
function show(state: Record<string, unknown>) {
  const win = new FakeWindow();
  win.useFakeTimers();
  const doc = win.document;
  doc.documentElement.setAttribute("lang", "en");
  const screen = doc.createElement("div");
  screen.setAttribute("id", "screen");
  doc.body.appendChild(screen);
  const posted: Record<string, unknown>[] = [];
  win.acquireVsCodeApi = () => ({ postMessage: (m: unknown) => { posted.push(JSON.parse(JSON.stringify(m))); },
    getState: () => undefined, setState: () => undefined });
  const html = fs.readFileSync(path.join(DASHBOARD, "screens.html"), "utf8");
  runScripts(win, Array.from(html.matchAll(/<script src="([^"]+)"><\/script>/g)).map((m) => path.join(DASHBOARD, m[1])));
  const strings = Object.assign({}, ...["kit", "finish"].map((a) =>
    JSON.parse(fs.readFileSync(path.join(DASHBOARD, "strings", `${a}.en.json`), "utf8"))));
  win.advance(0);
  const send = (msg: unknown) => win.emit("message", JSON.parse(JSON.stringify(msg)));
  send({ type: "init", section: "run", tabs: [{ id: "finish", label: "Finish", count: null }], active: "finish",
    frame: { project: null, checkedAt: null, rechecking: null, run: null, tabs: [] }, dev: false, features: {}, strings });
  send({ type: "tab", tab: "finish", state, version: 1 });
  const buttons = (label: string) => screen.findAll((e) => e.tagName === "button" && e.textContent === label);
  const last = () => posted[posted.length - 1];
  return { screen, posted, buttons, last };
}

/** A Finish view with the commit check off and the merge control in the given state. */
function view(over: Record<string, unknown> = {}, merge: Record<string, unknown> = {}, guard: Record<string, unknown> = {}) {
  const files = { path: "lib/l10n/app_fr.arb", change: "modified", language: "French", ticked: true };
  return {
    status: "ok", checkedAt: "2026-12-04T10:00:00Z", error: null, lastGood: false, branch: "main", files: [files], history: [],
    message: "Update translations: French", busy: null, note: null, last: null, push: null,
    settings: { commitAfterReview: false, pushAfterCommit: false, canSave: true }, auto: null,
    guard: { state: "installed", refused: [], preview: { action: "remove", file: ".git/hooks/pre-commit", lines: ["# saropa-translate-check"],
      chains_existing: false }, note: null, pending: null, approvalSwitch: null, approvalNote: null,
      merge: { state: "absent", refused: [], preview: { action: "install", file: ".git/hooks/pre-merge-commit",
        lines: ["# saropa-translate-check", "sh x || exit 1"], chains_existing: false }, note: null, pending: null, ...merge }, ...guard },
    publish: { state: "none", steps: [], step: null, refused: [], preview: null, note: null, pending: null },
    gates: { state: "idle", worst: null, summary: null, gates: [], busy: null, needsApproval: false, readOnly: false, approvalSwitch: null,
      approvalNote: null, note: null, pending: null }, ...over,
  };
}

/** The nearest ancestor card (class finish-card) of an element. */
function cardOf(e: FakeElement): FakeElement {
  let at: FakeElement | null = e;
  while (at && !(at.getAttribute("class") || "").split(/\s+/).includes("finish-card")) {
    at = at.parentNode as FakeElement | null;
  }
  assert.ok(at, "inside a card");
  return at!;
}

describe("finish screen: Check Before Every Merge", () => {
  it("off: says what it stops and offers Add Merge Check in the commit check's card", () => {
    const d = show(view());
    assert.match(d.screen.textContent, /Merge check: off/);
    d.buttons("Add Merge Check")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "mergeInstall", args: null });
    assert.ok(cardOf(d.buttons("Add Merge Check")[0]).textContent.includes("Check before every commit"));
  });

  it("on: offers Remove Merge Check once", () => {
    const d = show(view({}, { state: "installed", preview: { action: "remove", file: ".git/hooks/pre-merge-commit", lines: ["x"], chains_existing: false } }));
    assert.match(d.screen.textContent, /Merge check: on/);
    assert.equal(d.buttons("Remove Merge Check").length, 1);
    d.buttons("Remove Merge Check")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "mergeRemove", args: null });
  });

  // Pins the fix for a healthy card that advised removal: each Remove button sits only in the closed Details section.
  it("a working check offers removal only inside the closed Details section, with what it would allow", () => {
    const d = show(view({}, { state: "installed", preview: { action: "remove", file: ".git/hooks/pre-merge-commit", lines: ["x"], chains_existing: false } }));
    const folds = d.screen.findAll((e) => e.tagName === "details" && e.getAttribute("data-fold") === "finish.guard.removal");
    assert.equal(folds.length, 1);
    assert.equal(folds[0].hasAttribute("open"), false);
    assert.match(folds[0].textContent, /Without the commit check, Git accepts/);
    assert.match(folds[0].textContent, /Without the merge check/);
    for (const label of ["Remove Commit Check", "Remove Merge Check"]) {
      assert.equal(folds[0].findAll((e) => e.tagName === "button" && e.textContent === label).length, 1);
      assert.equal(d.buttons(label).length, 1);
    }
  });

  it("no_commit_check: the refusal and its Add Commit Check fix are in the same card, and no merge button is drawn", () => {
    const reason = "The commit check is not on yet. The merge check runs the same check, so add the commit check first.";
    const d = show(view({}, { refused: [{ reason_key: "guard.refused.no_commit_check", reason }], preview: null },
      { state: "absent", preview: { action: "install", file: ".git/hooks/pre-commit", lines: ["x"], chains_existing: false } }));
    const fix = d.buttons("Add Commit Check").filter((b) => cardOf(b).textContent.includes(reason));
    assert.ok(fix.length >= 1, "an Add Commit Check button sits in the card that says the refusal");
    assert.equal(d.buttons("Add Merge Check").length, 0);
    // The button on the refusal's own line is the one that carries the fix.
    const line = d.screen.findAll((e) => (e.getAttribute("class") || "").includes("finish-note") && e.textContent.includes(reason))[0];
    const own = line.findAll((e) => e.tagName === "button" && e.textContent === "Add Commit Check");
    assert.equal(own.length, 1);
    own[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "guardInstall", args: null });
  });

  it("merge_uses_it: said in Details beside the one Remove Merge Check, never as a warning on the card", () => {
    const reason = "The merge check still calls the commit check, so the commit check cannot be removed yet. Remove the merge check first.";
    const d = show(view({}, { state: "installed", preview: { action: "remove", file: ".git/hooks/pre-merge-commit", lines: ["x"], chains_existing: false } },
      { refused: [{ reason_key: "guard.refused.merge_uses_it", reason }], preview: null }));
    assert.equal(d.screen.findAll((e) => (e.getAttribute("class") || "").includes("finish-note") && e.textContent.includes(reason)).length, 0);
    const fold = d.screen.findAll((e) => e.tagName === "details" && e.getAttribute("data-fold") === "finish.guard.removal")[0];
    assert.ok(fold.textContent.includes(reason));
    const fix = fold.findAll((e) => e.tagName === "button" && e.textContent === "Remove Merge Check");
    assert.equal(fix.length, 1);
    // Not drawn twice: the merge control's own button would repeat it.
    assert.equal(d.buttons("Remove Merge Check").length, 1);
    fix[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "mergeRemove", args: null });
  });

  it("the question shows the file and the lines in the merge control, with the confirm bar", () => {
    const d = show(view({ confirm: { id: "c1", text: "Add the merge check to .git/hooks/pre-merge-commit?", action: "Add Merge Check", anchor: "guard" } },
      { pending: "merge_install" }));
    assert.match(d.screen.textContent, /These lines are added to \.git\/hooks\/pre-merge-commit/);
    assert.match(d.screen.textContent, /sh x \|\| exit 1/);
    assert.match(d.screen.textContent, /Add the merge check to \.git\/hooks\/pre-merge-commit\?/);
    // While the question is open, the change button is not drawn beside it.
    assert.equal(d.buttons("Add Merge Check").filter((b) => !b.getAttribute("class")?.includes("confirm")).length <= 1, true);
  });

  it("an unreadable merge check says so with Check Again; a merge note says what happened", () => {
    const d = show(view({}, { state: "unknown", preview: null }));
    assert.match(d.screen.textContent, /The merge check could not be read/);
    assert.ok(d.buttons("Check Again").length >= 1);
    const done = show(view({}, { note: { code: "installed" } }));
    assert.match(done.screen.textContent, /The merge check was added/);
  });
});

describe("finish screen: Project Checks", () => {
  const gate = (over: Record<string, unknown>) => ({ id: "literals", title: "Hardcoded text", about: "about", ok: false, message: "2 files have more.",
    items: [{ path: "lib/ui/home.dart", text: "lib/ui/home.dart: 7 hardcoded texts (accepted 4)" }, { path: "lib/ui/x.dart", text: "" }], more: 0,
    fix: { kind: "action", label: "Accept Current Counts", text: "Move the texts, or accept the current counts." }, ...over });
  const cdn = gate({ id: "cdn_drift", title: "Public web address", message: "Two hosts.", items: [], fix: { kind: "text", text: "Choose the right host." } });
  const done = (over: Record<string, unknown> = {}) => view({ gates: { state: "done", worst: "failed", summary: { total: 2, ok: 0, failed: 2 },
    gates: [gate({}), cdn], busy: null, needsApproval: false, readOnly: false, approvalSwitch: null, approvalNote: null, note: null, pending: null, ...over } });

  it("a closed fold with Run Project Checks, and no level before the first run", () => {
    const d = show(view());
    const fold = d.screen.findAll((e) => e.tagName === "details" && e.textContent.includes("Project Checks"))[0];
    assert.ok(fold, "the fold exists");
    assert.ok(!fold.hasAttribute("open"), "closed by default");
    assert.match(fold.textContent, /Not run yet/);
    d.buttons("Run Project Checks")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "gatesRun", args: null });
  });

  it("a failed run: the header names the worst status, each row has its verdict, files and fix", () => {
    const d = show(done());
    const fold = d.screen.findAll((e) => e.tagName === "details" && e.getAttribute("data-fold") === "finish.gates")[0];
    const head = fold.children.filter((c) => (c as FakeElement).tagName === "summary")[0] as FakeElement;
    assert.match(head.textContent, /2 failed/);
    assert.ok((fold.getAttribute("class") || "").includes("level-problem"), "the fold carries the red level while closed");
    assert.match(fold.textContent, /Hardcoded text/);
    // A path the tool's sentence does not name is shown on its own; one it names is shown once, inside the sentence.
    assert.match(fold.textContent, /lib\/ui\/home\.dart: 7 hardcoded texts \(accepted 4\)/);
    assert.equal(fold.textContent.split("lib/ui/home.dart").length, 2);
    assert.match(fold.textContent, /lib\/ui\/x\.dart/);
    // The action fix is a button named by the tool; the text fix is its plain sentence, with no button.
    d.buttons("Accept Current Counts")[0].click();
    assert.deepEqual(d.last(), { type: "op", tab: "finish", op: "gatesAccept", args: { gate: "literals" } });
    assert.match(fold.textContent, /Choose the right host\./);
  });

  it("a passed run says so on the header and draws no fix", () => {
    const d = show(view({ gates: { state: "done", worst: "ok", summary: { total: 1, ok: 1, failed: 0 },
      gates: [gate({ ok: true, fix: null, items: [], message: "Fine." })], busy: null, needsApproval: false, readOnly: false,
      approvalSwitch: null, approvalNote: null, note: null, pending: null } }));
    const fold = d.screen.findAll((e) => e.tagName === "details" && e.textContent.includes("Project Checks"))[0];
    assert.match(fold.textContent, /All passed/);
    assert.equal(d.buttons("Accept Current Counts").length, 0);
  });

  it("no approval: Allow Changes sits in the same fold and the accept button waits", () => {
    const d = show(done({ needsApproval: true, approvalSwitch: { allowed: false, token: "tok:approval:gates" } })); // secret-guard: allow
    assert.equal(d.buttons("Accept Current Counts").length, 0);
    const allow = d.buttons("Allow Changes");
    assert.equal(allow.length, 1);
    assert.ok((allow[0].parentNode as FakeElement | null) && d.screen.findAll((e) => e.tagName === "details" && e.textContent.includes("Project Checks"))[0].textContent.includes("Allow Changes"));
    allow[0].click();
    assert.deepEqual(d.last(), { type: "confirm", tab: "finish", confirmId: "tok:approval:gates" });
  });

  it("a failed run keeps its log and a way to run again; a read-only refusal is plain information", () => {
    const failedRun = show(view({ gates: { state: "failed", worst: null, summary: null, gates: [], busy: null, needsApproval: false, readOnly: false,
      approvalSwitch: null, approvalNote: null, note: { code: "failed", text: "The tool stopped.", logRef: "ref:x.log" }, pending: null } }));
    assert.match(failedRun.screen.textContent, /The tool stopped\. Open the log for the cause/);
    // The run bar of the frame has an Open Log of its own; this one is on the failure line in the fold.
    // Fix: the Open Log button sits in its Copy Path wrapper (kit.withCopyPath), so the failure line is its grandparent, not its parent;
    // the test now walks up the ancestors instead of reading only the direct parent.
    const inNote = (b: FakeElement): boolean => {
      for (let p = b.parentNode as FakeElement | null; p; p = p.parentNode as FakeElement | null) {
        if ((p.getAttribute("class") || "").includes("finish-note")) { return true; }
      }
      return false;
    };
    const own = failedRun.buttons("Open Log").filter(inNote);
    assert.equal(own.length, 1);
    own[0].click();
    assert.deepEqual(failedRun.last(), { type: "openRef", ref: "ref:x.log" });
    assert.equal(failedRun.buttons("Run Project Checks").length, 1);
    const ro = show(done({ note: { code: "refused", readOnly: true, text: "Saropa Translate never changes this project." } }));
    assert.match(ro.screen.textContent, /never changes this project/);
  });

  it("the accept question and the accepted result are drawn inside the fold", () => {
    const asking = show(Object.assign(done({ pending: "literals" }), { confirm: { id: "c9", text: "Accept Current Counts for Hardcoded text?", action: "Accept Current Counts", anchor: "gates" } }));
    assert.match(asking.screen.textContent, /Accept Current Counts for Hardcoded text\?/);
    const ok = show(done({ note: { code: "accepted", total: 10, files: 2, file: ".saropa/translate/literal_baseline.json" } }));
    assert.match(ok.screen.textContent, /Accepted: 10 texts in 2 files\. The counts are saved in \.saropa\/translate\/literal_baseline\.json\./);
  });
});

describe("finish screen: a read-only project", () => {
  it("lists the files with no ticks, commit or checks, and says why with no warning", () => {
    const d = show(view({ readOnly: true, readOnlyWhy: { why: "A reason." } }));
    assert.equal(d.screen.findAll((e) => e.tagName === "input" && e.getAttribute("type") === "checkbox").length, 0);
    for (const label of ["Commit 1 Translation File", "Add Merge Check", "Remove Commit Check", "Check Again"]) {
      assert.equal(d.buttons(label).length, 0, label);
    }
    assert.equal(d.buttons("Show Changes").length, 1);
    assert.match(d.screen.textContent, /never changes this project/);
    assert.ok(d.screen.findAll((e) => e.getAttribute("title") === "A reason.").length > 0);
    assert.equal(d.screen.findAll((e) => e.classList.contains("level-attention")).length, 0);
  });
});
