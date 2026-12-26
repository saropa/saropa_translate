/*
 * Audit > Problems, extension side (W2-3): the view model from the project check and the repairs
 * kind, every action's command line, the inline confirmations, the owner go-ahead only from a
 * confirm click, rows leaving or turning red after a write, Undo, the link of a row to its issue, and
 * row selection from openScreen arguments.
 *
 * Isolation (repo rule 2): no process starts and no file is written; the run service, the checks
 * and the selection file are fakes. The JSON is the contract fixtures in test/fixtures/screens.
 */
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { describe, it } from "node:test";

import { CheckResult, ProjectCheck } from "../../src/checks/types";
import { RunOutcome } from "../../src/screens/runService";
import { inventoryEntry } from "../../src/inventory";
import { FINE_REASONS, controller, problemsFiles, projectArg } from "../../src/screens/tabs/problems";
import { reviewHooks } from "../../src/screens/tabs/review";
import { FIX_UNDO_REASON, HELD, RowView, brokenSteps, keepWords, parseFocus, pathView, retryCheckArgs, retryPlan, unusedId, warningSteps,
  withPlacesUnknown } from "../../src/screens/tabs/problemsModel";
import { AT, FOLDER, LATER, PRE, fixture, labelCheck, passed, repairsData, rig } from "./problemsFixtures";
import { flush } from "./fakeChild";

/** A removal answer that wrote and names the fixture's one unused text (oldBanner) as removed. */
const REMOVED_BANNER = { written: true, removed: 1, removed_items: [{ resource: "lib/l10n/app_en.arb", key: "oldBanner" }] };

/** Replace the selection file writer for one test; returns what was written. */
function captureSelect(): { texts: string[]; removed: string[]; restore(): void } {
  const saved = { ...problemsFiles };
  const out = { texts: [] as string[], removed: [] as string[], restore: () => Object.assign(problemsFiles, saved) };
  problemsFiles.writeTemp = (text) => { out.texts.push(text); return "SELECT.json"; };
  problemsFiles.removeTemp = (file) => { out.removed.push(file); };
  return out;
}

describe("Problems view model", () => {
  // Owner report: a language could say "394 broken" while the shared list, cut at 500, held none of them.
  it("reads one language's own list once when the shared list was cut short", async () => {
    const data = fixture<ProjectCheck>("project-check.ok.json");
    const first = data.problems.find((p) => p.locale === "de")!;
    const own = { ...data, problems_truncated: false, problems: [{ ...first, id: "p-own", key: "ownText", line: 7, file: "lib/l10n/app_de.arb" }] };
    const r = rig({ checks: { project: passed("project", { ...data, problems_truncated: true }) } });
    const asked: string[][] = [];
    r.ctx.run = async (request) => {
      asked.push(request.args);
      return { ok: true, json: own, summary: "" } as unknown as Awaited<ReturnType<typeof r.ctx.run>>;
    };
    await controller.handle("loadLanguage", { locale: "de" }, r.ctx);
    await controller.handle("loadLanguage", { locale: "de" }, r.ctx);
    await controller.handle("loadLanguage", { locale: "not-a-language" }, r.ctx);
    assert.equal(asked.length, 1);
    assert.deepEqual(asked[0].slice(-2), ["--rows-locale", "de"]);
    const s = r.state();
    assert.deepEqual(s.rows.filter((x) => x.locale === "de" && x.severity !== "unused").map((x) => x.key), ["ownText"]);
    assert.equal(s.rows.find((x) => x.id === "p-own")!.file!.label, "lib/l10n/app_de.arb:7");
    assert.deepEqual([s.truncated, s.rowsLocale, s.rowsCut], [true, "de", false]);
  });

  // Hardening (review): a failed read only said so in a notice, and the screen kept waiting for the rows (a
  // cause clicked on Overview stayed pending). The failure is now state the screen shows where the rows would
  // be, with Try Again; a plain repeat still does not read again, Try Again does, and success clears it.
  it("a failed read of one language's list is state with Try Again, and a retry that works clears it", async () => {
    const data = fixture<ProjectCheck>("project-check.ok.json");
    const own = { ...data, problems_truncated: false };
    const r = rig({ checks: { project: passed("project", { ...data, problems_truncated: true }) } });
    const asked: string[][] = [];
    let works = false;
    r.ctx.run = async (request) => {
      asked.push(request.args);
      return (works ? { ok: true, json: own, summary: "", log: null }
        : { ok: false, json: null, summary: "failed", log: "D:\\logs\\x.log" }) as unknown as Awaited<ReturnType<typeof r.ctx.run>>;
    };
    await controller.handle("loadLanguage", { locale: "de" }, r.ctx);
    let s = r.state();
    assert.equal(s.rowsFailed?.locale, "de");
    assert.equal(s.rowsFailed?.name, data.languages.find((l) => l.locale === "de")!.name);
    assert.ok(s.rowsFailed?.logRef, "the log of the failed read is reachable");
    assert.equal(s.notice, null, "said once, inline, not again as a notice");
    // The screen's own repeat (a redraw) does not loop on a failure.
    await controller.handle("loadLanguage", { locale: "de" }, r.ctx);
    assert.equal(asked.length, 1);
    works = true;
    await controller.handle("loadLanguage", { locale: "de", retry: true }, r.ctx);
    assert.equal(asked.length, 2, "Try Again reads it once more");
    s = r.state();
    assert.equal(s.rowsFailed, null);
    assert.deepEqual([s.rowsLocale, s.rowsCut], ["de", false]);
    // Try Again on a read that worked asks nothing more.
    await controller.handle("loadLanguage", { locale: "de", retry: true }, r.ctx);
    assert.equal(asked.length, 2);
  });

  // Hardening: a read refused because another run was going read as a plain failure with nothing to do.
  it("a language list refused because another run is going says why and what to do, and Try Again reads it", async () => {
    const data = fixture<ProjectCheck>("project-check.ok.json");
    const r = rig({ checks: { project: passed("project", { ...data, problems_truncated: true }) } });
    const busy = "Another run is under way on this screen. Stop it or wait for it to end.";
    let refused = true;
    r.ctx.run = async () => (refused ? { ok: false, code: null, reason: "busy", json: null, log: null, summary: busy }
      : { ok: false, code: 1, reason: "exit", json: null, log: "D:\\logs\\x.log", summary: "failed" }) as unknown as Awaited<ReturnType<typeof r.ctx.run>>;
    const idle: Array<() => void> = [];
    r.ctx.whenIdle = (callback) => { idle.push(callback); };
    await controller.handle("loadLanguage", { locale: "de" }, r.ctx);
    assert.equal(r.state().rowsFailed?.reason, busy);
    assert.equal(r.state().rowsFailed?.logRef, null);
    // Review fix: the line stayed after the other run ended. The read waits for the screen to be idle once.
    assert.equal(idle.length, 1);
    // Busy again when it tries by itself (a new run started meanwhile): it waits again, up to a cap, then
    // only Try Again is left (no endless loop).
    for (let n = 0; n < 3; n += 1) {
      idle.shift()!();
      await flush(20);
      assert.equal(r.state().rowsFailed?.reason, busy);
    }
    assert.equal(idle.length, 0);
    // A plain failure (the read ran) carries no refusal sentence: the log says what happened.
    refused = false;
    await controller.handle("loadLanguage", { locale: "de", retry: true }, r.ctx);
    assert.equal(r.state().rowsFailed?.reason, null);
    assert.ok(r.state().rowsFailed?.logRef);
  });

  // Review fix: once the other run ends, the read is tried again by itself and the line clears.
  it("a busy-refused language list reads again by itself once the screen is idle", async () => {
    const data = fixture<ProjectCheck>("project-check.ok.json");
    const own = { ...data, problems_truncated: false };
    const r = rig({ checks: { project: passed("project", { ...data, problems_truncated: true }) } });
    let busy = true;
    r.ctx.run = async () => (busy ? { ok: false, code: null, reason: "busy", json: null, log: null, summary: "Busy." }
      : { ok: true, code: 0, reason: "exit", json: own, log: null, summary: "" }) as unknown as Awaited<ReturnType<typeof r.ctx.run>>;
    const idle: Array<() => void> = [];
    r.ctx.whenIdle = (callback) => { idle.push(callback); };
    await controller.handle("loadLanguage", { locale: "de" }, r.ctx);
    assert.ok(r.state().rowsFailed);
    busy = false;
    idle.shift()!();
    await flush(20);
    assert.equal(r.state().rowsFailed, null);
    assert.deepEqual([r.state().rowsLocale, r.state().rowsCut], ["de", false]);
  });

  // Plan 4.7b: the badge's tooltip names its unit; with the gear option the warnings are named as added.
  it("the badge tooltip names broken texts, and the added warnings with the gear option on", () => {
    assert.equal(controller.countTip!(rig().ctx), "9 broken texts");
    assert.equal(controller.countTip!(rig({ options: { "audit.warningsAsProblems": true } }).ctx), "9 broken + 4 may be wrong");
    assert.equal(controller.countTip!(rig({ checks: { project: null } }).ctx), null);
  });

  it("opens with skeleton rows before the first check", () => {
    const r = rig({ checks: { project: null, repairs: null } });
    assert.equal(r.state().status, "not_checked");
  });

  it("is not available without a folder, with no translation files or only English, each with one way out", () => {
    const none = rig({ project: null }).state();
    assert.equal(none.status, "unavailable");
    assert.equal(none.unavailable!.action!.command, "vscode.openFolder");
    for (const [file, title] of [["project-check.no-files.json", "No translation files found"], ["project-check.only-english.json", "Only English so far"]]) {
      const s = rig({ checks: { project: passed("project", fixture<ProjectCheck>(file)) } }).state();
      assert.equal(s.status, "unavailable", file);
      assert.equal(s.unavailable!.title, title);
      assert.equal(s.unavailable!.action!.command, "saropaTranslate.openScreen");
    }
    const noPython = rig({ checks: { prereq: passed("prereq", { ...PRE, state: "no_python" }) } }).state();
    assert.equal(noPython.status, "unavailable");
  });

  it("lists an English-only project's unused texts, with no Remove action and the uncertain ones apart", async () => {
    // Why: the unused scan now runs before a second language exists; the removal command has no project to write
    // then (and never edits English), so a certain text offers its place in the English file, never Remove.
    const english = { ...fixture<ProjectCheck>("project-check.only-english.json"),
      totals: { ...fixture<ProjectCheck>("project-check.only-english.json").totals, unused: 1 },
      unused: [
        { key: "oldBanner", resource: "lib/l10n/app_en.arb", dynamic: false, reason: "", where: [], file: "lib/l10n/app_en.arb", line: 20 },
        { key: "status_archived", resource: "lib/l10n/app_en.arb", dynamic: true, reason: "dynamic_prefix",
          where: [{ file: "lib/status.dart", line: 12 }], file: "lib/l10n/app_en.arb", line: 31 },
      ] };
    const r = rig({ checks: { project: passed("project", english) } });
    const s = r.state();
    assert.equal(s.status, "attention");
    assert.equal(s.totals.unused, 1);
    assert.deepEqual(s.groups.map((g) => [g.id, g.count]), [["unused:unused", 1], ["unused:maybe_used", 1]]);
    assert.deepEqual(s.rows.map((x) => [x.key, x.kind, x.detail, x.actions]), [
      ["oldBanner", "unused", "english_only", ["where"]],
      ["*", "maybe_used", "dynamic_prefix", ["where"]]]);
    assert.equal(s.rows[0].where[0].label, "lib/l10n/app_en.arb:20");
    assert.ok(!s.rows.some((x) => x.actions.includes("removeUnused")));
    // A forged Remove click asks nothing, runs nothing, and says how to delete them instead.
    await controller.handle("removeUnused", { ids: s.rows.map((x) => x.id) }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.equal(r.runs.length, 0);
    assert.match(r.state().notice!.text, /deleted by hand/);
  });

  it("lists problems worst first, with the safe fix beside its row and unused texts last", () => {
    const s = rig().state();
    assert.equal(s.status, "attention");
    assert.equal(s.checkedAt, AT);
    assert.deepEqual(s.totals, { broken: 9, warnings: 4, missing: 48, unused: 1, languages: 8 });
    assert.equal(s.groups[0].id, "broken:placeholder_changed");
    // Unused, then the uncertain texts in their own group, counted apart from unused.
    assert.deepEqual(s.groups.slice(-2).map((g) => [g.id, g.count]), [["unused:unused", 1], ["unused:maybe_used", 1]]);
    const row = s.rows.find((x) => x.id === "p-d68b22b2b420118f")!;
    assert.equal(row.repair!.after, "{count} Kontakte");
    // Edit and It's Fine moved to For Translators: the main flow keeps the rule fix, then Remove and Where.
    assert.deepEqual(row.actions.slice(0, 3), ["fix", "remove", "where"]);
    assert.deepEqual(row.translatorActions!.slice(0, 2), ["edit", "fine"]);
    assert.equal(row.where[0].label, "lib/views/home_view.dart:42");
    // The token names the file inside the project; the screen never sees the path.
    assert.ok(r0Refs(row.where[0].ref));
    const unused = s.rows.filter((x) => x.severity === "unused");
    // The uncertain text has no Remove action: only the place to check, its reason and its own kind and group.
    assert.deepEqual(unused.map((x) => [x.key, x.kind, x.group, x.actions]), [["oldBanner", "unused", "unused:unused", ["removeUnused"]],
      ["*", "maybe_used", "unused:maybe_used", ["where"]]]);
    assert.equal(unused[1].detail, "dynamic_prefix");
    assert.equal(unused[1].where[0].label, "lib/status.dart:12");
    assert.equal(unused[0].id, unusedId("lib/l10n/app_en.arb", "oldBanner"));
    // The one known problem is counted; Hide Known Problems is then not offered (the tool refuses a second list).
    assert.equal(s.known, 1);
    assert.equal(s.canHideKnown, false);
    assert.deepEqual(s.bad, { found: 2, checked: 4200 });
    // The reported bugs moved to the Issues tab's developer card: Problems shows none.
    assert.ok(!("qa" in s));
  });

  it("keeps an uncertain text from an older tool apart from unused, with no Remove action", () => {
    // Documents from before keyscan.2 have no reason or place; the row still never offers removal.
    const data = fixture<ProjectCheck>("project-check.ok.json");
    data.unused = data.unused.map((u) => ({ key: u.key, resource: u.resource, dynamic: u.dynamic }));
    const s = rig({ checks: { project: passed("project", data) } }).state();
    const maybe = s.rows.find((x) => x.kind === "maybe_used")!;
    assert.deepEqual([maybe.kind, maybe.detail, maybe.where, maybe.actions], ["maybe_used", "dynamic_prefix", [], []]);
    assert.equal(s.totals.unused, 1);
  });

  it("summarizes uncertain texts into one row per blocking pattern, never one row per text", () => {
    // Fix: a scan that read no code made every text "maybe still used": thousands of identical rows.
    const data = fixture<ProjectCheck>("project-check.ok.json");
    const many = (n: number, key: (i: number) => string, extra: Record<string, unknown>) => Array.from({ length: n }, (_, i) =>
      ({ key: key(i), resource: "dashboard/strings/engines.en.json", dynamic: true, ...extra }));
    data.unused = [
      ...many(40, (i) => `engines.node.${i}`, { reason: "dynamic_prefix", pattern: "engines.node.*", where: [{ file: "dashboard/js/a.js", line: 3 }] }),
      ...many(25, (i) => `engines.other.${i}`, { reason: "name_in_source", pattern: "x", where: [{ file: "scripts/x.py", line: 9 }] }),
      ...many(7, (i) => `engines.lost.${i}`, { reason: "scan_untrusted", pattern: "", where: [] }),
    ] as ProjectCheck["unused"];
    const s = rig({ checks: { project: passed("project", data) } }).state();
    const maybe = s.rows.filter((x) => x.kind === "maybe_used");
    assert.deepEqual(maybe.map((x) => [x.key, x.count, x.detail, x.actions]), [
      ["engines.node.*", 40, "dynamic_prefix", ["where"]],
      ["scripts/x.py", 25, "name_in_source", ["where"]],
      ["dashboard/strings/engines.en.json", 7, "scan_untrusted", []]]);
    assert.deepEqual(maybe[0].examples, ["engines.node.0", "engines.node.1", "engines.node.2"]);
    // The group counts the patterns to decide on, and none of them is removable.
    assert.equal(s.groups.find((g) => g.id === "unused:maybe_used")!.count, 3);
    assert.ok(!maybe.some((x) => x.actions.includes("removeUnused")));
  });

  it("offers Keep in English only where a text may stay English, with the words of the English to pick", () => {
    const s = rig().state();
    const left = s.rows.find((x) => x.kind === "english_left")!;
    assert.ok(left.actions.includes("keepText") && left.actions.includes("keepWord"));
    assert.deepEqual(left.words, ["Fahrenheit"]);
    const broken = s.rows.find((x) => x.kind === "placeholder_changed")!;
    assert.ok(!broken.actions.includes("keepWord"));
    const missing = s.rows.find((x) => x.severity === "missing")!;
    // A missing text can still get a glossary entry (settings UI plan 4.5); it has no difference to allow.
    assert.deepEqual(missing.actions.filter((a) => a !== "where"), ["keepText"]);
    assert.deepEqual(missing.translatorActions, ["edit", "glossary"]);
  });

  it("offers Check Meaning to everyone where model runs are allowed (gap 18: no longer developer only)", () => {
    assert.ok(rig().state().rows[0].translatorActions!.includes("meaning"));
    assert.ok(rig({ dev: true }).state().rows[0].translatorActions!.includes("meaning"));
  });

  it("is green when nothing is left", () => {
    const s = rig({ checks: { project: passed("project", fixture<ProjectCheck>("project-check.clean.json")), repairs: passed("repairs", repairsData({ repairs: [] })) } }).state();
    assert.equal(s.status, "success");
    assert.equal(s.rows.length, 0);
  });

  it("a failed check keeps the last good rows below the failure, marked stale, with the log to open", () => {
    const good = fixture<ProjectCheck>("project-check.ok.json");
    const failed: CheckResult<ProjectCheck> = { kind: "project", at: LATER, ok: false, data: null, lastGood: { at: AT, data: good },
      error: { line: "The check did not finish: a file is locked.", log: "D:\\my_app\\reports\\x.log" } };
    const r = rig({ checks: { project: failed } });
    const s = r.state();
    assert.equal(s.status, "failed");
    assert.equal(s.error!.line, "The check did not finish: a file is locked.");
    assert.ok(s.error!.logRef);
    assert.equal(s.stale, true);
    assert.equal(s.checkedAt, AT);
    assert.ok(s.rows.length > 0);
    // A failed result never counts as zero problems.
    const doc = rig({ checks: { project: passed("project", fixture<ProjectCheck>("project-check.failed.json")) } }).state();
    assert.equal(doc.status, "failed");
    assert.equal(doc.error!.line, "A translation file cannot be read.");
  });

  it("a failed check with last good rows says the rows are from an earlier check, and what to do, without the save-file advice", () => {
    const good = fixture<ProjectCheck>("project-check.ok.json");
    const failed: CheckResult<ProjectCheck> = { kind: "project", at: LATER, ok: false, data: null, lastGood: { at: AT, data: good },
      error: { line: "The project check took longer than 10 minutes and was stopped.", log: "D:\\my_app\\reports\\x.log" } };
    const s = rig({ checks: { project: failed } }).state();
    assert.equal(s.stale, true);
    assert.match(s.error!.fix!, /earlier check/);
    assert.match(s.error!.fix!, /Try Again/);
    assert.doesNotMatch(s.error!.fix!, /Save the translation file/);
    assert.equal(s.error!.cause, undefined, "a check timeout carries no translation-run cause card");
  });

  it("a failed check with no earlier good result shows no rows, not stale, and a fix that names Try Again", () => {
    const failed: CheckResult<ProjectCheck> = { kind: "project", at: LATER, ok: false, data: null, lastGood: null,
      error: { line: "The project check took longer than 10 minutes and was stopped." } };
    const s = rig({ checks: { project: failed } }).state();
    assert.equal(s.status, "failed");
    assert.equal(s.stale, false);
    assert.equal(s.rows.length, 0);
    assert.match(s.error!.fix!, /Try Again/);
    assert.doesNotMatch(s.error!.fix!, /Save the translation file/);
    assert.equal(s.error!.logRef, null, "no log: the card says so itself");
  });

  it("counts broken texts, and warnings too when the gear option says so, with the matching status", () => {
    const r = rig();
    assert.equal(controller.count(r.ctx), 9);
    assert.equal(controller.level!(r.ctx), "problem");
    assert.equal(controller.count(rig({ options: { "audit.warningsAsProblems": true } }).ctx), 13);
    const clean = rig({ checks: { project: passed("project", fixture<ProjectCheck>("project-check.clean.json")) } });
    assert.equal(controller.level!(clean.ctx), "ok");
    assert.equal(controller.count(rig({ checks: { project: null } }).ctx), null);
  });

  it("every control names a row of the function inventory", () => {
    for (const c of controller.controls) {
      assert.ok(inventoryEntry(c.fn), c.fn);
    }
    // Close Fixed Reports moved to the Issues tab's developer card; Problems no longer declares it.
    assert.ok(!controller.controls.some((c) => c.fn === "findings.qa_close"));
    assert.ok(controller.controls.some((c) => c.fn === "projconf.change"));
  });
});

/** True for a token the fake issued. */
function r0Refs(ref: string): boolean {
  return /^ref\d+$/.test(ref);
}

describe("Problems actions", () => {
  // Plan 4.7a R-P11: Fix runs on its click (backup and Undo instead of a confirm). Owner decision (2026-12-14): "There is
  // no person! The tool has to fix these." The plural fix the tool used to hold for a person's Accept is written too.
  it("Fix by rule runs at once, writes every fix (the plural one included) and drops the written rows", async () => {
    const sel = captureSelect();
    try {
      const r = rig({ outcome: () => ({ json: fixture("repair-apply.partial.json"), ok: false, code: 1 }) });
      const fixable = r.state().rows.filter((x) => x.repair).map((x) => x.id);
      await controller.handle("fix", { ids: fixable }, r.ctx);
      assert.equal(r.confirms.length, 0, "no confirm before a fix by rule");
      assert.deepEqual([...JSON.parse(sel.texts[0])].sort(), ["r-1eedd2bae29ffd39", "r-cf02e30e93e799a2"],
        "the plural fix is written with the rest");
      assert.deepEqual(sel.removed, ["SELECT.json"]);
      const run = r.runs[0];
      assert.deepEqual(run.args, ["repair", "--apply", "--select", "SELECT.json", "--json", "--", "my_app"]);
      assert.equal(run.writesProject, true);
      assert.equal(run.ownerGo, undefined, "a fix runs no model");
      const s = r.state();
      // Written: gone at once. The plural fix the tool did not write this time (not in `written`) stays. The busy list empties.
      assert.ok(!s.rows.some((x) => x.id === "p-d68b22b2b420118f"));
      assert.ok(s.rows.some((x) => x.id === "p-7690cf30b2fb2895"));
      assert.deepEqual(s.busy, []);
      const group = s.groups.find((g) => g.id === "broken:placeholder_changed")!;
      assert.equal(group.count, 2);
      // The known list is shrunk after a write when the project keeps one.
      assert.deepEqual(r.runs[1].args.slice(0, 2), ["catalog_check", "--shrink-baseline"]);
      // R-P13: the result line offers Undo even with refused rows, since one text was written with a backup.
      assert.equal(s.undos.length, 1);
    } finally {
      sel.restore();
    }
  });

  // Owner decision (2026-12-14): no fix waits for a person to read it, so Fix on a plural fix writes it.
  it("Fix on a plural fix writes it like any other fix", async () => {
    const sel = captureSelect();
    try {
      const r = rig({ outcome: () => ({ json: { schema: "repair-apply.v1", written: ["r-1eedd2bae29ffd39"], refused: [], backup: "B\\repair-x" } }) });
      await controller.handle("fix", { ids: ["p-7690cf30b2fb2895"] }, r.ctx);
      assert.equal(r.confirms.length, 0);
      assert.deepEqual(JSON.parse(sel.texts[0]), ["r-1eedd2bae29ffd39"]);
      assert.ok(!r.state().rows.some((x) => x.id === "p-7690cf30b2fb2895"));
      assert.equal(r.state().undos.length, 1);
    } finally {
      sel.restore();
    }
  });

  // R-P13: Undo on the Fix result line restores exactly that run, and the rows show again at once.
  it("Undo after a Fix restores that run and says how many texts came back", async () => {
    const sel = captureSelect();
    try {
      let undoing = false;
      const r = rig({ outcome: () => (undoing
        ? { json: { schema: "restore.v1", project: "my_app", restored: 1, skipped: 0 } }
        : { json: fixture("repair-apply.ok.json") }) });
      await controller.handle("fix", { ids: ["p-d68b22b2b420118f"] }, r.ctx);
      assert.match(r.state().undos[0].text, /Backup: repair-20261129T140311Z-1a2b3c4d/);
      assert.ok(!r.state().rows.some((x) => x.id === "p-d68b22b2b420118f"));
      undoing = true;
      await controller.handle("undo", {}, r.ctx);
      const run = r.runs[r.runs.length - 1];
      assert.deepEqual(run.args, ["restore", "my_app", "--run=repair-20261129T140311Z-1a2b3c4d", "--apply", "--reason",
        "Fix undone on the Problems screen", "--json"]);
      assert.deepEqual(run.writesLocales, ["de"]);
      assert.equal(r.state().notice!.text, "Fixes undone: 1.");
      assert.ok(r.state().rows.some((x) => x.id === "p-d68b22b2b420118f"), "the undone row is a problem again");
    } finally {
      sel.restore();
    }
  });

  it("Undo of a Fix whose texts changed since names them and what to do", async () => {
    const sel = captureSelect();
    try {
      let undoing = false;
      const r = rig({ outcome: () => (undoing
        ? { ok: false, code: 1, json: { schema: "restore.v1", project: "my_app", restored: 0, skipped: 1 } }
        : { json: fixture("repair-apply.ok.json") }) });
      await controller.handle("fix", { ids: ["p-d68b22b2b420118f"] }, r.ctx);
      undoing = true;
      await controller.handle("undo", {}, r.ctx);
      assert.equal(r.state().notice!.tone, "warn");
      assert.match(r.state().notice!.text, /Not undone: 1, changed since the fix\. Edit those texts by hand in For Translators\./);
    } finally {
      sel.restore();
    }
  });

  // D8: a plural form that needs new words offers a gray Translate Again; its question names language and model.
  it("a broken plural form that needs new words offers Translate Again, asking with the language and model", async () => {
    const skipped = [{ problem_id: "p-07a8a3536d3d47fe", reason_key: "repair.skip.plural_needs_words", reason: "Needs words." }];
    const flutter = passed("flutter", { project: "my_app", languages: [{ locale: "de", missing: 0, changed: 0, broken: 1,
      model: "qwen3.5:9b", preview: [] }], planError: null, regional: null, regionalError: null, flutter: true, manifest: null,
      manifestError: null } as unknown);
    const r = rig({ checks: { repairs: passed("repairs", repairsData({ skipped })), flutter } });
    const row = r.state().rows.find((x) => x.id === "p-07a8a3536d3d47fe")!;
    assert.deepEqual(row.actions.slice(0, 1), ["retry"]);
    assert.ok(row.translatorActions!.includes("edit"));
    await controller.handle("retry", { id: row.id }, r.ctx);
    assert.match(r.confirms[0].text, /^Send greetingName in German to Qwen .* once more\?/);
    // Without model runs the row offers Edit alone.
    const off = rig({ translation: false, checks: { repairs: passed("repairs", repairsData({ skipped })) } });
    assert.ok(!off.state().rows.find((x) => x.id === "p-07a8a3536d3d47fe")!.actions.includes("retry"));
  });

  // Review fix: a run sends only missing, failed or outdated texts; the dry run says so before any question.
  it("Translate Again checks with a dry run first: a text the run would leave out is said, never asked", async () => {
    const skipped = [{ problem_id: "p-07a8a3536d3d47fe", reason_key: "repair.skip.plural_needs_words", reason: "Needs words." }];
    const dry = (doc: unknown) => rig({ checks: { repairs: passed("repairs", repairsData({ skipped })) },
      outcome: (req) => (req.args.includes("--dry-run") ? { json: doc } : {}) });
    const empty = (skippedBy: Record<string, number>) => ({ schema: "run-dry.v1", project: "my_app",
      estimate: { strings: 0, locales: {}, skipped: skippedBy }, requests: [], held: [] });
    // Recorded as fine: no question, the reason and its fix (Edit) instead.
    const level = dry(empty({ level: 1 }));
    await controller.handle("retry", { id: "p-07a8a3536d3d47fe" }, level.ctx);
    assert.equal(level.confirms.length, 0);
    assert.equal(level.runs.length, 1);
    assert.deepEqual(level.runs[0].args.slice(-2), ["--dry-run", "--json"]);
    // Read only: no go-ahead and no write declared.
    assert.equal(level.runs[0].ownerGo, undefined);
    assert.equal(level.runs[0].writesProject, undefined);
    assert.equal(level.state().notice?.tone, "warn");
    assert.match(level.state().notice!.text, /only texts that are missing or marked as failed\. A person who reads the language can write it in For Translators\.$/);
    // Left out for another reason: still said with Edit.
    const other = dry(empty({ blocked: 1 }));
    await controller.handle("retry", { id: "p-07a8a3536d3d47fe" }, other.ctx);
    assert.match(other.state().notice!.text, /the run leaves this text out\. A person who reads the language can write it in For Translators\.$/);
    // No model chosen: the fix is Setup > Models.
    const noModel = dry({ schema: "run-dry.v1", requests: [{ resource: "lib/l10n/app_de.arb", key: "greetingName", locale: "de", model: null }] });
    await controller.handle("retry", { id: "p-07a8a3536d3d47fe" }, noModel.ctx);
    assert.equal(noModel.confirms.length, 0);
    assert.match(noModel.state().notice!.text, /Choose one on \[This PC > Models\]\(tab:benchmark\), then use Translate Again\.$/);
    // Sent: the question names the model the dry run will use.
    const send = dry({ schema: "run-dry.v1", requests: [{ resource: "lib/l10n/app_de.arb", key: "greetingName", locale: "de", model: "qwen3.5:9b" }] });
    await controller.handle("retry", { id: "p-07a8a3536d3d47fe" }, send.ctx);
    assert.match(send.confirms[0].text, /^Send greetingName in German to Qwen 3\.5 9B once more\?/);
    // A failed read says so with the way to try again, and asks nothing.
    const failed = rig({ checks: { repairs: passed("repairs", repairsData({ skipped })) },
      outcome: () => ({ ok: false, code: 2, summary: "The run did not start.", log: "D:/r.log" }) });
    await controller.handle("retry", { id: "p-07a8a3536d3d47fe" }, failed.ctx);
    assert.equal(failed.confirms.length, 0);
    assert.equal(failed.state().notice?.tone, "bad");
    assert.equal(failed.state().notice?.text, "The run did not start. Use Translate Again to try once more.");
    assert.ok(failed.state().notice?.logRef);
  });

  // W6: one model run at a time; a refused Translate Again says so on the row's line with Show It to the running run.
  it("Translate Again refused because another model run goes is attention on the line, with Show It", async () => {
    const skipped = [{ problem_id: "p-07a8a3536d3d47fe", reason_key: "repair.skip.plural_needs_words", reason: "Needs words." }];
    const line = "A translation is running. Pause or stop it, or wait for it to end. Then try again.";
    const r = rig({ checks: { repairs: passed("repairs", repairsData({ skipped })) },
      outcome: (req) => (req.args.includes("--dry-run")
        ? { json: { schema: "run-dry.v1", requests: [{ resource: "lib/l10n/app_de.arb", key: "greetingName", locale: "de", model: "qwen3.5:9b" }] } }
        : { ok: false, code: null, reason: "busy", summary: line, message: line, cause: { code: "model_busy", line: "A translation is running.",
          fix: "Pause or stop it, or wait for it to end. Then try again.", action: { label: "Show It", tab: "translate" } } }) });
    await controller.handle("retry", { id: "p-07a8a3536d3d47fe" }, r.ctx);
    await r.click();
    const run = r.runs[r.runs.length - 1];
    assert.equal(run.ownerGo, true);
    assert.equal(run.ownRefusal, true, "the tab says the refusal itself, not the run bar too");
    assert.equal(r.state().notice?.tone, "warn");
    assert.equal(r.state().notice?.text, line);
    assert.deepEqual(r.state().notice?.fix, { label: "Show It", tab: "translate" });
  });

  it("the plan of a dry run answer: sent with its model, or why not; null for anything else", () => {
    assert.deepEqual(retryPlan({ schema: "run-dry.v1", requests: [{ model: "m:1" }] }), { send: true, model: "m:1" });
    assert.deepEqual(retryPlan({ schema: "run-dry.v1", requests: [{ model: null }] }), { send: false, why: "no_model" });
    assert.deepEqual(retryPlan({ schema: "run-dry.v1", requests: [], estimate: { skipped: { level: 2 } } }), { send: false, why: "level" });
    assert.deepEqual(retryPlan({ schema: "run-dry.v1", requests: [] }), { send: false, why: "other" });
    for (const doc of [null, "x", { schema: "run.v1", requests: [] }, { schema: "run-dry.v1" }]) {
      assert.equal(retryPlan(doc), null);
    }
    assert.deepEqual(retryCheckArgs("my_app", { key: "k", locale: "de", resource: "a.arb" }),
      ["run", "my_app", "--locale", "de", "--resource=a.arb", "--key=k", "--dry-run", "--json"]);
  });

  it("written rows come back only if a newer check still has them", async () => {
    const sel = captureSelect();
    try {
      const r = rig({ outcome: () => ({ json: fixture("repair-apply.ok.json") }) });
      await controller.handle("fix", { ids: ["p-d68b22b2b420118f"] }, r.ctx);
      assert.ok(!r.state().rows.some((x) => x.id === "p-d68b22b2b420118f"));
      r.checks.project = passed("project", fixture<ProjectCheck>("project-check.ok.json"), LATER);
      assert.ok(r.state().rows.some((x) => x.id === "p-d68b22b2b420118f"), "the newer check is the truth");
    } finally {
      sel.restore();
    }
  });

  it("Fix on rows without a safe fix says so instead of asking", async () => {
    const r = rig();
    await controller.handle("fix", { ids: ["p-07a8a3536d3d47fe"] }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.equal(r.state().notice!.tone, "warn");
  });

  // UI_STYLE_GUIDE 7.11: a notice with nothing to fix is neutral, never a warning.
  it("7.11: notices with nothing to fix are neutral, and a warning notice names its fix", async () => {
    const r = rig();
    await controller.handle("undo", {}, r.ctx);
    assert.equal(r.state().notice!.tone, "neutral", "nothing to undo");
    await controller.handle("keepText", { id: "p-gone" }, r.ctx);
    assert.equal(r.state().notice!.tone, "neutral", "row gone");
    await controller.handle("openIssue", { id: "p-07a8a3536d3d47fe" }, r.ctx);
    assert.equal(r.state().notice!.tone, "neutral", "no open issue");
    await controller.handle("remove", { ids: [] }, r.ctx);
    assert.equal(r.state().notice!.tone, "neutral", "no translation to remove");
    // No safe fix stays a warning because its sentence says what to do.
    await controller.handle("fix", { ids: ["p-07a8a3536d3d47fe"] }, r.ctx);
    assert.equal(r.state().notice!.tone, "warn");
    assert.match(r.state().notice!.text, /open For Translators/);
  });

  // Plan 6b and 9.8: Write Text keeps a backup and offers Undo, so it writes on its click with no question.
  it("Edit writes the typed text on its click, as a value even when it starts with a dash, and offers Undo", async () => {
    const r = rig({ outcome: (req) => (req.args[0] === "set" ? { json: { schema: "set.v1", backup_run: "set-r1", summary: "Wrote." } }
      : req.args[0] === "restore" ? { json: { schema: "restore.v1", restored: 1, skipped: 0, summary: "Restored 1 values." } } : {}) });
    await controller.handle("edit", { id: "p-07a8a3536d3d47fe", value: "-Hallo {name}" }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.deepEqual(r.runs[0].args, ["set", "--resource", "lib/l10n/app_de.arb", "--json", "--", "my_app", "greetingName", "de", "-Hallo {name}"]);
    assert.equal(r.runs[0].log, "always");
    assert.equal(r.state().undos[0].text, "Text written. A backup is kept.");
    assert.equal(r.state().notice, null, "said once, on the Undo line");
    // Undo restores exactly that run; the text the person typed is protected by the write, so Undo includes it.
    await controller.handle("undo", null, r.ctx);
    const undo = r.runs.find((x) => x.args[0] === "restore")!;
    assert.deepEqual(undo.args, ["restore", "my_app", "--run=set-r1", "--apply", "--include-protected", "--reason", FIX_UNDO_REASON, "--json"]);
    await controller.handle("edit", { id: "p-49665fd5d8e4caa7", value: "   " }, r.ctx);
    assert.equal(r.runs.filter((x) => x.args[0] === "set").length, 1, "an empty text is refused with a line, not written");
  });

  it("It's Fine records the reason at once and offers Undo, which runs the undo command", async () => {
    const r = rig();
    await controller.handle("fine", { ids: ["p-395ab343889d3764"], reason: "name" }, r.ctx);
    assert.deepEqual(r.runs[0].args, ["set", "--resource", "lib/l10n/app_de.arb", "--accept-finding", "english.leftover", "--reason",
      FINE_REASONS.name, "--json", "--", "my_app", "weatherFahrenheit", "de", "Fahrenheit"]);
    const s = r.state();
    assert.equal(s.undos.length, 1);
    assert.ok(!s.rows.some((x) => x.id === "p-395ab343889d3764"));
    await controller.handle("undo", null, r.ctx);
    assert.deepEqual(r.runs[1].args, ["set", "--resource", "lib/l10n/app_de.arb", "--unaccept-finding", "english.leftover", "--", "my_app",
      "weatherFahrenheit", "de"]);
    assert.equal(r.state().notice!.text, "Undone.");
  });

  it("a refused write turns its row red with the reason and the rest carry on", async () => {
    const r = rig({ outcome: (req) => (req.args.includes("greetingName") ? { ok: false, code: 1, summary: "The value still loses {name}." } : {}) });
    await controller.handle("remove", { ids: ["p-07a8a3536d3d47fe", "p-49665fd5d8e4caa7"] }, r.ctx);
    // Plan 9.8: each removal keeps a backup run, so there is no question first.
    assert.equal(r.confirms.length, 0);
    // Two writes, then the known list is shrunk (this project keeps one).
    assert.deepEqual(r.runs.map((x) => x.args[0]), ["set", "set", "catalog_check"]);
    assert.deepEqual(r.runs[0].args.slice(0, 5), ["set", "--resource", "lib/l10n/app_de.arb", "--remove", "--reason"]);
    const s = r.state();
    assert.equal(s.errors["p-07a8a3536d3d47fe"], "The value still loses {name}.");
    assert.ok(!s.rows.some((x) => x.id === "p-49665fd5d8e4caa7"));
  });

  it("Keep in English changes the tool's copy of the settings, rechecks, and can be undone", async () => {
    const r = rig();
    await controller.handle("keepWord", { id: "p-395ab343889d3764", word: "Fahrenheit" }, r.ctx);
    assert.deepEqual(r.runs[0].args, ["projconf", FOLDER, "change", "--op", "add-dnt", "--value=Fahrenheit", "--json"]);
    assert.deepEqual(r.requested, ["projconf", "project"]);
    assert.equal(r.state().undos[0].text, "Fahrenheit is now kept in English. It is not saved to the project yet.");
    await controller.handle("undo", null, r.ctx);
    assert.deepEqual(r.runs[1].args, ["projconf", FOLDER, "change", "--op", "remove-dnt", "--value=Fahrenheit", "--json"]);
    await controller.handle("keepText", { id: "p-ffe803dc4b73baca" }, r.ctx);
    assert.deepEqual(r.runs[2].args, ["projconf", FOLDER, "change", "--op", "add-english-only", "--value=weatherFahrenheit", "--json"]);
    // A word that is not in the text is refused without a run.
    await controller.handle("keepWord", { id: "p-395ab343889d3764", word: "Celsius" }, r.ctx);
    assert.equal(r.runs.length, 3);
    assert.equal(r.state().notice!.tone, "bad");
  });

  it("Remove Unused Text asks, then removes every picked text in one run; a name the app may build is never offered", async () => {
    const r = rig();
    const ids = r.state().rows.filter((x) => x.severity === "unused").map((x) => x.id);
    await controller.handle("removeUnused", { ids }, r.ctx);
    assert.equal(r.confirms[0].action, "Remove 1 Unused Text");
    await r.click();
    // The read-only preview first (which files change), then the removal itself.
    // Each text goes with its English file, so texts of several files are one removal (review finding 2); the list
    // travels on stdin, never as arguments (review items 3 and 6).
    const list = JSON.stringify([{ resource: "lib/l10n/app_en.arb", key: "oldBanner" }]);
    assert.deepEqual(r.runs[0].args, ["keyscan", "remove", "--items", "-", "--preview", "--json", "--", "my_app"]);
    assert.equal(r.runs[0].stdin, list);
    assert.equal(r.runs[0].writesProject, undefined);
    assert.deepEqual(r.runs[1].args, ["keyscan", "remove", "--items", "-", "--json", "--", "my_app"]);
    assert.equal(r.runs[1].stdin, list);
    // No preview document from the fake: every language is marked, never none.
    assert.equal(r.runs[1].writesLocales, "all");
  });

  // Hardening: Remove Unused marked every language; the preview names each changed file's language.
  it("Remove Unused marks only the languages whose files the preview says change", async () => {
    const preview = { resource: "app", keys: ["oldBanner"], files: [{ path: "lib/l10n/app_en.arb", locale: "en", diff: "" },
      { path: "lib/l10n/app_de.arb", locale: "de", diff: "" }], missing_files: [], manual_edits: [] };
    const r = rig({ outcome: (req) => (req.args.includes("--preview") ? { json: preview } : {}) });
    const ids = r.state().rows.filter((x) => x.severity === "unused").map((x) => x.id);
    await controller.handle("removeUnused", { ids }, r.ctx);
    await r.click();
    // English is in the preview but the tool never writes it, so only German is declared.
    assert.deepEqual(r.runs[1].writesLocales, ["de"]);
  });

  // Review fix: Stop during the preview still ran the removal. Every file is now one preview and one removal (review
  // finding 2), so a Stop at either ends the action with no row left spinning.
  it("Stop during Remove Unused ends it: no removal after a stopped preview, no row left busy", async () => {
    const data = fixture<ProjectCheck>("project-check.ok.json");
    const twoFiles = { ...data, unused: [...data.unused, { key: "oldFooter", resource: "lib/l10n/more_en.arb", dynamic: false,
      reason: "", where: [], file: "lib/l10n/more_en.arb", line: 4 }] } as ProjectCheck;
    for (const stopAt of ["--preview", "remove", null] as const) {
      const r = rig({ checks: { project: passed("project", twoFiles) },
        outcome: (req) => (stopAt && (stopAt === "--preview" ? req.args.includes("--preview") : !req.args.includes("--preview"))
          ? { ok: false, reason: "cancel", summary: "Stopped." } : {}) });
      const ids = r.state().rows.filter((x) => x.severity === "unused").map((x) => x.id);
      await controller.handle("removeUnused", { ids }, r.ctx);
      await r.click();
      // Not stopped or stopped removal: one preview and one removal for both files. Stopped preview: no removal.
      const label = String(stopAt);
      assert.equal(r.runs.length, stopAt === "--preview" ? 1 : 2, label);
      assert.equal(r.runs.filter((x) => x.writesProject).length, stopAt === "--preview" ? 0 : 1, label);
      // No row is left spinning.
      assert.deepEqual(r.state().busy.filter((id) => ids.includes(id)), [], label);
    }
  });

  // Hardening: Fix Plural Texts marked every language; the preview card lists each file with its language.
  it("Fix Plural Texts previews again and marks only the languages it changes now", async () => {
    // The card's preview (older) says French; the files changed since, and the fresh preview says German.
    const plurals = { schema: "plural-forms.v1" as const, texts: 2, files: [{ resource: "lib/l10n/app_fr.arb", locale: "fr", texts: 2 }] };
    const fresh = { schema: "plural-forms.v1", texts: 1, files: [{ resource: "lib/l10n/app_de.arb", locale: "de", texts: 1 }] };
    const r = rig({ checks: { repairs: passed("repairs", repairsData({ plurals })) },
      outcome: (req) => (req.args.includes("--preview") ? { json: fresh } : {}) });
    await controller.handle("fixPlurals", null, r.ctx);
    // Plan 9.8: the apply is a whole-file run Undo can restore, so there is no question first.
    assert.equal(r.confirms.length, 0);
    assert.deepEqual(r.runs[0].args, ["plural_forms", "--preview", "--json", "--", "my_app"]);
    assert.equal(r.runs[0].writesProject, undefined, "the preview only reads");
    assert.deepEqual([r.runs[1].args[1], r.runs[1].writesLocales], ["--apply", ["de"]]);
  });

  // Adversarial review: Stop during that preview must run nothing; a preview with nothing left writes nothing.
  it("Fix Plural Texts runs nothing after a stopped preview, and no write when nothing is left", async () => {
    const plurals = { schema: "plural-forms.v1" as const, texts: 2, files: [{ resource: "lib/l10n/app_fr.arb", locale: "fr", texts: 2 }] };
    for (const [answer, runs] of [[{ ok: false, reason: "cancel" as const, summary: "Stopped." }, 1],
      [{ json: { schema: "plural-forms.v1", texts: 0, files: [] } }, 1], [{ ok: false, reason: "exit" as const, summary: "x" }, 2]] as const) {
      const r = rig({ checks: { repairs: passed("repairs", repairsData({ plurals })) },
        outcome: (req) => (req.args.includes("--preview") ? answer : {}) });
      await controller.handle("fixPlurals", null, r.ctx);
      assert.equal(r.runs.length, runs, JSON.stringify(answer));
      // An unreadable preview still writes, marking every language rather than none.
      if (runs === 2) {
        assert.equal(r.runs[1].writesLocales, "all");
      }
    }
  });

  // Adversarial review: Stop on one row's write let the next row's start, and tidied the known list after.
  it("Stop during Remove or It's Fine ends the row-by-row writes there", async () => {
    const r = rig({ outcome: (req) => (req.writesProject ? { ok: false, reason: "cancel", summary: "Stopped." } : {}) });
    const rows = r.state().rows.filter((x) => x.actions.includes("remove")).slice(0, 2);
    assert.equal(rows.length, 2);
    await controller.handle("remove", { ids: rows.map((x) => x.id) }, r.ctx);
    assert.equal(r.runs.length, 1, "the second row and the known-list update are not started");
    assert.deepEqual(r.state().busy, []);
  });

  // Plan 9.8 (undo, not confirm): the first known-problems list is a whole-file run, so it is written on its click.
  it("Hide Known Problems writes on its click and offers Undo, which says why when the list changed since", async () => {
    const r = rig({ checks: { project: passed("project", { ...fixture<ProjectCheck>("project-check.ok.json"),
      problems: fixture<ProjectCheck>("project-check.ok.json").problems.map((p) => ({ ...p, known: false })) }) },
    outcome: (req) => (req.args[0] === "catalog_check"
      ? { json: { schema: "catalog-check.v1", action: { type: "init", count: 9, backup_run: "known-problems-r1" } } }
      : { ok: false, code: 1, json: { schema: "restore.v1", kind: "files", restored: 0, refused_reason: "changed",
        summary: "Not undone: baseline.json changed after this run. To change it now, run the action again or edit the file." } }) });
    assert.equal(r.state().canHideKnown, true);
    await controller.handle("hideKnown", null, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.deepEqual(r.runs[0].args, ["catalog_check", "--init-baseline", "--format", "json", "--", "my_app"]);
    assert.equal(r.state().undos.length, 1);
    await controller.handle("undo", null, r.ctx);
    assert.deepEqual(r.runs[1].args, ["restore", "my_app", "--run=known-problems-r1", "--apply", "--json"]);
    // A later change owns the list: the warning names its fix and the button goes (it would only refuse again).
    assert.equal(r.state().undos.length, 0);
    assert.equal(r.state().notice!.tone, "warn");
    assert.match(r.state().notice!.text, /run the action again or edit the file/);
  });

  it("Fix Plural Texts offers Undo of its whole-file run", async () => {
    const plurals = { schema: "plural-forms.v1" as const, texts: 1, files: [{ resource: "lib/l10n/app_de.arb", locale: "de", texts: 1 }] };
    const r = rig({ checks: { repairs: passed("repairs", repairsData({ plurals })) },
      outcome: (req) => (req.args.includes("--preview") ? { json: plurals }
        : req.args.includes("--apply") && req.args[0] === "plural_forms"
          ? { json: { schema: "plural-forms-apply.v1", texts: 1, files: [{ resource: "lib/l10n/app_de.arb", texts: 1 }], failed: [],
            refused: null, backup: "D:/b/app/plural-forms-r1", backup_run: "plural-forms-r1" } }
          : req.args[0] === "restore" ? { json: { schema: "restore.v1", kind: "files", restored: 1, refused_reason: null, summary: "x" } } : {}) });
    await controller.handle("fixPlurals", null, r.ctx);
    assert.equal(r.state().undos.length, 1);
    await controller.handle("undo", null, r.ctx);
    const undo = r.runs.find((x) => x.args[0] === "restore")!;
    assert.deepEqual(undo.args, ["restore", "my_app", "--run=plural-forms-r1", "--apply", "--json"]);
    assert.deepEqual(undo.writesLocales, ["de"]);
    assert.equal(r.state().notice!.text, "Undone: the plural texts are back as they were.");
  });

  // Plan 9.8 (undo, not confirm): the purge journals what it removes, so it runs on its click and offers Undo.
  it("Remove Bad Translations runs on its click and offers Undo, which keeps keys saved again since", async () => {
    const r = rig({ outcome: (req) => (req.args.includes("--purge") ? { json: { undo_id: "abc123def456" } }
      : req.args.includes("--undo") ? { json: { ok: true, restored: 1, kept: 1, refused_reason: null } } : {}) });
    await controller.handle("forgetBad", null, r.ctx);
    assert.equal(r.confirms.length, 0, "no question first");
    assert.deepEqual(r.runs[0].args, ["bad_translations", "--purge", "--project", "my_app", "--json"]);
    assert.ok(r.requested.includes("repairs"));
    assert.equal(r.state().undos[0].text, "Bad saved translations removed.");
    await controller.handle("undo", null, r.ctx);
    assert.deepEqual(r.runs[1].args, ["bad_translations", "--undo", "abc123def456", "--project", "my_app", "--json"]);
    assert.ok(!r.runs[1].writesProject, "only the tool's saved copy changes");
    assert.equal(r.state().undos.length, 0);
    assert.equal(r.state().notice!.text, "Undone. 1 saved again since were left as they are.");
  });

  it("a second Undo of Remove Bad Translations is neutral information, not a warning", async () => {
    const r = rig({ outcome: (req) => (req.args.includes("--purge") ? { json: { undo_id: "abc123def456" } }
      : req.args.includes("--undo") ? { ok: false, code: 1, json: { ok: false, restored: 0, kept: 0, refused_reason: "already" } } : {}) });
    await controller.handle("forgetBad", null, r.ctx);
    await controller.handle("undo", null, r.ctx);
    assert.equal(r.state().notice!.tone, "neutral");
    assert.equal(r.state().undos.length, 0);
  });

  it("Check Meaning asks first, and the owner go-ahead goes only with its confirm click", async () => {
    const r = rig();
    await controller.handle("meaning", { ids: ["p-07a8a3536d3d47fe"] }, r.ctx);
    // The confirm says that a model runs and that the go-ahead is asked each time; nothing ran yet.
    assert.match(r.confirms[0].text, /needs your go-ahead each time/);
    assert.equal(r.runs.length, 0);
    await r.click();
    assert.deepEqual(r.runs[0].args, ["semantic_check", "--project", "my_app", "--locales", "de", "--json"]);
    assert.equal(r.runs[0].ownerGo, true);
    assert.equal(r.runs[0].clicked, true);
  });

  it("links a row to its open issue in the tool's record, and opens the Issues tab at it", async () => {
    // Why: the owner wants each problem's history one click away; the issue is the tool's own record.
    const issues = fixture<{ issues: { number: number; source: string; rule: string; locale: string | null; status: string }[] }>("issues.ok.json");
    // Issue 4 of the fixture is placeholder_changed in German, open; the row of that kind and language links to it.
    const r = rig({ checks: { issues: passed("issues", issues) } });
    const opened: unknown[] = [];
    r.ctx.open = (tab, focus) => { opened.push([tab, focus]); };
    const row = r.state().rows.find((x) => x.kind === "placeholder_changed" && x.locale === "de")!;
    assert.equal(row.issue, 4);
    await controller.handle("openIssue", { id: row.id }, r.ctx);
    assert.deepEqual(opened, [["issues", { number: 4 }]]);
    // A row of another language has no issue: no link, and a forged click says so in the row.
    const other = r.state().rows.find((x) => x.kind === "placeholder_changed" && x.locale !== "de");
    if (other) {
      assert.equal(other.issue, null);
    }
    const none = rig();
    const plain = none.state().rows[0];
    assert.equal(plain.issue, null);
    await controller.handle("openIssue", { id: plain.id }, none.ctx);
    assert.match(none.state().notice!.text, /no open issue/);
    // A closed issue is not linked: the row is the news, and its issue reopens with the next check.
    const closed = { ...issues, issues: issues.issues.map((i) => ({ ...i, status: "closed" })) };
    assert.equal(rig({ checks: { issues: passed("issues", closed) } }).state().rows.find((x) => x.id === row.id)!.issue, null);
  });

  it("each language carries its exact missing count, and Translate These only opens Run > Translate", async () => {
    const r = rig();
    const s = r.state();
    // The per-language counts come from the check and add up to the headline's missing total.
    assert.equal(s.languages.reduce((n, l) => n + l.missing, 0), s.totals.missing);
    const lang = s.languages.find((l) => l.missing > 0)!;
    const opened: unknown[] = [];
    r.ctx.open = (tab, focus) => { opened.push([tab, focus]); };
    await controller.handle("translateMissing", { locale: lang.locale }, r.ctx);
    // Nothing runs from Problems: the click opens the Translate tab, where the owner confirms a run.
    assert.deepEqual(opened, [["translate", { locale: lang.locale }]]);
    assert.equal(r.runs.length, 0);
    assert.equal(controller.anchor!("translateMissing", { locale: lang.locale }, r.ctx), "missing");
    // A language with nothing missing, or a forged value, opens nothing and says why.
    await controller.handle("translateMissing", { locale: "xx-forged" }, r.ctx);
    assert.equal(opened.length, 1);
    assert.match(r.state().notice!.text, /nothing left to translate/);
  });

  it("every op leaves something visible: a run, a confirm bar or a redraw", async () => {
    for (const op of ["fix", "edit", "fine", "keepText", "keepWord", "remove", "removeUnused", "hideKnown", "forgetBad", "meaning",
      "openIssue", "translateMissing", "undo", "dismiss", "clearError", "nonsense"]) {
      const r = rig();
      await controller.handle(op, { ids: ["nope"], id: "nope" }, r.ctx);
      assert.ok(r.runs.length + r.confirms.length + r.refreshes() > 0, op);
    }
  });

  // Fix: Edit, It's Fine, Remove and Hide Known Problems wrote into any registered project; the tool now
  // refuses one whose changes are not allowed, so the tab says so first and offers Allow Changes.
  it("a failed Allow Changes keeps its log reachable from the notice", async () => {
    const r = rig({ checks: { review: passed("review", { approval: { approved: false, name: "my_app" },
      exportFolder: path.join(FOLDER, "reports") } as unknown) }, outcome: () => ({ ok: false, summary: "Refused.", log: "x.log" }) });
    await controller.handle("fine", { ids: ["p-395ab343889d3764"] }, r.ctx);
    r.state();
    await r.clickOneClick("approval");
    assert.equal(r.state().notice!.tone, "bad");
    assert.ok(r.state().notice!.logRef);
  });

  it("writes into a project whose changes are not allowed stop at a notice with Allow Changes", async () => {
    const review = (approved: boolean | null, readOnly = false) => passed("review", { approval: { approved, name: "my_app",
      ...(readOnly ? { protected: true } : {}) }, exportFolder: path.join(FOLDER, "reports") } as unknown);
    const r = rig({ checks: { review: review(false) } });
    for (const [op, args] of [["edit", { id: "p-07a8a3536d3d47fe", value: "Hallo {name}" }], ["fine", { ids: ["p-395ab343889d3764"] }],
      ["remove", { ids: ["p-07a8a3536d3d47fe"] }], ["hideKnown", null], ["fix", { ids: [] }]] as const) {
      await controller.handle(op, args, r.ctx);
      assert.equal(r.runs.length + r.confirms.length, 0, op);
      assert.equal(r.state().notice!.approve, true, op);
      assert.match(r.state().notice!.text, /not approved yet\. Press Allow Changes on this line first/);
    }
    // The op alone (no click) records nothing; the notice's button carries a one-click token instead.
    await controller.handle("approveProject", null, r.ctx);
    assert.equal(r.runs.length + r.confirms.length, 0);
    assert.equal(r.state().notice!.approveToken, "tok:approval");
    // ...and the notice says nothing changed, so the op's click is not without a visible outcome.
    assert.match(r.state().notice!.text, /out of date, so nothing changed/);
    // One click records the approval: no confirm bar first.
    await r.clickOneClick("approval");
    assert.equal(r.confirms.length, 0);
    assert.deepEqual(r.runs[0].args, ["projects", "approve", "my_app", "--yes"]);
    assert.equal(r.runs[0].clicked, true);
    assert.ok(r.requested.includes("review"));
    // Success adds no green notice (one fact, once): the approval row flips instead. The refusal's
    // "out of date" notice from the op above is gone, not replaced.
    assert.equal(r.state().notice, null);
    // A read-only project can never be allowed: its exports go to the tool's folder, and It's Fine runs (tool's store).
    const lints = rig({ checks: { review: review(false, true) } });
    await controller.handle("fine", { ids: ["p-395ab343889d3764"], reason: "name" }, lints.ctx);
    assert.equal(lints.runs[0].args[0], "set");
    // The read-only sentence is neutral information with no button: nothing can clear it (style guide 7.11).
    await controller.handle("approveProject", null, lints.ctx);
    assert.deepEqual([lints.state().notice!.tone, lints.state().notice!.approve, lints.state().notice!.text],
      ["neutral", false, "Saropa Translate never changes this project."]);
    // Unknown approval: the tool decides, as before.
    const unknown = rig({ checks: { review: review(null) } });
    await controller.handle("fine", { ids: ["p-395ab343889d3764"], reason: "name" }, unknown.ctx);
    assert.equal(unknown.runs.length, 1);
  });

  it("short-label dismissals name the registered project, never the folder", async () => {
    const r = rig({ checks: { project: passed("project", labelCheck()) },
      outcome: () => ({ json: { schema: "dismiss.v1", items: [] } }) });
    await controller.handle("dismissLabels", {}, r.ctx);
    assert.equal(r.runs[0].args[r.runs[0].args.length - 1], "my_app");
  });

  it("uses the folder for a project the tool does not know by name", () => {
    const doc = fixture<ProjectCheck>("project-check.ok.json");
    const r = rig({ checks: { project: passed("project", { ...doc, project: { ...doc.project, registered: false } }) } });
    assert.equal(projectArg(r.ctx), FOLDER);
  });
});

describe("Problems focus (openScreen arguments)", () => {
  it("keeps only known, short fields", () => {
    assert.deepEqual(parseFocus({ problemId: "p-1", locale: "de", kind: "nope", severity: "broken", extra: 1 }),
      { problemId: "p-1", locale: "de", severity: "broken" });
    assert.equal(parseFocus("p-1"), null);
    assert.equal(parseFocus({ key: 5 }), null);
    assert.equal(parseFocus({ key: "x".repeat(201) }), null);
  });

  it("each request gets a new sequence number, so the screen applies it once", () => {
    const r = rig();
    controller.focus({ problemId: "p-07a8a3536d3d47fe", locale: "de" }, r.ctx);
    assert.deepEqual(r.state().focus, { problemId: "p-07a8a3536d3d47fe", locale: "de", seq: 1 });
    controller.focus({ problemId: "p-07a8a3536d3d47fe" }, r.ctx);
    assert.equal(r.state().focus!.seq, 2);
    controller.focus("junk", r.ctx);
    assert.equal(r.state().focus!.seq, 2);
    assert.ok(r.refreshes() >= 3);
  });
});

describe("Keep a word in English", () => {
  it("offers the words of the English, not placeholders, tags or numbers", () => {
    assert.deepEqual(keepWords("Fahrenheit"), ["Fahrenheit"]);
    assert.deepEqual(keepWords("{count} items in <b>Saropa</b> Contacts 2"), ["items", "in", "Saropa", "Contacts"]);
    assert.deepEqual(keepWords("OK ok Ok"), ["OK"]);
  });
});

describe("Problems: suspicious short labels", () => {
  const checks = () => ({ project: passed("project", labelCheck()) });
  const answer = (keys: string[]) => ({ json: { schema: "dismiss.v1", items: keys.map((key) => ({ resource: "lib/l10n/app_de.arb",
    key, locale: "de" })) } });

  it("are one group with the check's count, and each row can be marked as fine", () => {
    const s = rig({ checks: checks() }).state();
    assert.equal(s.groups.find((g) => g.kind === "short_label")!.count, 3);
    assert.ok(s.rows.filter((r) => r.kind === "short_label").every((r) => r.translatorActions!.includes("fine")));
  });

  it("one is dismissed with its own command and undone the same way", async () => {
    const select = captureSelect();
    try {
      const r = rig({ checks: checks(), outcome: () => answer(["ok"]) });
      await controller.handle("fine", { ids: ["p-label-ok"], reason: "correct" }, r.ctx);
      assert.deepEqual(r.runs[0].args.slice(0, 4), ["findings", "accept", "--select", "SELECT.json"]);
      assert.deepEqual(JSON.parse(select.texts[0]), [{ resource: "lib/l10n/app_de.arb", key: "ok", locale: "de" }]);
      assert.ok(!r.state().rows.some((x) => x.id === "p-label-ok"));
      await controller.handle("undo", {}, r.ctx);
      assert.deepEqual(r.runs[1].args.slice(0, 2), ["findings", "unaccept"]);
    } finally {
      select.restore();
    }
  });

  // Review: Stop on the short labels' run must not go on to mark the other rows one by one.
  it("Stop during It's Fine on short labels marks no other row", async () => {
    const r = rig({ checks: checks(), outcome: (req) => (req.args[1] === "accept" ? { ok: false, reason: "cancel", summary: "Stopped." } : {}) });
    const other = r.state().rows.find((x) => x.kind !== "short_label" && x.translatorActions?.includes("fine"))!;
    assert.ok(other, "a row of another check is marked row by row");
    await controller.handle("fine", { ids: ["p-label-ok", other.id], reason: "correct" }, r.ctx);
    assert.deepEqual(r.runs.map((x) => x.args.slice(0, 2)), [["findings", "accept"]]);
    assert.deepEqual(r.state().busy, []);
  });

  // Review: Stop during Undo must not start the remaining undo runs.
  it("Stop during Undo starts no further undo run", async () => {
    let stop = false;
    const r = rig({ outcome: (req) => (stop ? { ok: false, reason: "cancel", summary: "Stopped.", runId: "run-9" } : {}) });
    // The host's stopNote (steps.ts): the summary that replaces the stopped run bar's "Stopped.".
    const notes: Array<[string, string]> = [];
    (r.ctx as { stopNote?: (id: string, note: string) => void }).stopNote = (id, note) => { notes.push([id, note]); };
    const rows = r.state().rows.filter((x) => x.kind !== "short_label" && x.translatorActions?.includes("fine")).slice(0, 2);
    assert.equal(rows.length, 2);
    await controller.handle("fine", { ids: rows.map((x) => x.id), reason: "correct" }, r.ctx);
    const before = r.runs.length;
    stop = true;
    await controller.handle("undo", null, r.ctx);
    assert.equal(r.runs.length, before + 1, "the second row's undo is not started after Stop");
    // The bar gives the counts only; the card's line offers Undo again for the parts not undone (review fix:
    // Undo had forgotten them, so "press the same button again" could not be done).
    const [id, note] = notes.at(-1)!;
    assert.equal(id, "run-9");
    assert.match(note, /^Stopped\. Done: 0 of 2\. Not done: .+ in .+, .+ in .+\.$/);
    assert.equal(r.state().undos[0].text, "The rest can still be undone.");
    // Undo again (no longer stopped) undoes both rows.
    stop = false;
    const again = r.runs.length;
    await controller.handle("undo", null, r.ctx);
    assert.equal(r.runs.length, again + 2);
    assert.equal(r.state().notice!.text, "Undone.");
  });

  // A10: an outdated row's check is no validator finding, so It's Fine must go through findings accept --check.
  it("an outdated row is marked fine with findings accept --check text.outdated and undone the same way", async () => {
    const check = labelCheck();
    // Built apart, as labelCheck builds its rows: the row type does not list "checks" (it is read loosely).
    const row = { id: "p-old-bye", kind: "outdated" as const, severity: "warning" as const, checks: ["text.outdated"],
      resource: "lib/l10n/app_de.arb", key: "bye", locale: "de", english: "Goodbye for now", value: "Auf Wiedersehen",
      detail: "the English changed since this translation was last changed", known: false, where: [], found_by: ["history"] };
    check.problems.push(row);
    const select = captureSelect();
    try {
      const r = rig({ checks: { project: passed("project", check) },
        outcome: () => ({ json: { schema: "dismiss.v1", check: "text.outdated",
          items: [{ resource: "lib/l10n/app_de.arb", key: "bye", locale: "de" }] } }) });
      assert.ok(r.state().rows.find((x) => x.id === "p-old-bye")!.translatorActions!.includes("fine"));
      await controller.handle("fine", { ids: ["p-old-bye"], reason: "correct" }, r.ctx);
      assert.deepEqual(r.runs[0].args.slice(0, 6), ["findings", "accept", "--select", "SELECT.json", "--check", "text.outdated"]);
      await controller.handle("undo", {}, r.ctx);
      assert.deepEqual(r.runs[1].args.slice(0, 6), ["findings", "unaccept", "--select", "SELECT.json", "--check", "text.outdated"]);
    } finally {
      select.restore();
    }
  });

  // Plan 9.8 (undo, not confirm): the dismissals can be taken back, so the whole group runs on its click.
  it("the whole group runs once with --all on its click and offers Undo", async () => {
    const r = rig({ checks: checks(), outcome: () => answer(["ok", "go", "more"]) });
    await controller.handle("dismissLabels", {}, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.runs[0].args.slice(0, 3), ["findings", "accept", "--all"]);
    assert.equal(r.state().undos.length, 1);
  });

  // Keep All for a rule code: one run on the click (no question), scoped to a language, Undo per check id.
  it("Keep All runs once with --kind and --locale, offers Undo, and ignores a kind it does not cover", async () => {
    const r = rig({ checks: checks(), outcome: () => ({ json: { schema: "dismiss.v1", check: null, kind: "english_left",
      items: [{ resource: "lib/l10n/app_de.arb", key: "ok", locale: "de", check: "english.leftover" },
        { resource: "lib/l10n/app_de.arb", key: "go", locale: "de", check: "english.bracketed" }] } }) });
    await controller.handle("keepKind", { kind: "english_left", locale: "de" }, r.ctx);
    assert.equal(r.confirms.length, 0);
    assert.equal(r.runs.length, 1);
    assert.deepEqual(r.runs[0].args.slice(0, 7), ["findings", "accept", "--all", "--kind", "english_left", "--locale", "de"]);
    assert.equal(r.state().undos.length, 1);
    // Undo takes each check id back with its own run.
    await controller.handle("undo", {}, r.ctx);
    assert.deepEqual(r.runs.slice(1).map((x) => x.args[x.args.indexOf("--check") + 1]).sort(), ["english.bracketed", "english.leftover"]);
    // A kind the action does not cover is never run.
    await controller.handle("keepKind", { kind: "plural_broken", locale: null }, r.ctx);
    assert.equal(r.runs.length, 3);
  });
});

// Bug: the tab kept one Undo, on the notice, so the next line threw it away.
describe("Problems Undo lines", () => {
  const answers = (req: { args: string[] }) => (req.args[0] === "set" && !req.args.includes("--accept-finding") && !req.args.includes("--unaccept-finding")
    ? { json: { schema: "set.v1", backup_run: "set-r1", summary: "Wrote." } }
    : req.args[0] === "restore" ? { json: { schema: "restore.v1", restored: 1, skipped: 0 } } : {});

  it("every reversible action keeps its own Undo past later actions and notices", async () => {
    const r = rig({ outcome: answers });
    await controller.handle("edit", { id: "p-07a8a3536d3d47fe", value: "Hallo {name}" }, r.ctx);
    await controller.handle("fine", { ids: ["p-395ab343889d3764"], reason: "name" }, r.ctx);
    // A plain notice replaces the one before it, never an Undo.
    await controller.handle("openIssue", { id: "gone" }, r.ctx);
    await controller.handle("dismiss", null, r.ctx);
    const undos = r.state().undos;
    assert.deepEqual(undos.map((u) => u.text), ["1 text marked as fine.", "Text written. A backup is kept."]);
    assert.match(undos[0].subject, /^weatherFahrenheit in /);
    // The older one is undone by its id; the newer one stays.
    await controller.handle("undo", { id: undos[1].id }, r.ctx);
    assert.ok(r.runs.some((x) => x.args[0] === "restore" && x.args.includes("--run=set-r1")));
    assert.deepEqual(r.state().undos.map((u) => u.id), [undos[0].id]);
    assert.equal(r.state().notice!.text, "Texts put back as they were: 1.");
    // The close button of a line gives up that Undo alone.
    await controller.handle("dismiss", { id: undos[0].id }, r.ctx);
    assert.deepEqual(r.state().undos, []);
  });

  it("a failed Undo keeps its button, with the reason in its own line", async () => {
    let fail = false;
    const r = rig({ outcome: (req) => (fail ? { ok: false, code: 1, summary: "The file is open elsewhere." } : answers(req)) });
    await controller.handle("fine", { ids: ["p-395ab343889d3764"], reason: "name" }, r.ctx);
    fail = true;
    await controller.handle("undo", { id: r.state().undos[0].id }, r.ctx);
    const line = r.state().undos[0];
    assert.equal(line.tone, "bad");
    assert.match(line.text, /^Not undone: 1\./);
    assert.equal(line.busy, undefined);
    assert.equal(r.state().notice, null);
    fail = false;
    await controller.handle("undo", { id: line.id }, r.ctx);
    assert.deepEqual(r.state().undos, []);
  });

  it("alike results show once, and the older one returns after the newer is undone", async () => {
    const r = rig({ outcome: answers });
    await controller.handle("edit", { id: "p-07a8a3536d3d47fe", value: "Hallo {name}" }, r.ctx);
    r.checks.project = passed("project", fixture<ProjectCheck>("project-check.ok.json"), LATER);
    await controller.handle("edit", { id: "p-07a8a3536d3d47fe", value: "Servus {name}" }, r.ctx);
    const first = r.state().undos;
    assert.equal(first.length, 1);
    await controller.handle("undo", { id: first[0].id }, r.ctx);
    assert.equal(r.state().undos.length, 1);
    assert.notEqual(r.state().undos[0].id, first[0].id);
  });

  it("an Undo under a newer change of the same text stays and says to undo that one first", async () => {
    let skipped = false;
    const r = rig({ outcome: (req) => (req.args[0] === "restore" && skipped ? { json: { schema: "restore.v1", restored: 0, skipped: 1 } } : answers(req)) });
    await controller.handle("edit", { id: "p-07a8a3536d3d47fe", value: "Hallo {name}" }, r.ctx);
    const older = r.state().undos[0].id;
    r.checks.project = passed("project", fixture<ProjectCheck>("project-check.ok.json"), LATER);
    await controller.handle("edit", { id: "p-07a8a3536d3d47fe", value: "Servus {name}" }, r.ctx);
    skipped = true;
    await controller.handle("undo", { id: older }, r.ctx);
    skipped = false;
    await controller.handle("undo", { id: r.state().undos[0].id }, r.ctx);
    assert.equal(r.state().undos[0].id, older);
    assert.match(r.state().undos[0].text, /Undo the newer change first/);
  });
});

// Run Again of a meaning check blocked by a stopped Ollama.
describe("Problems: Run Again of a blocked meaning check", () => {
  it("declares its confirmation, leaves no notice, and the same question starts the same run", async () => {
    const r = rig({ dev: true, outcome: () => ({ ok: false, code: 2, summary: "Ollama is not running.",
      cause: { code: "ollama_not_running" } as RunOutcome["cause"] }) });
    await controller.handle("meaning", { ids: ["p-07a8a3536d3d47fe"] }, r.ctx);
    await r.click();
    assert.equal((r.runs[0] as { repeat?: unknown }).repeat, "confirm");
    assert.ok(!JSON.stringify(r.state()).includes("Ollama is not running"));
    // No repeat hook: the host asks the very confirmation that was clicked.
    assert.equal(controller.repeat, undefined);
    r.ctx.askConfirm(r.confirms[0]);
    assert.equal(r.runs.length, 1);
    await r.click();
    assert.deepEqual(r.runs[1].args, r.runs[0].args);
    assert.equal(r.runs[1].ownerGo, true);
  });
});

/** A bare row for the path tests: only the fields the steps read. */
function pathRow(id: string, key: string, over: Partial<RowView> = {}): RowView {
  return { id, group: "g", severity: "broken", kind: "plural_broken", key, locale: "de", resource: "app", english: "", value: "",
    detail: "", known: false, where: [], repair: null, dynamic: false, words: [], allow: null, actions: [], issue: null, ...over } as RowView;
}

/** A repair for pathRow: by rule (no check) or a suggestion to check. */
const fixOf = (needsReview: boolean): RowView["repair"] =>
  ({ id: "r", kind: "plural", before: "", after: "", highlight: { before: [], after: [] }, needsReview } as unknown as RowView["repair"]);

// Plan 4.7b requirement 2: each broken text in exactly one step, the first that can finish it, so the counts add up.
describe("Problems guided path", () => {
  it("puts each broken text in one step: rule, check, or hand when any row has no fix", () => {
    const steps = brokenSteps([
      pathRow("a1", "a", { repair: fixOf(false) }),
      pathRow("b1", "b", { repair: fixOf(true) }), pathRow("b2", "b", { repair: fixOf(false) }),
      pathRow("c1", "c", { repair: fixOf(true) }), pathRow("c2", "c"),
      pathRow("w1", "w", { severity: "warning" }),
    ]);
    assert.deepEqual(steps.map((s) => [s.id, s.texts, s.ids]), [["rule", 1, ["a1"]], ["check", 1, ["b1", "b2"]], ["hand", 1, ["c1", "c2"]]]);
  });

  // Review fix: a held row stands in for a broken text (one text, one row); the text stays on the path, by hand.
  it("a held row standing in for a broken text counts in the hand step; other held rows do not", () => {
    const rows = [pathRow("a1", "a", { repair: fixOf(false) }), pathRow("h1", "h", { severity: "warning", kind: HELD }),
      pathRow("h2", "x", { severity: "warning", kind: HELD })];
    const steps = brokenSteps(rows, new Set(["h1"]));
    assert.deepEqual(steps.map((s) => [s.id, s.texts, s.ids]), [["rule", 1, ["a1"]], ["check", 0, []], ["hand", 1, ["h1"]]]);
  });

  it("marks only rows from the export that have no place of use", () => {
    const rows = [pathRow("e1", "a"), pathRow("e2", "b", { where: [{ label: "x:1", ref: "r" }] }), pathRow("c1", "c")];
    const marked = withPlacesUnknown(rows, new Set(["e1", "e2"]));
    assert.deepEqual(marked.map((r) => r.placesUnknown), [true, undefined, undefined]);
    // Nothing from the export: the same rows, unmarked.
    assert.deepEqual(withPlacesUnknown(rows, new Set()), rows);
  });

  it("the tab's broken path keeps a held broken text in its total", () => {
    const check = fixture<ProjectCheck>("project-check.ok.json");
    const broken = check.problems.find((p) => p.severity === "broken")!;
    const held = { resource: broken.resource, key: broken.key, locale: broken.locale, model: "qwen3.5:9b", english: broken.english,
      file: broken.resource, line: 3, why: "plural_number_outside", draft: null };
    const flutter = passed("flutter", { project: "my_app", languages: [], planError: null, regional: null, regionalError: null,
      flutter: true, manifest: null, manifestError: null, held: [held] } as unknown);
    const r = rig({ checks: { flutter } });
    const path = r.state().path!;
    // The check's row stepped aside for the held row, and the counts still add up to the check's broken total.
    assert.equal(path.steps.reduce((n, s) => n + s.texts, 0) + path.unlisted, r.state().totals.broken);
    const heldRow = r.state().rows.find((x) => x.kind === HELD)!;
    assert.ok(path.steps.find((s) => s.id === "hand")!.ids.includes(heldRow.id));
  });

  it("orders warning steps by size, counts each text once, and folds past three kinds into Other", () => {
    const rows = [
      pathRow("e1", "e1", { severity: "warning", kind: "english_left" }), pathRow("e2", "e2", { severity: "warning", kind: "english_left" }),
      pathRow("e3", "e3", { severity: "warning", kind: "english_left" }), pathRow("e3b", "e3", { severity: "warning", kind: "brand_changed" }),
      pathRow("b1", "b1", { severity: "warning", kind: "brand_changed" }), pathRow("b2", "b2", { severity: "warning", kind: "brand_changed" }),
      pathRow("s1", "s1", { severity: "warning", kind: "script_wrong" }), pathRow("g1", "g1", { severity: "warning", kind: "garbage" }),
      // Outside the warning total: never a step.
      pathRow("h1", "h1", { severity: "warning", kind: "plural_held" }),
    ];
    assert.deepEqual(warningSteps(rows).map((s) => [s.id, s.texts]), [["english_left", 3], ["brand_changed", 2], ["other", 2]]);
  });

  it("keeps the total of a path while texts are written, and has no path when nothing is left", () => {
    assert.deepEqual(pathView("broken", [{ id: "rule", texts: 2, ids: [] }], 1, 9), { level: "broken", total: 9, done: 6, left: 3,
      steps: [{ id: "rule", texts: 2, ids: [] }], unlisted: 1 });
    assert.equal(pathView("broken", [{ id: "rule", texts: 0, ids: [] }], 0, 9), null);
  });

  it("the tab's path counts every broken text, and progress moves when a fix by rule is written", async () => {
    const sel = captureSelect();
    try {
      // Owner decision (2026-12-14): the plural fix is a fix by rule too, so both fixable texts are in the rule step.
      const r = rig({ outcome: () => ({ json: { schema: "repair-apply.v1", written: ["r-cf02e30e93e799a2", "r-1eedd2bae29ffd39"], refused: [], backup: "B/repair-x" } }) });
      const before = r.state().path!;
      assert.equal(before.level, "broken");
      assert.equal(before.steps.reduce((n, s) => n + s.texts, 0) + before.unlisted, r.state().totals.broken);
      assert.deepEqual([before.done, before.total], [0, before.left]);
      const rule = before.steps.find((s) => s.id === "rule")!;
      await controller.handle("fix", { ids: rule.ids }, r.ctx);
      const after = r.state().path!;
      assert.ok(rule.texts >= 2, "the plural fix's text is in the rule step");
      assert.deepEqual([after.done, after.total, after.left], [rule.texts, before.total, before.left - rule.texts]);
      assert.equal(after.steps.find((s) => s.id === "rule")!.texts, 0);
    } finally {
      sel.restore();
    }
  });

  // Item 28: an older window would write with rules the installed version knows are wrong. The state carries the
  // sentence for the block, and a stale Fix or Accept click runs nothing and says what to do.
  it("in an out-of-date window the state carries the sentence and Fix and Accept run nothing", async () => {
    const r = rig();
    r.ctx.outdated = () => ({ running: "0.4.2", installed: "0.4.3" });
    assert.equal(r.state().outdated!.text, "This window runs Saropa Translate 0.4.2; 0.4.3 is installed.");
    await controller.handle("fix", { ids: ["p-d68b22b2b420118f"] }, r.ctx);
    await controller.handle("accept", { ids: ["p-7690cf30b2fb2895"] }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.equal(r.state().notice!.tone, "warn");
    assert.match(r.state().notice!.text, /0\.4\.3 is installed\. Reload the window/);
    assert.deepEqual(r.state().notice!.fix, { label: "Reload Window", command: "workbench.action.reloadWindow" });
  });
});

// Plan 4.7a R-P1 to R-P3 and R-P10: Export for AI writes the problems file (read only) and keeps its result line; the
// AI's answers come back through Review's import, with who wrote them, a backup, refused rows and Undo.
/** A run id the screen names before an import writes, in the tool's own form (reviewModel.newImportRunId). */
const RUN_ID = /^import-\d{8}T\d{6}Z-[0-9a-f]{8}$/;

describe("Problems export for AI and import", () => {
  const RESULT = { schema: "problems-export-result.v1", file: "D:\\my_app\\reports\\problems-for-ai-1.json", scope: "all", problems: 62, unused: 1,
    counts: {} };

  it("exports every problem, the shown filters or the ticked ids, read only, and keeps the result line", async () => {
    const sel = captureSelect();
    try {
      const r = rig({ outcome: () => ({ json: RESULT }) });
      await controller.handle("export", {}, r.ctx);
      assert.deepEqual(r.runs[0].args, ["problems_export", "my_app", "--json"]);
      assert.equal(r.runs[0].writesProject, undefined, "the export writes nothing in the project");
      // Owner rule: the whole path, so the file can be handed to an AI by its path; Copy Path copies the same path.
      assert.equal(r.state().exported!.text, `Exported 62 problems (all problems) to ${RESULT.file}.`);
      assert.equal(r.state().exported!.path, RESULT.file);
      await controller.handle("export", { filters: { severity: "warning", locale: "de", kind: "nope", search: "Hallo", includeKnown: false } }, r.ctx);
      // An unknown kind is not passed on; the rest are.
      assert.deepEqual(r.runs[1].args, ["problems_export", "my_app", "--severity", "warning", "--locale", "de", "--search", "Hallo", "--json"]);
      assert.match(r.state().exported!.text, /\(shown problems\)/);
      await controller.handle("export", { ids: ["p-d68b22b2b420118f"] }, r.ctx);
      assert.deepEqual(r.runs[2].args, ["problems_export", "my_app", "--select", "SELECT.json", "--json"]);
      assert.deepEqual(JSON.parse(sel.texts[0]), ["p-d68b22b2b420118f"]);
      assert.deepEqual(sel.removed, ["SELECT.json"]);
      await controller.handle("dismissExport", {}, r.ctx);
      assert.equal(r.state().exported, null);
    } finally {
      sel.restore();
    }
  });

  it("imports an AI's answers with --origin ai on its click, lists refused rows and offers Undo", async () => {
    const saved = { ...reviewHooks };
    try {
      const removed: string[] = [];
      reviewHooks.pickFile = async () => "D:\\answers.json";
      reviewHooks.readText = () => JSON.stringify({ overrides: [{ locale: "de", key: "greetingName", from_value: "Hallo", new_value: "Hallo {name}", reason: "x" }] });
      reviewHooks.writeTemp = () => "CORR.json";
      reviewHooks.removeTemp = (file) => { removed.push(file); };
      const r = rig({ outcome: (req) => (req.args.includes("--dry-run")
        ? { json: { schema: "import.v1", dry_run: true, counts: { apply: 1 }, problems: [] } }
        : { json: { schema: "import.v1", dry_run: false, counts: { apply: 1, drift: 1 }, run_id: "import-1",
          problems: [{ status: "drift", locale: "fr", key: "appTitle", reason: "The text changed since the export." }] } }) });
      await controller.handle("importCorrections", { origin: "ai" }, r.ctx);
      assert.deepEqual(r.runs[0].args, ["import_overrides", "my_app", "CORR.json", "--origin", "ai", "--dry-run", "--json"]);
      // Plan 6b (R-P10): the read-only check, then the write on the same click; Undo stands on the result line.
      assert.equal(r.confirms.length, 0);
      // The write names its backup run before it starts (--run-id), so a Stop part-way can still be undone.
      assert.deepEqual(r.runs[1].args, ["import_overrides", "my_app", "CORR.json", "--origin", "ai", "--run-id", r.runs[1].args[6], "--json"]);
      assert.match(r.runs[1].args[6], RUN_ID);
      assert.equal(r.runs[1].writesProject, true);
      // Fix: exit 1 (rows left out) showed "The run did not finish, and gave no reason." on the run bar beside this
      // card's result; the card's result line is now the one verdict.
      assert.equal(r.runs[1].resultInTab, true);
      assert.deepEqual(removed, ["CORR.json"]);
      const s = r.state();
      // Item 10: each left-out row names the listed problem row of the same text and language, when one is listed.
      const listed = s.rows.find((x) => x.locale === "fr" && x.key === "appTitle" && x.translatorActions!.includes("edit"));
      assert.deepEqual(s.importRefused, [{ label: "fr · appTitle", reason: "The text changed since the export.", id: listed ? listed.id : null }]);
      assert.equal(s.undos.length, 1);
      assert.match(s.undos[0].text, /Corrections imported: 1\. Not imported: 1/);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  it("offers Accept as Translated on rows refused only for matching the English, keeps them with Undo", async () => {
    const saved = { ...reviewHooks };
    try {
      const temps: string[] = [];
      reviewHooks.pickFile = async () => "D:\answers.json";
      reviewHooks.readText = () => JSON.stringify({ overrides: [{ locale: "es", key: "confirmNo", from_value: null, new_value: "No", reason: "x" }] });
      reviewHooks.writeTemp = (_name, body) => { temps.push(body); return "CORR.json"; };
      reviewHooks.removeTemp = () => undefined;
      const same = { status: "refused", locale: "es", key: "confirmNo", path: "lib/l10n/app_es.arb", reason: "The answer is the same as the English text.",
        same_as_english: true, override: { locale: "es", key: "confirmNo", resource: "lib/l10n/app_es.arb", from_value: null, new_value: "No", reason: "x" } };
      const other = { status: "refused", locale: "fr", key: "appTitle", path: "lib/l10n/app_fr.arb", reason: "A placeholder is missing.", same_as_english: false };
      const r = rig({ outcome: (req) => (req.args[0] === "restore"
        ? { json: { schema: "restore.v1", project: "my_app", restored: 1, skipped: 0 } }
        : req.args.includes("--accept-english")
        // `changes` names the written row (import.v1), as the tool reports it: only a written row is undone back to the list.
        ? { json: { schema: "import.v1", dry_run: false, counts: { apply: 1 }, accepted: 1, run_id: "import-9", problems: [],
          changes: [{ status: "apply", locale: "es", key: "confirmNo", path: "lib/l10n/app_es.arb", row: 0, from: null, to: "No", accepted: true }] } }
        : { json: { schema: "import.v1", dry_run: true, counts: { apply: 0 }, problems: [same, other] } }) });
      // Nothing can be written: only the check runs, and the left-out rows are listed.
      await controller.handle("importCorrections", { origin: "ai" }, r.ctx);
      assert.equal(r.runs.length, 1);
      const listed = r.state().importRefused!;
      // Only the same-as-English row carries the Accept token; a placeholder failure never does.
      assert.equal(listed.find((x) => x.label === "es · confirmNo")!.accept, "es|lib/l10n/app_es.arb|confirmNo");
      assert.equal(listed.find((x) => x.label === "fr · appTitle")!.accept, undefined);
      await controller.handle("acceptEnglish", { row: "es|lib/l10n/app_es.arb|confirmNo" }, r.ctx);
      // The same import, with only that answer, the import's origin and --accept-english all; no confirm (Undo).
      assert.deepEqual(r.runs[1].args, ["import_overrides", "my_app", "CORR.json", "--origin", "ai", "--accept-english", "all", "--run-id", r.runs[1].args[8], "--json"]);
      assert.match(r.runs[1].args[8], RUN_ID);
      assert.deepEqual(JSON.parse(temps[temps.length - 1]), { overrides: [same.override] });
      assert.equal(r.runs[1].writesProject, true);
      assert.equal(r.confirms.length, 0);
      const s = r.state();
      // The kept row leaves the list; the other stays with its reason.
      assert.deepEqual(s.importRefused!.map((x) => x.label), ["fr · appTitle"]);
      assert.equal(s.undos.length, 1);
      assert.equal(s.undos[0].text, "Kept as translated: 1.");
      // A stale click still says something.
      await controller.handle("acceptEnglish", { row: "es|lib/l10n/app_es.arb|confirmNo" }, r.ctx);
      assert.equal(r.state().notice!.text, "That row is no longer waiting to be accepted.");
      // Undo restores that run with protected texts (the accepted text is the owner's), and lists the row again.
      await controller.handle("undo", {}, r.ctx);
      const undoRun = r.runs[r.runs.length - 1];
      assert.equal(undoRun.args[0], "restore");
      assert.ok(undoRun.args.includes("--run=import-9"), undoRun.args.join(" "));
      assert.ok(undoRun.args.includes("--include-protected"), undoRun.args.join(" "));
      assert.equal(r.state().undos.length, 0);
      assert.equal(r.state().importRefused!.find((x) => x.label === "es · confirmNo")!.accept, "es|lib/l10n/app_es.arb|confirmNo");
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  it("says an import stopped part-way, with the tool's own reason, instead of a complete result", async () => {
    const saved = { ...reviewHooks };
    try {
      reviewHooks.pickFile = async () => "D:\\answers.json";
      reviewHooks.readText = () => JSON.stringify({ overrides: [{ locale: "de", key: "greetingName", from_value: null, new_value: "Hallo {name}", reason: "x" }] });
      reviewHooks.writeTemp = () => "CORR.json";
      reviewHooks.removeTemp = () => undefined;
      const summary = "Answers written: 1. The import stopped part-way: disk full. Not done: 1. Texts already written are kept; import the file again.";
      const r = rig({ outcome: (req) => (req.args.includes("--dry-run")
        ? { json: { schema: "import.v1", dry_run: true, counts: { apply: 2 }, problems: [] } }
        : { json: { schema: "import.v1", dry_run: false, counts: { apply: 1 }, run_id: "import-2", problems: [],
          error: "disk full", not_attempted: 1, summary } }) });
      await controller.handle("importCorrections", { origin: "ai" }, r.ctx);
      const s = r.state();
      // The written part keeps its Undo; the line names the stop and its fix, not "Corrections imported: 1."
      assert.equal(s.undos.length, 1);
      assert.equal(s.undos[0].text, summary);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  /** Two rows refused only for matching the English, listed by a check, ready for Accept All as Translated. */
  const SAME = ["confirmNo", "confirmYes"].map((key) => ({ status: "refused", locale: "es", key, path: "lib/l10n/app_es.arb",
    reason: "The answer is the same as the English text.", same_as_english: true,
    override: { locale: "es", key, resource: "lib/l10n/app_es.arb", from_value: null, new_value: key, reason: "x" } }));

  /**
   * The tool's answers after a Stop before the first write, or null for a run that is not a restore: the preview
   * finds no backup (exit 2, no document) and the run list does not name the run.
   */
  function noBackup(req: { args: string[] }): Record<string, unknown> | null {
    if (req.args[0] !== "restore") {
      return null;
    }
    return req.args.some((a) => a.startsWith("--run="))
      ? { ok: false, code: 2, json: null, summary: "No backup of the run." }
      : { json: { schema: "restore.v1", project: "my_app", runs: [] } };
  }

  /**
   * The tool's answers about a stopped run that wrote `items` (restore.v1 preview), or null for a run that is not a
   * restore; an Undo (--apply) puts back one text.
   */
  function wrote(req: { args: string[] }, items: { resource: string; key: string; locale: string; status: string }[]): Record<string, unknown> | null {
    if (req.args[0] !== "restore") {
      return null;
    }
    return req.args.includes("--apply")
      ? { json: { schema: "restore.v1", project: "my_app", restored: items.length, skipped: 0 } }
      : { json: { schema: "restore.v1", project: "my_app", run: "x", items, refused: null, created: [] } };
  }

  /** A rig whose import check lists SAME and whose accept run answers with `accept`; the hooks are faked for the run. */
  async function listedSame(accept: (req: { args: string[] }) => Record<string, unknown>) {
    reviewHooks.pickFile = async () => "D:\\answers.json";
    reviewHooks.readText = () => JSON.stringify({ overrides: SAME.map((p) => p.override) });
    reviewHooks.writeTemp = () => "CORR.json";
    reviewHooks.removeTemp = () => undefined;
    const r = rig({ outcome: (req) => (req.args.includes("--accept-english") || req.args[0] === "restore" ? accept(req)
      : { json: { schema: "import.v1", dry_run: true, counts: { apply: 0 }, problems: SAME } }) });
    await controller.handle("importCorrections", { origin: "ai" }, r.ctx);
    assert.equal(r.state().importRefused!.length, 2);
    return r;
  }

  // Review fix: an interrupted accept run removed every chosen row, also those it never reached.
  it("Accept as Translated stopped part-way by an error keeps the rows it never reached, and says why", async () => {
    const saved = { ...reviewHooks };
    try {
      const summary = "Answers written: 1. The import stopped part-way: disk full. Not done: 1. Texts already written are kept; import the file again.";
      const r = await listedSame(() => ({ ok: false, code: 2, json: { schema: "import.v1", dry_run: false, counts: { apply: 1 }, accepted: 1,
        run_id: "import-3", problems: [], error: "disk full", not_attempted: 1, summary,
        changes: [{ status: "apply", locale: "es", key: "confirmNo", path: "lib/l10n/app_es.arb", row: 0, from: null, to: "confirmNo", accepted: true }] } }));
      await controller.handle("acceptEnglish", {}, r.ctx);
      const s = r.state();
      // Before: both rows left the list. After: the unreached row stays, with its Accept button.
      assert.deepEqual(s.importRefused!.map((x) => [x.label, x.accept]), [["es · confirmYes", "es|lib/l10n/app_es.arb|confirmYes"]]);
      // The tool's sentence, as a warning with Undo for the written part, never "Kept as translated: 1." in green.
      assert.equal(s.undos[0].text, summary);
      assert.equal(s.undos[0].tone, "warn");
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  // Review fix: the result was merged into whatever list stood after the run, so a Dismiss during it was undone.
  it("Accept as Translated leaves a list dismissed during its run alone", async () => {
    const saved = { ...reviewHooks };
    try {
      let r: Awaited<ReturnType<typeof listedSame>> | null = null;
      r = await listedSame(() => {
        // The owner closes the import card while the accept run goes.
        void controller.handle("dismissExport", {}, r!.ctx);
        return { json: { schema: "import.v1", dry_run: false, counts: { refused: 1 }, accepted: 0, problems: [SAME[1]], changes: [] } };
      });
      await controller.handle("acceptEnglish", {}, r.ctx);
      // Before: the run's refused row came back under the closed card. After: the dismissed list stays empty.
      assert.deepEqual(r.state().importRefused, []);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  // Review fix: Undo listed the accepted rows again although it skipped texts changed since.
  it("Undo of Accept as Translated that skipped a changed text does not list the rows again", async () => {
    const saved = { ...reviewHooks };
    try {
      const r = await listedSame((req) => (req.args[0] === "restore"
        ? { json: { schema: "restore.v1", project: "my_app", restored: 0, skipped: 1 } }
        : { json: { schema: "import.v1", dry_run: false, counts: { apply: 1 }, accepted: 1, run_id: "import-4", problems: [],
          changes: [{ status: "apply", locale: "es", key: "confirmNo", path: "lib/l10n/app_es.arb", row: 0, from: null, to: "confirmNo", accepted: true }] } }));
      await controller.handle("acceptEnglish", { row: "es|lib/l10n/app_es.arb|confirmNo" }, r.ctx);
      assert.deepEqual(r.state().importRefused!.map((x) => x.label), ["es · confirmYes"]);
      await controller.handle("undo", {}, r.ctx);
      // The skipped text stays as it is now; its row is not offered for an accept against text the file no longer holds.
      assert.deepEqual(r.state().importRefused!.map((x) => x.label), ["es · confirmYes"]);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  // Review fix: Stop read as a red failure on the check, the import and Accept as Translated.
  it("Stop on the import check, the import and Accept as Translated is a neutral line", async () => {
    const saved = { ...reviewHooks };
    try {
      const stop = { ok: false, code: null, reason: "cancel" as const, json: null, summary: "Stopped." };
      reviewHooks.pickFile = async () => "D:\\answers.json";
      reviewHooks.readText = () => JSON.stringify({ overrides: SAME.map((p) => p.override) });
      reviewHooks.writeTemp = () => "CORR.json";
      reviewHooks.removeTemp = () => undefined;
      const check = rig({ outcome: () => stop });
      await controller.handle("importCorrections", { origin: "ai" }, check.ctx);
      assert.equal(check.state().notice!.tone, "neutral");
      assert.equal(check.state().notice!.text, "Check stopped. Nothing was written. Use Import Corrections to check the file again.");
      // A Stop before the first write: the run has no backup, so the run list does not name it.
      const write = rig({ outcome: (req) => (req.args.includes("--dry-run")
        ? { json: { schema: "import.v1", dry_run: true, counts: { apply: 2 }, problems: [] } } : noBackup(req) ?? stop) });
      await controller.handle("importCorrections", { origin: "ai" }, write.ctx);
      assert.equal(write.state().notice!.tone, "neutral");
      assert.equal(write.state().notice!.text, "Import stopped before it wrote anything. Use Import Corrections to import the file again.");
      const accept = await listedSame((req) => noBackup(req) ?? stop);
      await controller.handle("acceptEnglish", {}, accept.ctx);
      assert.equal(accept.state().notice!.tone, "neutral");
      assert.equal(accept.state().notice!.text, "Accept as Translated stopped before it wrote anything. The rows are still listed.");
      // The rows stay listed for another try.
      assert.equal(accept.state().importRefused!.length, 2);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  /** The import's hooks, faked: one answer file whose check finds `count` texts to write. */
  function fakeImportFile(): void {
    reviewHooks.pickFile = async () => "D:\\answers.json";
    reviewHooks.readText = () => JSON.stringify({ overrides: [{ locale: "de", key: "greetingName", from_value: null, new_value: "Hallo {name}", reason: "x" }] });
    reviewHooks.writeTemp = () => "CORR.json";
    reviewHooks.removeTemp = () => undefined;
  }

  const STOP = { ok: false, code: null, reason: "cancel" as const, json: null, summary: "Stopped." };
  const DRY = { json: { schema: "import.v1", dry_run: true, counts: { apply: 2 }, problems: [] } };

  // Review fix (second round): a Stop part-way offered no Undo, although the written part had a backup.
  it("Stop part-way through an import says how many texts it wrote and offers Undo of that run", async () => {
    const saved = { ...reviewHooks };
    try {
      fakeImportFile();
      const items = [{ resource: "lib/l10n/app_de.arb", key: "greetingName", locale: "de", status: "ready" }];
      const r = rig({ outcome: (req) => (req.args.includes("--dry-run") ? DRY : wrote(req, items) ?? STOP) });
      await controller.handle("importCorrections", { origin: "ai" }, r.ctx);
      const id = r.runs[1].args[6];
      assert.match(id, RUN_ID);
      // The read-only look at the run's backup, by the id named before the write; it writes nothing.
      assert.deepEqual(r.runs[2].args, ["restore", "my_app", `--run=${id}`, "--json"]);
      assert.equal(r.runs[2].writesProject, undefined);
      const s = r.state();
      assert.equal(s.undos.length, 1);
      assert.equal(s.undos[0].tone, "neutral");
      assert.equal(s.undos[0].text, "Import stopped. Written before the stop: 1; the rest was not imported. Undo takes the written texts back; use Import Corrections to import the rest.");
      await controller.handle("undo", {}, r.ctx);
      const undo = r.runs[r.runs.length - 1];
      assert.ok(undo.args.includes(`--run=${id}`) && undo.args.includes("--apply"), undo.args.join(" "));
      assert.equal(r.state().undos.length, 0);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  it("a Stop whose written part cannot be read says where it can still be seen and undone", async () => {
    const saved = { ...reviewHooks };
    try {
      fakeImportFile();
      const unread = { ok: false, code: 2, json: null, summary: "The backups folder could not be read.", log: "D:\\logs\\r.log" };
      const r = rig({ outcome: (req) => (req.args.includes("--dry-run") ? DRY : req.args[0] === "restore" ? unread : STOP) });
      await controller.handle("importCorrections", { origin: "ai" }, r.ctx);
      const n = r.state().notice!;
      // A warning with its fix: where the run is listed and can be undone by hand (style guide 7.11).
      assert.equal(n.tone, "warn");
      assert.equal(n.text, `Import stopped. What it wrote could not be read: The backups folder could not be read. Open [Review](tab:review), Restore From Backup, to see and undo run ${r.runs[1].args[6]}.`);
      assert.ok(n.logRef);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  // Code review: three ways a stopped import's line could say more than it knew.
  it("a stopped import's line never claims more than the backup shows", async () => {
    const saved = { ...reviewHooks };
    try {
      fakeImportFile();
      const line = async (answer: (req: { args: string[] }) => Record<string, unknown> | null) => {
        const r = rig({ outcome: (req) => (req.args.includes("--dry-run") ? DRY : answer(req) ?? STOP) });
        await controller.handle("importCorrections", { origin: "ai" }, r.ctx);
        return r.state();
      };
      // A backup with no recorded text: the stop may have come between a file write and its record.
      let s = await line((req) => wrote(req, []));
      assert.equal(s.notice!.tone, "warn");
      assert.match(s.notice!.text, /^Import stopped\. What it wrote could not be read: The backup was made, but no written text was recorded\. Open \[Review\]/);
      // The look stopped by the person too: said as such, not as a failure without a reason.
      s = await line((req) => (req.args[0] === "restore" ? STOP : null));
      assert.match(s.notice!.text, /could not be read: Reading it was stopped too\. Open \[Review\]/);
      // An AI import's Undo leaves protected texts alone, so a protected text alone offers no Undo.
      s = await line((req) => wrote(req, [{ resource: "lib/l10n/app_de.arb", key: "greetingName", locale: "de", status: "protected" }]));
      assert.equal(s.undos.length, 0);
      assert.equal(s.notice!.text, "Import stopped. Written before the stop: 1; the rest was not imported. Use Import Corrections to import the rest.");
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  it("Stop part-way through Accept as Translated takes the written rows off the list, keeps the rest, and Undo lists them again", async () => {
    const saved = { ...reviewHooks };
    try {
      const items = [{ resource: "lib/l10n/app_es.arb", key: "confirmNo", locale: "es", status: "protected" }];
      const r = await listedSame((req) => wrote(req, items) ?? STOP);
      await controller.handle("acceptEnglish", {}, r.ctx);
      const s = r.state();
      assert.deepEqual(s.importRefused!.map((x) => x.label), ["es · confirmYes"]);
      assert.equal(s.undos[0].text, "Accept as Translated stopped. Kept as translated before the stop: 1; the rows still listed were not reached. Undo takes the kept texts back.");
      await controller.handle("undo", {}, r.ctx);
      const undo = r.runs[r.runs.length - 1];
      assert.ok(undo.args.includes("--include-protected"), undo.args.join(" "));
      assert.deepEqual(r.state().importRefused!.map((x) => x.label).sort(), ["es · confirmNo", "es · confirmYes"]);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  it("a Stop that arrives after the tool's report uses the report", async () => {
    const saved = { ...reviewHooks };
    try {
      const r = await listedSame(() => ({ ...STOP, json: { schema: "import.v1", dry_run: false, counts: { apply: 2 }, accepted: 2, run_id: "import-7",
        problems: [], changes: SAME.map((p) => ({ status: "apply", locale: "es", key: p.key, path: p.path, row: 0, from: null, to: p.key, accepted: true })) } }));
      await controller.handle("acceptEnglish", {}, r.ctx);
      // The document is the whole truth: no look at the backup, and the result is the run's own.
      assert.ok(!r.runs.some((x) => x.args[0] === "restore"));
      assert.equal(r.state().undos[0].text, "Kept as translated: 2.");
      assert.deepEqual(r.state().importRefused, []);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  // Review fix (second round): an Undo that rebuilt the list during the run made the array test skip the merge.
  it("Accept as Translated still merges its result when an Undo rebuilt the list during the run", async () => {
    const saved = { ...reviewHooks };
    try {
      let r: Awaited<ReturnType<typeof listedSame>> | null = null;
      const again = { ...SAME[1], reason: "The text changed since the check." };
      r = await listedSame(() => {
        // What an Undo of an earlier accept does to the list: a new array holding the same rows.
        const mem = r!.ctx.memory as { importRefused: unknown[] };
        mem.importRefused = [...mem.importRefused];
        return { json: { schema: "import.v1", dry_run: false, counts: { apply: 1, drift: 1 }, accepted: 1, run_id: "import-5", problems: [again],
          changes: [{ status: "apply", locale: "es", key: "confirmNo", path: "lib/l10n/app_es.arb", row: 0, from: null, to: "confirmNo", accepted: true }] } };
      });
      await controller.handle("acceptEnglish", {}, r.ctx);
      // Before: both rows stayed with their old reasons. After: the kept row left; the refused one has the run's reason.
      assert.deepEqual(r.state().importRefused!.map((x) => [x.label, x.reason]), [["es · confirmYes", "The text changed since the check."]]);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  // Review fix (second round): a row the run found already done left the list with no word about it.
  it("a finished accept counts the rows the file already held", async () => {
    const saved = { ...reviewHooks };
    try {
      const r = await listedSame(() => ({ json: { schema: "import.v1", dry_run: false, counts: { apply: 1, done: 1 }, accepted: 1, run_id: "import-6", problems: [],
        changes: [{ status: "apply", locale: "es", key: "confirmNo", path: "lib/l10n/app_es.arb", row: 0, from: null, to: "confirmNo", accepted: true }] } }));
      await controller.handle("acceptEnglish", {}, r.ctx);
      assert.equal(r.state().undos[0].text, "Kept as translated: 1. Already in the file, so nothing changed for them: 1.");
      assert.deepEqual(r.state().importRefused, []);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });

  // Review fix (second round): rows were matched by language and text ID, so two files holding one ID mixed up.
  it("two files holding the same text ID in one language are told apart by their file", async () => {
    const saved = { ...reviewHooks };
    try {
      const twin = { ...SAME[0], path: "lib/l10n/extra_es.arb", override: { ...SAME[0].override, resource: "lib/l10n/extra_es.arb" } };
      reviewHooks.pickFile = async () => "D:\\answers.json";
      reviewHooks.readText = () => JSON.stringify({ overrides: [SAME[0].override, twin.override] });
      reviewHooks.writeTemp = () => "CORR.json";
      reviewHooks.removeTemp = () => undefined;
      // Interrupted after the first file: the second file's row was never reached.
      const r = rig({ outcome: (req) => (req.args.includes("--accept-english")
        ? { ok: false, code: 2, json: { schema: "import.v1", dry_run: false, counts: { apply: 1 }, accepted: 1, run_id: "import-8", problems: [],
          error: "disk full", not_attempted: 1, summary: "Stopped part-way.",
          changes: [{ status: "apply", locale: "es", key: "confirmNo", path: "lib/l10n/app_es.arb", row: 0, from: null, to: "confirmNo", accepted: true }] } }
        : { json: { schema: "import.v1", dry_run: true, counts: { apply: 0 }, problems: [SAME[0], twin] } }) });
      await controller.handle("importCorrections", { origin: "ai" }, r.ctx);
      await controller.handle("acceptEnglish", {}, r.ctx);
      // Before: the write to app_es.arb marked the extra_es.arb row as kept too, and it left the list.
      assert.deepEqual(r.state().importRefused!.map((x) => x.accept), ["es|lib/l10n/extra_es.arb|confirmNo"]);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });
});

// Style guide 7.14: a failure of Keep in English, Hide Known Problems, Remove Bad Translations and Check Meaning was said
// twice in the clicked card, on the run bar and on the tab's line. Each is now said once.
describe("Problems run failures said once", () => {
  const FAIL = { ok: false, code: 1, reason: "exit" as const, json: null, summary: "The tool refused.", log: "D:\\logs\\x.log" };

  it("Keep in English, Hide Known Problems and Remove Bad Translations say a failure on the tab line only, with the log", async () => {
    for (const [op, args] of [["keepWord", { id: "p-395ab343889d3764", word: "Fahrenheit" }], ["hideKnown", null], ["forgetBad", null]] as const) {
      const r = rig({ outcome: () => FAIL });
      await controller.handle(op, args, r.ctx);
      // The run bar steps aside once the run ends (resultInTab): the line below is the one place the failure is said.
      assert.equal(r.runs[0].resultInTab, true, op);
      const s = r.state();
      assert.equal(s.notice!.tone, "bad", op);
      assert.equal(s.notice!.text, "The tool refused. Press the same button to try again.", op);
      assert.ok(s.notice!.logRef, `${op}: the log the run bar no longer offers is on the line`);
      assert.equal(s.undos.length, 0, op);
    }
  });

  // Review fix (second round): a failure whose cause has its own fix still said "Press the same button to try again.",
  // which sent the person to the wrong button.
  it("a failure with a known cause says that cause's fix, not the same button", async () => {
    const line = "Python was not found.";
    const fix = "Open Setup and choose Python.";
    const known = { ...FAIL, summary: `${line} ${fix}`, cause: { code: "python_missing", line, fix } };
    for (const [op, args] of [["hideKnown", null], ["forgetBad", null], ["export", {}]] as const) {
      const r = rig({ outcome: () => known });
      await controller.handle(op, args, r.ctx);
      assert.equal(r.state().notice!.text, `${line} ${fix}`, op);
    }
  });

  it("a Stop of those runs is neutral, not a failure", async () => {
    const r = rig({ outcome: () => ({ ok: false, code: null, reason: "cancel", json: null, summary: "Stopped." }) });
    await controller.handle("hideKnown", null, r.ctx);
    assert.equal(r.state().notice!.tone, "neutral");
    assert.equal(r.state().notice!.text, "Stopped. Press the same button to start again.");
  });

  it("Check Meaning leaves its result to the run bar alone (fake run, no model)", async () => {
    // The run is the rig's fake: nothing starts a model or an embedding.
    const r = rig({ dev: true, outcome: () => FAIL });
    await controller.handle("meaning", { ids: ["p-07a8a3536d3d47fe"] }, r.ctx);
    await r.click();
    assert.equal(r.runs[0].args[0], "semantic_check");
    // The run bar keeps the result (log, a stopped Ollama's words, the cause's fix): no second line on the tab.
    assert.equal(r.runs[0].resultInTab, undefined);
    assert.equal(r.state().notice, null);
  });
});

// Plan 4.7b requirement 3 (item 31): a cut check list is completed from the uncut export, once per check, so every
// text is reachable; a failed read says so with Try Again and does not start again by itself.
describe("Problems uncut list", () => {
  it("reads every problem once, merges the rows the check left out, and is no longer cut", async () => {
    const data = fixture<ProjectCheck>("project-check.ok.json");
    const r = rig({ checks: { project: passed("project", { ...data, problems_truncated: true }) } });
    const saved = { ...problemsFiles };
    const extra = { id: "p-extra", language: "German", locale: "de", key: "extraText", file: "lib/l10n/app_de.arb", line: 40, kind: "plural_broken",
      severity: "broken", checks: [], detail: "", english: "{n} items", current: "{n} Dinge", suggested: null, needs_review: false, skip_reason: "x",
      known: false };
    try {
      problemsFiles.tempName = () => "ALL.json";
      problemsFiles.readText = () => JSON.stringify({ schema: "problems-export.v1", problems: [extra, { id: data.problems[0].id }] });
      problemsFiles.removeTemp = () => undefined;
      assert.equal(r.state().snapshot, "loading");
      await controller.handle("loadAll", {}, r.ctx);
      assert.deepEqual(r.runs[0].args, ["problems_export", "my_app", "--include-known", "--out", "ALL.json", "--json"]);
      const s = r.state();
      assert.equal(s.truncated, false);
      assert.equal(s.snapshot, null);
      const added = s.rows.find((x) => x.id === "p-extra")!;
      assert.equal(added.resource, "lib/l10n/app_de.arb");
      assert.equal(added.value, "{n} Dinge");
      // A row the check listed keeps its own data (one row per id).
      assert.equal(s.rows.filter((x) => x.id === data.problems[0].id).length, 1);
      // The export names no places of use: the added row says where to look and keeps Open File (its file and line).
      assert.equal(added.placesUnknown, true);
      assert.equal(added.actions.includes("where"), false);
      assert.equal(added.file?.label, "lib/l10n/app_de.arb:40");
      // A row the check listed is never marked.
      assert.equal(s.rows.find((x) => x.id === data.problems[0].id)!.placesUnknown, undefined);
      await controller.handle("loadAll", {}, r.ctx);
      assert.equal(r.runs.length, 1, "read once per check");
    } finally {
      Object.assign(problemsFiles, saved);
    }
  });

  it("a failed read shows as failed and only Try Again reads it again", async () => {
    const data = fixture<ProjectCheck>("project-check.ok.json");
    const r = rig({ checks: { project: passed("project", { ...data, problems_truncated: true }) },
      outcome: () => ({ ok: false, code: 1, reason: "exit", log: "D:/x.log", summary: "Failed." }) });
    const saved = { ...problemsFiles };
    try {
      problemsFiles.tempName = () => "ALL.json";
      problemsFiles.readText = () => null;
      problemsFiles.removeTemp = () => undefined;
      await controller.handle("loadAll", {}, r.ctx);
      assert.equal(r.state().snapshot, "failed");
      assert.ok(r.state().snapshotFailed!.logRef);
      assert.equal(r.state().truncated, true);
      await controller.handle("loadAll", {}, r.ctx);
      assert.equal(r.runs.length, 1);
      await controller.handle("loadAll", { retry: true }, r.ctx);
      assert.equal(r.runs.length, 2);
    } finally {
      Object.assign(problemsFiles, saved);
    }
  });
});

// The Problems walk (handover items 10, 13, 17, 18, 21): plain result lines, Problems' own import wording, the
// left-out rows of an import check that wrote nothing, and Check Meaning naming where it is turned on.
describe("Problems walk fixes", () => {
  it("Remove and Remove Unused end with one plain result line; Remove offers Undo of every row's run", async () => {
    // Without a backup run (an older tool) the line is a plain notice.
    const plain = rig();
    await controller.handle("remove", { ids: ["p-07a8a3536d3d47fe"] }, plain.ctx);
    assert.equal(plain.state().notice!.text, "1 translation removed. A backup is kept.");
    let n = 0;
    const r = rig({ outcome: (req) => (req.args[0] === "set" ? { json: { schema: "set.v1", backup_run: `set-r${++n}` } }
      : req.args[0] === "restore" ? { json: { schema: "restore.v1", restored: 1, skipped: 0 } } : {}) });
    await controller.handle("remove", { ids: ["p-07a8a3536d3d47fe", "p-49665fd5d8e4caa7"] }, r.ctx);
    assert.ok(r.runs[0].args.includes("--json"), "the answer names the backup run");
    assert.equal(r.state().undos[0].text, "2 translations removed. A backup is kept.");
    await controller.handle("undo", null, r.ctx);
    // Newest first, each run restored once.
    assert.deepEqual(r.runs.filter((x) => x.args[0] === "restore").map((x) => x.args[2]), ["--run=set-r2", "--run=set-r1"]);
    assert.equal(r.state().undos.length, 0);
    // Fix: the Undo of a removal said "Fixes undone"; it says what came back.
    assert.equal(r.state().notice!.text, "Translations put back: 2.");
    const u = rig({ outcome: (req) => (req.args[0] === "keyscan" && !req.args.includes("--preview") ? { json: REMOVED_BANNER } : {}) });
    await controller.handle("removeUnused", { ids: u.state().rows.filter((x) => x.severity === "unused").map((x) => x.id) }, u.ctx);
    await u.click();
    // The tool never writes English, so the line says the English line is deleted by hand.
    assert.equal(u.state().notice!.text, "1 unused text removed from the language files. A backup is kept. Delete it from the English file by hand.");
  });

  // Before: nothing said that a resource sharing the text was never scanned. After: the result line says what to do.
  it("Remove Unused Text names a resource whose code was not checked, in the same result line", async () => {
    const r = rig({ outcome: (req) => (req.args[0] === "keyscan" ? { json: { ...REMOVED_BANNER, unchecked: ["web"],
      files: [{ path: "lib/l10n/app_de.arb", locale: "de" }] } } : {}) });
    await controller.handle("removeUnused", { ids: r.state().rows.filter((x) => x.severity === "unused").map((x) => x.id) }, r.ctx);
    await r.click();
    assert.equal(r.state().notice!.text, "1 unused text removed from the language files. A backup is kept. Delete it from the English file by hand."
      + " The code of web was not checked for unused texts. Search it for each text's ID before deleting its English line.");
  });

  // Before (data loss): a translation two texts shared (one English) was deleted with the unused one. After: the tool
  // keeps it, and the result line says which texts still need it, once even when preview and result both list it.
  it("Remove Unused Text says which translation stays because other texts still need it", async () => {
    const kept = [{ path: "l10n/bundle.l10n.de.json", locale: "de", entry: "On", keys: ["panel.copy"],
      needed_by: [{ resource: "registry", key: "panel.state.on" }] }];
    const r = rig({ outcome: (req) => (req.args[0] === "keyscan" ? { json: { ...REMOVED_BANNER, kept,
      files: [{ path: "lib/l10n/app_de.arb", locale: "de" }] } } : {}) });
    await controller.handle("removeUnused", { ids: r.state().rows.filter((x) => x.severity === "unused").map((x) => x.id) }, r.ctx);
    await r.click();
    assert.equal(r.state().notice!.text, "1 unused text removed from the language files. A backup is kept. Delete it from the English file by hand."
      + " The translation of \"On\" stays in the language files: other texts still need it (panel.state.on).");
  });

  // Review finding 1. Before: a text whose every translation is kept for other texts was told "No translation of
  // oldBanner is left to remove". After: the line says its translation stays and which texts need it.
  it("Remove Unused Text reports a text whose translation is kept as kept, never as having none left", async () => {
    const kept = [{ path: "lib/l10n/app_de.arb", locale: "de", entry: "oldBanner", keys: ["oldBanner"],
      needed_by: [{ resource: "web", key: "oldBanner" }] }];
    const r = rig({ outcome: (req) => (req.args[0] === "keyscan" && req.args.includes("--preview")
      ? { json: { kept, removed_keys: [], files: [{ path: "lib/l10n/app_en.arb", locale: "en" }] } } : {}) });
    const ids = r.state().rows.filter((x) => x.actions.includes("removeUnused")).map((x) => x.id);
    await controller.handle("removeUnusedAt", { ids }, r.ctx);
    await r.clickOneClick("removeUnused");
    assert.doesNotMatch(r.state().notice!.text, /No translation of/);
    assert.match(r.state().notice!.text, /stays in the language files: other texts still need it \(oldBanner\)/);
    assert.match(r.state().notice!.text, /Delete (it|them) from the English file by hand\./);
  });

  // Review findings 2, 5 and 9: texts of two English files go in one removal; the count and Undo cover only the texts
  // whose translations left; a caveat comes only from the removal that ran, never from a preview or a failed run.
  it("Remove Unused Text over two files runs once, counts only removed texts and says caveats only from the removal", async () => {
    const data = fixture<ProjectCheck>("project-check.ok.json");
    const twoFiles = { ...data, unused: [...data.unused, { key: "oldFooter", resource: "lib/l10n/more_en.arb", dynamic: false,
      reason: "", where: [], file: "lib/l10n/more_en.arb", line: 4 }] } as ProjectCheck;
    const kept = [{ path: "lib/l10n/app_de.arb", locale: "de", entry: "Footer", keys: ["oldFooter"],
      needed_by: [{ resource: "app", key: "footer" }] }];
    const r = rig({ checks: { project: passed("project", twoFiles) },
      outcome: (req) => (req.args[0] !== "keyscan" ? {}
        : req.args.includes("--preview") ? { json: { unchecked: ["web"], kept, removed_keys: ["oldBanner"],
          files: [{ path: "lib/l10n/app_de.arb", locale: "de" }] } }
          : { json: { written: true, removed: 1, backup_run: "keyscan-r1", unchecked: [], kept, removed_keys: ["oldBanner"] } }) });
    const ids = r.state().rows.filter((x) => x.actions.includes("removeUnused")).map((x) => x.id);
    assert.equal(ids.length, 2);
    await controller.handle("removeUnusedAt", { ids }, r.ctx);
    await r.clickOneClick("removeUnused");
    const removals = r.runs.filter((x) => x.args[0] === "keyscan" && !x.args.includes("--preview"));
    assert.equal(removals.length, 1, "one removal for both files");
    assert.deepEqual(removals[0].args, ["keyscan", "remove", "--items", "-", "--json", "--", "my_app"]);
    assert.deepEqual(JSON.parse(removals[0].stdin!), [{ resource: "lib/l10n/app_en.arb", key: "oldBanner" },
      { resource: "lib/l10n/more_en.arb", key: "oldFooter" }]);
    const undo = r.state().undos[0];
    assert.match(undo.text, /^1 unused text removed/);
    assert.doesNotMatch(undo.text, /was not checked/);
    assert.match(undo.text, /The translation of "Footer" stays/);
    // The kept text stays listed; the removed one leaves the list.
    const footer = ids.find((id) => r.state().rows.some((x) => x.id === id && x.key === "oldFooter"));
    assert.ok(footer, "the kept text is still listed");
    assert.equal(r.state().rows.filter((x) => ids.includes(x.id)).length, 1);
  });

  // Before: the second file's preview named "web" and its removal failed, yet the first file's result line said "web was
  // not checked". After: caveats come from the removal that ran, so a failed one adds none.
  it("a failed Remove Unused Text run adds no caveat from its preview", async () => {
    const data = fixture<ProjectCheck>("project-check.ok.json");
    const twoFiles = { ...data, unused: [...data.unused, { key: "oldFooter", resource: "lib/l10n/more_en.arb", dynamic: false,
      reason: "", where: [], file: "lib/l10n/more_en.arb", line: 4 }] } as ProjectCheck;
    const r = rig({ checks: { project: passed("project", twoFiles) }, outcome: (req) => (req.args[0] !== "keyscan" ? {}
      : req.args.includes("--preview") ? { json: { unchecked: ["web"], files: [{ path: "lib/l10n/app_de.arb", locale: "de" }] } }
        : (req.stdin || "").includes("lib/l10n/more_en.arb") ? { ok: false, reason: "exit", summary: "The run did not finish." }
          : { json: { written: true, removed: 1 } }) });
    const ids = r.state().rows.filter((x) => x.actions.includes("removeUnused")).map((x) => x.id);
    await controller.handle("removeUnusedAt", { ids }, r.ctx);
    await r.clickOneClick("removeUnused");
    assert.ok(!(r.state().notice?.text || "").includes("was not checked"));
  });

  /** The project check with extra unused texts (key, English file) beside the fixture's oldBanner. */
  const withUnused = (...extra: [string, string][]): ProjectCheck => {
    const data = fixture<ProjectCheck>("project-check.ok.json");
    return { ...data, unused: [...data.unused, ...extra.map(([key, file]) => ({ key, resource: file, dynamic: false,
      reason: "", where: [], file, line: 4 }))] } as ProjectCheck;
  };

  // Review item 1. Before: one refused value made the run exit 1, every row turned red and no Undo was offered,
  // though the other text was deleted. After: only the refused row is red (with its fix), the removed one is
  // counted, and Undo has the backup run.
  it("a Remove Unused Text with one refused value marks only that row and keeps the Undo", async () => {
    const r = rig({ checks: { project: passed("project", withUnused(["oldFooter", "lib/l10n/more_en.arb"])) },
      outcome: (req) => (req.args[0] !== "keyscan" || req.args.includes("--preview") ? {}
        : { ok: false, code: 1, reason: "exit", summary: "The run did not finish.", json: { written: true, removed: 1, backup_run: "keyscan-r1",
          removed_items: [{ resource: "lib/l10n/app_en.arb", key: "oldBanner" }], kept_items: [], kept: [],
          refused_items: [{ resource: "lib/l10n/more_en.arb", key: "oldFooter", path: "lib/l10n/more_de.arb", locale: "de",
            reason: "oldFooter [de] is blocked", codes: ["blocked"] }] } }) });
    const ids = r.state().rows.filter((x) => x.actions.includes("removeUnused")).map((x) => x.id);
    await controller.handle("removeUnusedAt", { ids }, r.ctx);
    await r.clickOneClick("removeUnused");
    const footer = ids.find((id) => r.state().rows.some((x) => x.id === id && x.key === "oldFooter"))!;
    assert.ok(footer, "the refused text stays listed");
    assert.ok(!r.state().rows.some((x) => ids.includes(x.id) && x.key === "oldBanner"), "the removed text leaves the list");
    assert.match(r.state().errors[footer], /locked\. Unlock it on \[Review\]\(tab:review\), then remove it again\./);
    const undo = r.state().undos[0];
    assert.match(undo.text, /^1 unused text removed/);
    assert.match(undo.text, /oldFooter was not removed; its row says why\./);
    await controller.handle("undo", null, r.ctx);
    assert.deepEqual(r.runs[r.runs.length - 1].args, ["restore", "my_app", "--run=keyscan-r1", "--apply", "--json"]);
  });

  // Review item 2. Before: removed_keys named the bare ID, so both rows of "oldBanner" (two English files) left the
  // list though one translation stayed. After: rows are matched by English file and ID.
  it("Remove Unused Text tells two rows with one ID apart by their English file", async () => {
    const r = rig({ checks: { project: passed("project", withUnused(["oldBanner", "lib/l10n/more_en.arb"])) },
      outcome: (req) => (req.args[0] !== "keyscan" || req.args.includes("--preview") ? {}
        : { json: { written: true, removed: 1, backup_run: "keyscan-r1", removed_keys: ["oldBanner"],
          removed_items: [{ resource: "lib/l10n/app_en.arb", key: "oldBanner" }],
          kept_items: [{ resource: "lib/l10n/more_en.arb", key: "oldBanner" }],
          kept: [{ path: "lib/l10n/more_de.arb", locale: "de", entry: "oldBanner", keys: ["oldBanner"], needed_by: [{ resource: "legacy", key: "oldBanner" }] }] } }) });
    const ids = r.state().rows.filter((x) => x.actions.includes("removeUnused")).map((x) => x.id);
    assert.equal(ids.length, 2);
    await controller.handle("removeUnusedAt", { ids }, r.ctx);
    await r.clickOneClick("removeUnused");
    const left = r.state().rows.filter((x) => ids.includes(x.id));
    assert.deepEqual(left.map((x) => [x.key, x.resource]), [["oldBanner", "lib/l10n/more_en.arb"]]);
    assert.match(r.state().undos[0].text, /^1 unused text removed/);
  });

  // Review items 3 and 6. Before: one --item FILE KEY per text, past the Windows command line limit at a few hundred
  // texts, and an ID starting with "-" read as an option. After: one short command, the list on stdin.
  it("Remove Unused Text sends any number of texts, and IDs starting with a dash, on stdin", async () => {
    const extra: [string, string][] = Array.from({ length: 600 }, (_, i) => [`spareText${i}`, `lib/l10n/part${i % 7}_en.arb`]);
    extra.push(["-dash", "lib/l10n/app_en.arb"]);
    const r = rig({ checks: { project: passed("project", withUnused(...extra)) } });
    const ids = r.state().rows.filter((x) => x.actions.includes("removeUnused")).map((x) => x.id);
    assert.equal(ids.length, 602);
    await controller.handle("removeUnusedAt", { ids }, r.ctx);
    await r.clickOneClick("removeUnused");
    const removal = r.runs.find((x) => x.args[0] === "keyscan" && !x.args.includes("--preview"))!;
    assert.ok(removal.args.join(" ").length < 100, "the command line does not grow with the texts");
    assert.ok(!removal.args.includes("-dash"));
    const sent = JSON.parse(removal.stdin!) as { resource: string; key: string }[];
    assert.equal(sent.length, 602);
    assert.ok(sent.some((i) => i.key === "-dash" && i.resource === "lib/l10n/app_en.arb"));
  });

  // Review item 4. Before: a project whose changes are not allowed answered written false with exit 0, and the screen
  // said the texts were removed and hid them. After: the rows stay and the line says nothing was written, with its fix.
  it("Remove Unused Text that wrote nothing keeps the rows and says how to allow changes", async () => {
    const answer = { json: { written: false, not_written: "not_approved", removed: 0, removed_keys: [], removed_items: [], backup_run: null,
      files: [{ path: "lib/l10n/app_de.arb", locale: "de" }] } };
    const r = rig({ outcome: (req) => (req.args[0] === "keyscan" && !req.args.includes("--preview") ? answer : {}) });
    const ids = r.state().rows.filter((x) => x.actions.includes("removeUnused")).map((x) => x.id);
    await controller.handle("removeUnusedAt", { ids }, r.ctx);
    await r.clickOneClick("removeUnused");
    assert.ok(r.runs.some((x) => x.args[0] === "keyscan" && !x.args.includes("--preview")), "the removal ran");
    assert.ok(ids.every((id) => r.state().rows.some((x) => x.id === id)), "the rows stay listed");
    assert.equal(r.state().undos.length, 0);
    assert.equal(r.state().notice!.tone, "warn");
    assert.doesNotMatch(r.state().notice!.text, /removed from the language files/);
    assert.match(r.state().notice!.text, /^Nothing was removed: .* Allow Changes/);
  });

  // Safety: a removal whose answer could not be read (no document) was counted as removing every picked text.
  it("Remove Unused Text with no readable answer claims nothing and keeps the rows", async () => {
    const r = rig();
    const ids = r.state().rows.filter((x) => x.actions.includes("removeUnused")).map((x) => x.id);
    await controller.handle("removeUnusedAt", { ids }, r.ctx);
    await r.clickOneClick("removeUnused");
    assert.ok(ids.every((id) => r.state().rows.some((x) => x.id === id)));
    assert.equal(r.state().undos.length, 0);
    assert.match(r.state().notice!.text, /could not be read\. Check again to see what is left\./);
    // Every problem fixable: the warning carries the button that clears it, not a sentence about a button elsewhere.
    assert.deepEqual(r.state().notice!.fix, { label: "Check Again", command: "saropaTranslate.refreshScreen" });
  });

  // Fix: after a removal English still holds the text, so the next check lists it with Remove again; a second press
  // wrote nothing and still said "1 unused text removed".
  it("Remove Unused Text with only the English file left to change writes nothing and says to delete it by hand", async () => {
    const r = rig({ outcome: (req) => (req.args[0] === "keyscan" && req.args.includes("--preview")
      ? { json: { files: [{ path: "lib/l10n/app_en.arb", locale: "en" }] } } : {}) });
    const ids = r.state().rows.filter((x) => x.actions.includes("removeUnused")).map((x) => x.id);
    await controller.handle("removeUnusedAt", { ids }, r.ctx);
    await r.clickOneClick("removeUnused");
    assert.ok(!r.runs.some((x) => x.args[0] === "keyscan" && !x.args.includes("--preview")), "no removal run");
    assert.equal(r.state().notice!.tone, "warn");
    assert.match(r.state().notice!.text, /Delete (it|them) from the English file by hand\./);
    // The rows stay listed: nothing was removed.
    assert.ok(ids.every((id) => r.state().rows.some((x) => x.id === id)));
  });

  // Plan 9.8 (undo not confirm): Remove Unused Text ran only after a question, although the removal keeps a backup.
  it("Remove Unused Text removes on its one click and offers an Undo that puts the files back", async () => {
    const r = rig({ outcome: (req) => (req.args[0] === "keyscan" && !req.args.includes("--preview")
      ? { json: { ...REMOVED_BANNER, backup_run: "keyscan-r1" } }
      : req.args[0] === "restore" ? { json: { schema: "restore.v1", kind: "files", restored: 2 } } : {}) });
    const ids = r.state().rows.filter((x) => x.actions.includes("removeUnused")).map((x) => x.id);
    // The token covers every removable row; the button names its rows just before the click.
    assert.ok(r.state().removeUnusedClick);
    assert.deepEqual((r.oneClicks.removeUnused as { ids: string[] }).ids, ids);
    await controller.handle("removeUnusedAt", { ids }, r.ctx);
    await r.clickOneClick("removeUnused");
    assert.equal(r.confirms.length, 0, "no question first");
    const removal = r.runs.find((x) => x.args[0] === "keyscan" && !x.args.includes("--preview"))!;
    // The click is the tool's "yes": the run carries it, and --json names the backup run.
    assert.equal(removal.clicked, true);
    assert.ok(removal.args.includes("--json"));
    assert.equal(r.state().undos[0].text, "1 unused text removed from the language files. A backup is kept. Delete it from the English file by hand.");
    assert.ok(!r.state().rows.some((x) => ids.includes(x.id)));
    await controller.handle("undo", null, r.ctx);
    const undo = r.runs[r.runs.length - 1];
    assert.deepEqual(undo.args, ["restore", "my_app", "--run=keyscan-r1", "--apply", "--json"]);
    assert.equal(r.state().notice!.text, "Undone: the unused texts are back in every language file.");
    // The rows are listed again at once.
    assert.ok(ids.every((id) => r.state().rows.some((x) => x.id === id)));
  });

  it("a Remove Unused Text click without named rows, or for rows its token did not cover, removes nothing and says so", async () => {
    const r = rig();
    // The state hands out the token, as a redraw does.
    r.state();
    await r.clickOneClick("removeUnused");
    await controller.handle("removeUnusedAt", { ids: ["made-up"] }, r.ctx);
    await r.clickOneClick("removeUnused");
    assert.equal(r.runs.length, 0);
    assert.equal(r.state().notice!.tone, "warn");
    assert.equal(r.state().notice!.text, "The list changed before the click, so nothing was removed. Check again for the new list.");
    assert.deepEqual(r.state().notice!.fix, { label: "Check Again", command: "saropaTranslate.refreshScreen" });
  });

  // Style guide 7.14 and 7.11: one failure line, in the action bar's card, with its fix; the run bar steps aside.
  it("a failed export says it once under the action bar, with its fix", async () => {
    const r = rig({ outcome: () => ({ ok: false, reason: "exit", summary: "The run did not finish." }) });
    await controller.handle("export", {}, r.ctx);
    assert.equal(r.runs[0].resultInTab, true);
    assert.equal(r.state().notice!.text, "The run did not finish. Press the export button to try again.");
    for (const op of ["export", "importCorrections", "dismissExport", "hideKnown"]) {
      assert.equal(controller.anchor!(op, {}, r.ctx), "actions");
    }
  });

  it("a run is anchored to the place of its button: the block, the totals line or the clicked row's card", () => {
    const r = rig();
    assert.equal(controller.anchor!("fix", { ids: ["a", "b"], from: "block" }, r.ctx), "block");
    assert.equal(controller.anchor!("removeUnused", { ids: ["a"], from: "totals" }, r.ctx), "totals");
    assert.equal(controller.anchor!("fix", { ids: ["a", "b"], from: "made-up" }, r.ctx), "actions");
    assert.equal(controller.anchor!("accept", { ids: ["a", "b"], row: "a" }, r.ctx), "row:a");
  });

  it("an export of one problem reads in the singular", async () => {
    const r = rig({ outcome: () => ({ json: { schema: "problems-export-result.v1", file: "D:/my_app/reports/p.json", problems: 1 } }) });
    await controller.handle("export", {}, r.ctx);
    assert.equal(r.state().exported!.text, "Exported 1 problem (all problems) to D:/my_app/reports/p.json.");
  });

  it("Check Meaning with Model is offered only where it can run, and a forged click in a build without models says why", async () => {
    // A build without model runs never offers it, developer functions or not.
    assert.ok(!rig({ dev: true, translation: false }).state().rows[0].translatorActions!.includes("meaning"));
    const none = rig({ translation: false });
    await controller.handle("meaning", { ids: ["p-07a8a3536d3d47fe"] }, none.ctx);
    assert.match(none.state().notice!.text, /runs no models/);
    assert.equal(none.confirms.length, 0);
    const plain = rig();
    await controller.handle("meaning", { ids: ["p-07a8a3536d3d47fe"] }, plain.ctx);
    assert.equal(plain.confirms[0].action, "Check Meaning with Model");
  });

  it("without cross-tab opening, Translate These names the Translate screen", async () => {
    const r = rig();
    r.ctx.open = undefined;
    const lang = r.state().languages.find((l) => l.missing > 0)!;
    await controller.handle("translateMissing", { locale: lang.locale }, r.ctx);
    assert.equal(r.state().notice!.text, "Translate runs from its own tab.");
    assert.deepEqual(r.state().notice!.fix, { label: "Open Translate", tab: "translate" });
  });

  it("Import Corrections from Problems uses its own wording and lists left-out rows when nothing is written", async () => {
    const saved = { ...reviewHooks };
    try {
      reviewHooks.pickFile = async () => "D:/answers.json";
      reviewHooks.writeTemp = () => "CORR.json";
      reviewHooks.removeTemp = () => undefined;
      // Not a corrections file: the line names Export for AI, never Review's spreadsheet column.
      reviewHooks.readText = () => JSON.stringify({ problems: [] });
      const r = rig();
      await controller.handle("importCorrections", { origin: "ai" }, r.ctx);
      assert.match(r.state().notice!.text, /Use Brief for AI Tool, fill its overrides list/);
      assert.doesNotMatch(r.state().notice!.text, /Translator|Corrected translation column/);
      // A file whose every row is refused: nothing is written, and each left-out row is listed by ID with its reason.
      reviewHooks.readText = () => JSON.stringify({ overrides: [{ locale: "de", key: "greetingName", from_value: "x", new_value: "y" }] });
      const n = rig({ outcome: () => ({ json: { schema: "import.v1", dry_run: true, counts: { apply: 0 },
        problems: [{ status: "drift", locale: "de", key: "greetingName", reason: "The text changed since the export." }] } }) });
      await controller.handle("importCorrections", { origin: "ai" }, n.ctx);
      assert.equal(n.runs.length, 1, "only the read-only check ran");
      assert.deepEqual(n.state().importRefused, [{ label: "de · greetingName", reason: "The text changed since the export.", id: "p-07a8a3536d3d47fe" }]);
    } finally {
      Object.assign(reviewHooks, saved);
    }
  });
});

// W9 (UX redesign section 8): Overview's Repairs needed card is drawn on Problems and run by Overview's controller.
describe("problems: the Repairs needed card", () => {
  it("lists the languages with broken texts and runs the safe-fix preview with a memory part of its own", async () => {
    const r = rig();
    const state = controller.state(r.ctx) as { repairs: { cards: { id: string; total: number }[] } };
    const card = state.repairs.cards.find((c) => c.id === "repairs");
    assert.ok(card && card.total > 0, "the card names the broken texts");
    assert.equal(controller.anchor!("card", { id: "repairs" }, r.ctx), "card:repairs", "its run bar opens in the card");
    await controller.handle("card", { id: "repairs" }, r.ctx);
    assert.equal(r.runs[0].args[0], "repair");
    assert.ok(r.runs[0].args.includes("--preview"), "a preview first: nothing is written by this run");
    // The card's memory is kept apart from this tab's (both use `busy`).
    assert.equal(typeof (r.ctx.memory as Record<string, unknown>).repairCard, "object");
    assert.ok(Array.isArray((r.ctx.memory as Record<string, unknown>).busy));
  });

  // W10: the home's per-language Write Safe Fixes and Retranslate live in this card; a card narrowed to one language
  // (Problems filtered to it) names it, and only that language is repaired.
  it("repairs one language when the click names it, and nothing for a language the card does not list", async () => {
    const r = rig();
    const state = controller.state(r.ctx) as { repairs: { cards: { id: string; languages: { locale: string }[] }[] } };
    const one = state.repairs.cards.find((c) => c.id === "repairs")!.languages[0].locale;
    await controller.handle("card", { id: "repairs", locale: one }, r.ctx);
    const args = r.runs[0].args;
    assert.deepEqual(args.filter((_a, i) => args[i - 1] === "--locale"), [one]);
    const stale = rig();
    await controller.handle("card", { id: "repairs", locale: "xx" }, stale.ctx);
    assert.equal(stale.runs.length, 0, "a language the card does not list writes nothing");
  });

  // W10: after Allow Changes, the card's "not allowed" line stayed until closed or clicked again.
  it("the card's not-allowed line clears itself once changes are allowed", async () => {
    const review = (approved: boolean) => passed("review", { approval: { approved, name: "my_app" },
      exportFolder: path.join(FOLDER, "reports") } as unknown);
    const r = rig({ checks: { review: review(false) } });
    const cardOf = () => (controller.state(r.ctx) as { repairs: { cards: { id: string; result: { line: string } | null }[] } })
      .repairs.cards.find((c) => c.id === "repairs")!;
    await controller.handle("card", { id: "repairs" }, r.ctx);
    assert.equal(r.runs.length, 0);
    assert.match(cardOf().result!.line, /Allow/);
    // The Review check reads the new approval after the click (changeApproval); the line goes on the next draw.
    r.checks.review = review(true);
    assert.equal(cardOf().result, null);
  });

  // keyscan_undo gaps a-c: every ending of a removal says what happened and offers Undo when files may have changed.
  /** Run a Remove Unused Text click whose removal answers *removal*; the record-run answer is *record*. */
  async function removeWith(removal: Partial<RunOutcome>, record: unknown, logText = "Removal run keyscan-20261205T101010Z-abcd1234 started; x") {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "ks-log-"));
    const log = path.join(dir, "removal.log");
    fs.writeFileSync(log, logText, "utf8");
    const r = rig({ outcome: (req) => (req.args[0] !== "keyscan" || req.args.includes("--preview") ? {}
      : req.args.includes("--record-run") ? { json: record } : { log, ...removal }) });
    const ids = r.state().rows.filter((x) => x.actions.includes("removeUnused")).map((x) => x.id);
    await controller.handle("removeUnusedAt", { ids }, r.ctx);
    await r.clickOneClick("removeUnused");
    return { r, ids };
  }
  const RUN = "keyscan-20261205T101010Z-abcd1234";

  it("a removal stopped with no answer records its Undo from the run id in its log and offers it", async () => {
    const { r, ids } = await removeWith({ ok: false, code: null, reason: "cancel", json: null },
      { recorded: true, backup_run: RUN });
    assert.deepEqual(r.runs.find((x) => x.args.includes("--record-run"))!.args, ["keyscan", "remove", "--record-run", RUN, "--json", "--", "my_app"]);
    const undo = r.state().undos[0];
    assert.match(undo.text, /may have been removed from the language files\. Undo puts every language file back/);
    // Nothing is claimed as removed: the rows stay listed.
    assert.ok(ids.every((id) => r.state().rows.some((x) => x.id === id)));
    await controller.handle("undo", null, r.ctx);
    assert.deepEqual(r.runs[r.runs.length - 1].args, ["restore", "my_app", `--run=${RUN}`, "--apply", "--json"]);
  });

  it("a removal whose answer cannot be read offers the Undo of its run", async () => {
    const { r } = await removeWith({ ok: true, json: null }, { recorded: true, backup_run: RUN });
    assert.match(r.state().undos[0].text, /answer could not be read, so some texts may have been removed/);
    assert.equal(r.state().notice, null);
  });

  it("a failed removal whose run has no backup keeps the red rows and offers no Undo", async () => {
    const { r, ids } = await removeWith({ ok: false, code: 1, reason: "exit", json: null, summary: "failed" },
      { recorded: false, backup_run: null });
    assert.equal(r.state().undos.length, 0);
    assert.ok(ids.some((id) => r.state().errors[id]));
  });

  it("a removal that stopped early says which texts are left and keeps the Undo", async () => {
    const { r } = await removeWith({ ok: false, code: 1, reason: "exit", summary: "failed",
      json: { ...REMOVED_BANNER, backup_run: RUN, interrupted: "disk gone" } }, null);
    const undo = r.state().undos[0];
    assert.match(undo.text, /^1 unused text removed/);
    assert.match(undo.text, /The removal stopped early, so some texts were left\. Remove them again\./);
  });

  it("a removal whose Undo could not be recorded says Undo is not available instead of 'A backup is kept'", async () => {
    const { r } = await removeWith({ json: { ...REMOVED_BANNER, backup_run: null, backup_folder: "D:\\backups\\my_app\\run" } }, null);
    assert.equal(r.state().undos.length, 0);
    const notice = r.state().notice!;
    assert.equal(notice.tone, "warn");
    assert.match(notice.text, /Undo is not available; Open Log shows the folder with the files as they were\./);
    assert.doesNotMatch(notice.text, /A backup is kept/);
  });
});
